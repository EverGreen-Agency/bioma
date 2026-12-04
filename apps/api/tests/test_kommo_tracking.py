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
    assert kommo_tracking.find_ref_code(messages) == ("UV7K3M9Q", "visivel")
    assert kommo_tracking.find_ref_code([{"text": "sem código"}]) == (None, None)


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
    ref, attribution, landing, button, prefill = kommo_tracking.clean_session_payload(
        {
            "ref": "uv7k3m9q",
            "prefill": "Olá!​‌ Gostaria de mais informações.",
            "attribution": {"utm_source": "google", "gclid": "x" * 400, "senha": "nao"},
            "landing_page": "/dental",
            "button": "floating_icon",
        }
    )
    assert ref == "UV7K3M9Q"
    assert attribution == {"utm_source": "google", "gclid": "x" * 255}
    assert landing == "/dental" and button == "floating_icon"
    assert prefill == "Olá! Gostaria de mais informações."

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


def test_codigo_invisivel_ida_e_volta_e_verificador():
    hidden = kommo_tracking.encode_invisible_ref("UV7K3M9Q")
    assert len(hidden) == 35 and set(hidden) <= {"​", "‌"}

    texto = f"Olá!{hidden} Gostaria de mais informações."
    assert kommo_tracking.decode_invisible_ref(texto) == "UV7K3M9Q"
    assert kommo_tracking.strip_invisible(texto) == "Olá! Gostaria de mais informações."

    # Um bit trocado quebra o verificador: nada é atribuído por engano.
    corrompido = ("‌" if hidden[0] == "​" else "​") + hidden[1:]
    assert kommo_tracking.decode_invisible_ref(corrompido) is None

    msgs = [{"created_at": 10, "text": texto, "author": {"type": "contact"}}]
    assert kommo_tracking.find_ref_code(msgs) == ("UV7K3M9Q", "invisivel")


def test_encoder_do_site_bate_com_o_decoder():
    """Mesma regra do site (whatsapp-tracking.ts): 5 bits por símbolo + soma mod 31."""
    alphabet = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    idx = [alphabet.index(c) for c in "ZZZZZZ"]
    idx.append(sum(idx) % 31)
    bits = "".join(format(i, "05b") for i in idx)
    zw = "".join("​" if b == "0" else "‌" for b in bits)
    assert kommo_tracking.decode_invisible_ref(zw) == "UVZZZZZZ"


def _sess(ref, ts, text="Olá! Gostaria de mais informações.", matched=None):
    return {"ref_code": ref, "created_at": ts, "prefill_text": text, "matched_lead_id": matched, "attribution": {}}


def test_pick_session_by_time_casa_clique_unico_e_desempata_por_texto():
    first_ts = 10_000.0
    unico, sinal = kommo_tracking.pick_session_by_time([_sess("UVAAAAAA", first_ts - 120)], first_ts, "oi, quero preço")
    assert unico["ref_code"] == "UVAAAAAA" and sinal == "janela_unica"

    sessoes = [
        _sess("UVAAAAAA", first_ts - 300, "Olá! Vi a página de lupas para Endodontia"),
        _sess("UVBBBBBB", first_ts - 60, "Olá! Gostaria de mais informações."),
    ]
    escolhido, sinal = kommo_tracking.pick_session_by_time(sessoes, first_ts, "Olá! Gostaria de mais informações.")
    assert escolhido["ref_code"] == "UVBBBBBB" and sinal == "janela_texto"


def test_pick_session_by_time_nao_casa_quando_ambiguo_ou_fora_da_janela():
    first_ts = 10_000.0
    ambiguos = [_sess("UVAAAAAA", first_ts - 300), _sess("UVBBBBBB", first_ts - 60)]
    assert kommo_tracking.pick_session_by_time(ambiguos, first_ts, "texto reescrito") == (None, "janela_ambigua_2")

    antigo = [_sess("UVAAAAAA", first_ts - 3 * 3600)]
    assert kommo_tracking.pick_session_by_time(antigo, first_ts, "x") == (None, "janela_vazia")

    ja_usado = [_sess("UVAAAAAA", first_ts - 60, matched=123)]
    assert kommo_tracking.pick_session_by_time(ja_usado, first_ts, "x") == (None, "janela_vazia")


# --- Histórico de toques / cobertura / origem ---------------------------------------------


def test_build_touch_mesmo_anuncio_pelo_kommo_e_pelo_site_vira_um_toque_so():
    kommo = kommo_tracking.touch_from_compact(
        {"utm": {"source": "meta", "medium": "paid_social", "campaign": "LUPAS TTL", "content": "Video 01"},
         "ads": {"meta_campaign_id": "1202", "meta_ad_id": "999"}}
    )
    depois = kommo_tracking.touch_from_compact(
        {"utm": {"source": "meta", "campaign": "LUPAS TTL renomeada", "content": "Video 01"},
         "ads": {"meta_campaign_id": "1202", "meta_ad_id": "999"}}
    )
    assert kommo["platform"] == "meta" and kommo["campaign_id"] == "1202"
    assert kommo["key"] == depois["key"]  # identidade por ID, não pelo nome

    outro = kommo_tracking.touch_from_compact({"utm": {}, "ads": {"meta_campaign_id": "1203", "meta_ad_id": "888"}})
    assert outro["key"] != kommo["key"]

    site = kommo_tracking.touch_from_session(
        {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": "23891234567", "gclid": "EAIa"}
    )
    assert site["platform"] == "google" and site["campaign_id"] == "23891234567"
    assert site["click_ids"] == {"gclid": "EAIa"}

    direto = kommo_tracking.touch_from_session({})
    assert direto["platform"] == "site"
    assert kommo_tracking.touch_from_compact({"utm": {}, "ads": {}}) is None


def test_campaign_keys_usa_toque_do_modelo_e_cai_para_utm_do_lead():
    lead = {"utm": {"campaign": "HIRATA"}, "ads": {"meta_campaign_id": "120213249061090433"}}
    assert kommo_tracking.campaign_keys_for_lead(lead, None) == ["hirata", "120213249061090433"]
    touch = {"campaign_id": "1202", "campaign_name": "TABUSE", "utm": {"campaign": "TABUSE"}}
    assert kommo_tracking.campaign_keys_for_lead(lead, touch) == ["1202", "tabuse"]


def test_field_coverage_conta_cada_tipo_de_dado():
    cov = kommo_tracking.field_coverage(
        [
            {"utm": {"campaign": "x", "source": "meta"}, "ads": {}, "dims": {"origem": ["Site"]}},
            {"utm": {}, "ads": {"meta_ad_id": "1", "meta_campaign_id": "2"}, "dims": {}},
            {"utm": {}, "ads": {"gclid": "g"}, "dims": {}},
            {"utm": {}, "ads": {}, "dims": {}},
        ]
    )
    assert cov == {
        "total": 4, "utm_campaign": 1, "utm_source": 1, "meta_ad": 1, "meta_campaign": 1,
        "gclid": 1, "fbclid": 0, "origem": 1, "any": 3,
    }


def test_infer_origin_separa_instagram_organico_de_meta_ads():
    assert kommo_tracking.infer_origin({"utm_source": "instagram", "utm_medium": "bio"}) == "Instagram orgânico"
    assert kommo_tracking.infer_origin({"utm_source": "meta", "utm_medium": "paid_social"}) == "Meta Ads"
    assert kommo_tracking.infer_origin({"utm_source": "google", "utm_medium": "organic"}) == "Site"
    assert kommo_tracking.infer_origin({"utm_source": "google", "utm_medium": "cpc"}) == "Google Ads"
    assert kommo_tracking.values_from_meta({"ad_id": "1"}, None)["utm_medium"] == "paid_social"
