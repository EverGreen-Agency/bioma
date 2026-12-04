"""Fila de conversões: quando gerar, com quais identificadores e em que formato."""

import hashlib
from datetime import datetime, timezone

from bioma_api.services import ad_conversions as ac

NOW = 1_800_000_000.0
SETTINGS = {
    "qualified_status_ids": [555],
    "google_conversions": {"enabled": True},
    "meta_conversions": {"enabled": True},
}


def _lead(status_id, ads=None, price=8190):
    return {"id": 42, "status_id": status_id, "price": price, "utm": {}, "ads": ads or {}}


def test_normalize_phone_e_hashes_no_formato_de_cada_plataforma():
    assert ac.normalize_phone_br("(11) 99786-3652") == "5511997863652"
    assert ac.normalize_phone_br("123") is None
    hashes = ac.hashed_user_data("+55 11 99786-3652")
    assert hashes["google_phone_sha256"] == hashlib.sha256(b"+5511997863652").hexdigest()
    assert hashes["meta_ph_sha256"] == hashlib.sha256(b"5511997863652").hexdigest()


def test_venda_ganha_com_gclid_gera_evento_google_com_valor():
    events = ac.build_events(_lead(142, {"gclid": "EAIa"}), SETTINGS, [], None, "11997863652", NOW, now=NOW)
    assert [e["platform"] for e in events] == ["google_ads"]
    ev = events[0]
    assert ev["event_name"] == "purchase" and ev["value"] == 8190.0
    assert ev["transaction_id"] == "kommo-42-purchase" and ev["status"] == "pendente"
    assert set(ev["user_data"]) == {"google_phone_sha256"}


def test_lead_qualificado_vindo_do_site_pela_meta_gera_evento_website():
    touches = [{"click_ids": {"fbclid": "AbC", "fbp": "fb.1.1.2"}, "observed_at": datetime(2027, 1, 1, tzinfo=timezone.utc)}]
    session = {"landing_page": "/dental", "client_user_agent": "Mozilla/5.0"}
    events = ac.build_events(_lead(555), SETTINGS, touches, session, None, NOW, now=NOW)
    assert [e["platform"] for e in events] == ["meta_ads"]
    ev = events[0]
    assert ev["event_name"] == "qualified_lead" and ev["value"] is None
    assert ev["click_ids"]["fbc"].startswith("fb.1.") and ev["click_ids"]["fbc"].endswith(".AbC")
    assert ev["context"]["event_source_url"] == "https://www.univetloupes.com.br/dental"


def test_click_to_whatsapp_fica_com_a_capi_nativa_do_kommo():
    lead = _lead(142, {"meta_ad_id": "999", "fbclid": "x"})
    assert ac.build_events(lead, SETTINGS, [], None, None, NOW, now=NOW) == []


def test_sem_etapa_de_conversao_ou_sem_clique_nao_gera_nada_e_meta_antiga_expira():
    assert ac.build_events(_lead(777, {"gclid": "g"}), SETTINGS, [], None, None, NOW, now=NOW) == []
    assert ac.build_events(_lead(142), SETTINGS, [], None, None, NOW, now=NOW) == []
    old = ac.build_events(_lead(142, {"fbc": "fb.1.1.x"}), SETTINGS, [], None, None, NOW - 8 * 86400, now=NOW)
    assert old[0]["status"] == "expirado"


def test_google_csv_segue_o_modelo_de_importacao():
    rows = [
        {"event_name": "purchase", "transaction_id": "kommo-42-purchase", "value": 8190, "currency": "BRL",
         "click_ids": {"gclid": "EAIa"}, "event_time": datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)},
        {"event_name": "qualified_lead", "transaction_id": "kommo-43-qualified_lead", "value": None, "currency": "BRL",
         "click_ids": {"gclid": "EAIb"}, "event_time": datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)},
    ]
    out = ac.google_csv(rows, {"purchase": "Venda Kommo", "qualified_lead": ""}).splitlines()
    assert out[0] == "Parameters:TimeZone=America/Sao_Paulo"
    assert out[1] == "Google Click ID,Conversion Name,Conversion Time,Conversion Value,Conversion Currency,Order ID"
    assert out[2] == "EAIa,Venda Kommo,2026-12-04 12:00:00,8190.00,BRL,kommo-42-purchase"
    assert len(out) == 3  # sem nome de ação para "qualificado": linha não sai
