"""Testes de regressão da blindagem anti-viés (`UNIVET_INTERNO`, `TESTE_EG`, `TESTE_MAIA` e lista customizada)."""

from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from bioma_api.services import kommo_portal


def test_is_live_lead_internal_detecta_tags_no_lead_contato_e_telefone():
    assert kommo_portal._is_live_lead_internal(
        {"id": 1, "_embedded": {"tags": [{"name": "TESTE_MAIA"}], "contacts": []}}
    )
    assert kommo_portal._is_live_lead_internal(
        {"id": 2, "_embedded": {"tags": [], "contacts": [{"id": 9, "_embedded": {"tags": [{"name": "UNIVET_INTERNO"}]}}]}}
    )
    assert kommo_portal._is_live_lead_internal(
        {"id": 3, "_embedded": {"tags": [], "contacts": []}},
        contact_tags=["teste_eg"],
    )
    assert kommo_portal._is_live_lead_internal(
        {"id": 4, "_embedded": {"tags": [], "contacts": []}},
        extra_contacts=[{"name": "QA", "phone": "11 98888-7777"}],
        contact_phone="+55 (11) 98888-7777",
    )
    assert not kommo_portal._is_live_lead_internal(
        {"id": 5, "_embedded": {"tags": [{"name": "VIP"}], "contacts": []}},
        contact_phone="11 91111-2222",
    )


def test_internal_snapshot_lead_ids_filtra_por_lista_customizada_e_tags():
    snapshot = {
        "leads": [
            {"id": 10, "tags": ["TESTE_MAIA"], "phones": []},
            {"id": 11, "tags": [], "phones": ["11988887777"]},
            {"id": 12, "tags": [], "phones": ["11911112222"]},
        ]
    }
    internal_ids = kommo_portal._internal_snapshot_lead_ids(
        snapshot, extra_contacts=[{"name": "QA", "phone": "11 98888-7777"}]
    )
    assert internal_ids == [10, 11]


def test_classify_and_store_aborta_lead_interno_e_limpa_registro_antigo():
    org_id = uuid4()
    deleted: list[int] = []
    upserted: list[int] = []

    @contextmanager
    def fake_connect():
        yield object()

    with (
        patch.object(kommo_portal, "connect", side_effect=fake_connect),
        patch.object(
            kommo_portal,
            "_classify_lead",
            return_value={
                "status": "interno_ignorado",
                "engine": "filtro_interno",
                "messages_count": 0,
                "fields": {},
                "fields_written": 0,
                "model_error": None,
            },
        ),
        patch.object(kommo_portal.kommo_repo, "delete_lead_classification", side_effect=lambda _c, _o, lid: deleted.append(lid)),
        patch.object(kommo_portal.kommo_repo, "upsert_lead_classification", side_effect=lambda _c, _o, lid, *_a: upserted.append(lid)),
    ):
        res = kommo_portal._classify_and_store(org_id, None, [], 777, write=False, trigger="webhook")

    assert res["status"] == "interno_ignorado"
    assert deleted == [777]
    assert upserted == []


def test_apply_decisions_to_kommo_grava_lead_contato_legal_entity_e_cria_empresa():
    calls: list[tuple[str, str, object]] = []

    class FakeMultiApi:
        def request(self, method: str, path: str, **kwargs):
            calls.append((method, path, kwargs.get("json") or kwargs.get("params")))
            if method == "GET" and path == "/api/v4/leads/500":
                return {
                    "id": 500,
                    "name": "Lead Teste PJ",
                    "pipeline_id": 1,
                    "status_id": 10,
                    "custom_fields_values": [],
                    "_embedded": {"contacts": [{"id": 80, "is_main": True}], "companies": []},
                }
            if method == "GET" and path == "/api/v4/contacts/80":
                return {"id": 80, "name": "Dra. Ana", "custom_fields_values": []}
            if method == "GET" and path == "/api/v4/leads/custom_fields":
                return {"_embedded": {"custom_fields": [{"id": 1162207, "name": "CPF/CNPJ do comprador", "type": "text"}]}}
            if method == "GET" and path == "/api/v4/contacts/custom_fields":
                return {
                    "_embedded": {
                        "custom_fields": [
                            {"id": 1162201, "name": "CPF", "type": "legal_entity"},
                            {"id": 477168, "name": "O email", "type": "multitext", "code": "EMAIL"},
                        ]
                    }
                }
            if method == "GET" and path == "/api/v4/companies/custom_fields":
                return {
                    "_embedded": {
                        "custom_fields": [
                            {"id": 1162199, "name": "CNPJ", "type": "text"},
                        ]
                    }
                }
            if method == "GET" and path == "/api/v4/companies":
                return {"_embedded": {"companies": []}}
            if method == "POST" and path == "/api/v4/companies":
                return {"_embedded": {"companies": [{"id": 999}]}}
            return {}

    decisions = {
        "cpf_cnpj_comprador": {"values": ["11.222.333/0001-81"], "confidence": 0.99, "source": "regra"},
        "contato_cpf": {"values": ["529.982.247-25"], "confidence": 0.99, "source": "regra"},
        "contato_email": {"values": ["ana@clinica.com.br"], "confidence": 0.95, "source": "regra"},
        "empresa_cnpj": {"values": ["11.222.333/0001-81"], "confidence": 0.99, "source": "regra"},
        "empresa_razao_social": {"values": ["Clinica Ana Ltda"], "confidence": 0.9, "source": "texto"},
    }
    updated, total_written, moved = kommo_portal._apply_decisions_to_kommo(
        FakeMultiApi(), 500, decisions, [], {}, organization_id=None
    )

    assert moved is False
    assert total_written == 5
    assert updated["contato_cpf"]["written"] is True
    assert updated["empresa_razao_social"]["written"] is True

    patch_contact = next(p for m, pth, p in calls if m == "PATCH" and pth == "/api/v4/contacts/80")
    cpf_cf = next(f for f in patch_contact["custom_fields_values"] if f["field_id"] == 1162201)
    assert cpf_cf["values"][0]["value"] == {"name": "Dra. Ana", "vat_id": "529.982.247-25"}
    email_cf = next(f for f in patch_contact["custom_fields_values"] if f["field_id"] == 477168)
    assert email_cf["values"][0] == {"value": "ana@clinica.com.br", "enum_code": "WORK"}

    post_company = next(p for m, pth, p in calls if m == "POST" and pth == "/api/v4/companies")
    assert post_company[0]["name"] == "Clinica Ana Ltda"
    assert ("POST", "/api/v4/leads/500/link", [{"to_entity_id": 999, "to_entity_type": "companies"}]) in calls


def test_collect_internal_contacts_inclui_tags_teste_no_contato_e_no_lead():
    class FakeScanApi:
        def request(self, method: str, path: str, **kwargs):
            assert method == "GET"
            if path == "/api/v4/contacts":
                return {
                    "_embedded": {
                        "contacts": [
                            {
                                "id": 10,
                                "name": "Contato Teste Maia",
                                "custom_fields_values": [],
                                "_embedded": {"tags": [{"name": "TESTE_MAIA"}], "leads": [{"id": 100}]},
                            },
                            {
                                "id": 20,
                                "name": "Contato Lead Teste",
                                "custom_fields_values": [],
                                "_embedded": {"tags": [], "leads": [{"id": 200}]},
                            },
                        ]
                    },
                    "_links": {},
                }
            if path == "/api/v4/leads":
                return {
                    "_embedded": {
                        "leads": [
                            {"id": 100, "name": "Lead Teste 1", "_embedded": {"tags": [], "contacts": [{"id": 10}]}},
                            {"id": 200, "name": "Lead Teste 2", "_embedded": {"tags": [{"name": "TESTE_EG"}], "contacts": [{"id": 20}]}},
                            {"id": 300, "name": "Lead Solto Teste", "_embedded": {"tags": [{"name": "TESTE"}], "contacts": []}},
                        ]
                    },
                    "_links": {},
                }
            return {}

    scan = kommo_portal._collect_internal_contacts(FakeScanApi(), custom_contacts=[])
    assert scan["matched_contacts"] == 3
    by_id = {m["contact_id"]: m for m in scan["matches"]}
    assert 10 in by_id
    assert "TESTE_MAIA" in by_id[10]["sheet_name"]
    assert 20 in by_id
    assert "TESTE_EG" in by_id[20]["sheet_name"]
    assert -300 in by_id
    assert scan["contacts_missing_tag"] == 0


def test_get_vega_calibration_status_nao_acorda_gpu_sem_ping():
    org_id = uuid4()
    http_calls: list[str] = []

    class FakeApi:
        def close(self):
            return None

    class FakeResponse:
        def __init__(self, payload: dict):
            self._payload = payload
            self.status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_httpx_get(url: str, **_kwargs):
        http_calls.append(url)
        if url.endswith("/health"):
            return FakeResponse({"status": "ok", "engine": "vega-U", "backbone": "4b"})
        return FakeResponse({"active": True, "policy_id": str(org_id)})

    @contextmanager
    def fake_connect():
        yield object()

    with (
        patch.object(kommo_portal, "connect", side_effect=fake_connect),
        patch.object(kommo_portal, "_organization", return_value={"id": org_id}),
        patch.object(kommo_portal.kommo_repo, "get_crm_snapshot", return_value=None),
        patch.object(kommo_portal, "_custom_internal_contacts_for_org", return_value=[]),
        patch.object(kommo_portal.kommo_repo, "list_classification_feedback", return_value=[]),
        patch.object(kommo_portal, "_api", return_value=FakeApi()),
        patch.object(kommo_portal, "_cached_field_specs", return_value=[]),
        patch.object(kommo_portal, "_cached_pipeline_stages", return_value={}),
        patch.object(kommo_portal, "_vega_endpoint", return_value=("https://vega.modal.run", "secret", "candidate")),
        patch.object(kommo_portal.httpx, "get", side_effect=fake_httpx_get),
    ):
        standby_status = kommo_portal.get_vega_calibration_status("univet")
        assert standby_status["standby"] is True
        assert standby_status["vega_online"] is False
        assert http_calls == []

        online_status = kommo_portal.get_vega_calibration_status("univet", ping=True)
        assert online_status["standby"] is False
        assert online_status["vega_online"] is True
        assert any(u.endswith("/health") for u in http_calls)


