"""Deploy serverless GPU (NVIDIA L4 + Qwen3.5-4B / vega-U) no Modal para o Laya-Vega.

Uso após autenticar (`modal setup`) e criar o secret `bioma-laya-vega-secrets` no Modal:
    modal deploy apps/laya-vega/modal_app.py
"""
from __future__ import annotations

from pathlib import Path

import modal

APP_DIR = Path(__file__).resolve().parent

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "torch>=2.4,<2.7",
        "laya==0.5.10",
        "vegaml>=0.20.5,<0.21.0",
        "fastapi[standard]>=0.115.0,<1.0.0",
        "pydantic>=2.9.0,<3.0.0",
        "boto3>=1.35.0,<2.0.0",
        "numpy>=1.26.0",
        "huggingface-hub>=0.25.0",
    )
    .env(
        {
            "HF_HOME": "/models/hf",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "USE_TF": "0",
        }
    )
    # Baixa Qwen/Qwen3.5-4B + porta nandakishorm/vega-U no cache sem carregar pesos na RAM do build.
    .run_commands(
        'python -c "from vegaml.hub import fetch; from huggingface_hub import snapshot_download; fetch(\'4b\'); snapshot_download(\'Qwen/Qwen3.5-4B\')"'
    )
    .env(
        {
            "HF_HUB_OFFLINE": "1",
            "LAYA_VEGA_MODEL": "4b",
            "LAYA_VEGA_DEVICE": "cuda",
            "LAYA_S3_PREFIX": "laya-vega/policies",
        }
    )
    .add_local_file(str(APP_DIR / "policy_store.py"), remote_path="/app/policy_store.py")
    .add_local_file(str(APP_DIR / "server.py"), remote_path="/app/server.py")
)

app = modal.App("bioma-laya-vega")
vega_secret = modal.Secret.from_name("bioma-laya-vega-secrets")


@app.function(
    image=image,
    gpu="L4",
    memory=32768,
    scaledown_window=180,
    min_containers=0,
    max_containers=4,
    timeout=300,
    secrets=[vega_secret],
)
@modal.asgi_app()
def fastapi_entrypoint():
    import sys

    if "/app" not in sys.path:
        sys.path.insert(0, "/app")
    from server import create_app

    return create_app()
