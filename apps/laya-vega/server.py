"""API HTTP dedicada para Laya + vegaml (Qwen3.5-0.8B / vega-U) com políticas isoladas no S3."""
from __future__ import annotations

import asyncio
import hmac
import os
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from policy_store import PolicyManager, PolicyStore, sanitize_policy_id

MODEL_SPEC_ENV = os.environ.get("LAYA_VEGA_MODEL", "").strip()
DEVICE_ENV = os.environ.get("LAYA_VEGA_DEVICE", "").strip() or "cpu"
LAYA_ENABLE_LOCAL_AUDIO = os.environ.get("LAYA_ENABLE_LOCAL_AUDIO", "false").strip().lower() in ("1", "true", "yes")
Text = str | dict[str, Any] | list[Any]


def cpu_quota() -> int:
    """Lê a cota real de vCPU do cgroup do Railway para evitar oversubscription de threads do PyTorch."""
    try:
        quota, period = open("/sys/fs/cgroup/cpu.max").read().split()
        if quota != "max":
            return max(1, int(quota) // int(period))
    except (OSError, ValueError):
        pass
    return os.cpu_count() or 1


def configured_threads() -> int:
    raw = os.environ.get("LAYA_THREADS", "").strip()
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            print(f"WARNING: LAYA_THREADS={raw!r} inválido; usando cota de CPU")
    return cpu_quota()


class Choice(BaseModel):
    type: Literal["choice"]
    instructions: Text = ""
    criteria: dict[str, Text | None] = Field(min_length=1, max_length=255)


class Score(BaseModel):
    type: Literal["score"]
    instructions: Text = ""
    criteria: list[Text] = Field(min_length=2, max_length=10)


class NoulCriteria(BaseModel):
    true: Text | None = None
    false: Text | None = None


class Noul(BaseModel):
    type: Literal["noul"]
    instructions: Text = ""
    criteria: NoulCriteria | None = None


class SystemOneRequest(BaseModel):
    state: Text
    model: str = "laya-vega"
    questions: dict[str, Annotated[Choice | Score | Noul, Field(discriminator="type")]] = Field(min_length=1)
    policy_id: str | None = None
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class FitRequest(BaseModel):
    policy_id: str = Field(min_length=1, max_length=80)
    rows: list[dict[str, Any]] = Field(min_length=1)
    questions: dict[str, Annotated[Choice | Score | Noul, Field(discriminator="type")]] | None = None
    calibrate: bool = True
    target_precision: float = Field(default=0.95, gt=0.5, lt=1.0)


def _load_default_agent():
    import torch
    import laya

    if DEVICE_ENV == "cpu":
        torch.set_num_threads(configured_threads())
    warnings.showwarning = lambda message, category, *_: print(f"{category.__name__}: {message}")
    vegaml_arg: bool | str = MODEL_SPEC_ENV if MODEL_SPEC_ENV else True
    return laya.Agent(vegaml=vegaml_arg, device=DEVICE_ENV)


def create_app(
    agent: Any | None = None,
    policy_store: PolicyStore | None = None,
    api_key: str | None = None,
) -> FastAPI:
    resolved_key = (os.environ.get("LAYA_API_KEY", "") if api_key is None else api_key).strip()
    no_key_msg = (
        ""
        if resolved_key
        else "LAYA_API_KEY não configurada no ambiente. Defina a variável para liberar as rotas /v1."
    )
    if no_key_msg:
        print("WARNING: " + no_key_msg)

    loaded_agent = agent if agent is not None else _load_default_agent()
    store = policy_store if policy_store is not None else PolicyStore()
    policies = PolicyManager(loaded_agent, store)
    inference_executor = ThreadPoolExecutor(max_workers=1)

    def authorized(creds: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
        if no_key_msg:
            raise HTTPException(503, no_key_msg)
        if creds is None or not hmac.compare_digest(creds.credentials.encode(), resolved_key.encode()):
            raise HTTPException(401, "Missing or invalid API key", {"WWW-Authenticate": "Bearer"})

    app = FastAPI(
        title="Laya-Vega",
        version="0.5.11-vega",
        redoc_url=None,
        description="Motor TypeSafe-compatible sobre Laya + vegaml com políticas isoladas no S3.",
    )

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "engine": "vega-U",
            "backbone": getattr(loaded_agent, "model_id", "nandakishorm/vega-U"),
            "context_tokens": getattr(loaded_agent, "context_tokens", 73728),
            "storage": store.backend_name,
            "local_audio_enabled": LAYA_ENABLE_LOCAL_AUDIO,
            "policies_cached": policies.cached_policy_ids(),
        }

    @app.get("/v1/models", dependencies=[Depends(authorized)])
    def list_models():
        ctx = getattr(loaded_agent, "context_tokens", 73728)
        return {
            "models": [
                {
                    "name": "laya-vega",
                    "description": f"vega-U ({getattr(loaded_agent, 'model_id', 'Qwen3.5-0.8B')}), {ctx} tokens",
                },
                {
                    "name": "laya-auto",
                    "description": f"Alias compatível roteado para laya-vega ({ctx} tokens)",
                },
            ]
        }

    def _run_predict(req: SystemOneRequest, questions: dict[str, Any]) -> dict[str, Any]:
        policy_meta = policies.activate(req.policy_id)
        result = loaded_agent.predict(
            req.state,
            questions,
            min_confidence=req.min_confidence,
        )
        return {
            **result,
            "model": "laya-vega",
            "policy_id": sanitize_policy_id(req.policy_id),
            "policy_active": policy_meta is not None,
        }

    @app.post("/v1/systemone", dependencies=[Depends(authorized)])
    async def system_one(req: SystemOneRequest):
        questions = {qid: q.model_dump() for qid, q in req.questions.items()}
        try:
            sanitize_policy_id(req.policy_id)
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(inference_executor, _run_predict, req, questions)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    def _run_fit(req: FitRequest, questions: dict[str, Any] | None) -> dict[str, Any]:
        report, meta = policies.fit_and_save(
            policy_id=req.policy_id,
            rows=req.rows,
            questions=questions,
            calibrate=req.calibrate,
            target_precision=req.target_precision,
        )
        return {
            "status": "ok",
            "policy_id": meta["policy_id"],
            "report": report,
            "meta": meta,
        }

    @app.post("/v1/fit", dependencies=[Depends(authorized)])
    async def fit_policy(req: FitRequest):
        questions = {qid: q.model_dump() for qid, q in req.questions.items()} if req.questions else None
        try:
            sanitize_policy_id(req.policy_id)
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(inference_executor, _run_fit, req, questions)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/v1/policies/{policy_id}", dependencies=[Depends(authorized)])
    async def get_policy_status(policy_id: str):
        try:
            sanitize_policy_id(policy_id)
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(inference_executor, policies.get_status, policy_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.delete("/v1/policies/{policy_id}", dependencies=[Depends(authorized)])
    async def delete_policy(policy_id: str):
        try:
            sanitize_policy_id(policy_id)
            loop = asyncio.get_running_loop()
            deleted = await loop.run_in_executor(inference_executor, policies.delete, policy_id)
            return {"status": "ok", "policy_id": policy_id, "deleted": deleted}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    app.state.policy_manager = policies
    app.state.policy_store = store
    return app


if __name__ == "__main__":
    import uvicorn
    from uvicorn.config import LOGGING_CONFIG

    LOGGING_CONFIG["handlers"]["default"]["stream"] = "ext://sys.stdout"
    application = create_app()
    uvicorn.run(
        application,
        host="",
        port=int(os.environ.get("PORT", "8080")),
        log_config=LOGGING_CONFIG,
        timeout_keep_alive=3600,
    )
