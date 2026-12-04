"""Formato das requisições de conversão (Data Manager API e Meta Conversions API)."""

from datetime import datetime, timezone

from bioma_worker import ad_conversions as ac

EV = {
    "transaction_id": "kommo-42-purchase",
    "event_name": "purchase",
    "event_time": datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc),
    "value": 8190,
    "currency": "BRL",
    "click_ids": {"gclid": "EAIa", "fbc": "fb.1.1.x", "fbp": "fb.1.1.2"},
    "user_data": {"google_phone_sha256": "g" * 64, "meta_ph_sha256": "m" * 64},
    "context": {"event_source_url": "https://www.univetloupes.com.br/dental", "client_user_agent": "Mozilla/5.0"},
}


def test_google_body_data_manager():
    body = ac.google_request_body({"customer_id": "1234567890"}, "987", [EV])
    dest = body["destinations"][0]
    assert dest["operatingAccount"] == {"accountType": "GOOGLE_ADS", "accountId": "1234567890"}
    assert dest["loginAccount"]["accountId"] == "1234567890" and dest["productDestinationId"] == "987"
    ev = body["events"][0]
    assert ev["adIdentifiers"] == {"gclid": "EAIa"}
    assert ev["eventTimestamp"] == "2026-12-04T15:00:00Z" and ev["transactionId"] == "kommo-42-purchase"
    assert ev["conversionValue"] == 8190.0 and ev["currency"] == "BRL" and ev["eventSource"] == "WEB"
    assert ev["userData"] == {"userIdentifiers": [{"phoneNumber": "g" * 64}]}
    assert body["encoding"] == "HEX"


def test_meta_body_website_com_event_id_e_sem_dado_em_claro():
    body = ac.meta_request_body({"test_event_code": "TEST1"}, [EV])
    item = body["data"][0]
    assert item["event_name"] == "Purchase" and item["event_id"] == "kommo-42-purchase"
    assert item["action_source"] == "website" and item["event_source_url"].endswith("/dental")
    assert item["user_data"] == {"fbc": "fb.1.1.x", "fbp": "fb.1.1.2", "ph": ["m" * 64], "client_user_agent": "Mozilla/5.0"}
    assert item["custom_data"]["value"] == 8190.0 and body["test_event_code"] == "TEST1"

    sem_navegador = ac.meta_request_body({}, [{**EV, "context": {}}])["data"][0]
    assert sem_navegador["action_source"] == "system_generated" and "event_source_url" not in sem_navegador
