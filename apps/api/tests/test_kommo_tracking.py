"""Ponte de origem dos leads: REF do site, Click-to-WhatsApp Meta e campos do grupo Estatística."""

import pytest
from fastapi import HTTPException

from bioma_api.services import kommo_portal, kommo_tracking

# Formato real da API v4: campos do grupo "Estatística" têm code + tipo tracking_data.
FIELDS = [
    {"id": 1, "name": "Origem do lead", "type": "select", "code": None, "group_id": None,
     "enums": [{"id": 11, "value": "Site"}, {"id": 12, "value": "Meta Ads"}, {"id": 13, "value": "Google Ads"}]},
    {"id": 2, "name": "Cidade", "type": "text", "code": None},
    {"id": 101, "name": "utm_source", "type": "tracking_data", "code": "UTM_SOURCE", "group_id": "statistic"},
    {"id": 102, "name": "utm_medium", "type": "tracking_data", "code": "UTM_MEDIUM", "group_id": "statistic"},
    {"id": 103, "name": "utm_campaign", "type": "tracking_data", "code": "UTM_CAMPAIGN", "group_id": "statistic"},
    {"id": 104, "name": "utm_content", "type": "tracking_data", "code": "UTM_CONTENT", "group_id": "statistic"},
    {"id": 105, "name": "gclid", "type": "tracking_data", "code": "GCLID", "group_id": "statistic"},
    {"id": 106, "name": "fbclid", "type": "tracking_data", "code": "FBCLID", "group_id": "statistic"},
]


class _PagedApi:
    """Simula o Kommo: 50 campos por página e `_links.next` enquanto houver mais."""

    def __init__(self, fields):
        self.fields = fields
        self.calls = []

    def request(self, method, path, params=None, **_kw):
        self.calls.append((method, path, dict(params or {})))
        page = int((params or {}).get("page", 1))
        limit = min(int((params or {}).get("limit", 50)), 50)
        chunk = self.fields[(page - 1) * limit : page * limit]
        links = {"next": {"href": "x"}} if page * limit < len(self.fields) else {}
        return {"_embedded": {"custom_fields": chunk}, "_links": links}


def test_list_custom_fields_le_todas_as_paginas_ate_o_grupo_estatistica():
    principal = [{"id": i, "name": f"Campo {i}", "type": "text"} for i in range(1000, 1060)]
    api = _PagedApi(principal + FIELDS[2:])

    fields = kommo_portal._list_custom_fields(api, "leads")

    assert len(fields) == 66
    assert {f["code"] for f in fields if f.get("code")} >= {"UTM_SOURCE", "UTM_CAMPAIGN", "GCLID", "FBCLID"}
    assert [c[2]["page"] for c in api.calls] == [1, 2]
    assert all(c[2]["limit"] == 50 for c in api.calls)


def test_resolve_tracking_fields_casa_por_code_e_por_nome():
    mapping = kommo_tracking.resolve_tracking_fields(FIELDS)

    assert mapping["utm_source"]["id"] == 101
    assert mapping["gclid"]["code"] == "GCLID"
    assert mapping["origem"]["type"] == "select"
    assert "utm_term" not in mapping


def test_build_patch_so_preenche_campo_vazio_e_opcao_existente():
    mapping = kommo_tracking.resolve_tracking_fields(FIELDS)
    lead = {"custom_fields_values": [{"field_id": 101, "values": [{"value": "google"}]}]}

    payload, written = kommo_tracking.build_patch(
        mapping,
        lead,
        {"utm_source": "meta", "utm_campaign": "04 | LEADS", "origem": "Meta Ads", "fbclid": "abc"},
    )

    assert written == ["utm_campaign", "origem", "fbclid"]
    assert {"field_id": 1, "values": [{"enum_id": 12}]} in payload
    assert all(item["field_id"] != 101 for item in payload)


def test_build_patch_descarta_origem_sem_opcao_no_campo():
    mapping = kommo_tracking.resolve_tracking_fields(FIELDS)
    payload, written = kommo_tracking.build_patch(mapping, {}, {"origem": "TikTok"})
    assert payload == [] and written == []


def test_find_ref_code_prioriza_mensagem_do_cliente():
    messages = [
        {"created_at": 2, "text": "Olá! Gostaria de mais informações. [REF: uv7k3m9q]", "author": {"type": "contact"}},
        {"created_at": 1, "text": "Exemplo REF: UVAAAAAA", "author": {"type": "user"}},
    ]
    assert kommo_tracking.find_ref_code(messages) == "UV7K3M9Q"
    assert kommo_tracking.find_ref_code([{"text": "sem código"}]) is None


def test_detect_meta_ad_le_referral_do_click_to_whatsapp():
    messages = [
        {
            "text": "Olá! Quero saber mais",
            "author": {"type": "contact"},
            "referral": {
                "source_type": "ad",
                "source_id": "120211111111",
                "source_url": "https://fb.me/abc",
                "headline": "Lupas Univet",
                "ctwa_clid": "ARAkLm",
            },
        }
    ]
    ad, signals = kommo_tracking.detect_meta_ad({"id": 1}, messages)

    assert ad["ad_id"] == "120211111111"
    assert ad["ctwa_clid"] == "ARAkLm"
    assert "referral" in signals

    values = kommo_tracking.values_from_meta(ad, {"campaign_name": "04 | LEADS | WHATSAPP", "ad_name": "Vídeo 1"})
    assert values["utm_campaign"] == "04 | LEADS | WHATSAPP"
    assert values["utm_content"] == "Vídeo 1"
    assert values["origem"] == "Meta Ads"


def test_detect_meta_ad_ignora_source_id_fora_do_referral():
    ad, _signals = kommo_tracking.detect_meta_ad({"id": 1, "source_id": 999}, [{"text": "oi"}])
    assert ad == {}


def test_clean_session_payload_filtra_chaves_e_valida_ref():
    ref, attribution, landing, button = kommo_tracking.clean_session_payload(
        {
            "ref": "uv7k3m9q",
            "attribution": {"utm_source": "google", "gclid": "x" * 400, "senha": "nao"},
            "landing_page": "/dental",
            "button": "floating_icon",
        }
    )
    assert ref == "UV7K3M9Q"
    assert attribution == {"utm_source": "google", "gclid": "x" * 255}
    assert landing == "/dental" and button == "floating_icon"

    with pytest.raises(HTTPException):
        kommo_tracking.clean_session_payload({"ref": "DROP TABLE"})


def test_infer_origin():
    assert kommo_tracking.infer_origin({"gclid": "1"}) == "Google Ads"
    assert kommo_tracking.infer_origin({"utm_source": "instagram"}) == "Meta Ads"
    assert kommo_tracking.infer_origin({}) == "Site"


# Campos reais da conta Univet (lidos de produção em 2026-12-03).
REAL_FIELDS = [
    {"id": 1, "name": "Origem do lead", "type": "select", "enums": [
        {"id": 21, "value": "Instagram orgânico"}, {"id": 22, "value": "Instagram Ads"},
        {"id": 23, "value": "Google Ads"}, {"id": 24, "value": "Site"}, {"id": 25, "value": "Whatsapp direto"},
    ]},
    {"id": 477178, "name": "utm_campaign", "code": "UTM_CAMPAIGN", "type": "tracking_data", "group_id": "statistic"},
    {"id": 477180, "name": "utm_source", "code": "UTM_SOURCE", "type": "tracking_data", "group_id": "statistic"},
    {"id": 1153457, "name": "Meta Ads ID do anúncio", "code": "META_AD_ID", "type": "tracking_data", "group_id": "statistic"},
    {"id": 1153461, "name": "Meta Ads ID da campanha", "code": "META_CAMPAIGN_ID", "type": "tracking_data", "group_id": "statistic"},
]


def test_meta_ad_from_kommo_fields_le_campos_nativos_e_grava_instagram_ads():
    mapping = kommo_tracking.resolve_tracking_fields(REAL_FIELDS)
    lead = {"custom_fields_values": [
        {"field_id": 1153457, "values": [{"value": "120244"}]},
        {"field_id": 1153461, "values": [{"value": "120233"}]},
    ]}

    ad = kommo_tracking.meta_ad_from_kommo_fields(mapping, lead)
    assert ad == {"ad_id": "120244", "campaign_id": "120233"}

    values = kommo_tracking.values_from_meta(ad, None)
    payload, written = kommo_tracking.build_patch(mapping, lead, values)

    assert values["utm_campaign"] == "120233"  # o BI casa campanha por ID também
    assert {"field_id": 1, "values": [{"enum_id": 22}]} in payload  # "Meta Ads" -> opção "Instagram Ads"
    assert "meta_ad_id" not in written and all(p["field_id"] != 1153457 for p in payload)
