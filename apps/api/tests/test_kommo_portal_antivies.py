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
