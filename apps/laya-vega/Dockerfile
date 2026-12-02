# Contexto de build: apps/laya-vega/ (definido como Root Directory do serviço no Railway).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    USE_TF=0 \
    HF_HOME=/models/hf

WORKDIR /app

COPY requirements.txt .
# Instala PyTorch CPU-only primeiro para evitar ~2.5 GB de bibliotecas CUDA desnecessárias.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && pip install --no-cache-dir -r requirements.txt

# Pre-download dos pesos (Qwen/Qwen3.5-0.8B + nandakishorm/vega-U) na imagem para boot offline determinístico.
RUN python -c "import laya; laya.Agent(vegaml=True, device='cpu')"

COPY policy_store.py server.py ./

RUN useradd --system --no-create-home laya \
    && mkdir -p /tmp/laya-policies \
    && chown -R laya:laya /models/hf /tmp/laya-policies /app

USER laya
ENV HF_HUB_OFFLINE=1 \
    PORT=8080

EXPOSE 8080

CMD ["python", "server.py"]
