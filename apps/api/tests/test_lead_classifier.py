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


_UNIVET_PIPELINE_RAW = [
    {
        "id": 9001,
        "name": "Univet Loupes | Inbound",
        "_embedded": {
            "statuses": [
                {"id": 100, "name": "Etapa de Leads de Entrada", "sort": 10},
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

    # Etapas intocáveis: Entrada, 01, 02, 05 Pós-Venda, Venda Ganha, Venda Perdida
    for sid in (100, 101, 102, 105, 142, 143):
        st = find_stage(stages, status_id=sid)
        assert allowed_stage_targets(st, stages) == []

    # A partir de 03 Clientes em dúvida: pode ir para 04, 05, 06, 07, 08 ou Venda Perdida (nunca Venda Ganha)
    st03 = find_stage(stages, status_id=103)
    targets03 = allowed_stage_targets(st03, stages)
    assert [t.status_id for t in targets03] == [104, 105, 106, 107, 108, 143]

    # Pergunta inclui opção de manter etapa atual e orienta a não usar DDD
    q = build_stage_question(st03, targets03)
    assert STAGE_KEEP_CURRENT in q["criteria"]
    assert "nunca o DDD" in q["instructions"]

    # Limiar de confiança: 0.84 rejeitado; 0.88 aceito; Venda Perdida exige >= 0.90
    assert stage_decision_from_answer({"choice": "06 Representante", "confidence": 0.84}, st03, targets03) is None
    dec_rep = stage_decision_from_answer({"choice": "06 Representante", "confidence": 0.88}, st03, targets03)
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



