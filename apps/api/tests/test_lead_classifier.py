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
    zip_msg = {
        "id": "m-zip-1",
        "type": "incoming",
        "attachment": {"type": "file", "link": "https://cdn.example.com/arquivo.zip", "file_name": "arquivo.zip"},
    }
    text_only_msg = {"id": "m-txt-1", "type": "incoming", "text": "Olá"}

    audio = extract_message_media(voice_msg)
    assert audio is not None and audio.kind == "audio" and audio.mime_type == "audio/ogg" and audio.key == "m-audio-1"

    photo = extract_message_media(photo_msg)
    assert photo is not None and photo.kind == "image" and photo.mime_type == "image/jpeg"

    video = extract_message_media(video_file_msg)
    assert video is not None and video.kind == "video" and video.mime_type == "video/mp4"

    pdf_att = extract_message_media(pdf_msg)
    assert pdf_att is not None and pdf_att.kind == "document" and pdf_att.mime_type == "application/pdf"
    assert extract_message_media(zip_msg) is None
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


_UNIVET_PIPELINE_RAW = [
    {
        "id": 9001,
        "name": "Univet Loupes | Inbound",
        "_embedded": {
            "statuses": [
                {"id": 100, "name": "Incoming leads", "sort": 10},
                {"id": 101, "name": "01 Qualificação IA", "sort": 20},
                {"id": 102, "name": "02 Primeiro atendimento", "sort": 30},
                {"id": 103, "name": "03 Clientes em dúvida", "sort": 40},
                {"id": 104, "name": "04 Repescagem", "sort": 50},
                {"id": 105, "name": "05 Pós-Venda", "sort": 60},
                {"id": 106, "name": "06 Representante", "sort": 70},
                {"id": 107, "name": "07 Aguardando visita na região", "sort": 80},
                {"id": 108, "name": "08 Aguardando visita SP", "sort": 90},
                {"id": 142, "name": "Venda Ganha", "sort": 10000},
                {"id": 143, "name": "Venda Perdida", "sort": 11000},
            ]
        },
    }
]


def test_transicao_etapa_so_atua_a_partir_da_03_e_nunca_retrocede():
    from bioma_api.lead_classifier import (
        STAGE_KEEP_CURRENT,
        allowed_stage_targets,
        build_stage_question,
        can_apply_stage_transition,
        find_stage,
        parse_pipeline_stages,
        stage_decision_from_answer,
    )

    stages = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)[9001]

    # Etapas intocáveis pela IA: 05 Pós-Venda, Venda Ganha e Venda Perdida
    for sid in (105, 142, 143):
        st = find_stage(stages, status_id=sid)
        assert allowed_stage_targets(st, stages) == []

    # Incoming leads, 01 Qualificação IA e 02 Primeiro atendimento podem avançar para 03..08 ou Perdido
    for sid in (100, 101, 102):
        st = find_stage(stages, status_id=sid)
        assert st is not None and st.code in ("entrada", "01_qualificacao_ia", "02_primeiro_atendimento")
        assert [t.status_id for t in allowed_stage_targets(st, stages)] == [103, 104, 105, 106, 107, 108, 143]

    # A partir de 03 Clientes em dúvida: pode ir para 04, 05, 06, 07, 08 ou Venda Perdida (nunca Venda Ganha)
    st03 = find_stage(stages, status_id=103)
    targets03 = allowed_stage_targets(st03, stages)
    assert [t.status_id for t in targets03] == [104, 105, 106, 107, 108, 143]

    # Pergunta inclui opção de manter etapa atual e orienta a não usar DDD
    q = build_stage_question(st03, targets03)
    assert STAGE_KEEP_CURRENT in q["criteria"]
    assert "nunca o DDD" in q["instructions"]

    # Limiar de confiança: 0.74 rejeitado; 0.78 aceito; Venda Perdida exige >= 0.90
    assert stage_decision_from_answer({"choice": "06 Representante", "confidence": 0.74}, st03, targets03) is None
    dec_rep = stage_decision_from_answer({"choice": "06 Representante", "confidence": 0.78}, st03, targets03)
    assert dec_rep is not None and dec_rep["status_id"] == 106 and dec_rep["from_stage"] == "03 Clientes em dúvida"
    assert stage_decision_from_answer({"choice": "Venda Perdida", "confidence": 0.87}, st03, targets03) is None
    dec_lost = stage_decision_from_answer({"choice": "Venda Perdida", "confidence": 0.92}, st03, targets03)
    assert dec_lost is not None and dec_lost["status_id"] == 143

    # Trava monotônica: 06 não volta p/ 03/04/05; 08 não volta p/ 06
    st06 = find_stage(stages, status_id=106)
    st08 = find_stage(stages, status_id=108)
    assert [t.status_id for t in allowed_stage_targets(st06, stages)] == [107, 108, 143]
    assert [t.status_id for t in allowed_stage_targets(st08, stages)] == [143]
    assert can_apply_stage_transition(st08, st06, is_human_override=False) is False
    assert can_apply_stage_transition(st06, st08, is_human_override=False) is True


def test_apply_decisions_move_etapa_no_mesmo_funil_e_respeita_trava_ao_vivo():
    from bioma_api.lead_classifier import parse_pipeline_stages
    from bioma_api.services import kommo_portal

    stages_by_pipeline = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)
    patched = []

    class FakeApi:
        def __init__(self, live_status_id: int):
            self.live_status_id = live_status_id

        def request(self, method: str, path: str, **kwargs):
            if method == "GET":
                return {"id": 555, "pipeline_id": 9001, "status_id": self.live_status_id, "custom_fields_values": []}
            patched.append((method, path, kwargs.get("json")))
            return {}

    decisions = {
        "segmento": {"values": ["Dental"], "confidence": 0.92, "source": "modelo"},
        "etapa": {
            "values": ["06 Representante"],
            "status_id": 106,
            "pipeline_id": 9001,
            "from_stage": "03 Clientes em dúvida",
            "from_status_id": 103,
            "confidence": 0.90,
            "source": "modelo",
        },
    }

    # 1. Lead ainda em 03: grava campo + move para 06 no mesmo PATCH, sem alterar pipeline_id
    updated, written, moved = kommo_portal._apply_decisions_to_kommo(FakeApi(103), 555, decisions, SPECS, stages_by_pipeline)
    assert moved is True
    assert written == 2
    assert updated["etapa"]["status"] == "gravado"
    assert patched[0][2]["status_id"] == 106
    assert "pipeline_id" not in patched[0][2]

    # 2. Se a Bruna já avançou o lead para 08 manualmente, não retrocede para 06
    patched.clear()
    updated2, written2, moved2 = kommo_portal._apply_decisions_to_kommo(FakeApi(108), 555, decisions, SPECS, stages_by_pipeline)
    assert moved2 is False
    assert written2 == 1
    assert updated2["etapa"]["status"] == "mantido"
    assert "status_id" not in patched[0][2]


def test_config_descarta_gemini_api_key_placeholder(monkeypatch):
    from bioma_api.config import Settings

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    for placeholder in ("", "   ", "none", "null", "todo", "TEST", "abcd", "placeholder"):
        assert Settings(_env_file=None, GEMINI_API_KEY=placeholder).gemini_api_key is None
    assert (
        Settings(_env_file=None, GEMINI_API_KEY="  AIzaSyD-chave-valida-de-teste-123  ").gemini_api_key
        == "AIzaSyD-chave-valida-de-teste-123"
    )
    assert (
        Settings(_env_file=None, GOOGLE_API_KEY="AIzaSyD-alias-google-api-key-456").gemini_api_key
        == "AIzaSyD-alias-google-api-key-456"
    )


def test_normalize_gemini_mime_e_erro_chave_invalida(monkeypatch):
    import httpx
    import pytest
    from bioma_api import lead_classifier

    assert lead_classifier.normalize_gemini_mime("audio/oga; codecs=opus", "audio") == "audio/ogg"
    assert lead_classifier.normalize_gemini_mime("audio/x-m4a", "audio") == "audio/mp4"
    assert lead_classifier.normalize_gemini_mime("image/jpg", "image") == "image/jpeg"
    assert lead_classifier.normalize_gemini_mime("application/octet-stream", "audio") == "audio/ogg"

    def fake_post_invalid_key(url, headers=None, json=None, timeout=None):
        req = httpx.Request("POST", url)
        return httpx.Response(
            400,
            request=req,
            json={
                "error": {
                    "code": 400,
                    "message": "API key not valid. Please pass a valid API key.",
                    "details": [{"reason": "API_KEY_INVALID"}],
                }
            },
        )

    monkeypatch.setattr(lead_classifier.httpx, "post", fake_post_invalid_key)
    with pytest.raises(lead_classifier.GeminiMediaAuthError) as exc_info:
        lead_classifier.extract_media_with_gemini(b"ogg", "audio/oga", "audio", "bad-key-value")
    assert "API_KEY_INVALID" in str(exc_info.value)

    # Chaves AQ. emitidas pelo AI Studio tentam generativelanguage primeiro e caem em aiplatform só em erro auth/endpoint
    calls_aistudio: list[str] = []

    def fake_aq_aistudio(url, headers=None, json=None, timeout=None):
        calls_aistudio.append(url)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"candidates": [{"content": {"parts": [{"text": "Áudio transcrito"}]}}]},
        )

    monkeypatch.setattr(lead_classifier.httpx, "post", fake_aq_aistudio)
    txt = lead_classifier.extract_media_with_gemini(b"ogg", "audio/ogg", "audio", "AQ.fake-ai-studio-key")
    assert txt == "Áudio transcrito"
    assert calls_aistudio == ["https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"]

    calls_vertex: list[str] = []

    def fake_aq_vertex_fallback(url, headers=None, json=None, timeout=None):
        calls_vertex.append(url)
        if "generativelanguage.googleapis.com" in url:
            return httpx.Response(403, request=httpx.Request("POST", url), json={"error": {"message": "Vertex key"}})
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"candidates": [{"content": {"parts": [{"text": "Fallback Vertex OK"}]}}]},
        )

    monkeypatch.setattr(lead_classifier.httpx, "post", fake_aq_vertex_fallback)
    txt_v = lead_classifier.extract_media_with_gemini(b"ogg", "audio/ogg", "audio", "AQ.fake-vertex-key")
    assert txt_v == "Fallback Vertex OK"
    assert len(calls_vertex) == 2
    assert "generativelanguage.googleapis.com" in calls_vertex[0]
    assert "aiplatform.googleapis.com" in calls_vertex[1]


def test_enrich_customer_media_interrompe_em_chave_invalida_sem_sujar_cache(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4
    from bioma_api import lead_classifier
    from bioma_api.services import kommo_portal

    org_id = uuid4()
    messages = [
        {"id": "m1", "type": "incoming", "created_at": 20, "attachment": {"type": "voice", "link": "https://a.kommo.com/1.ogg"}},
        {"id": "m2", "type": "incoming", "created_at": 10, "attachment": {"type": "voice", "link": "https://a.kommo.com/2.ogg"}},
    ]

    monkeypatch.setattr(kommo_portal, "connect", MagicMock())
    monkeypatch.setattr(kommo_portal.kommo_repo, "get_media_transcriptions", lambda *_args: {})
    upserts = []
    monkeypatch.setattr(kommo_portal.kommo_repo, "upsert_media_transcription", lambda *args: upserts.append(args))
    monkeypatch.setattr(
        kommo_portal,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key="AIza-chave-revogada", media_extraction_model="gemini-2.5-flash", media_max_bytes=1024, media_max_items_per_lead=6),
    )

    downloads = []
    monkeypatch.setattr(
        kommo_portal,
        "_download_customer_media",
        lambda _api, media, _max: (downloads.append(media.key) or b"audio", "audio/ogg", None),
    )

    def raise_auth(*_args):
        raise lead_classifier.GeminiMediaAuthError("Gemini HTTP 400 (API_KEY_INVALID)")

    monkeypatch.setattr(kommo_portal.lead_classifier, "extract_media_with_gemini", raise_auth)

    res = kommo_portal._enrich_customer_media(org_id, MagicMock(), 999, messages)
    assert res == {}
    assert downloads == ["m1"]  # interrompe na 1a mídia sem tentar m2
    assert upserts == []  # não grava erro no cache por falha de credencial


def test_vega_abstain_e_metadados_conformal_preservados():
    from bioma_api.lead_classifier import (
        allowed_stage_targets,
        find_stage,
        parse_pipeline_stages,
        stage_decision_from_answer,
    )

    answers = {
        "segmento": {
            "choice": "Dental",
            "confidence": 0.94,
            "abstain": False,
            "route": "auto",
            "route_reason": "band: precision >= 0.95",
            "calibrated": True,
            "prediction_set": ["Dental"],
        },
        "produto": {
            "choice": "Galileana",
            "confidence": 0.92,
            "abstain": True,
            "route": "review",
            "prediction_set": ["Galileana", "Prismática"],
        },
    }
    decs = decisions_from_answers(answers, SPECS)
    assert "segmento" in decs
    assert decs["segmento"]["route"] == "auto"
    assert decs["segmento"]["calibrated"] is True
    assert decs["segmento"]["prediction_set"] == ["Dental"]
    assert "produto" not in decs  # abstain=True descarta sugestão mesmo com confiança alta

    stages = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)[9001]
    st03 = find_stage(stages, status_id=103)
    targets = allowed_stage_targets(st03, stages)
    assert stage_decision_from_answer({"choice": "06 Representante", "confidence": 0.95, "abstain": True}, st03, targets) is None
    st_dec = stage_decision_from_answer(
        {"choice": "06 Representante", "confidence": 0.91, "abstain": False, "route": "review", "route_reason": "conformal set"},
        st03,
        targets,
    )
    assert st_dec is not None and st_dec["route"] == "review"

    # Vega `route="auto"` com `confidence` (entropia) baixa mas `answer_confidence` real alta é aceito
    auto_low_entropy = decisions_from_answers(
        {
            "produto": {
                "choice": "Galileana",
                "confidence": 0.592,
                "answer_confidence": 0.765,
                "abstain": False,
                "route": "auto",
                "prediction_set": ["Galileana"],
            }
        },
        SPECS,
    )
    assert auto_low_entropy["produto"]["values"] == ["Galileana"]
    assert auto_low_entropy["produto"]["confidence"] == 0.765
    assert auto_low_entropy["produto"]["route"] == "auto"


def test_build_state_contexto_expandido_e_dataset_fit_vega():
    from bioma_api.lead_classifier import (
        STAGE_KEEP_CURRENT,
        build_vega_fit_dataset,
        filter_ready_vega_dataset,
        parse_pipeline_stages,
        vega_min_rows_for_question,
    )

    long_msgs = [{"type": "incoming", "text": "x" * 6000, "created_at": 1}]
    short_t, _ = build_state(long_msgs, max_chars=3200)
    wide_t, _ = build_state(long_msgs, max_chars=32000)
    assert "[...]" in short_t
    assert "[...]" not in wide_t and len(wide_t) > 6000

    # 3 opções (Dental, Medical, nao_informado) -> fits 5*3=15, cal max(10, ceil(15*0.25/0.75)=5)=10 -> 25
    assert vega_min_rows_for_question(3) == 25

    stages = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)
    # Gera 25 feedbacks de segmento (pronto) + 5 de produto (ainda insuficiente) + 2 de etapa (falso positivo)
    fb_rows = []
    for i in range(25):
        fb_rows.append(
            {
                "lead_id": 1000 + i,
                "field_key": "segmento",
                "corrected_values": ["Dental" if i % 2 == 0 else "Medical"],
                "is_false_positive": False,
                "transcript_excerpt": f"Cliente: Sou dentista ou medico #{i}",
            }
        )
    fb_rows.append(
        {
            "lead_id": 1000,
            "field_key": "etapa",
            "corrected_values": [],
            "is_false_positive": True,
            "transcript_excerpt": "Cliente: Só tirando dúvida",
        }
    )
    fb_rows.append(
        {
            "lead_id": 1001,
            "field_key": "produto",
            "corrected_values": ["Galileana"],
            "is_false_positive": False,
            "transcript_excerpt": "Cliente: Quero galileana",
        }
    )

    rows, questions, stats = build_vega_fit_dataset(fb_rows, SPECS, stages)
    assert stats["segmento"]["ready"] is True
    assert stats["produto"]["ready"] is False
    assert stats["etapa"]["ready"] is False
    # Confirma mapeamento de falso positivo de etapa no dataset completo
    row_1000 = next(r for r in rows if "1000" not in r["state"] and "0" in r["state"] or "dentista" in r["state"])
    assert any(r["gold"].get("etapa") == STAGE_KEEP_CURRENT for r in rows)

    ready_rows, ready_questions = filter_ready_vega_dataset(rows, questions, stats)
    assert list(ready_questions.keys()) == ["segmento"]
    assert len(ready_rows) == 25


def test_apply_classification_grava_feedback_positivo_e_benchmark_shadow(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4
    from bioma_api import lead_classifier
    from bioma_api.services import kommo_portal

    org_id = uuid4()
    inserted_pos = []

    class FakeApi:
        def request(self, method: str, path: str, **kwargs):
            if method == "GET" and "/leads/" in path:
                return {"id": 501, "name": "Dr. Teste", "pipeline_id": 9001, "status_id": 103, "_embedded": {"contacts": [{"id": 10, "is_main": True}]}}
            if method == "GET" and "/talks/" in path and "/messages" in path:
                return {"_embedded": {"messages": [{"id": "m1", "type": "incoming", "text": "Sou dentista e quero lupa Galileana", "created_at": 1}]}}
            if method == "GET" and path == "/api/v4/talks":
                return {"_embedded": {"talks": [{"talk_id": 77}]}}
            return {}

        def close(self):
            pass

    monkeypatch.setattr(kommo_portal, "connect", MagicMock())
    monkeypatch.setattr(kommo_portal, "_organization", lambda *_args: {"id": org_id, "slug": "univet"})
    monkeypatch.setattr(kommo_portal, "_api", lambda *_args: FakeApi())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda *_args: SPECS)
    monkeypatch.setattr(
        kommo_portal,
        "_cached_pipeline_stages",
        lambda *_args: lead_classifier.parse_pipeline_stages(_UNIVET_PIPELINE_RAW),
    )
    monkeypatch.setattr(kommo_portal, "_enrich_customer_media", lambda *_args: {})
    monkeypatch.setattr(kommo_portal, "_contact_phone", lambda *_args: None)
    monkeypatch.setattr(kommo_portal, "_audit", lambda *_args: None)
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_lead_classification_detail",
        lambda *_args: {
            "lead_id": 501,
            "fields": {"segmento": {"values": ["Dental"], "confidence": 0.93, "source": "modelo"}},
        },
    )
    monkeypatch.setattr(
        kommo_portal,
        "_apply_decisions_to_kommo",
        lambda *_args: ({"segmento": {"values": ["Dental"], "confidence": 0.93, "source": "modelo", "written": True, "status": "gravado"}}, 1, False),
    )
    monkeypatch.setattr(kommo_portal.kommo_repo, "update_lead_classification_applied", lambda *_args: None)
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "insert_positive_classification_feedback_if_absent",
        lambda _conn, _org, lid, fkey, *_rest, **kw: inserted_pos.append((lid, fkey)) or True,
    )

    res = kommo_portal.apply_classification("univet", 501)
    assert res["status"] == "gravado"
    assert inserted_pos == [(501, "segmento")]

    # Benchmark shadow compara dois endpoints sem alterar o CRM
    monkeypatch.setattr(
        kommo_portal,
        "get_settings",
        lambda: SimpleNamespace(
            decision_model_url="https://laya-antiga/v1/systemone",
            decision_model_api_key="old-key",
            decision_model_name="laya-multilingual",
            decision_model_candidate_url="https://laya-vega/v1/systemone",
            decision_model_candidate_api_key="vega-key",
            decision_model_timeout_seconds=30,
        ),
    )
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "list_lead_classifications",
        lambda *_args, **_kw: [{"lead_id": 501, "status": "sugerido", "messages_count": 2}],
    )

    def fake_ask(_state, questions, url, _key, _model, **_kw):
        if "laya-vega" in url:
            return {
                k: {"choice": "Medical" if k == "segmento" else next(iter(q["criteria"])), "confidence": 0.95, "route": "auto", "abstain": False}
                for k, q in questions.items()
            }
        return {
            k: {"choice": "Dental" if k == "segmento" else next(iter(q["criteria"])), "confidence": 0.88}
            for k, q in questions.items()
        }

    monkeypatch.setattr(kommo_portal.lead_classifier, "ask_decision_model", fake_ask)
    bench = kommo_portal.benchmark_vega_shadow("univet", limit=5)
    assert bench["tested_leads"] == 1
    assert bench["items"][0]["diverged"] is True
    assert bench["vega_auto_rate"] == 1.0


def test_extract_profile_fields_rules_modulo11_e_anti_colisao_celular():
    from bioma_api.lead_classifier import (
        FieldSpec,
        extract_cnpjs,
        extract_cpfs,
        extract_profile_fields_rules,
        is_valid_cnpj,
        is_valid_cpf,
        extract_message_media,
    )

    assert is_valid_cpf("52998224725") is True
    assert is_valid_cpf("11111111111") is False
    assert is_valid_cpf("52998224720") is False
    assert is_valid_cnpj("11222333000181") is True
    assert is_valid_cnpj("11222333000180") is False

    # Celular de 11 dígitos sem contexto de CPF NÃO pode ser confundido com CPF mesmo se passar no dígito verificador
    assert extract_cpfs("Meu WhatsApp é (11) 52998224725, pode chamar") == []
    # CPF pontuado ou com contexto explícito "CPF" deve ser capturado e formatado
    assert extract_cpfs("Meu CPF é 52998224725 e email dr.joao@clinica.com.br") == ["529.982.247-25"]
    assert extract_cnpjs("Faturar para CNPJ 11222333000181") == ["11.222.333/0001-81"]

    specs = [
        FieldSpec(key="tipo_comprador", field_id=9, name="Tipo de comprador", multiple=False, options={"PF": 91, "PJ": 92}),
    ]
    prof = extract_profile_fields_rules(
        "Pode emitir NF no CNPJ 11.222.333/0001-81, email compras@clinicasaojoao.com.br em Belo Horizonte",
        specs=specs,
    )
    assert prof["empresa_cnpj"]["values"] == ["11.222.333/0001-81"]
    assert prof["cpf_cnpj_comprador"]["values"] == ["11.222.333/0001-81"]
    assert prof["contato_email"]["values"] == ["compras@clinicasaojoao.com.br"]
    assert prof["cidade"]["values"] == ["Belo Horizonte"]
    assert prof["tipo_comprador"]["values"] == ["PJ"]

    # Suporte a anexo PDF (ex: Cartão CNPJ)
    pdf_msg = {
        "id": "pdf-1",
        "type": "incoming",
        "attachment": {"type": "file", "file_name": "cartao_cnpj.pdf", "link": "https://cdn.example.com/cartao.pdf"},
    }
    att = extract_message_media(pdf_msg)
    assert att is not None and att.kind == "document" and att.mime_type == "application/pdf"


def test_classification_results_orders_by_kommo_arrival_and_filters_status(monkeypatch):
    from contextlib import contextmanager
    from datetime import datetime, timezone
    from uuid import uuid4

    from bioma_api.services import kommo_portal

    org_id = uuid4()

    @contextmanager
    def fake_connect():
        yield object()

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal.kommo_repo, "get_config_public", lambda _conn, _oid: {"subdomain": "univet"})
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_crm_snapshot",
        lambda _conn, _oid: {
            "leads": [
                {"id": 100, "created_at": 1000},
                {"id": 200, "created_at": 2000},
                {"id": 300, "created_at": 3000},
            ]
        },
    )
    monkeypatch.setattr(kommo_portal, "_custom_internal_contacts_for_org", lambda _conn, _oid: [])
    monkeypatch.setattr(kommo_portal, "_internal_snapshot_lead_ids", lambda _snap, _extra: [])
    monkeypatch.setattr(kommo_portal.kommo_repo, "classification_summary", lambda _conn, _oid, **_kw: {"total": 4})
    monkeypatch.setattr(kommo_portal.kommo_repo, "count_classification_feedback", lambda _conn, _oid, **_kw: 1)

    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    # Note: lead 100 has newer classified_at (t2) simulating human edit, yet older Kommo arrival (1000)
    rows = [
        {"lead_id": 100, "status": "sugerido", "engine": "modelo", "trigger": "historico", "messages_count": 3, "fields_written": 0, "error": None, "classified_at": t2, "fields": {}},
        {"lead_id": 200, "status": "gravado", "engine": "modelo", "trigger": "historico", "messages_count": 4, "fields_written": 2, "error": None, "classified_at": t1, "fields": {}},
        {"lead_id": 300, "status": "sugerido", "engine": "modelo", "trigger": "webhook", "messages_count": 5, "fields_written": 2, "error": None, "classified_at": t1, "fields": {}},
        {"lead_id": 400, "status": "aguardando_cliente", "engine": "regras", "trigger": "webhook", "messages_count": 1, "fields_written": 0, "error": None, "classified_at": t2, "fields": {}},
    ]
    monkeypatch.setattr(kommo_portal.kommo_repo, "list_all_lead_classifications", lambda _conn, _oid, **_kw: rows)

    pending = kommo_portal.classification_results("univet", 1, 15, status_filter="pending")
    # Lead 400 is waiting, Lead 200 is gravado -> only [300, 100] in pending, ordered by Kommo arrival (300 desc before 100)!
    assert [r["lead_id"] for r in pending["results"]] == [300, 100]
    assert pending["results"][0]["reclassified"] is True
    assert pending["results"][1]["reclassified"] is False
    assert pending["filter_counts"] == {"all": 4, "pending": 2, "gravado": 1, "waiting": 1}

    gravado = kommo_portal.classification_results("univet", 1, 15, status_filter="gravado")
    assert [r["lead_id"] for r in gravado["results"]] == [200]

    waiting = kommo_portal.classification_results("univet", 1, 15, status_filter="waiting")
    assert [r["lead_id"] for r in waiting["results"]] == [400]


def test_representante_seed_classifier_and_two_tag_scanner():
    from bioma_api.lead_classifier import FieldSpec, StageInfo, classify_representative_from_transcript
    from bioma_api.services import kommo_portal
    from bioma_api.univet_internal_contacts import is_internal_lead

    specs = [
        FieldSpec(
            key="representante",
            field_id=77,
            name="Regiao/Representante Indicado",
            multiple=False,
            options={"São Paulo - DVDENT": 701, "MG - Kau DK": 702, "SP - Lucas Portela": 703},
        )
    ]
    current_stage = StageInfo(status_id=3, pipeline_id=1, name="03 Clientes em dúvida", code="03_duvida", sort=3)
    targets = [
        StageInfo(status_id=6, pipeline_id=1, name="06 Representante", code="06_representante", sort=6),
    ]

    transcript = "Cliente: Quero atendimento em BH.\nAtendente: Vou passar o WhatsApp do Kau: +55 31 99109-5280."
    rep_dec = classify_representative_from_transcript(transcript, specs, current_stage=current_stage, stage_targets=targets)
    assert rep_dec["representante"]["values"] == ["MG - Kau DK"]
    assert rep_dec["representante"]["source"] == "regra"
    assert rep_dec["etapa"]["values"] == ["06 Representante"]

    # Lucas Portela é representante externo: lead direto dele é excluído dos KPIs de cliente
    assert is_internal_lead({"phones": ["+55 11 94146-2995"], "tags": []}) is True
    # Lead de cliente que apenas cita representante NÃO é excluído
    assert is_internal_lead({"phones": ["+55 31 99888-0001"], "tags": []}) is False

    class FakeRepScanApi:
        def request(self, method: str, path: str, **_kw):
            if path == "/api/v4/contacts":
                return {
                    "_embedded": {
                        "contacts": [
                            {"id": 11, "name": "Lucas Portela", "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "+55 11 94146-2995"}]}], "_embedded": {"tags": [], "leads": []}},
                            {"id": 12, "name": "Mayara", "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "+55 11 91429-3601"}]}], "_embedded": {"tags": [], "leads": []}},
                        ]
                    },
                    "_links": {},
                }
            return {"_embedded": {"leads": []}, "_links": {}}

    scan = kommo_portal._collect_internal_contacts(FakeRepScanApi(), custom_contacts=[])
    by_id = {m["contact_id"]: m for m in scan["matches"]}
    assert by_id[11]["contact_type"] == "representative"
    assert by_id[11]["expected_tag"] == "UNIVET_REPRESENTANTE"
    assert by_id[12]["contact_type"] == "internal"
    assert by_id[12]["expected_tag"] == "UNIVET_INTERNO"


def test_etapa_03_clientes_em_duvida_habilitada_no_seletor_humano():
    from bioma_api.lead_classifier import (
        HUMAN_STAGE_TARGET_CODES,
        build_stage_fit_question,
        can_apply_stage_transition,
        find_stage,
        parse_pipeline_stages,
    )
    from bioma_api.services.kommo_portal import _human_stage_option_names

    assert "03_duvida" in HUMAN_STAGE_TARGET_CODES
    stages_by_pipeline = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)
    options = _human_stage_option_names(stages_by_pipeline)
    assert "03 Clientes em dúvida" in options
    assert options[0] == "03 Clientes em dúvida"

    stages = stages_by_pipeline[9001]
    st01 = find_stage(stages, status_id=101)
    st03 = find_stage(stages, status_id=103)
    st06 = find_stage(stages, status_id=106)
    st_won = find_stage(stages, status_id=142)
    assert can_apply_stage_transition(st01, st03, is_human_override=False) is True
    assert can_apply_stage_transition(st06, st03, is_human_override=False) is False
    assert can_apply_stage_transition(st_won, st03, is_human_override=True) is False
    assert can_apply_stage_transition(st01, st03, is_human_override=True) is True

    fit_q = build_stage_fit_question(stages_by_pipeline)
    assert fit_q is not None
    assert "03 Clientes em dúvida" in fit_q["criteria"]


def test_classify_origin_from_lead_tracking_and_preserves_recorded_status():
    from bioma_api.lead_classifier import (
        FieldSpec,
        classify_origin_from_lead_tracking,
        merge_decisions,
    )

    specs = [
        FieldSpec(
            key="origem",
            field_id=10,
            name="Origem do lead",
            multiple=False,
            options={"Google Ads": 1, "Meta Ads": 2, "Instagram orgânico": 3, "Site": 4},
        )
    ]

    lead_google = {
        "custom_fields_values": [
            {"field_code": "GCLID", "values": [{"value": "CjwKCAiA123"}]},
            {"field_code": "UTM_SOURCE", "values": [{"value": "google"}]},
        ]
    }
    res_g = classify_origin_from_lead_tracking(lead_google, [], specs)
    assert res_g["origem"] == {"values": ["Google Ads"], "confidence": 0.99, "source": "regra"}

    # Factual UTM deve vencer palpite diferente da Laya AI
    merged = merge_decisions({"origem": {"values": ["Meta Ads"], "confidence": 0.85, "source": "modelo"}}, res_g)
    assert merged["origem"]["values"] == ["Google Ads"]

    lead_meta_ctwa = {
        "custom_fields_values": [
            {"field_code": "META_AD_ID", "values": [{"value": "12021456"}]},
        ]
    }
    res_m = classify_origin_from_lead_tracking(lead_meta_ctwa, [], specs)
    assert res_m["origem"] == {"values": ["Meta Ads"], "confidence": 0.99, "source": "regra"}

    lead_ig_org = {
        "custom_fields_values": [
            {"field_name": "utm_source", "values": [{"value": "instagram"}]},
            {"field_name": "utm_medium", "values": [{"value": "organic_bio"}]},
        ]
    }
    res_ig = classify_origin_from_lead_tracking(lead_ig_org, [], specs)
    assert res_ig["origem"]["values"] == ["Instagram orgânico"]


def test_reevaluate_keyset_pagination_and_preserva_gravado(monkeypatch):
    from contextlib import contextmanager
    from uuid import uuid4

    from bioma_api.services import kommo_portal

    org_id = uuid4()

    @contextmanager
    def fake_connect():
        yield object()

    class FakeApi:
        def close(self):
            return None

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal, "_custom_internal_contacts_for_org", lambda _conn, _oid: [])
    monkeypatch.setattr(kommo_portal, "_api", lambda _conn, _oid: FakeApi())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda _api, _oid: [])
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "list_all_lead_classifications",
        lambda _conn, _oid, **_kw: [
            {"lead_id": 10, "status": "gravado", "trigger": "historico", "fields_written": 2, "fields": {}},
            {"lead_id": 30, "status": "sugerido", "trigger": "webhook", "fields_written": 0, "fields": {}},
            {"lead_id": 20, "status": "gravado", "trigger": "historico", "fields_written": 1, "fields": {}},
        ],
    )

    seen: list[int] = []

    def fake_store(_oid, _api, _specs, lid, **_kw):
        seen.append(lid)
        if lid == 30:
            return {"status": "sugerido"}
        if lid == 20:
            return {"status": "interno_ignorado"}
        return {"status": "gravado"}

    monkeypatch.setattr(kommo_portal, "_classify_and_store", fake_store)

    p1 = kommo_portal.reevaluate_existing_classifications("univet", limit=2, after_lead_id=None, delay_seconds=0)
    assert seen == [30, 20]
    assert p1["remaining"] == 1
    assert p1["last_lead_id"] == 20
    assert p1["promoted_to_pending"] == 1
    assert p1["removed_internal"] == 1

    p2 = kommo_portal.reevaluate_existing_classifications("univet", limit=2, after_lead_id=p1["last_lead_id"], delay_seconds=0)
    assert seen == [30, 20, 10]
    assert p2["remaining"] == 0
    assert p2["kept_written"] == 1


def test_reevaluate_background_job_completa_e_retoma_apos_restart(monkeypatch):
    from contextlib import contextmanager
    import time
    from uuid import uuid4

    from bioma_api.services import kommo_portal

    org_id = uuid4()
    stored: dict = {}

    @contextmanager
    def fake_connect():
        yield object()

    class FakeApi:
        def close(self):
            return None

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal, "_custom_internal_contacts_for_org", lambda _conn, _oid: [])
    monkeypatch.setattr(kommo_portal, "_api", lambda _conn, _oid: FakeApi())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda _api, _oid: [])
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "list_all_lead_classifications",
        lambda _conn, _oid, **_kw: [
            {"lead_id": 10, "status": "gravado", "trigger": "historico", "fields_written": 2, "fields": {}},
            {"lead_id": 30, "status": "sugerido", "trigger": "webhook", "fields_written": 0, "fields": {}},
            {"lead_id": 20, "status": "gravado", "trigger": "historico", "fields_written": 1, "fields": {}},
        ],
    )
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_background_job",
        lambda _conn, _oid, name: dict(stored[name]) if name in stored else None,
    )

    def fake_upsert(_conn, _oid, name, payload):
        stored[name] = dict(payload)
        return dict(payload)

    monkeypatch.setattr(kommo_portal.kommo_repo, "upsert_background_job", fake_upsert)

    seen: list[int] = []

    def fake_store(_oid, _api, _specs, lid, **_kw):
        seen.append(lid)
        return {"status": "sugerido" if lid == 30 else "gravado"}

    monkeypatch.setattr(kommo_portal, "_classify_and_store", fake_store)

    # 1. Simula estado interrompido por restart no meio da execução (lead 30 já feito)
    stored[kommo_portal._REEVALUATE_JOB_NAME] = {
        "status": "running",
        "total": 3,
        "processed": 1,
        "remaining": 2,
        "last_lead_id": 30,
        "promoted_to_pending": 1,
        "kept_written": 0,
        "removed_internal": 0,
        "errors": 0,
    }
    recovered = kommo_portal.get_reevaluate_job_status("univet")
    assert recovered["status"] == "paused"
    assert recovered["last_lead_id"] == 30

    # 2. Retoma em segundo plano: não repassa o lead 30, processa apenas [20, 10]
    started = kommo_portal.start_reevaluate_job("univet", resume=True, chunk_limit=1, delay_seconds=0)
    assert started["status"] == "running"

    for _ in range(50):
        st = kommo_portal.get_reevaluate_job_status("univet")
        if st["status"] == "completed":
            break
        time.sleep(0.02)

    final = kommo_portal.get_reevaluate_job_status("univet")
    assert final["status"] == "completed"
    assert final["processed"] == 3
    assert final["remaining"] == 0
    assert seen == [20, 10]


def test_segmento_classificador_restringe_a_dental_e_medico():
    from bioma_api.lead_classifier import classify_with_rules, field_specs

    custom_fields = [
        {
            "id": 1,
            "name": "Segmento",
            "type": "select",
            "enums": [
                {"id": 11, "value": "Dental"},
                {"id": 12, "value": "Medical"},
                {"id": 13, "value": "Veterinário"},
                {"id": 14, "value": "Beauty"},
            ],
        }
    ]
    specs = field_specs(custom_fields, {"segmento": "segmento"})
    assert list(specs[0].options.keys()) == ["Dental", "Medical"]

    decs = classify_with_rules("sou veterinario e tambem trabalho com estetica", None, specs)
    assert "segmento" not in decs


def test_reevaluate_only_unwritten_ignora_gravados(monkeypatch):
    from contextlib import contextmanager
    from uuid import uuid4

    from bioma_api.services import kommo_portal

    org_id = uuid4()

    @contextmanager
    def fake_connect():
        yield object()

    class FakeApi:
        def close(self):
            return None

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal, "_custom_internal_contacts_for_org", lambda _conn, _oid: [])
    monkeypatch.setattr(kommo_portal, "_api", lambda _conn, _oid: FakeApi())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda _api, _oid: [])
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "list_all_lead_classifications",
        lambda _conn, _oid, **_kw: [
            {"lead_id": 10, "status": "gravado", "trigger": "historico", "fields_written": 2, "fields": {}},
            {"lead_id": 30, "status": "sugerido", "trigger": "webhook", "fields_written": 0, "fields": {}},
            {"lead_id": 20, "status": "aguardando_cliente", "trigger": "historico", "fields_written": 0, "fields": {}},
        ],
    )

    seen: list[int] = []

    def fake_store(_oid, _api, _specs, lid, **_kw):
        seen.append(lid)
        return {"status": "sugerido"}

    monkeypatch.setattr(kommo_portal, "_classify_and_store", fake_store)

    res = kommo_portal.reevaluate_existing_classifications("univet", limit=10, delay_seconds=0, only_unwritten=True)
    assert res["total"] == 2
    assert res["processed"] == 2
    assert seen == [30, 20]


def test_build_state_inclui_timestamps_e_contexto_temporal():
    t_cli = 1_760_000_000
    t_age = t_cli + 3600
    t_now = t_age + (12 * 86400)
    messages = [
        {"type": "incoming", "text": "Tenho interesse na lupa.", "created_at": t_cli},
        {"type": "outgoing", "text": "Segue nosso catálogo!", "created_at": t_age},
    ]
    transcript, customer = build_state(messages, now_ts=t_now)
    first_line = transcript.splitlines()[0]
    assert first_line.startswith("[Contexto temporal:")
    assert "última msg cliente há 12 dias" in first_line
    assert "última msg atendente há 12 dias" in first_line
    assert "último a falar: Atendente" in first_line
    assert "] Cliente: Tenho interesse na lupa." in transcript
    assert "] Atendente: Segue nosso catálogo!" in transcript
    assert customer == "Tenho interesse na lupa."


def test_build_state_separa_cliente_atendente_e_robo_ia():
    t0 = 1_760_000_000
    t_now = t0 + (5 * 86400)
    messages = [
        {"type": "incoming", "author": {"type": "contact"}, "text": "Olá, quero saber da lupa.", "created_at": t0},
        {"type": "outgoing", "author": {"type": "bot", "name": "Salesbot"}, "text": "Qual seu CRO?", "created_at": t0 + 60},
        {"type": "outgoing", "author": {"type": "user", "id": 99, "name": "Bruna"}, "text": "Posso te ajudar?", "created_at": t0 + 120},
    ]
    transcript, customer = build_state(messages, now_ts=t_now)
    assert "] Cliente: Olá, quero saber da lupa." in transcript
    assert "] Robô/IA: Qual seu CRO?" in transcript
    assert "] Atendente: Posso te ajudar?" in transcript
    assert "última msg Robô/IA" in transcript
    assert customer == "Olá, quero saber da lupa."

    bot_only_t, _ = build_state(messages[:2], now_ts=t_now)
    assert "sem atendimento humano (só Robô/IA" in bot_only_t


def test_resolve_active_decision_model_alterna_entre_railway_e_modal_vega(monkeypatch):
    from contextlib import contextmanager
    from uuid import uuid4

    from bioma_api.config import Settings
    from bioma_api.services import kommo_portal

    org_id = uuid4()
    saved_mode: dict = {}

    @contextmanager
    def fake_connect():
        yield object()

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(
        kommo_portal,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            decision_model_url="https://laya-railway.test/v1/systemone",
            decision_model_api_key="k1",
            decision_model_name="laya-multilingual",
            decision_model_candidate_url="https://modal-vega.test/v1/systemone",
            decision_model_candidate_api_key="k2",
        ),
    )
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_background_job",
        lambda _c, _oid, name: saved_mode.get(name),
    )

    url, key, name, chars, timeout, eng = kommo_portal._resolve_active_decision_model(org_id)
    assert (url, key, name, chars, eng) == ("https://laya-railway.test/v1/systemone", "k1", "laya-multilingual", 3200, "primary")

    saved_mode[kommo_portal._DECISION_ENGINE_JOB_NAME] = {"engine": "vega"}
    url2, key2, name2, chars2, timeout2, eng2 = kommo_portal._resolve_active_decision_model(org_id)
    assert (url2, key2, name2, chars2, eng2) == ("https://modal-vega.test/v1/systemone", "k2", "laya-vega", 32000, "vega")
    assert timeout2 >= 90


def test_classify_stage_with_rules_repescagem_duvida_e_pos_venda():
    from bioma_api.lead_classifier import (
        allowed_stage_targets,
        classify_stage_with_rules,
        find_stage,
        parse_pipeline_stages,
    )

    stages = parse_pipeline_stages(_UNIVET_PIPELINE_RAW)[9001]
    st_in = find_stage(stages, status_id=100)
    targets_in = allowed_stage_targets(st_in, stages)

    t0 = 1_760_000_000
    # 1. Parado há 10 dias com sinal real -> 04 Repescagem
    msgs_old = [
        {"type": "incoming", "author": {"type": "contact"}, "text": "Quero saber preço da lupa", "created_at": t0},
        {"type": "outgoing", "author": {"type": "user", "id": 9}, "text": "Qual seu CRO?", "created_at": t0 + 300},
    ]
    dec_old = classify_stage_with_rules(msgs_old, {}, st_in, targets_in, has_signal=True, now_ts=t0 + (10 * 86400))
    assert dec_old is not None and dec_old["values"] == ["04 Repescagem"] and dec_old["source"] == "regra"

    # 2. Recente (< 7d) com atendente humano -> 03 Clientes em dúvida
    dec_recent = classify_stage_with_rules(msgs_old, {}, st_in, targets_in, has_signal=True, now_ts=t0 + (2 * 86400))
    assert dec_recent is not None and dec_recent["values"] == ["03 Clientes em dúvida"]

    # 3. Apenas Robô/IA recente (< 7d) -> mantém etapa inicial
    msgs_bot = [
        {"type": "incoming", "author": {"type": "contact"}, "text": "Quero saber preço da lupa", "created_at": t0},
        {"type": "outgoing", "author": {"type": "bot"}, "text": "Olá! Sou a assistente virtual.", "created_at": t0 + 60},
    ]
    assert classify_stage_with_rules(msgs_bot, {}, st_in, targets_in, has_signal=True, now_ts=t0 + (1 * 86400)) is None

    # 4. Pós-venda / Garantia -> 05 Pós-Venda
    dec_pv = classify_stage_with_rules(
        msgs_old,
        {"tipo_atendimento": {"values": ["Garantia"], "confidence": 0.9}},
        st_in,
        targets_in,
        has_signal=True,
        now_ts=t0 + (20 * 86400),
    )
    assert dec_pv is not None and dec_pv["values"] == ["05 Pós-Venda"]


def test_apply_batch_background_job_persists_resumes_and_completes(monkeypatch):
    import contextlib
    import time
    from uuid import uuid4

    from bioma_api.services import kommo_portal

    org_id = uuid4()
    stored: dict[str, dict] = {}
    pending = [20, 10]
    applied_order: list[int] = []

    @contextlib.contextmanager
    def fake_connect():
        yield object()

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal, "_count_pending_suggested_for_org", lambda _conn, _oid: len(pending))
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_background_job",
        lambda _conn, _oid, name: dict(stored[name]) if name in stored else None,
    )

    def fake_upsert(_conn, _oid, name, payload):
        stored[name] = dict(payload)
        return dict(payload)

    monkeypatch.setattr(kommo_portal.kommo_repo, "upsert_background_job", fake_upsert)

    def fake_apply_chunk(_slug, limit=10):
        batch = pending[:limit]
        del pending[:limit]
        applied_order.extend(batch)
        return {
            "processed": len(batch),
            "fields_written": len(batch) * 3,
            "stages_moved": len(batch),
            "remaining": len(pending),
        }

    monkeypatch.setattr(kommo_portal, "apply_classification_batch", fake_apply_chunk)

    # 1. Simula restart do servidor com 1 lead já gravado e 2 restantes
    stored[kommo_portal._APPLY_BATCH_JOB_NAME] = {
        "status": "running",
        "total": 3,
        "processed": 1,
        "fields_written": 3,
        "stages_moved": 1,
        "remaining": 2,
    }
    recovered = kommo_portal.get_apply_batch_job_status("univet")
    assert recovered["status"] == "paused"
    assert recovered["remaining"] == 2

    # 2. Retoma em segundo plano e conclui os 2 leads restantes
    started = kommo_portal.start_apply_batch_job("univet", resume=True, chunk_limit=1, delay_seconds=0)
    assert started["status"] == "running"

    for _ in range(50):
        st = kommo_portal.get_apply_batch_job_status("univet")
        if st["status"] == "completed":
            break
        time.sleep(0.02)

    final = kommo_portal.get_apply_batch_job_status("univet")
    assert final["status"] == "completed"
    assert final["processed"] == 3
    assert final["fields_written"] == 9
    assert final["stages_moved"] == 3
    assert final["remaining"] == 0
    assert applied_order == [20, 10]


def test_is_visibility_campaign():
    from bioma_api.services import kommo_portal

    assert kommo_portal._is_visibility_campaign({"campaign_name": "TABUSE", "leads": 0, "crm_leads": 0}) is True
    assert kommo_portal._is_visibility_campaign({"campaign_name": "VISITA NO PERFIL [SEGUIDORES]", "leads": 0, "crm_leads": 0}) is True
    assert kommo_portal._is_visibility_campaign({"campaign_name": "SEARCH | CORE | LOUPES", "leads": 80, "crm_leads": 0}) is False
    assert kommo_portal._is_visibility_campaign({"campaign_name": "04 | LEADS | WARM | WHATSAPP", "leads": 0, "crm_leads": 5}) is False


def test_webhook_queue_batches_without_waking_gpu_and_runs_at_2359_brt(monkeypatch):
    import contextlib
    from datetime import datetime, timezone
    import time
    from uuid import uuid4

    from bioma_api.services import kommo_portal, kommo_tracking

    org_id = uuid4()
    stored: dict[str, dict] = {}
    classified_calls: list[int] = []
    tracking_calls: list[list[int]] = []

    @contextlib.contextmanager
    def fake_connect():
        yield object()

    class FakeApi:
        def close(self):
            return None

    monkeypatch.setattr(kommo_portal, "connect", fake_connect)
    monkeypatch.setattr(kommo_portal, "_organization", lambda _conn, _slug: {"id": org_id})
    monkeypatch.setattr(kommo_portal, "_api", lambda _conn, _oid: FakeApi())
    monkeypatch.setattr(kommo_portal, "_cached_field_specs", lambda _api, _oid: [])
    monkeypatch.setattr(kommo_portal, "_custom_internal_contacts_for_org", lambda _conn, _oid: [])
    monkeypatch.setattr(kommo_portal, "_internal_snapshot_lead_ids", lambda _snap, _extra: [999])
    monkeypatch.setattr(kommo_portal.kommo_repo, "get_crm_snapshot", lambda _conn, _oid: {"leads": []})
    monkeypatch.setattr(kommo_portal.kommo_repo, "get_lead_classification_detail", lambda _conn, _oid, _lid: None)
    monkeypatch.setattr(kommo_portal.kommo_repo, "list_webhook_organization_slugs", lambda _conn: ["univet"])
    monkeypatch.setattr(
        kommo_portal.kommo_repo,
        "get_background_job",
        lambda _conn, _oid, name: dict(stored[name]) if name in stored else None,
    )

    def fake_upsert(_conn, _oid, name, payload):
        stored[name] = dict(payload)
        return dict(payload)

    monkeypatch.setattr(kommo_portal.kommo_repo, "upsert_background_job", fake_upsert)
    monkeypatch.setattr(
        kommo_tracking,
        "process_webhook_leads",
        lambda _api, _oid, ids: tracking_calls.append(list(ids)),
    )

    def fake_classify(_oid, _api, _specs, lid, *_a, **_kw):
        classified_calls.append(lid)
        return {"status": "sugerido", "fields_written": 0}

    monkeypatch.setattr(kommo_portal, "_classify_and_store", fake_classify)

    # 1. Webhooks ao longo do dia apenas enfileiram (zero chamada ao classificador/GPU), mantendo tracking instantâneo
    kommo_portal.webhook_process(org_id, {101, 999})
    kommo_portal.webhook_process(org_id, {101, 202})
    assert classified_calls == []
    assert tracking_calls == [[101], [101, 202]]

    st = kommo_portal.get_webhook_queue_status("univet")
    assert st["queued_count"] == 2
    assert st["schedule_time_brt"] == "23:59"

    # 2. Fora da janela das 23:59 BRT (ex: 15:00 BRT = 18:00 UTC) não dispara lote
    assert kommo_portal.run_scheduled_webhook_batches(datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)) == []
    assert classified_calls == []

    # 3. Às 23:59 BRT (= 02:59 UTC do dia seguinte) dispara em lote 1x sequencialmente
    triggered = kommo_portal.run_scheduled_webhook_batches(datetime(2026, 12, 12, 2, 59, 10, tzinfo=timezone.utc))
    assert triggered == ["univet"]

    for _ in range(50):
        cur = kommo_portal.get_webhook_queue_status("univet")
        if cur["status"] == "completed":
            break
        time.sleep(0.02)

    final = kommo_portal.get_webhook_queue_status("univet")
    assert final["status"] == "completed"
    assert final["queued_count"] == 0
    assert final["processed"] == 2
    assert final["classified"] == 2
    assert final["last_run_date_brt"] == "2026-12-11"
    assert sorted(classified_calls) == [101, 202]

    # 4. Novo webhook no mesmo dia depois do lote zera contador anterior e volta para idle aguardando próximo dia
    kommo_portal.webhook_process(org_id, {303})
    after_new = kommo_portal.get_webhook_queue_status("univet")
    assert after_new["status"] == "idle"
    assert after_new["queued_count"] == 1
    assert after_new["processed"] == 0
    # Não re-dispara para a mesma data BRT dentro da janela de tolerância
    assert kommo_portal.run_scheduled_webhook_batches(datetime(2026, 12, 12, 3, 2, tzinfo=timezone.utc)) == []


















