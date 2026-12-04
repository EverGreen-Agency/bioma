"""Coleta diária do Clarity: 4 chamadas no máximo, nunca repete no mesmo dia."""

from uuid import uuid4

import httpx

from bioma_worker.providers import clarity


class _Settings:
    secret_encryption_key = "x"


class _Conn:
    def __init__(self, done=()):
        self.done = set(done)
        self.inserted = []

    def execute(self, sql, params=None):
        conn = self

        class _R:
            def fetchall(self_inner):
                return [{"dimension_set": d} for d in conn.done]

            def fetchone(self_inner):
                return None

        if sql.strip().startswith("insert"):
            self.inserted.append(params[4])
        return _R()


def _run(monkeypatch, conn, handler):
    monkeypatch.setattr(clarity, "decrypt_secret", lambda enc, key: "TOKEN")
    monkeypatch.setattr(clarity, "resolve_workspace_id", lambda c, cid: uuid4())
    client = httpx.Client(transport=httpx.MockTransport(handler))
    conn_info = {"external_account_id": "abc123", "metadata": {"api_token": "enc"}}
    return clarity.sync(conn, client, _Settings(), uuid4(), conn_info, None, None)


def test_coleta_os_quatro_recortes_com_token_e_um_dia(monkeypatch):
    calls = []

    def handler(request: httpx.Request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer TOKEN"
        assert request.url.params["numOfDays"] == "1"
        return httpx.Response(200, json=[{"metricName": "Traffic", "information": []}])

    conn = _Conn()
    assert _run(monkeypatch, conn, handler) == 4
    assert [c.url.params.get("dimension1") for c in calls] == ["URL", "Channel", "Source", "Device"]
    assert conn.inserted == ["url", "channel_source", "campaign", "device"]


def test_nao_repete_recorte_ja_coletado_e_para_no_limite(monkeypatch):
    def handler(request: httpx.Request):
        return httpx.Response(429, json={"error": "Exceeded daily limit"})

    conn = _Conn(done={"url", "channel_source", "campaign"})
    assert _run(monkeypatch, conn, handler) == 0  # já tinha dados hoje: não acusa erro

    calls = []

    def ok(request: httpx.Request):
        calls.append(request)
        return httpx.Response(200, json=[])

    conn2 = _Conn(done={"url", "channel_source", "campaign", "device"})
    assert _run(monkeypatch, conn2, ok) == 0 and calls == []
