"""Persistência S3/local e cache multi-tenant de políticas treinadas do VegaAgent."""
from __future__ import annotations

import io
import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

_POLICY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
POLICY_FILES = ("heads.npz", "calibration.json", "questions.json", "manifest.json", "manifest.sig")


def sanitize_policy_id(policy_id: str | None) -> str | None:
    if policy_id is None:
        return None
    cleaned = policy_id.strip()
    if not cleaned:
        return None
    if not _POLICY_ID_RE.match(cleaned):
        raise ValueError(
            "policy_id inválido: use apenas letras, números, '-' e '_' (máx. 80 caracteres)."
        )
    return cleaned


def _env_first(*names: str) -> str | None:
    for name in names:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return None


@dataclass(frozen=True)
class S3Config:
    bucket: str
    region: str
    endpoint_url: str | None
    access_key_id: str | None
    secret_access_key: str | None
    prefix: str

    @classmethod
    def from_env(cls) -> "S3Config | None":
        bucket = _env_first("STORAGE_S3_BUCKET", "BUCKET")
        if not bucket:
            return None
        prefix = (_env_first("LAYA_S3_PREFIX") or "laya-vega/policies").strip("/")
        return cls(
            bucket=bucket,
            region=_env_first("STORAGE_S3_REGION", "REGION") or "auto",
            endpoint_url=_env_first("STORAGE_S3_ENDPOINT_URL", "ENDPOINT_URL", "ENDPOINT"),
            access_key_id=_env_first("STORAGE_S3_ACCESS_KEY_ID", "ACCESS_KEY_ID"),
            secret_access_key=_env_first("STORAGE_S3_SECRET_ACCESS_KEY", "SECRET_ACCESS_KEY"),
            prefix=prefix,
        )


def pack_policy_dir(dir_path: Path) -> bytes:
    """Empacota os artefatos de save_calibration() em .zip preservando hashes do manifest.json."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in POLICY_FILES:
            fpath = dir_path / fname
            if fpath.is_file():
                zf.write(fpath, arcname=fname)
    return buf.getvalue()


class PolicyStore:
    """Armazena policy.zip + meta.json por organização no Bucket S3 (ou em disco local no dev)."""

    def __init__(self, local_dir: str | Path | None = None, s3_config: S3Config | None = None) -> None:
        self.s3_config = s3_config if s3_config is not None else S3Config.from_env()
        self.local_dir = Path(local_dir or os.environ.get("LAYA_POLICY_DIR") or "/tmp/laya-policies")
        self._s3 = None

    @property
    def backend_name(self) -> str:
        return "s3" if self.s3_config else "local"

    def _client(self):
        if self._s3 is None:
            assert self.s3_config is not None
            self._s3 = boto3.client(
                "s3",
                region_name=self.s3_config.region,
                endpoint_url=self.s3_config.endpoint_url,
                aws_access_key_id=self.s3_config.access_key_id,
                aws_secret_access_key=self.s3_config.secret_access_key,
                config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
            )
        return self._s3

    def _s3_key(self, policy_id: str, filename: str) -> str:
        assert self.s3_config is not None
        return f"{self.s3_config.prefix}/{policy_id}/{filename}" if self.s3_config.prefix else f"{policy_id}/{filename}"

    def _local_policy_dir(self, policy_id: str) -> Path:
        return self.local_dir / policy_id

    def save_policy_dir(self, policy_id: str, dir_path: Path, meta: dict[str, Any]) -> dict[str, Any]:
        pid = sanitize_policy_id(policy_id)
        assert pid is not None
        zip_bytes = pack_policy_dir(dir_path)
        enriched_meta = {
            **meta,
            "policy_id": pid,
            "storage": self.backend_name,
            "size_bytes": len(zip_bytes),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        meta_bytes = json.dumps(enriched_meta, ensure_ascii=False, indent=2).encode("utf-8")

        if self.s3_config:
            client = self._client()
            client.put_object(
                Bucket=self.s3_config.bucket,
                Key=self._s3_key(pid, "policy.zip"),
                Body=zip_bytes,
                ContentType="application/zip",
            )
            client.put_object(
                Bucket=self.s3_config.bucket,
                Key=self._s3_key(pid, "meta.json"),
                Body=meta_bytes,
                ContentType="application/json",
            )
        else:
            target = self._local_policy_dir(pid)
            target.mkdir(parents=True, exist_ok=True)
            (target / "policy.zip").write_bytes(zip_bytes)
            (target / "meta.json").write_bytes(meta_bytes)
        return enriched_meta

    def load_policy_zip(self, policy_id: str) -> tuple[bytes, dict[str, Any]] | None:
        pid = sanitize_policy_id(policy_id)
        if not pid:
            return None

        if self.s3_config:
            client = self._client()
            try:
                zip_obj = client.get_object(Bucket=self.s3_config.bucket, Key=self._s3_key(pid, "policy.zip"))
                zip_bytes = zip_obj["Body"].read()
            except ClientError as exc:
                code = (exc.response.get("Error") or {}).get("Code", "")
                if code in ("NoSuchKey", "404", "NotFound"):
                    return None
                raise
            meta: dict[str, Any] = {"policy_id": pid, "storage": "s3"}
            try:
                meta_obj = client.get_object(Bucket=self.s3_config.bucket, Key=self._s3_key(pid, "meta.json"))
                meta = json.loads(meta_obj["Body"].read().decode("utf-8"))
            except (ClientError, ValueError):
                pass
            return zip_bytes, meta

        pdir = self._local_policy_dir(pid)
        zip_path = pdir / "policy.zip"
        if not zip_path.is_file():
            return None
        meta = {"policy_id": pid, "storage": "local"}
        meta_path = pdir / "meta.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return zip_path.read_bytes(), meta

    def get_policy_meta(self, policy_id: str) -> dict[str, Any] | None:
        pid = sanitize_policy_id(policy_id)
        if not pid:
            return None
        if self.s3_config:
            client = self._client()
            try:
                meta_obj = client.get_object(Bucket=self.s3_config.bucket, Key=self._s3_key(pid, "meta.json"))
                return json.loads(meta_obj["Body"].read().decode("utf-8"))
            except ClientError as exc:
                code = (exc.response.get("Error") or {}).get("Code", "")
                if code in ("NoSuchKey", "404", "NotFound"):
                    return None
                raise
        meta_path = self._local_policy_dir(pid) / "meta.json"
        if meta_path.is_file():
            return json.loads(meta_path.read_text(encoding="utf-8"))
        return None

    def delete_policy(self, policy_id: str) -> bool:
        pid = sanitize_policy_id(policy_id)
        if not pid:
            return False
        existed = False
        if self.s3_config:
            client = self._client()
            for fname in ("policy.zip", "meta.json"):
                key = self._s3_key(pid, fname)
                try:
                    client.head_object(Bucket=self.s3_config.bucket, Key=key)
                    existed = True
                    client.delete_object(Bucket=self.s3_config.bucket, Key=key)
                except (ClientError, BotoCoreError):
                    pass
            return existed

        pdir = self._local_policy_dir(pid)
        for fname in ("policy.zip", "meta.json"):
            fpath = pdir / fname
            if fpath.is_file():
                existed = True
                fpath.unlink()
        try:
            if pdir.is_dir():
                pdir.rmdir()
        except OSError:
            pass
        return existed


class PolicyManager:
    """Alterna heads/calibrations leves sobre um único VegaAgent sem recarregar o leitor LLM."""

    def __init__(self, agent: Any, store: PolicyStore) -> None:
        self.agent = agent
        self.store = store
        self._cache: dict[str, dict[str, Any]] = {}

    def cached_policy_ids(self) -> list[str]:
        return sorted(self._cache.keys())

    def _clear_agent_state(self) -> None:
        self.agent.vega.heads = {}
        self.agent.calibration = None
        self.agent._novelty = None
        if hasattr(self.agent, "policy_questions"):
            self.agent.policy_questions = None

    def _snapshot_from_agent(self, meta: dict[str, Any]) -> dict[str, Any]:
        return {
            "heads": dict(self.agent.vega.heads),
            "calibration": self.agent.calibration,
            "novelty": getattr(self.agent, "_novelty", None),
            "policy_questions": getattr(self.agent, "policy_questions", None),
            "meta": meta,
        }

    def _apply_snapshot(self, snap: dict[str, Any]) -> None:
        self.agent.vega.heads = dict(snap["heads"])
        self.agent.calibration = snap["calibration"]
        self.agent._novelty = snap["novelty"]
        if hasattr(self.agent, "policy_questions") or snap.get("policy_questions") is not None:
            self.agent.policy_questions = snap.get("policy_questions")

    def activate(self, policy_id: str | None) -> dict[str, Any] | None:
        """Ativa a política do tenant (se existir) ou reseta o agente para zero-shot limpo."""
        pid = sanitize_policy_id(policy_id)
        if not pid:
            self._clear_agent_state()
            return None

        snap = self._cache.get(pid)
        if snap is not None:
            self._apply_snapshot(snap)
            return snap["meta"]

        loaded = self.store.load_policy_zip(pid)
        if loaded is None:
            self._clear_agent_state()
            return None

        zip_bytes, meta = loaded
        self._clear_agent_state()
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "policy.zip"
            zip_path.write_bytes(zip_bytes)
            load_info = self.agent.load_calibration(str(zip_path))
        meta = {**meta, "verified": load_info.get("verified"), "heads_loaded": load_info.get("heads", [])}
        snap = self._snapshot_from_agent(meta)
        self._cache[pid] = snap
        return meta

    def get_status(self, policy_id: str) -> dict[str, Any]:
        pid = sanitize_policy_id(policy_id)
        assert pid is not None
        snap = self._cache.get(pid)
        if snap is not None:
            self._apply_snapshot(snap)
            thresholds = self.agent.thresholds() if hasattr(self.agent, "thresholds") else {}
            return {"active": True, "policy_id": pid, "meta": snap["meta"], "thresholds": thresholds}

        meta = self.store.get_policy_meta(pid)
        if meta is None:
            return {"active": False, "policy_id": pid, "meta": None, "thresholds": None}
        # Se existe no storage mas não está no cache em RAM, carrega sob demanda para exibir thresholds reais
        activated_meta = self.activate(pid)
        thresholds = self.agent.thresholds() if hasattr(self.agent, "thresholds") else {}
        return {"active": True, "policy_id": pid, "meta": activated_meta or meta, "thresholds": thresholds}

    def fit_and_save(
        self,
        policy_id: str,
        rows: list[dict[str, Any]],
        questions: dict[str, Any] | None = None,
        calibrate: bool = True,
        target_precision: float = 0.95,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        pid = sanitize_policy_id(policy_id)
        assert pid is not None
        self._clear_agent_state()
        report = self.agent.fit(
            rows,
            questions=questions,
            calibrate=calibrate,
            target_precision=target_precision,
        )
        thresholds = self.agent.thresholds() if hasattr(self.agent, "thresholds") else {}
        meta_input = {
            "n_rows": report.get("n_rows", len(rows)),
            "n_fit": report.get("n_fit", 0),
            "n_calibrate": report.get("n_calibrate", 0),
            "serving": report.get("serving", []),
            "kept": report.get("kept", []),
            "heads": report.get("heads", {}),
            "target_precision": target_precision,
            "calibrated": self.agent.calibration is not None,
            "thresholds": thresholds,
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            self.agent.save_calibration(str(tmp_dir))
            saved_meta = self.store.save_policy_dir(pid, tmp_dir, meta_input)

        self._cache[pid] = self._snapshot_from_agent(saved_meta)
        return report, saved_meta

    def delete(self, policy_id: str) -> bool:
        pid = sanitize_policy_id(policy_id)
        assert pid is not None
        was_cached = pid in self._cache
        self._cache.pop(pid, None)
        self._clear_agent_state()
        deleted_store = self.store.delete_policy(pid)
        return was_cached or deleted_store
