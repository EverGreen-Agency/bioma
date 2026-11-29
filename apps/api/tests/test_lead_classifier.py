"""Classificador de leads (`bioma_api.lead_classifier`).

Fixam o contrato que protege o CRM do cliente: o classificador só escolhe opção que
existe no campo, só grava campo vazio, e o estado vem do DDD, não de palpite.
"""

from bioma_api.kommo_insights import DIMENSIONS
from bioma_api.lead_classifier import (
    UNDECIDED,
    build_questions,
    build_state,
    classify_with_rules,
    decisions_from_answers,
    field_specs,
    merge_decisions,
    payload_for_kommo,
    uf_from_phone,
)
from bioma_api.services.kommo_portal import webhook_lead_ids

FIELD_TO_KEY = {name: key for key, _label, names in DIMENSIONS for name in names}

CUSTOM_FIELDS = [
    {"id": 1, "name": "Segmento", "type": "select", "enums": [{"id": 11, "value": "Dental"}, {"id": 12, "value": "Medical"}]},
    {
        "id": 2,
        "name": "Produto de Interesse",
        "type": "multiselect",
        "enums": [{"id": 21, "value": "Galileana"}, {"id": 22, "value": "Prismática"}, {"id": 23, "value": "Fotóforo"}],
    },
    {"id": 3, "name": "UF", "type": "select", "enums": [{"id": 31, "value": "SP"}, {"id": 32, "value": "MG"}]},
    {"id": 4, "name": "Solicitação inicial", "type": "select", "enums": [{"id": 41, "value": "Preço"}]},
    {"id": 5, "name": "Resumo do atendimento", "type": "textarea"},
    {"id": 6, "name": "Cidade", "type": "text"},
]
SPECS = field_specs(CUSTOM_FIELDS, FIELD_TO_KEY)


def test_so_campos_de_lista_viram_alvo():
    assert {spec.key for spec in SPECS} == {"segmento", "produto", "uf", "solicitacao"}
    produto = next(spec for spec in SPECS if spec.key == "produto")
    assert produto.multiple is True
    assert produto.options == {"Galileana": 21, "Prismática": 22, "Fotóforo": 23}


def test_uf_pelo_ddd_em_varios_formatos():
    assert uf_from_phone("+55 (11) 98765-4321") == "SP"
    assert uf_from_phone("31987654321") == "MG"
    assert uf_from_phone("3134567890") == "MG"
    assert uf_from_phone("+1 415 555 0100") is None
    assert uf_from_phone(None) is None


def test_regras_leem_so_a_fala_do_cliente():
    messages = [
        {"type": "outgoing", "text": "Temos galileana e fotóforo, quer o catálogo?", "created_at": 2},
        {"type": "incoming", "text": "Sou dentista, quanto custa a lupa prismática?", "created_at": 1},
    ]
    transcript, customer = build_state(messages)
    assert transcript.splitlines()[0].startswith("Cliente:")
    decisions = classify_with_rules(customer, "(11) 98765-4321", SPECS)
    assert decisions["segmento"]["values"] == ["Dental"]
    assert decisions["produto"]["values"] == ["Prismática"]  # galileana foi dita pelo atendente
    assert decisions["solicitacao"]["values"] == ["Preço"]
    assert decisions["uf"] == {"values": ["SP"], "confidence": 0.85, "source": "ddd"}


def test_regra_nao_inventa_opcao_que_a_conta_nao_tem():
    decisions = classify_with_rules("sou veterinario e quero um combo", None, SPECS)
    assert decisions == {}


def test_modelo_so_vale_com_confianca_e_opcao_existente():
    questions = build_questions(SPECS)
    assert "uf" not in questions
    assert UNDECIDED in questions["segmento"]["criteria"]
    answers = {
        "segmento": {"choice": "Medical", "confidence": 0.91},
        "produto": {"choice": "Galileana", "confidence": 0.41},
        "solicitacao": {"choice": UNDECIDED, "confidence": 0.95},
        "origem": {"choice": "Inventado", "confidence": 0.99},
    }
    decisions = decisions_from_answers(answers, SPECS)
    assert decisions == {"segmento": {"values": ["Medical"], "confidence": 0.91, "source": "modelo"}}


def test_modelo_prevalece_sobre_regra_menos_no_estado():
    rules = {
        "segmento": {"values": ["Dental"], "confidence": 0.7, "source": "regra"},
        "uf": {"values": ["SP"], "confidence": 0.85, "source": "ddd"},
    }
    model = {
        "segmento": {"values": ["Medical"], "confidence": 0.9, "source": "modelo"},
        "uf": {"values": ["MG"], "confidence": 0.9, "source": "modelo"},
    }
    merged = merge_decisions(model, rules)
    assert merged["segmento"]["source"] == "modelo"
    assert merged["uf"]["values"] == ["SP"]


def test_payload_nunca_sobrescreve_campo_preenchido():
    decisions = {
        "segmento": {"values": ["Dental"], "confidence": 0.7, "source": "regra"},
        "produto": {"values": ["Galileana", "Fotóforo"], "confidence": 0.7, "source": "regra"},
    }
    payload = payload_for_kommo(decisions, SPECS, already_filled={"segmento"})
    assert payload == [{"field_id": 2, "values": [{"enum_id": 21}, {"enum_id": 23}]}]


def test_webhook_extrai_leads_de_mensagem_e_de_lead_novo():
    form = {
        "account[subdomain]": "cliente",
        "message[add][0][text]": "Olá",
        "message[add][0][entity_id]": "501",
        "message[add][0][entity_type]": "lead",
        "message[add][1][entity_id]": "777",
        "message[add][1][entity_type]": "contact",
        "leads[add][0][id]": "502",
        "leads[add][0][status_id]": "142",
    }
    assert webhook_lead_ids(form) == {501, 502}


def test_test_classification_com_regras_e_ddd(monkeypatch):
    from unittest.mock import MagicMock
    from bioma_api.services import kommo_portal

    monkeypatch.setattr(kommo_portal, "connect", MagicMock())
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": "11111111-1111-1111-1111-111111111111"})
    monkeypatch.setattr(kommo_portal, "_api", lambda _conn, _org_id: MagicMock())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda _api, _org_id: SPECS)

    result = kommo_portal.test_classification("univet", "Olá, sou dentista e quero comprar lupa galileana", "11987654321")
    assert result["status"] == "classificado"
    by_key = {f["key"]: f for f in result["fields"]}
    assert "segmento" in by_key and by_key["segmento"]["values"] == ["Dental"]
    assert "produto" in by_key and by_key["produto"]["values"] == ["Galileana"]
    assert "uf" in by_key and by_key["uf"]["values"] == ["SP"]


def test_normalize_model_name():
    from bioma_api.lead_classifier import normalize_model_name

    assert normalize_model_name("english,multilingual") == "laya-multilingual"
    assert normalize_model_name("multilingual") == "laya-multilingual"
    assert normalize_model_name("english") == "laya-english"
    assert normalize_model_name("auto") == "laya-auto"
    assert normalize_model_name("jev-latest") == "jev-latest"
    assert normalize_model_name(None) == "laya-multilingual"
    assert normalize_model_name("") == "laya-multilingual"


def test_localizacao_prioriza_texto_sobre_ddd():
    from bioma_api.lead_classifier import extract_location

    # Telefone com DDD 11 (SP), mas cliente disse no texto "pelotas RS"
    uf, conf, src = extract_location("pelotas RS", "11999998888")
    assert uf == "RS"
    assert src == "texto"
    assert conf == 0.95


def test_localizacao_por_cidade_polo():
    from bioma_api.lead_classifier import extract_location

    uf, conf, src = extract_location("estou atendendo em Porto Alegre e Caxias", None)
    assert uf == "RS"
    assert src == "texto"


def test_sinal_minimo_cliente_evita_classificacao_prematura():
    from bioma_api.lead_classifier import has_sufficient_customer_signal

    assert has_sufficient_customer_signal("Bom dia") is False
    assert has_sufficient_customer_signal("Oi, boa tarde!") is False
    assert has_sufficient_customer_signal("Tudo bem? Obrigado") is False
    assert has_sufficient_customer_signal("Sou dentista e gostaria de saber o valor da lupa") is True
    assert has_sufficient_customer_signal("qto tempo leva para uma lupa ficar pronta?") is True


def test_extract_message_media_identifica_audio_foto_video_e_ignora_pdf():
    from bioma_api.lead_classifier import extract_message_media

    voice_msg = {
        "id": "m-audio-1",
        "type": "incoming",
        "message_type": "voice",
        "attachment": {"type": "voice", "link": "https://cdn.example.com/audio.ogg", "file_name": "voice.ogg"},
    }
    photo_msg = {
        "id": "m-img-1",
        "type": "incoming",
        "attachment": {"type": "picture", "link": "https://cdn.example.com/foto.jpg", "file_name": "foto.jpg"},
    }
    video_file_msg = {
        "id": "m-vid-1",
        "type": "incoming",
        "attachment": {"type": "file", "link": "https://cdn.example.com/defeito.mp4", "file_name": "defeito.mp4"},
    }
    pdf_msg = {
        "id": "m-pdf-1",
        "type": "incoming",
        "attachment": {"type": "file", "link": "https://cdn.example.com/catalogo.pdf", "file_name": "catalogo.pdf"},
    }
    text_only_msg = {"id": "m-txt-1", "type": "incoming", "text": "Olá"}

    audio = extract_message_media(voice_msg)
    assert audio is not None and audio.kind == "audio" and audio.mime_type == "audio/ogg" and audio.key == "m-audio-1"

    photo = extract_message_media(photo_msg)
    assert photo is not None and photo.kind == "image" and photo.mime_type == "image/jpeg"

    video = extract_message_media(video_file_msg)
    assert video is not None and video.kind == "video" and video.mime_type == "video/mp4"

    assert extract_message_media(pdf_msg) is None
    assert extract_message_media(text_only_msg) is None


def test_build_state_injeta_midia_apenas_do_cliente_e_classifica_audio_sem_texto():
    from bioma_api.lead_classifier import has_sufficient_customer_signal

    messages = [
        {
            "id": "m1",
            "type": "incoming",
            "text": "",
            "created_at": 1,
            "attachment": {"type": "voice", "link": "https://cdn.example.com/a1.ogg"},
        },
        {
            "id": "m2",
            "type": "outgoing",
            "text": "Segue nosso catálogo",
            "created_at": 2,
            "attachment": {"type": "picture", "link": "https://cdn.example.com/banner.png"},
        },
        {
            "id": "m3",
            "type": "incoming",
            "text": "Segue foto",
            "created_at": 3,
            "attachment": {"type": "picture", "link": "https://cdn.example.com/foto.jpg"},
        },
    ]
    media_texts = {
        "m1": "Olá, sou dentista em Belo Horizonte e quero saber o preço da lupa Galileana",
        "m2": "Ignorar foto do atendente",
        "m3": "Print de catálogo mostrando lupa Galileana",
    }
    transcript, customer = build_state(messages, media_texts)

    assert "Cliente: [áudio]: Olá, sou dentista em Belo Horizonte e quero saber o preço da lupa Galileana" in transcript
    assert "Ignorar foto do atendente" not in transcript
    assert "Cliente: Segue foto [foto]: Print de catálogo mostrando lupa Galileana" in transcript
    assert has_sufficient_customer_signal(customer) is True

    decisions = classify_with_rules(customer, "11999998888", SPECS)
    assert decisions["segmento"]["values"] == ["Dental"]
    assert decisions["produto"]["values"] == ["Galileana"]
    assert decisions["solicitacao"]["values"] == ["Preço"]
    assert decisions["uf"] == {"values": ["MG"], "confidence": 0.95, "source": "texto"}


def test_extract_media_with_gemini_monta_payload_e_extrai_texto(monkeypatch):
    from unittest.mock import MagicMock
    from bioma_api import lead_classifier

    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        res = MagicMock()
        res.raise_for_status = lambda: None
        res.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Sou médico cirurgião em SP."}]}}]
        }
        return res

    monkeypatch.setattr(lead_classifier.httpx, "post", fake_post)
    out = lead_classifier.extract_media_with_gemini(b"audio-bytes", "audio/ogg", "audio", "key-123", "gemini-2.5-flash")

    assert out == "Sou médico cirurgião em SP."
    assert "gemini-2.5-flash:generateContent" in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "key-123"
    inline = captured["json"]["contents"][0]["parts"][1]["inline_data"]
    assert inline["mime_type"] == "audio/ogg"


def test_enrich_customer_media_cache_skip_e_sem_chave(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4
    from bioma_api.services import kommo_portal

    org_id = uuid4()
    messages = [
        {"id": "att-1", "type": "outgoing", "created_at": 10, "attachment": {"type": "voice", "link": "https://a.kommo.com/1.ogg"}},
        {"id": "cached-1", "type": "incoming", "created_at": 20, "attachment": {"type": "voice", "link": "https://a.kommo.com/2.ogg"}},
        {"id": "big-1", "type": "incoming", "created_at": 30, "attachment": {"type": "video", "link": "https://a.kommo.com/3.mp4"}},
        {"id": "new-1", "type": "incoming", "created_at": 40, "attachment": {"type": "picture", "link": "https://a.kommo.com/4.jpg"}},
    ]

    monkeypatch.setattr(kommo_portal, "connect", MagicMock())
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_media_transcriptions",
        lambda _conn, _org, _keys: {"cached-1": {"status": "ok", "extracted_text": "Texto em cache"}},
    )
    upserts = []
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "upsert_media_transcription",
        lambda _conn, _org, key, lead_id, kind, mime, fname, txt, status, err=None: upserts.append((key, status, txt, err)),
    )

    # 1. Sem GEMINI_API_KEY: retorna cache e não baixa novas mídias
    monkeypatch.setattr(
        kommo_portal,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, media_extraction_model="gemini-2.5-flash", media_max_bytes=100, media_max_items_per_lead=6),
    )
    download_calls = []
    monkeypatch.setattr(kommo_portal, "_download_customer_media", lambda *args: download_calls.append(args))
    res_no_key = kommo_portal._enrich_customer_media(org_id, MagicMock(), 999, messages)
    assert res_no_key == {"cached-1": "Texto em cache"}
    assert download_calls == []

    # 2. Com GEMINI_API_KEY: pula vídeo grande, extrai imagem nova, ignora anexo do atendente
    monkeypatch.setattr(
        kommo_portal,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key="gem-key", media_extraction_model="gemini-2.5-flash", media_max_bytes=100, media_max_items_per_lead=6),
    )
    monkeypatch.setattr(
        kommo_portal,
        "_download_customer_media",
        lambda _api, media, _max: (None, None, "skipped_too_large") if media.key == "big-1" else (b"img", "image/jpeg", None),
    )
    monkeypatch.setattr(kommo_portal.lead_classifier, "extract_media_with_gemini", lambda *_args: "Foto de lupa quebrada")

    res_with_key = kommo_portal._enrich_customer_media(org_id, MagicMock(), 999, messages)
    assert res_with_key == {"cached-1": "Texto em cache", "new-1": "Foto de lupa quebrada"}
    assert ("big-1", "skipped", None, "skipped_too_large") in upserts
    assert ("new-1", "ok", "Foto de lupa quebrada", None) in upserts
    assert all(item[0] != "att-1" for item in upserts)

