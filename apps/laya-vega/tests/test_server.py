"""Testes do micro-serviço laya-vega: auth, isolamento multi-tenant, fit/S3 e reset."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from policy_store import PolicyStore  # noqa: E402
from server import create_app  # noqa: E402


class FakeVegaAgent:
    """Stub determinístico simulando laya.Agent(vegaml=True) para validar o servidor HTTP."""

    model_id = "nandakishorm/vega-U"
    context_tokens = 73728

    def __init__(self) -> None:
        self.vega = SimpleNamespace(heads={})
        self.calibration = None
        self._novelty = None
        self.policy_questions = None

    def predict(self, state, questions, min_confidence=None):
        answers = {}
        for qid, q in questions.items():
            options = list((q.get("criteria") or {}).keys())
            trained = qid in self.vega.heads
            choice = self.vega.heads[qid][0] if trained else options[0]
            route = "auto" if (trained or len(options) <= 2) else "review"
            answers[qid] = {
                "type": q.get("type", "choice"),
                "choice": choice,
                "confidence": 0.96 if trained else 0.78,
                "answer_confidence": 0.96 if trained else 0.78,
                "probabilities": {choice: 0.96 if trained else 0.78},
                "prediction_set": [choice] if route == "auto" else options[:2],
                "abstain": False,
                "unbound": False,
                "readout": "head" if trained else "engine",
                "route": route,
                "route_reason": "band: fitted head" if trained else "conformal set",
                "calibrated": self.calibration is not None,
            }
        return {
            "answers": answers,
            "usage": {"input_tokens": max(1, len(str(state)) // 4), "output_tokens": 0},
            "latency_ms": 12.5,
            "modality": "text",
            "calibrated": self.calibration is not None,
        }

    def fit(self, rows, questions=None, calibrate=True, target_precision=0.95):
        if len(rows) < 5:
            raise ValueError(f"fit needs at least 5 labelled rows for these questions; got {len(rows)}.")
        gold_sample = rows[0].get("gold") or {}
        heads_report = {}
        for qid, val in gold_sample.items():
            self.vega.heads[qid] = (val, 0.94)
            heads_report[qid] = {"fitted": True, "used_by_auto": True, "cv_accuracy": 0.94, "engine_accuracy": 0.79}
        self.calibration = {"calibrated": calibrate, "target_precision": target_precision}
        return {
            "heads": heads_report,
            "n_rows": len(rows),
            "n_fit": max(1, int(len(rows) * 0.75)),
            "n_calibrate": len(rows) - max(1, int(len(rows) * 0.75)),
            "serving": sorted(heads_report.keys()),
            "kept": sorted(heads_report.keys()),
        }

    def thresholds(self):
        return {
            "policy": "band" if self.calibration else "conformal set + abstain",
            "heads": {q: {"cv_accuracy": cv, "serving": True} for q, (_val, cv) in self.vega.heads.items()},
        }

    def save_calibration(self, path: str):
        out = Path(path)
        (out / "heads.npz").write_bytes(b"fake-npz")
        (out / "calibration.json").write_text(
            json.dumps({"heads": {k: list(v) for k, v in self.vega.heads.items()}, "cal": self.calibration}),
            encoding="utf-8",
        )
        (out / "manifest.json").write_text(json.dumps({"format": "laya-policy/1"}), encoding="utf-8")
        return {"path": path, "heads": sorted(self.vega.heads.keys()), "calibrated": self.calibration is not None}

    def load_calibration(self, path: str):
        with zipfile.ZipFile(path, "r") as zf:
            payload = json.loads(zf.read("calibration.json").decode("utf-8"))
        self.vega.heads = {k: tuple(v) for k, v in (payload.get("heads") or {}).items()}
        self.calibration = payload.get("cal")
        return {"heads": sorted(self.vega.heads.keys()), "calibrated": self.calibration is not None, "verified": {"status": "ok"}}


SAMPLE_QUESTIONS = {
    "segmento": {
        "type": "choice",
        "instructions": "Qual o segmento?",
        "criteria": {"Dental": "Dentista", "Medical": "Médico", "Indefinido": "Não informado"},
    }
}


def test_health_auth_isolamento_persistencia_e_reset(tmp_path):
    agent = FakeVegaAgent()
    store = PolicyStore(local_dir=tmp_path)
    app = create_app(agent=agent, policy_store=store, api_key="segredo-laya-vega")
    client = TestClient(app)

    # 1. /health não exige auth
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.json()["context_tokens"] == 73728

    # 2. Rotas /v1 exigem Bearer token
    unauth = client.post("/v1/systemone", json={"state": "Sou dentista", "questions": SAMPLE_QUESTIONS})
    assert unauth.status_code == 401

    headers = {"Authorization": "Bearer segredo-laya-vega"}

    # 3. Erro 422 quando fit recebe linhas insuficientes
    bad_fit = client.post(
        "/v1/fit",
        headers=headers,
        json={"policy_id": "org_univet", "rows": [{"state": "oi", "gold": {"segmento": "Medical"}}], "questions": SAMPLE_QUESTIONS},
    )
    assert bad_fit.status_code == 422
    assert "at least 5" in bad_fit.json()["detail"]

    # 4. Fit em org_univet treina e persiste no store
    rows = [{"state": f"Sou cirurgiao {i}", "gold": {"segmento": "Medical"}} for i in range(6)]
    ok_fit = client.post(
        "/v1/fit",
        headers=headers,
        json={"policy_id": "org_univet", "rows": rows, "questions": SAMPLE_QUESTIONS},
    )
    assert ok_fit.status_code == 200
    body = ok_fit.json()
    assert body["report"]["serving"] == ["segmento"]
    assert (tmp_path / "org_univet" / "policy.zip").is_file()

    # 5. Isolamento multi-tenant: org_univet usa head ("Medical"/"auto"), org_outra usa zero-shot ("Dental"/"review")
    res_univet = client.post(
        "/v1/systemone",
        headers=headers,
        json={"state": "Texto neutro", "questions": SAMPLE_QUESTIONS, "policy_id": "org_univet"},
    ).json()
    assert res_univet["policy_active"] is True
    assert res_univet["answers"]["segmento"]["choice"] == "Medical"
    assert res_univet["answers"]["segmento"]["route"] == "auto"

    res_other = client.post(
        "/v1/systemone",
        headers=headers,
        json={"state": "Texto neutro", "questions": SAMPLE_QUESTIONS, "policy_id": "org_outra"},
    ).json()
    assert res_other["policy_active"] is False
    assert res_other["answers"]["segmento"]["choice"] == "Dental"
    assert res_other["answers"]["segmento"]["readout"] == "engine"

    # 6. Limpa cache em RAM e confirma reload transparente a partir do zip salvo
    app.state.policy_manager._cache.clear()
    res_reload = client.post(
        "/v1/systemone",
        headers=headers,
        json={"state": "Texto neutro", "questions": SAMPLE_QUESTIONS, "policy_id": "org_univet"},
    ).json()
    assert res_reload["policy_active"] is True
    assert res_reload["answers"]["segmento"]["choice"] == "Medical"

    # 7. GET status e DELETE reset voltam para zero-shot
    st = client.get("/v1/policies/org_univet", headers=headers).json()
    assert st["active"] is True and st["meta"]["n_rows"] == 6

    d = client.delete("/v1/policies/org_univet", headers=headers).json()
    assert d["deleted"] is True
    res_after_del = client.post(
        "/v1/systemone",
        headers=headers,
        json={"state": "Texto neutro", "questions": SAMPLE_QUESTIONS, "policy_id": "org_univet"},
    ).json()
    assert res_after_del["policy_active"] is False
    assert res_after_del["answers"]["segmento"]["readout"] == "engine"
