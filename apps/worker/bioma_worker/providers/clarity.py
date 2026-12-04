"""Microsoft Clarity — comportamento no site via Data Export API.

A API devolve só os últimos 1 a 3 dias, agregados, e aceita 10 chamadas por dia por
projeto. Então cada sincronização guarda UM retrato das últimas 24h por conjunto de
dimensões e nunca repete no mesmo dia (UTC): 4 chamadas por dia, sobrando 6 para uso
manual no próprio Clarity. A série histórica nasce desses retratos.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from psycopg.types.json import Jsonb

from bioma_worker.crypto import decrypt_secret
from bioma_worker.storage import resolve_workspace_id

EXPORT_URL = "https://www.clarity.ms/export-data/api/v1/project-live-insights"

# nome do retrato -> dimensões (máx. 3 por chamada)
DIMENSION_SETS: dict[str, tuple[str, ...]] = {
    "url": ("URL",),
    "channel_source": ("Channel", "Source"),
    "campaign": ("Source", "Medium", "Campaign"),
    "device": ("Device",),
}


def _params(dimensions: tuple[str, ...]) -> dict[str, str]:
    params = {"numOfDays": "1"}
    for idx, dim in enumerate(dimensions, start=1):
        params[f"dimension{idx}"] = dim
    return params


def _already_captured(conn, workspace_id: UUID, captured_on: date) -> set[str]:
    rows = conn.execute(
        "select dimension_set from workspace_clarity_snapshots where workspace_id = %s and captured_on = %s",
        (workspace_id, captured_on),
    ).fetchall()
    return {r["dimension_set"] for r in rows}


def sync(
    conn,
    client: httpx.Client,
    settings,
    client_id: UUID,
    connection: dict[str, Any],
    date_from: date,
    date_to: date,
) -> int:
    if not settings.secret_encryption_key:
        raise RuntimeError("SECRET_ENCRYPTION_KEY não configurado no worker — necessário para decifrar o token do Clarity.")
    encrypted = (connection.get("metadata") or {}).get("api_token")
    if not encrypted:
        raise RuntimeError("Conexão Clarity sem token — gere em Clarity → Configurações → Exportação de dados.")
    token = decrypt_secret(encrypted, settings.secret_encryption_key)
    project_id = str(connection["external_account_id"])
    workspace_id = resolve_workspace_id(conn, client_id)
    today = datetime.now(timezone.utc).date()

    done = _already_captured(conn, workspace_id, today)
    saved = 0
    errors: list[str] = []
    for name, dimensions in DIMENSION_SETS.items():
        if name in done:
            continue
        response = client.get(
            EXPORT_URL,
            params=_params(dimensions),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=60,
        )
        if response.status_code == 429:
            errors.append("limite diário de 10 consultas do Clarity atingido")
            break
        if response.is_error:
            errors.append(f"{name}: HTTP {response.status_code} {response.text[:160]}")
            if response.status_code in (401, 403):
                break  # token inválido: as próximas falhariam igual
            continue
        payload = response.json()
        conn.execute(
            """
            insert into workspace_clarity_snapshots
              (workspace_id, client_id, project_id, captured_on, dimension_set, num_of_days, payload)
            values (%s, %s, %s, %s, %s, 1, %s)
            on conflict (workspace_id, captured_on, dimension_set) do nothing
            """,
            (workspace_id, client_id, project_id, today, name, Jsonb(payload)),
        )
        saved += 1

    if errors and saved == 0 and not done:
        raise RuntimeError("Clarity: " + "; ".join(errors))
    return saved
