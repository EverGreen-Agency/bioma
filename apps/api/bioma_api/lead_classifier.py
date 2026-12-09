"""Classificação de leads a partir da conversa: decide os campos personalizados.

Dois motores, a mesma saída tipada (campo -> opção existente no Kommo + confiança):

- **Modelo de decisão** (Jev da TypeSafe, ou Laya atrás de um servidor compatível):
  recebe a conversa como `state` e uma pergunta de escolha por campo, com as opções
  que existem de verdade na conta. Devolve probabilidade por opção, sem gerar texto,
  então não há como "inventar" um valor fora da lista.
- **Regras**: palavras-chave e o DDD do telefone. É o que roda quando não há chave do
  modelo configurada, e cobre o estado (UF) mesmo quando há, porque DDD é fato.

Tudo aqui é função pura, exceto `ask_decision_model`, que faz a chamada HTTP.
O classificador nunca escolhe um valor que não seja opção do campo no Kommo.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import mimetypes
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlparse

import httpx

from bioma_api.kommo_insights import normalize

# Campos que a conversa consegue responder. A chave casa com `kommo_insights.DIMENSIONS`.
TARGET_FIELDS: dict[str, str] = {
    "segmento": "Qual é a área de atuação do cliente?",
    "produto": "Qual produto o cliente procura ou menciona?",
    "solicitacao": "O que o cliente pediu no primeiro contato?",
    "tipo_atendimento": "Que tipo de atendimento é este?",
    "tipo_comprador": "O cliente comprará como Pessoa Física (PF) ou Pessoa Jurídica (PJ)?",
    "origem": "Por onde o cliente disse que conheceu ou chegou até a empresa?",
    "uf": "Em qual estado brasileiro o cliente está?",
    "representante": "Para qual representante comercial ou região este lead foi encaminhado?",
}

# Campos cadastrais/livres distribuídos entre Lead, Contato e Empresa no Kommo CRM.
ENTITY_TEXT_FIELDS: dict[str, tuple[str, str]] = {
    "cpf_cnpj_comprador": ("lead", "CPF/CNPJ do comprador"),
    "cidade": ("lead", "Cidade"),
    "contato_cpf": ("contato", "CPF (Contato)"),
    "contato_email": ("contato", "E-mail (Contato)"),
    "empresa_razao_social": ("empresa", "Razão Social (Empresa)"),
    "empresa_cnpj": ("empresa", "CNPJ (Empresa)"),
    "empresa_endereco": ("empresa", "Endereço (Empresa)"),
}

STAGE_FIELD_KEY = "etapa"
STAGE_FIELD_LABEL = "Etapa do funil"
STAGE_KEEP_CURRENT = "manter_etapa_atual"
STAGE_QUESTION_PROMPT = "Com base na conversa completa até agora, para qual próxima etapa do funil este lead deve avançar?"
STAGE_MIN_CONFIDENCE = 0.75
STAGE_LOST_MIN_CONFIDENCE = 0.90

KOMMO_WON_STATUS_ID = 142
KOMMO_LOST_STATUS_ID = 143

UNDECIDED = "nao_informado"
MIN_CONFIDENCE = 0.80
RULE_CONFIDENCE = 0.7
DDD_CONFIDENCE = 0.85
TEXT_LOCATION_CONFIDENCE = 0.95
_STATE_BUDGET = 3200  # caracteres; o Laya multilíngue aceita ~1.024 tokens de contexto

_DDD_TO_UF = {
    **{d: "SP" for d in (11, 12, 13, 14, 15, 16, 17, 18, 19)},
    **{d: "RJ" for d in (21, 22, 24)},
    **{d: "ES" for d in (27, 28)},
    **{d: "MG" for d in (31, 32, 33, 34, 35, 37, 38)},
    **{d: "PR" for d in (41, 42, 43, 44, 45, 46)},
    **{d: "SC" for d in (47, 48, 49)},
    **{d: "RS" for d in (51, 53, 54, 55)},
    61: "DF", 62: "GO", 64: "GO", 63: "TO", 65: "MT", 66: "MT", 67: "MS", 68: "AC", 69: "RO",
    71: "BA", 73: "BA", 74: "BA", 75: "BA", 77: "BA", 79: "SE",
    81: "PE", 87: "PE", 82: "AL", 83: "PB", 84: "RN", 85: "CE", 88: "CE", 86: "PI", 89: "PI",
    91: "PA", 93: "PA", 94: "PA", 92: "AM", 97: "AM", 95: "RR", 96: "AP", 98: "MA", 99: "MA",
}

# Mapeamento de cidades polo/capitais brasileiras para UF (nomes normalizados em minúsculo e sem acento)
_CITY_TO_UF: dict[str, str] = {
    "pelotas": "RS", "porto alegre": "RS", "caxias do sul": "RS", "passo fundo": "RS",
    "santa maria": "RS", "canoas": "RS", "novo hamburgo": "RS", "sao leopoldo": "RS",
    "rio grande": "RS", "bento goncalves": "RS", "erechim": "RS", "lajeado": "RS",
    "florianopolis": "SC", "joinville": "SC", "blumenau": "SC", "chapeco": "SC",
    "itajai": "SC", "criciuma": "SC", "balneario camboriu": "SC",
    "curitiba": "PR", "londrina": "PR", "maringa": "PR", "cascavel": "PR",
    "ponta grossa": "PR", "foz do iguacu": "PR", "sao jose dos pinhais": "PR",
    "sao paulo": "SP", "campinas": "SP", "santos": "SP", "sao bernardo do campo": "SP",
    "santo andre": "SP", "osasco": "SP", "ribeirao preto": "SP", "sorocaba": "SP",
    "sao jose dos campos": "SP", "piracicaba": "SP", "bauru": "SP", "jundiai": "SP",
    "araraquara": "SP", "sao carlos": "SP", "presidente prudente": "SP", "franca": "SP",
    "belo horizonte": "MG", "uberlandia": "MG", "contagem": "MG", "juiz de fora": "MG",
    "betim": "MG", "montes claros": "MG", "uberaba": "MG", "governador valadares": "MG",
    "rio de janeiro": "RJ", "niteroi": "RJ", "duque de caxias": "RJ", "sao goncalo": "RJ",
    "nova iguacu": "RJ", "petropolis": "RJ", "volta redonda": "RJ", "campos dos goytacazes": "RJ",
    "vitoria": "ES", "vila velha": "ES", "serra": "ES", "cariacica": "ES",
    "brasilia": "DF", "goiania": "GO", "anapolis": "GO", "aparecida de goiania": "GO",
    "salvador": "BA", "feira de santana": "BA", "vitoria da conquista": "BA",
    "recife": "PE", "olinda": "PE", "caruaru": "PE", "petrolina": "PE",
    "fortaleza": "CE", "caucaia": "CE", "juazeiro do norte": "CE", "sobral": "CE",
    "natal": "RN", "mossoro": "RN", "joao pessoa": "PB", "campina grande": "PB",
    "maceio": "AL", "aracaju": "SE", "sao luis": "MA", "imperatriz": "MA",
    "teresina": "PI", "parnaiba": "PI", "belem": "PA", "santarem": "PA", "manaus": "AM",
    "cuiaba": "MT", "varzea grande": "MT", "campo grande": "MS", "dourados": "MS",
    "palmas": "TO", "porto velho": "RO", "rio branco": "AC", "boa vista": "RR", "macapa": "AP",
}

_STATE_NAME_TO_UF: dict[str, str] = {
    "sao paulo": "SP", "rio de janeiro": "RJ", "minas gerais": "MG", "rio grande do sul": "RS",
    "parana": "PR", "santa catarina": "SC", "bahia": "BA", "goias": "GO", "espirito santo": "ES",
    "ceara": "CE", "pernambuco": "PE", "distrito federal": "DF", "paraiba": "PB",
    "rio grande do norte": "RN", "alagoas": "AL", "sergipe": "SE", "maranhao": "MA",
    "piaui": "PI", "para": "PA", "amazonas": "AM", "mato grosso do sul": "MS",
    "mato grosso": "MT", "rondonia": "RO", "roraima": "RR", "acre": "AC",
    "amapa": "AP", "tocantins": "TO",
}

_SAFE_UFS = {"RS", "SP", "SC", "PR", "MG", "RJ", "BA", "DF", "ES", "CE", "PE", "RN", "PB", "AL", "MT", "MS", "RO", "RR", "AC", "AP", "PI"}

_GREETING_WORDS = {
    "ola", "oi", "oie", "opa", "bom", "dia", "boa", "tarde", "noite",
    "tudo", "bem", "tudo bem", "tudo bom", "td", "obrigado", "obrigada",
    "valeu", "ok", "por", "favor", "gentileza", "sim", "nao",
}

# (campo, opção desejada, padrão). A opção só vale se existir na conta; ver `_match_option`.
_KEYWORD_RULES: list[tuple[str, str, str]] = [
    ("produto", "Galileana", r"\bgalilean"),
    ("produto", "Prismática", r"\bprismatic|\bkepler|\bergo\b"),
    ("produto", "Fotóforo", r"\bfotoforo|\bfotoforos|\biluminacao frontal|\bfoco de luz|\beos\b"),
    ("produto", "Combo", r"\bcombo\b|\bkit\b"),
    ("produto", "Acessórios/Peça", r"\bpeca\b|\bacessorio|\bbateria|\bcabo\b|\bcarregador"),
    ("produto", "Reparo/Manutenção", r"\breparo|\bconsert|\bmanutencao"),
    ("segmento", "Dental", r"\bdentista|\bodonto|\bendodont|\bimplantodont|\bperiodont|\bortodont|\bcro\b"),
    ("segmento", "Medical", r"\bmedic[oa]\b|\bcirurgi|\bplastica\b|\bvascular|\bneuro|\boftalmo|\bhospital|\bcrm\b"),
    ("solicitacao", "Preço", r"\bpreco|\bvalor(es)?\b|\bquanto custa|\borcamento|\bcusta\b"),
    ("solicitacao", "Dúvidas/Catálogo", r"\bcatalogo|\bmodelos\b|\bopcoes\b|\bprazo|\bqto tempo|\bquanto tempo"),
    ("solicitacao", "Visita/demonstração", r"\bvisita|\bdemonstra|\btestar\b|\bexperimentar"),
    ("solicitacao", "Dúvida técnica/Pós-venda", r"\bgarantia|\bdefeito|\bassistencia|\bnao funciona|\bquebrou"),
    ("solicitacao", "Representante", r"\brepresentante"),
    ("tipo_atendimento", "Garantia", r"\bgarantia"),
    ("tipo_atendimento", "Reparo/Manutenção", r"\breparo|\bconsert|\bmanutencao|\bquebrou"),
    ("tipo_atendimento", "Peças/Acessórios", r"\bpeca\b|\bacessorio|\bbateria|\bcarregador"),
    ("tipo_atendimento", "Pós-venda", r"\bja comprei|\bja tenho|\bminha lupa|\bcomprei (com|de) voces"),
    ("tipo_atendimento", "Venda nova", r"\bquero comprar|\bgostaria de comprar|\bpreco|\borcamento|\bquanto custa"),
    ("origem", "Indicação", r"\bindicacao|\bindicou|\brecomend"),
    ("origem", "Evento/Congresso", r"\bcongresso|\bevento\b|\bfeira\b|\bciosp"),
    ("origem", "Instagram orgânico", r"\binstagram|\binsta\b"),
    ("origem", "Site", r"\bno site\b|\bpelo site\b"),
    ("tipo_comprador", "PJ", r"\bcnpj\b|\brazao social\b|\bpessoa juridica\b|\bpj\b|\bem nome da empresa\b|\bfaturar para empresa\b"),
    ("tipo_comprador", "PF", r"\bpessoa fisica\b|\bno meu cpf\b|\bcomo pf\b|\bcomprar no cpf\b"),
]


@dataclass(frozen=True)
class FieldSpec:
    """Um campo personalizado do Kommo que o classificador pode preencher."""

    key: str
    field_id: int
    name: str
    multiple: bool
    options: dict[str, int]  # valor exibido -> enum_id


ALLOWED_SEGMENTO_CLASSIFIER_OPTIONS: frozenset[str] = frozenset({"dental", "medical", "medico"})


def field_specs(custom_fields: list[dict[str, Any]], field_to_key: dict[str, str]) -> list[FieldSpec]:
    """Dos campos da conta, separa os que são alvo e têm lista de opções."""
    specs = []
    for field in custom_fields:
        key = field_to_key.get(normalize(field.get("name")))
        enums = field.get("enums") or []
        if key not in TARGET_FIELDS or field.get("type") not in ("select", "multiselect") or not enums:
            continue
        raw_options = {enum["value"]: enum["id"] for enum in enums if enum.get("value")}
        if key == "segmento":
            filtered_options = {
                val: eid for val, eid in raw_options.items() if normalize(val) in ALLOWED_SEGMENTO_CLASSIFIER_OPTIONS
            }
            options = filtered_options or raw_options
        else:
            options = raw_options
        specs.append(
            FieldSpec(
                key=key,
                field_id=field["id"],
                name=field.get("name") or key,
                multiple=field.get("type") == "multiselect",
                options=options,
            )
        )
    return specs


def _match_option(spec: FieldSpec, wanted: str) -> str | None:
    target = normalize(wanted)
    for option in spec.options:
        if normalize(option) == target:
            return option
    return None


def uf_from_phone(phone: str | None) -> str | None:
    """Estado pelo DDD. Aceita os formatos brasileiros usuais, com ou sem +55."""
    raw = (phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+") and not digits.startswith("55"):
        return None  # número internacional: o prefixo não é DDD
    if digits.startswith("55") and len(digits) >= 12:
        digits = digits[2:]
    if len(digits) not in (10, 11):
        return None
    return _DDD_TO_UF.get(int(digits[:2]))


def extract_location(customer_text: str, phone: str | None) -> tuple[str | None, float, str]:
    """Determina a UF priorizando a fala explícita do cliente sobre o DDD do telefone.

    Retorna (uf, confiança, source) onde source é 'texto' (0.95) ou 'ddd' (0.85).
    """
    text = normalize(customer_text)
    if text:
        # 1. Padrão direto "cidade UF" ou "cidade - UF" (ex: "pelotas rs", "porto alegre - rs")
        pattern_sigla = re.search(r"\b([a-z\s]{3,25})\s*[-/,\s]\s*([a-z]{2})\b", text)
        if pattern_sigla:
            sigla = pattern_sigla.group(2).upper()
            if sigla in _SAFE_UFS or sigla in _DDD_TO_UF.values():
                return sigla, TEXT_LOCATION_CONFIDENCE, "texto"

        # 2. Cidades polo conhecidas (ex: "pelotas", "porto alegre", "campinas", etc.)
        for city, uf in sorted(_CITY_TO_UF.items(), key=lambda item: len(item[0]), reverse=True):
            if re.search(rf"\b{re.escape(city)}\b", text):
                return uf, TEXT_LOCATION_CONFIDENCE, "texto"

        # 3. Nomes de estado por extenso (ex: "rio grande do sul", "sao paulo", "minas gerais")
        for state_name, uf in sorted(_STATE_NAME_TO_UF.items(), key=lambda item: len(item[0]), reverse=True):
            if re.search(rf"\b{re.escape(state_name)}\b", text):
                return uf, TEXT_LOCATION_CONFIDENCE, "texto"

        # 4. Sigla não ambígua no texto acompanhada de preposição ou contexto de lugar (ex: "sou de rs")
        prep_sigla = re.search(r"\b(em|de|no|na|sou de|moro em|estou em|falo de|aqui em)\s+([a-z]{2})\b", text)
        if prep_sigla:
            sigla = prep_sigla.group(2).upper()
            if sigla in _DDD_TO_UF.values():
                return sigla, TEXT_LOCATION_CONFIDENCE, "texto"

        # 5. Siglas seguras isoladas no texto (ex: apenas "RS" ou "pelotas RS")
        for sigla in _SAFE_UFS:
            if re.search(rf"\b{sigla.lower()}\b", text):
                return sigla, TEXT_LOCATION_CONFIDENCE, "texto"

    # Se nada no texto, usa o DDD do telefone como fallback
    uf_ddd = uf_from_phone(phone)
    if uf_ddd:
        return uf_ddd, DDD_CONFIDENCE, "ddd"

    return None, 0.0, "nenhum"


def has_sufficient_customer_signal(customer_text: str) -> bool:
    """Verifica se o cliente trouxe demanda real ou se apenas enviou saudações/mensagens vazias."""
    cleaned = normalize(customer_text).strip()
    if not cleaned:
        return False
    tokens = [w for w in re.split(r"[^\w]+", cleaned) if w]
    substantive = [w for w in tokens if w not in _GREETING_WORDS]
    if not substantive:
        return False
    # Exige ao menos 2 palavras de conteúdo ou uma palavra de pelo menos 6 letras (ex: "ortodontia", "catalogo", "preco")
    if len(substantive) < 2 and not any(len(w) >= 6 for w in substantive):
        return False
    return True


def is_customer_message(message: dict[str, Any]) -> bool:
    """Identifica se uma mensagem partiu do cliente e não de um atendente/bot."""
    author = message.get("author") or {}
    if isinstance(author, dict):
        author_type = (author.get("type") or "").lower()
        if author_type in ("contact", "client", "customer"):
            return True
        if author_type in ("user", "bot", "agent", "manager"):
            return False
    direction = (message.get("direction") or "").lower()
    if direction in ("in", "incoming", "inbound"):
        return True
    if direction in ("out", "outgoing", "outbound"):
        return False
    msg_type = (message.get("type") or "").lower()
    if msg_type in ("incoming", "in", "inbound"):
        return True
    if msg_type in ("outgoing", "out", "outbound"):
        return False
    return False


_AUDIO_EXTS = {".ogg", ".oga", ".opus", ".mp3", ".wav", ".m4a", ".aac", ".amr", ".flac"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif"}
_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".3gp", ".webm"}
_DOC_EXTS = {".pdf"}
_MEDIA_LABEL = {"audio": "áudio", "image": "foto", "video": "vídeo", "document": "documento"}
_DEFAULT_MIME = {
    "audio": "audio/ogg",
    "image": "image/jpeg",
    "video": "video/mp4",
    "document": "application/pdf",
}
_GEMINI_MIME_ALIASES = {
    "audio/oga": "audio/ogg",
    "audio/opus": "audio/ogg",
    "audio/x-ogg": "audio/ogg",
    "audio/mp3": "audio/mpeg",
    "audio/x-mpeg": "audio/mpeg",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/mp4a-latm": "audio/mp4",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "image/jpg": "image/jpeg",
    "video/quicktime": "video/mov",
}


class GeminiMediaAuthError(RuntimeError):
    """Chave da API do Gemini inválida ou sem permissão para transcrição de mídia."""


def normalize_gemini_mime(mime_type: str | None, media_kind: str) -> str:
    """Normaliza MIME types do WhatsApp/Kommo para formatos aceitos pelo Gemini inline_data."""
    cleaned = (mime_type or "").split(";", 1)[0].strip().lower()
    if cleaned in _GEMINI_MIME_ALIASES:
        return _GEMINI_MIME_ALIASES[cleaned]
    if cleaned == "application/pdf" or cleaned.startswith(("audio/", "image/", "video/")):
        return cleaned
    return _DEFAULT_MIME.get(media_kind, "image/jpeg")

_MEDIA_PROMPTS = {
    "audio": (
        "Transcreva fielmente em português o que o cliente falou neste áudio de atendimento comercial. "
        "Retorne apenas a transcrição, sem comentários extras. Se estiver inaudível ou sem fala, retorne vazio."
    ),
    "image": (
        "Descreva objetivamente em até 3 frases curtas em português o que aparece nesta imagem enviada por um "
        "cliente (ex.: modelo de lupa, peça danificada, especialidade ou comprovante). "
        "Se houver dados cadastrais visíveis (Nome, Razão Social, CPF, CNPJ, E-mail, CEP, Endereço, CRM/CRO), "
        "transcreva-os fielmente. Não invente detalhes."
    ),
    "video": (
        "Resuma objetivamente em até 3 frases curtas em português o que o cliente fala e mostra neste vídeo "
        "(transcrição de falas relevantes e elementos visuais como produto, modelo ou defeito). Não invente detalhes."
    ),
    "document": (
        "Leia este PDF enviado pelo cliente e extraia objetivamente o assunto e todos os dados cadastrais "
        "presentes (Nome completo, Razão Social, Nome Fantasia, CPF, CNPJ, E-mail, Telefone, CEP, Endereço, "
        "Cidade/UF, CRO/CRM/CRMV). Não invente nada que não esteja escrito no arquivo."
    ),
}


@dataclass(frozen=True)
class MediaAttachment:
    """Anexo de mídia (áudio, foto ou vídeo) associado a uma mensagem do chat."""

    key: str
    kind: str  # "audio" | "image" | "video"
    url: str
    mime_type: str | None
    file_name: str | None


def message_media_key(
    message: dict[str, Any],
    url: str = "",
    kind: str = "",
    file_name: str | None = None,
) -> str:
    msg_id = message.get("id") or message.get("uid")
    if msg_id:
        return str(msg_id)
    base = f"{message.get('created_at') or ''}|{kind}|{file_name or ''}|{url.split('?', 1)[0]}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:32]


def _classify_media_kind(raw_type: str, mime_type: str | None, file_name: str | None, url: str) -> str | None:
    norm_type = raw_type.strip().lower()
    if norm_type in ("voice", "audio", "voice_note"):
        return "audio"
    if norm_type in ("picture", "image", "photo", "sticker"):
        return "image"
    if norm_type in ("video", "video_note"):
        return "video"
    if norm_type in ("file", "document"):
        pass  # verifica extensão/mime antes de aceitar como PDF

    norm_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    if norm_mime == "application/pdf":
        return "document"
    if norm_mime.startswith("audio/"):
        return "audio"
    if norm_mime.startswith("image/"):
        return "image"
    if norm_mime.startswith("video/"):
        return "video"

    for candidate in (file_name or "", urlparse(url).path):
        ext = PurePosixPath(candidate.lower()).suffix
        if ext in _AUDIO_EXTS:
            return "audio"
        if ext in _IMAGE_EXTS:
            return "image"
        if ext in _VIDEO_EXTS:
            return "video"
        if ext in _DOC_EXTS:
            return "document"
    return None


def _media_candidates(message: dict[str, Any]) -> list[tuple[str, str, str | None, str | None]]:
    items: list[tuple[str, str, str | None, str | None]] = []
    msg_type = str(message.get("message_type") or message.get("type") or "")

    attachment = message.get("attachment")
    if isinstance(attachment, dict):
        url = str(attachment.get("link") or attachment.get("url") or "").strip()
        items.append((
            url,
            str(attachment.get("type") or msg_type),
            attachment.get("mime_type"),
            attachment.get("file_name") or attachment.get("name"),
        ))

    attachments = message.get("attachments")
    if isinstance(attachments, list):
        for att in attachments:
            if not isinstance(att, dict):
                continue
            url = str(att.get("link") or att.get("url") or "").strip()
            items.append((
                url,
                str(att.get("type") or msg_type),
                att.get("mime_type"),
                att.get("file_name") or att.get("name"),
            ))

    media_url = message.get("media")
    if isinstance(media_url, str) and media_url.strip():
        items.append((media_url.strip(), msg_type, message.get("mime_type"), message.get("file_name")))

    return items


def extract_message_media(message: dict[str, Any]) -> MediaAttachment | None:
    """Extrai o primeiro anexo de áudio, foto ou vídeo suportado de uma mensagem do Kommo."""
    for url, raw_type, mime_type, file_name in _media_candidates(message):
        if not url.startswith(("http://", "https://")):
            continue
        kind = _classify_media_kind(raw_type, mime_type, file_name, url)
        if not kind:
            continue
        resolved_mime = (mime_type or "").split(";", 1)[0].strip().lower() or None
        if not resolved_mime:
            guessed, _ = mimetypes.guess_type(file_name or url.split("?", 1)[0])
            if guessed and guessed.startswith(f"{kind}/"):
                resolved_mime = guessed
            else:
                resolved_mime = _DEFAULT_MIME[kind]
        return MediaAttachment(
            key=message_media_key(message, url=url, kind=kind, file_name=file_name),
            kind=kind,
            url=url,
            mime_type=resolved_mime,
            file_name=file_name,
        )
    return None


def gemini_generate_endpoints(api_key: str, model: str) -> list[str]:
    """Lista os endpoints candidatos (AI Studio primeiro; `AQ.` também tenta Vertex AI Express em fallback)."""
    clean_key = (api_key or "").strip()
    ai_studio = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    vertex_express = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
    if clean_key.startswith("AQ."):
        return [ai_studio, vertex_express]
    return [ai_studio]


def gemini_generate_endpoint(api_key: str, model: str) -> str:
    """Seleciona o endpoint principal de geração para a chave informada (AI Studio)."""
    return gemini_generate_endpoints(api_key, model)[0]


def parse_gemini_http_error(exc: httpx.HTTPStatusError) -> tuple[int, str, str, str]:
    """Extrai status HTTP, reason e mensagem real devolvida pela API do Gemini/Vertex."""
    detail = ""
    reason = ""
    try:
        err = exc.response.json().get("error") or {}
        detail = str(err.get("message") or "").strip()
        for item in err.get("details") or []:
            if isinstance(item, dict) and item.get("reason"):
                reason = str(item["reason"]).strip()
                break
        if not reason and err.get("status"):
            reason = str(err.get("status")).strip()
    except Exception:
        detail = (exc.response.text or "")[:240].strip()
    status_code = exc.response.status_code
    summary = f"Gemini HTTP {status_code}" + (f" ({reason})" if reason else "") + (f": {detail}" if detail else "")
    return status_code, reason, detail, summary


def post_gemini_generate(
    api_key: str,
    model: str,
    payload: dict[str, Any],
    *,
    timeout: float = 45.0,
) -> httpx.Response:
    """Envia `generateContent` ao AI Studio (`generativelanguage`), com fallback Vertex Express para `AQ.`."""
    clean_key = (api_key or "").strip()
    endpoints = gemini_generate_endpoints(clean_key, model)
    last_resp: httpx.Response | None = None
    for idx, endpoint in enumerate(endpoints):
        resp = httpx.post(
            endpoint,
            headers={"x-goog-api-key": clean_key, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        last_resp = resp
        if idx == len(endpoints) - 1:
            return resp
        status_code = resp.status_code if isinstance(resp.status_code, int) else 200
        if status_code not in (400, 401, 403, 404):
            return resp
    assert last_resp is not None
    return last_resp


def extract_media_with_gemini(
    content: bytes,
    mime_type: str,
    media_kind: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
) -> str:
    """Transcreve áudio ou resume foto/vídeo via API REST do Gemini sem dependências extras."""
    prompt = _MEDIA_PROMPTS.get(media_kind, _MEDIA_PROMPTS["image"])
    resolved_mime = normalize_gemini_mime(mime_type, media_kind)
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": resolved_mime, "data": base64.b64encode(content).decode("ascii")}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 400},
    }
    response = post_gemini_generate(api_key, model, payload, timeout=45.0)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status, reason, detail, summary = parse_gemini_http_error(exc)
        if status in (401, 403) or reason == "API_KEY_INVALID" or "api key not valid" in detail.lower():
            raise GeminiMediaAuthError(summary) from exc
        raise RuntimeError(summary) from exc
    candidates = response.json().get("candidates") or []
    if not candidates:
        return ""
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    texts = [str(part.get("text") or "").strip() for part in parts if isinstance(part, dict) and part.get("text")]
    return " ".join(texts).strip()


_BRT_TZ = timezone(timedelta(hours=-3))
_REAL_EPOCH_MIN = 1_000_000_000  # ignora timestamps sintéticos (ex.: 1, 2, 3) em testes


def _format_brt_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=_BRT_TZ).strftime("%d/%m/%Y %H:%M")


def _format_elapsed(delta_seconds: float) -> str:
    secs = max(0, int(delta_seconds))
    days = secs // 86400
    if days >= 1:
        return "há 1 dia" if days == 1 else f"há {days} dias"
    hours = secs // 3600
    if hours >= 1:
        return f"há {hours}h"
    mins = max(1, secs // 60)
    return f"há {mins}min"


def message_speaker_label(message: dict[str, Any]) -> str:
    """Distingue Cliente, Robô/IA (Salesbot/Agente de IA) e Atendente humano."""
    if is_customer_message(message):
        return "Cliente"
    author = message.get("author") or {}
    if isinstance(author, dict):
        author_type = str(author.get("type") or "").strip().lower()
        author_name = str(author.get("name") or "").strip().lower()
        author_id = author.get("id")
        if (
            author_type in ("bot", "salesbot", "agent", "ai", "automation")
            or author_id == 0
            or "bot" in author_name
            or "salesbot" in author_name
            or bool(re.search(r"\b(ia|ai|laya)\b", author_name))
        ):
            return "Robô/IA"
    return "Atendente"


def build_state(
    messages: list[dict[str, Any]],
    media_texts: dict[str, str] | None = None,
    max_chars: int = _STATE_BUDGET,
    now_ts: float | None = None,
) -> tuple[str, str]:
    """Devolve (transcrição para o modelo, só as falas do cliente para as regras).

    Quando `media_texts` é informado, injeta transcrições/descrições de áudio, foto e vídeo
    apenas nas mensagens do cliente. Distingue Cliente, Atendente humano e Robô/IA, e para
    timestamps reais (`created_at >= 1e9`) inclui data/hora em BRT e cabeçalho temporal.
    """
    lines = []
    customer = []
    last_customer_ts: float | None = None
    last_agent_ts: float | None = None
    last_bot_ts: float | None = None
    last_speaker: str | None = None
    last_speaker_ts: float | None = None

    for message in sorted(messages, key=lambda m: m.get("created_at") or 0):
        text = (message.get("text") or "").strip()
        incoming = is_customer_message(message)

        media_extracted = ""
        media_segment = ""
        if incoming and media_texts:
            media = extract_message_media(message)
            if media:
                media_extracted = (media_texts.get(media.key) or "").strip()
                if media_extracted:
                    media_segment = f"[{_MEDIA_LABEL[media.kind]}]: {media_extracted}"

        combined_line = " ".join(part for part in (text, media_segment) if part).strip()
        if not combined_line:
            continue

        raw_ts = message.get("created_at")
        ts_val = float(raw_ts) if isinstance(raw_ts, (int, float)) and raw_ts >= _REAL_EPOCH_MIN else None
        speaker = message_speaker_label(message)
        if ts_val is not None:
            lines.append(f"[{_format_brt_ts(ts_val)}] {speaker}: {combined_line}")
            if speaker == "Cliente":
                last_customer_ts = ts_val
            elif speaker == "Robô/IA":
                last_bot_ts = ts_val
            else:
                last_agent_ts = ts_val
            last_speaker = speaker
            last_speaker_ts = ts_val
        else:
            lines.append(f"{speaker}: {combined_line}")

        if incoming:
            raw_customer = " ".join(part for part in (text, media_extracted) if part).strip()
            if raw_customer:
                customer.append(raw_customer)

    if last_speaker_ts is not None:
        ref_now = float(now_ts) if now_ts is not None else time.time()
        parts = [f"hoje {_format_brt_ts(ref_now)}"]
        if last_customer_ts is not None:
            parts.append(f"última msg cliente {_format_elapsed(ref_now - last_customer_ts)} ({_format_brt_ts(last_customer_ts)})")
        if last_agent_ts is not None:
            parts.append(f"última msg atendente {_format_elapsed(ref_now - last_agent_ts)} ({_format_brt_ts(last_agent_ts)})")
        elif last_bot_ts is not None:
            parts.append(f"sem atendimento humano (só Robô/IA {_format_elapsed(ref_now - last_bot_ts)})")
        if last_bot_ts is not None and last_agent_ts is not None:
            parts.append(f"última msg Robô/IA {_format_elapsed(ref_now - last_bot_ts)}")
        if last_speaker is not None:
            parts.append(f"último a falar: {last_speaker}")
        header = f"[Contexto temporal: {' · '.join(parts)}]"
        lines.insert(0, header)

    transcript = "\n".join(lines)
    budget = max(400, int(max_chars or _STATE_BUDGET))
    if len(transcript) > budget:
        head = transcript[: int(budget * 0.6)]
        tail = transcript[-int(budget * 0.4) :]
        transcript = f"{head}\n[...]\n{tail}"
    return transcript, "\n".join(customer)


def classify_with_rules(customer_text: str, phone: str | None, specs: list[FieldSpec]) -> dict[str, dict[str, Any]]:
    by_key = {spec.key: spec for spec in specs}
    text = normalize(customer_text)
    decisions: dict[str, dict[str, Any]] = {}

    # Se o cliente não teve sinal suficiente (apenas saudações como "Bom dia"), não adivinha produtos/segmentos
    if has_sufficient_customer_signal(customer_text):
        for key, wanted, pattern in _KEYWORD_RULES:
            spec = by_key.get(key)
            if not spec or not text or not re.search(pattern, text):
                continue
            option = _match_option(spec, wanted)
            if not option:
                continue
            current = decisions.get(key)
            if current is None:
                decisions[key] = {"values": [option], "confidence": RULE_CONFIDENCE, "source": "regra"}
            elif spec.multiple and option not in current["values"]:
                current["values"].append(option)

    # Localização: Texto do cliente tem prioridade sobre DDD
    uf_spec = by_key.get("uf")
    if uf_spec:
        uf, conf, src = extract_location(customer_text, phone)
        if uf:
            option = _match_option(uf_spec, uf)
            if option:
                decisions["uf"] = {"values": [option], "confidence": conf, "source": src}
    return decisions


# --- Extração Híbrida de Dados Cadastrais (CPF, CNPJ, Razão Social, E-mail) -


def is_valid_cpf(raw: str | None) -> bool:
    """Valida CPF matematicamente via dígitos verificadores (Módulo 11)."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) != 11 or digits == digits[0] * 11:
        return False
    for check_pos in (9, 10):
        total = sum(int(digits[i]) * ((check_pos + 1) - i) for i in range(check_pos))
        expected = ((total * 10) % 11) % 10
        if int(digits[check_pos]) != expected:
            return False
    return True


def format_cpf(raw: str) -> str:
    d = re.sub(r"\D", "", raw)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}" if len(d) == 11 else raw


def is_valid_cnpj(raw: str | None) -> bool:
    """Valida CNPJ matematicamente via dígitos verificadores (Módulo 11)."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) != 14 or digits == digits[0] * 14:
        return False
    weights_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    weights_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    for weights, pos in ((weights_1, 12), (weights_2, 13)):
        total = sum(int(digits[i]) * weights[i] for i in range(pos))
        rem = total % 11
        expected = 0 if rem < 2 else 11 - rem
        if int(digits[pos]) != expected:
            return False
    return True


def format_cnpj(raw: str) -> str:
    d = re.sub(r"\D", "", raw)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else raw


def extract_cpfs(text: str) -> list[str]:
    """Extrai CPFs válidos sem confundir celulares brasileiros de 11 dígitos."""
    if not text:
        return []
    found: list[str] = []
    # 1. Formato pontuado explícito XXX.XXX.XXX-XX
    for m in re.finditer(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)", text):
        if is_valid_cpf(m.group(0)):
            formatted = format_cpf(m.group(0))
            if formatted not in found:
                found.append(formatted)
    # 2. Formato numérico puro de 11 dígitos apenas quando há contexto documental próximo
    for m in re.finditer(r"(?<!\d)(\d{11})(?!\d)", text):
        ctx = normalize(text[max(0, m.start() - 45) : m.start()])
        if re.search(r"(\+55|\bwhatsapp\b|\bcelular\b|\btelefone\b|\bfone\b|\btel\b|\(\d{2}\))", ctx[-20:]):
            continue
        if re.search(r"\b(cpf|documento|doc|cadastro|nf|nota|fatura|titular|dados)\b", ctx):
            if is_valid_cpf(m.group(1)):
                formatted = format_cpf(m.group(1))
                if formatted not in found:
                    found.append(formatted)
    return found


def extract_cnpjs(text: str) -> list[str]:
    """Extrai CNPJs válidos matematicamente de texto livre ou transcrições."""
    if not text:
        return []
    found: list[str] = []
    for m in re.finditer(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)", text):
        if is_valid_cnpj(m.group(0)):
            formatted = format_cnpj(m.group(0))
            if formatted not in found:
                found.append(formatted)
    return found


def extract_emails(text: str) -> list[str]:
    """Extrai e-mails válidos informados pelo cliente."""
    if not text:
        return []
    found: list[str] = []
    for m in re.finditer(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b", text):
        em = m.group(0).strip().lower().rstrip(".,;:")
        domain = em.split("@")[-1]
        if any(own in domain for own in ("evergreenmkt", "univet")):
            continue
        if em not in found:
            found.append(em)
    return found


def extract_city(customer_text: str) -> str | None:
    """Identifica cidade brasileira conhecida citada explicitamente pelo cliente."""
    norm = normalize(customer_text)
    if not norm:
        return None
    for city in sorted(_CITY_TO_UF.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(city)}\b", norm):
            # Preserva preposições em minúsculo
            words = [w if w in ("do", "da", "de", "dos", "das") else w.capitalize() for w in city.split()]
            return " ".join(words)
    return None


def extract_profile_fields_rules(
    customer_text: str,
    specs: list[FieldSpec] | None = None,
) -> dict[str, dict[str, Any]]:
    """Extrai CPF, CNPJ, E-mail, Cidade e Tipo de Comprador com regras determinísticas e Módulo 11."""
    decisions: dict[str, dict[str, Any]] = {}
    if not customer_text:
        return decisions

    cnpjs = extract_cnpjs(customer_text)
    cpfs = extract_cpfs(customer_text)
    emails = extract_emails(customer_text)
    city = extract_city(customer_text)

    if cnpjs:
        decisions["empresa_cnpj"] = {"values": [cnpjs[0]], "confidence": 0.99, "source": "regra"}
        decisions["cpf_cnpj_comprador"] = {"values": [cnpjs[0]], "confidence": 0.99, "source": "regra"}
    if cpfs:
        decisions["contato_cpf"] = {"values": [cpfs[0]], "confidence": 0.99, "source": "regra"}
        if "cpf_cnpj_comprador" not in decisions:
            decisions["cpf_cnpj_comprador"] = {"values": [cpfs[0]], "confidence": 0.99, "source": "regra"}
    if emails:
        decisions["contato_email"] = {"values": [emails[0]], "confidence": 0.95, "source": "regra"}
    if city:
        decisions["cidade"] = {"values": [city], "confidence": 0.92, "source": "texto"}

    if specs:
        by_key = {s.key: s for s in specs}
        tc_spec = by_key.get("tipo_comprador")
        if tc_spec:
            wanted = "PJ" if cnpjs else ("PF" if cpfs else None)
            if wanted:
                opt = _match_option(tc_spec, wanted)
                if opt:
                    decisions["tipo_comprador"] = {"values": [opt], "confidence": 0.99, "source": "regra"}
    return decisions


def should_run_profile_llm(customer_text: str, has_media: bool = False) -> bool:
    """Roda extração estruturada via Gemini apenas quando há indícios de dados cadastrais."""
    if has_media:
        return True
    norm = normalize(customer_text)
    if not norm:
        return False
    if extract_cnpjs(customer_text) or extract_cpfs(customer_text) or extract_emails(customer_text):
        return True
    return bool(
        re.search(
            r"\b(cnpj|cpf|razao|social|ltda|eireli|me\b|epp\b|clinica|consultorio|hospital|"
            r"faturamento|faturar|nota fiscal|nf|cadastro|cep|endereco|rua\b|av\b|avenida|moro em|sou de)\b",
            norm,
        )
    )


def extract_profile_fields_with_gemini(
    transcript: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
) -> dict[str, dict[str, Any]]:
    """Extrai Razão Social, CNPJ, CPF, E-mail, Endereço, Cidade e PF/PJ em JSON estrito."""
    if not transcript or not api_key:
        return {}
    prompt = (
        "Extraia APENAS dados cadastrais explicitamente informados pelo CLIENTE na conversa abaixo "
        "(incluindo transcrições de imagens/documentos marcados como [foto] ou [documento]).\n"
        "Regras estritas:\n"
        "- Nunca invente ou complete dados não ditos.\n"
        "- Se um dado não foi informado claramente pelo cliente, retorne null.\n"
        "- Ignore telefones ao preencher CPF ou CNPJ.\n"
        "Retorne um JSON com exatamente estas chaves:\n"
        '{"cpf": string|null, "cnpj": string|null, "razao_social": string|null, '
        '"email": string|null, "cidade": string|null, "endereco": string|null, '
        '"tipo_comprador": "PF"|"PJ"|null}\n\n'
        f"Conversa:\n{transcript[:16000]}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 450,
            "responseMimeType": "application/json",
        },
    }
    response = post_gemini_generate(api_key, model, payload, timeout=30.0)
    response.raise_for_status()
    candidates = response.json().get("candidates") or []
    if not candidates:
        return {}
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    raw_text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
    if not raw_text:
        return {}
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}

    extracted: dict[str, dict[str, Any]] = {}
    raw_cnpj = data.get("cnpj")
    if isinstance(raw_cnpj, str) and is_valid_cnpj(raw_cnpj):
        fmt = format_cnpj(raw_cnpj)
        extracted["empresa_cnpj"] = {"values": [fmt], "confidence": 0.95, "source": "texto"}
        extracted["cpf_cnpj_comprador"] = {"values": [fmt], "confidence": 0.95, "source": "texto"}

    raw_cpf = data.get("cpf")
    if isinstance(raw_cpf, str) and is_valid_cpf(raw_cpf):
        fmt = format_cpf(raw_cpf)
        extracted["contato_cpf"] = {"values": [fmt], "confidence": 0.95, "source": "texto"}
        if "cpf_cnpj_comprador" not in extracted:
            extracted["cpf_cnpj_comprador"] = {"values": [fmt], "confidence": 0.95, "source": "texto"}

    raw_rs = data.get("razao_social")
    if isinstance(raw_rs, str) and len(raw_rs.strip()) >= 3:
        extracted["empresa_razao_social"] = {"values": [raw_rs.strip()[:160]], "confidence": 0.90, "source": "texto"}

    raw_email = data.get("email")
    if isinstance(raw_email, str):
        emails = extract_emails(raw_email)
        if emails:
            extracted["contato_email"] = {"values": [emails[0]], "confidence": 0.93, "source": "texto"}

    raw_city = data.get("cidade")
    if isinstance(raw_city, str) and len(raw_city.strip()) >= 2:
        extracted["cidade"] = {"values": [raw_city.strip()[:80]], "confidence": 0.88, "source": "texto"}

    raw_addr = data.get("endereco")
    if isinstance(raw_addr, str) and len(raw_addr.strip()) >= 6:
        extracted["empresa_endereco"] = {"values": [raw_addr.strip()[:240]], "confidence": 0.88, "source": "texto"}

    raw_tc = str(data.get("tipo_comprador") or "").strip().upper()
    if raw_tc in ("PF", "PJ"):
        extracted["tipo_comprador"] = {"values": [raw_tc], "confidence": 0.90, "source": "texto"}
    return extracted


def build_questions(specs: list[FieldSpec]) -> dict[str, dict[str, Any]]:
    """Perguntas no formato TypeSafe (`/v1/systemone`): uma escolha por campo."""
    questions = {}
    for spec in specs:
        if spec.key in ("uf", "representante"):
            continue  # estado e representante vêm de regras determinísticas (DDD/telefones/texto)
        criteria = {option: f"O cliente procura ou solicitou: {option}" for option in spec.options}
        criteria[UNDECIDED] = "O cliente não deixou isso claro na conversa, não mencionou ou a demanda não é essa"
        instructions = (
            f"{TARGET_FIELDS[spec.key]} "
            f"(Atenção: responda APENAS se o CLIENTE expressou isso com total clareza. "
            f"Se o cliente não mencionou ou se partiu de sugestão/catálogo/PDF do bot ou atendente, selecione obrigatoriamente '{UNDECIDED}')."
        )
        questions[spec.key] = {"type": "choice", "instructions": instructions, "criteria": criteria}
    return questions


def _effective_confidence(answer: dict[str, Any] | None) -> float:
    """Retorna a probabilidade calibrada do Vega (`answer_confidence`) quando presente, ou `confidence` clássico."""
    if not isinstance(answer, dict):
        return 0.0
    raw = answer.get("answer_confidence")
    if raw is None:
        raw = answer.get("confidence")
    return float(raw or 0.0)


def _vega_meta(answer: dict[str, Any] | None) -> dict[str, Any]:
    """Extrai metadados de roteamento conformal do Vega quando presentes na resposta."""
    if not isinstance(answer, dict):
        return {}
    extra: dict[str, Any] = {}
    if answer.get("route") in ("auto", "review"):
        extra["route"] = answer["route"]
    if answer.get("route_reason"):
        extra["route_reason"] = str(answer["route_reason"])
    if isinstance(answer.get("calibrated"), bool):
        extra["calibrated"] = answer["calibrated"]
    if isinstance(answer.get("prediction_set"), list):
        extra["prediction_set"] = [str(item) for item in answer["prediction_set"]]
    if isinstance(answer.get("abstain"), bool):
        extra["abstain"] = answer["abstain"]
    return extra


def decisions_from_answers(answers: dict[str, Any], specs: list[FieldSpec]) -> dict[str, dict[str, Any]]:
    by_key = {spec.key: spec for spec in specs}
    decisions = {}
    for key, answer in (answers or {}).items():
        spec = by_key.get(key)
        ans = answer or {}
        if ans.get("abstain") is True:
            continue
        choice = ans.get("choice")
        confidence = _effective_confidence(ans)
        if not spec or choice in (None, UNDECIDED) or choice not in spec.options:
            continue
        # No Vega, `route == "auto"` com `abstain == False` já passou pela garantia conformal/banda.
        is_vega_auto = ans.get("route") == "auto" and ans.get("abstain") is False
        if not is_vega_auto and confidence < MIN_CONFIDENCE:
            continue
        decisions[key] = {"values": [choice], "confidence": round(confidence, 3), "source": "modelo", **_vega_meta(ans)}
    return decisions


def normalize_model_name(model: str | None) -> str:
    """Garante um identificador unitário válido para o TypeSafe / Laya.

    Evita falhas caso a variável contenha múltiplos modelos (ex: 'english,multilingual')
    ou apenas 'multilingual' em vez de 'laya-multilingual'.
    """
    raw = (model or "").strip()
    if not raw or raw in ("english,multilingual", "multilingual", "laya-multilingual"):
        return "laya-multilingual"
    if raw in ("english", "laya-english"):
        return "laya-english"
    if raw in ("auto", "laya-auto"):
        return "laya-auto"
    return raw


def ask_decision_model(
    state: str,
    questions: dict[str, Any],
    url: str,
    api_key: str,
    model: str,
    *,
    policy_id: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    resolved_model = normalize_model_name(model)
    body: dict[str, Any] = {"state": state, "model": resolved_model, "questions": questions}
    if policy_id:
        body["policy_id"] = policy_id
    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=body,
        timeout=timeout,
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.json().get("answers") or {}


def merge_decisions(model: dict[str, dict[str, Any]], rules: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """O modelo decide onde tem confiança; a regra cobre o resto. UF e Origem factual por UTM são mantidas."""
    merged = dict(rules)
    for key, decision in model.items():
        if key != "uf":
            merged[key] = decision
    if "uf" in rules:
        merged["uf"] = rules["uf"]
    if "origem" in rules and float(rules["origem"].get("confidence") or 0) >= 0.99:
        merged["origem"] = rules["origem"]
    return merged


def payload_for_kommo(decisions: dict[str, dict[str, Any]], specs: list[FieldSpec], already_filled: set[str]) -> list[dict]:
    """`custom_fields_values` só para campos ainda vazios: nunca sobrescreve o que o time preencheu."""
    by_key = {spec.key: spec for spec in specs}
    payload = []
    for key, decision in decisions.items():
        spec = by_key.get(key)
        if not spec or key in already_filled:
            continue
        values = decision["values"] if spec.multiple else decision["values"][:1]
        enum_items = [{"enum_id": spec.options[value]} for value in values if value in spec.options]
        if not enum_items:
            continue
        payload.append({"field_id": spec.field_id, "values": enum_items})
    return payload


def classify_representative_from_transcript(
    transcript: str | None,
    specs: list[FieldSpec],
    current_stage: "StageInfo | None" = None,
    stage_targets: "list[StageInfo] | None" = None,
) -> dict[str, dict[str, Any]]:
    """Identifica representante encaminhado na conversa e sugere campo + etapa 06 Representante."""
    from bioma_api.univet_representatives import (
        extract_representative_from_transcript,
        match_kommo_rep_option,
    )

    hit = extract_representative_from_transcript(transcript)
    if not hit:
        return {}

    rep, conf, detail = hit
    decisions: dict[str, dict[str, Any]] = {}
    rep_spec = next((spec for spec in specs if spec.key == "representante"), None)
    if rep_spec:
        option = match_kommo_rep_option(rep, rep_spec.options)
        if option:
            decisions["representante"] = {"values": [option], "confidence": conf, "source": "regra"}

    # Quando a equipe literalmente enviou o WhatsApp de um representante na conversa,
    # sugere avançar para 06_representante se o estágio atual permitir.
    if conf >= 0.99 and current_stage and stage_targets and current_stage.code != "05_pos_venda":
        rep_stage = next((t for t in stage_targets if t.code == "06_representante"), None)
        if rep_stage:
            decisions[STAGE_FIELD_KEY] = {
                "values": [rep_stage.name],
                "confidence": 0.96,
                "source": "regra",
                "from_stage": current_stage.name,
                "reason": f"Encaminhamento via {detail} -> {rep['name']} ({rep['nomus_vendor']}).",
            }
    return decisions


def classify_origin_from_lead_tracking(
    lead: dict[str, Any],
    messages: list[dict[str, Any]] | None,
    specs: list[FieldSpec],
) -> dict[str, dict[str, Any]]:
    """Infere `Origem do lead` via UTMs, Click IDs (`gclid`/`fbclid`/`ctwa_clid`) e dados Meta do card no Kommo."""
    orig_spec = next((spec for spec in specs if spec.key == "origem"), None)
    if not orig_spec:
        return {}

    from bioma_api.kommo_insights import _AD_CODES, _UTM_CODES, _UTM_FIELDS
    from bioma_api.services.kommo_tracking import _ORIGIN_ALIASES, detect_meta_ad, infer_origin

    utm: dict[str, str] = {}
    ads: dict[str, str] = {}
    referrer = ""
    for entry in lead.get("custom_fields_values") or []:
        name = normalize(entry.get("field_name"))
        code = str(entry.get("field_code") or "").upper()
        values = [str(v.get("value")).strip() for v in entry.get("values") or [] if v.get("value") not in (None, "")]
        if not values:
            continue
        if code in _AD_CODES:
            ads[_AD_CODES[code]] = values[0]
        elif code in _UTM_CODES:
            utm[_UTM_CODES[code]] = values[0]
        elif name in _UTM_FIELDS:
            utm[_UTM_FIELDS[name]] = values[0]
        elif code == "REFERRER" or name in ("referrer", "utm_referrer"):
            referrer = values[0]

    meta_ad, _signals = detect_meta_ad(lead, messages or [])
    has_gclid = bool(ads.get("gclid") or ads.get("gbraid") or ads.get("wbraid"))
    has_meta = bool(
        ads.get("meta_ad_id")
        or ads.get("meta_campaign_id")
        or ads.get("meta_source")
        or ads.get("fbclid")
        or ads.get("ctwa_clid")
        or meta_ad
    )
    ref_norm = normalize(referrer)
    has_ref_domain = any(tok in ref_norm for tok in ("google.", "facebook.", "instagram.", "fb.", "univet"))
    if not (utm.get("source") or has_gclid or has_meta or has_ref_domain):
        return {}

    attribution: dict[str, str] = {}
    if utm.get("source"):
        attribution["utm_source"] = utm["source"]
    elif has_meta:
        attribution["utm_source"] = "meta"
    elif has_gclid:
        attribution["utm_source"] = "google"
    elif "instagram" in ref_norm:
        attribution["utm_source"] = "instagram"
    elif "facebook" in ref_norm or "fb." in ref_norm:
        attribution["utm_source"] = "facebook"
    elif "google" in ref_norm:
        attribution["utm_source"] = "google"

    if utm.get("medium"):
        attribution["utm_medium"] = utm["medium"]
    elif has_meta and not utm.get("source"):
        attribution["utm_medium"] = "paid_social"
    for ck in ("gclid", "gbraid", "wbraid", "fbclid", "ctwa_clid"):
        if ads.get(ck):
            attribution[ck] = ads[ck]

    inferred = infer_origin(attribution)
    aliases = [inferred, *(_ORIGIN_ALIASES.get(inferred) or ())]
    if inferred == "Instagram orgânico":
        aliases.extend(["instagram organico", "instagram"])

    matched_opt: str | None = None
    for cand in aliases:
        matched_opt = _match_option(orig_spec, cand)
        if matched_opt:
            break
    if not matched_opt:
        norm_cands = [normalize(c) for c in aliases if c]
        for opt in orig_spec.options:
            opt_norm = normalize(opt)
            if any(cand in opt_norm for cand in norm_cands):
                matched_opt = opt
                break
    if not matched_opt:
        return {}
    return {"origem": {"values": [matched_opt], "confidence": 0.99, "source": "regra"}}


# --- Classificação de Transição de Etapas (dentro do mesmo funil) -------------


@dataclass(frozen=True)
class StageInfo:
    """Uma etapa de um pipeline do Kommo mapeada para código canônico."""

    status_id: int
    pipeline_id: int
    name: str
    code: str | None
    sort: int


_STAGE_CODE_PRIORITY: dict[str, int] = {
    "entrada": 0,
    "01_qualificacao_ia": 1,
    "02_primeiro_atendimento": 2,
    "03_duvida": 3,
    "04_repescagem": 4,
    "05_pos_venda": 5,
    "06_representante": 6,
    "07_visita_regiao": 7,
    "08_visita_sp": 8,
    "lost": 99,
    "won": 100,
}

_EARLY_HUMAN_TARGETS: tuple[str, ...] = (
    "03_duvida",
    "04_repescagem",
    "05_pos_venda",
    "06_representante",
    "07_visita_regiao",
    "08_visita_sp",
    "lost",
)

# Regras de progressão dentro do mesmo funil:
# - Leads em Entrada / 01 Qualificação IA / 02 Primeiro atendimento podem avançar para 03..08 ou Perdido.
# - Nunca toca em 05 Pós-Venda, Ganho ou Perdido (Venda Ganha é exclusiva da triangulação Nomus ERP).
# - Nunca retrocede etapas comerciais (06 não volta p/ 03/04; 07/08 não voltam p/ 03/04/05/06).
_ALLOWED_STAGE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "entrada": _EARLY_HUMAN_TARGETS,
    "01_qualificacao_ia": _EARLY_HUMAN_TARGETS,
    "02_primeiro_atendimento": _EARLY_HUMAN_TARGETS,
    "03_duvida": ("04_repescagem", "05_pos_venda", "06_representante", "07_visita_regiao", "08_visita_sp", "lost"),
    "04_repescagem": ("05_pos_venda", "06_representante", "07_visita_regiao", "08_visita_sp", "lost"),
    "06_representante": ("07_visita_regiao", "08_visita_sp", "lost"),
    "07_visita_regiao": ("06_representante", "lost"),
    "08_visita_sp": ("lost",),
}

# Etapas humanas que aparecem como opções no editor de feedback / treino RLCD
HUMAN_STAGE_TARGET_CODES: tuple[str, ...] = (
    "03_duvida",
    "04_repescagem",
    "05_pos_venda",
    "06_representante",
    "07_visita_regiao",
    "08_visita_sp",
    "lost",
)

_STAGE_CRITERIA: dict[str, str] = {
    "03_duvida": (
        "O atendimento humano já começou e o cliente está avaliando ou tirando dúvidas sobre produtos, "
        "especificações, valores ou condições, ainda sem encaminhamento ou agendamento."
    ),
    "04_repescagem": (
        "O cliente recebeu atendimento humano (ou valores/catálogo) e parou de responder há vários dias, "
        "esfriou, ou afirmou que não quer ou não pode avançar agora e prefere retomar depois. Use as datas das mensagens."
    ),
    "05_pos_venda": (
        "O atendimento trata na verdade de cliente já existente buscando pós-venda, garantia, reparo/manutenção "
        "ou compra de peças/acessórios."
    ),
    "06_representante": (
        "A equipe da Univet já passou/encaminhou o contato deste cliente para um representante comercial externo "
        "da região (ex.: passou o contato do representante ou avisou que o representante regional vai chamá-lo)."
    ),
    "07_visita_regiao": (
        "O cliente está em uma cidade/estado fora de SP onde não há representante disponível imediatamente e "
        "ficou aguardando visita/rota ou viagem de um representante chegar na região dele. Baseie-se APENAS no contexto da conversa."
    ),
    "08_visita_sp": (
        "O cliente está em São Paulo e foi encaminhado aos representantes internos de SP ou está aguardando "
        "visita presencial / showroom em SP. Baseie-se APENAS no contexto explícito da conversa, nunca presuma SP pelo DDD."
    ),
    "lost": (
        "O cliente recusou explicitamente comprar, desistiu de forma definitiva (ex.: fechou com concorrente, "
        "achou fora do orçamento e encerrou) ou está claramente fora do perfil comercial da Univet."
    ),
}


def canonical_stage_code(name: str | None, status_id: int | None = None) -> str | None:
    """Mapeia o nome ou status_id de uma etapa do Kommo para um código canônico."""
    if status_id == KOMMO_WON_STATUS_ID:
        return "won"
    if status_id == KOMMO_LOST_STATUS_ID:
        return "lost"
    norm = normalize(name)
    if not norm:
        return None
    if "venda ganha" in norm or norm == "ganho":
        return "won"
    if "venda perdida" in norm or "perdido" in norm or "fechado e nao realizado" in norm:
        return "lost"
    if "leads de entrada" in norm or "incoming lead" in norm or "unsorted" in norm or norm == "entrada":
        return "entrada"
    if norm.startswith("01 ") or "qualificacao ia" in norm:
        return "01_qualificacao_ia"
    if norm.startswith("02 ") or "primeiro atendimento" in norm:
        return "02_primeiro_atendimento"
    if norm.startswith("03 ") or "clientes em duvida" in norm or "em duvida" in norm:
        return "03_duvida"
    if norm.startswith("04 ") or "repescagem" in norm:
        return "04_repescagem"
    if norm.startswith("05 ") or "pos-venda" in norm or "pos venda" in norm:
        return "05_pos_venda"
    if norm.startswith("06 ") or "representante" in norm:
        return "06_representante"
    if norm.startswith("07 ") or "visita na regiao" in norm:
        return "07_visita_regiao"
    if norm.startswith("08 ") or "visita sp" in norm or "showroom sp" in norm:
        return "08_visita_sp"
    return None


def parse_pipeline_stages(pipelines_raw: list[dict[str, Any]]) -> dict[int, list[StageInfo]]:
    """Converte a resposta de `/api/v4/leads/pipelines` em etapas tipadas agrupadas por pipeline_id."""
    by_pipeline: dict[int, list[StageInfo]] = {}
    for pipe in pipelines_raw or []:
        pid = pipe.get("id")
        if pid is None:
            continue
        pid_int = int(pid)
        statuses = ((pipe.get("_embedded") or {}).get("statuses")) or pipe.get("statuses") or []
        stages: list[StageInfo] = []
        for st in statuses:
            sid = st.get("id")
            if sid is None:
                continue
            sid_int = int(sid)
            st_name = str(st.get("name") or "").strip() or (
                "Venda Ganha" if sid_int == KOMMO_WON_STATUS_ID else "Venda Perdida" if sid_int == KOMMO_LOST_STATUS_ID else str(sid_int)
            )
            stages.append(
                StageInfo(
                    status_id=sid_int,
                    pipeline_id=pid_int,
                    name=st_name,
                    code=canonical_stage_code(st_name, sid_int),
                    sort=int(st.get("sort") or 0),
                )
            )
        stages.sort(key=lambda s: (_STAGE_CODE_PRIORITY.get(s.code or "", 50), s.sort, s.status_id))
        by_pipeline[pid_int] = stages
    return by_pipeline


def find_stage(stages: list[StageInfo], status_id: int | None = None, name: str | None = None) -> StageInfo | None:
    """Localiza uma etapa dentro de um pipeline por `status_id` ou nome normalizado."""
    if status_id is not None:
        for st in stages:
            if st.status_id == int(status_id):
                return st
    if name:
        target_norm = normalize(name)
        target_code = canonical_stage_code(name)
        for st in stages:
            if normalize(st.name) == target_norm:
                return st
        if target_code:
            for st in stages:
                if st.code == target_code:
                    return st
    return None


def allowed_stage_targets(current_stage: StageInfo | None, pipeline_stages: list[StageInfo]) -> list[StageInfo]:
    """Retorna as etapas de destino permitidas dentro do MESMO funil a partir da etapa atual."""
    if not current_stage or not current_stage.code:
        return []
    allowed_codes = _ALLOWED_STAGE_TRANSITIONS.get(current_stage.code)
    if not allowed_codes:
        return []
    by_code: dict[str, StageInfo] = {}
    for st in pipeline_stages:
        if st.pipeline_id != current_stage.pipeline_id or st.status_id == current_stage.status_id:
            continue
        if st.code in allowed_codes and st.code not in by_code:
            by_code[st.code] = st
    return [by_code[code] for code in allowed_codes if code in by_code]


def build_stage_question(current_stage: StageInfo, targets: list[StageInfo]) -> dict[str, Any]:
    """Monta a pergunta de escolha de etapa para a Laya (`/v1/systemone`) puramente por contexto."""
    criteria: dict[str, str] = {}
    for st in targets:
        if st.code and st.code in _STAGE_CRITERIA:
            criteria[st.name] = _STAGE_CRITERIA[st.code]
    criteria[STAGE_KEEP_CURRENT] = (
        f"Ainda não há evidência clara e suficiente na conversa para sair da etapa atual '{current_stage.name}'; "
        f"manter o lead na etapa atual."
    )
    instructions = (
        f"O lead está atualmente na etapa '{current_stage.name}'. {STAGE_QUESTION_PROMPT} "
        f"(Atenção: 'Robô/IA:' são mensagens automáticas/Salesbot e 'Atendente:' é atendimento humano real. "
        f"Se houve apenas saudação inicial ou interação de 'Robô/IA:' sem atendimento humano nem avanço, "
        f"mantenha '{STAGE_KEEP_CURRENT}'. Se já houve 'Atendente:' humano e a conversa/datas comprovam "
        f"dúvidas em andamento, parada sem resposta há dias [repescagem], pós-venda, representante, visita confirmada "
        f"ou recusa definitiva, escolha a etapa correspondente. "
        f"Para distinguir visita em SP vs outra região, use APENAS o que foi dito na conversa, nunca o DDD)."
    )
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


REPESCAGEM_STALE_DAYS = 7


def classify_stage_with_rules(
    messages: list[dict[str, Any]],
    decisions: dict[str, dict[str, Any]],
    current_stage: StageInfo | None,
    stage_targets: list[StageInfo],
    *,
    has_signal: bool,
    now_ts: float | None = None,
) -> dict[str, Any] | None:
    """Sugere transição de etapa por regras objetivas (05 Pós-Venda, 04 Repescagem >= 7d e 03 Dúvida).

    Respeita estritamente `stage_targets`: nunca sugere retrocesso nem mexe em leads já fechados.
    """
    if not current_stage or not stage_targets:
        return None
    by_code = {st.code: st for st in stage_targets if st.code}

    ta_vals = (decisions.get("tipo_atendimento") or {}).get("values") or []
    prod_vals = (decisions.get("produto") or {}).get("values") or []
    is_post_sale = any(
        normalize(v) in ("pos-venda", "pos venda", "garantia", "reparo/manutencao", "pecas/acessorios")
        for v in (*ta_vals, *prod_vals)
    )
    if is_post_sale and "05_pos_venda" in by_code:
        target = by_code["05_pos_venda"]
        return {
            "values": [target.name],
            "status_id": target.status_id,
            "pipeline_id": target.pipeline_id,
            "from_stage": current_stage.name,
            "from_status_id": current_stage.status_id,
            "confidence": 0.88,
            "source": "regra",
        }

    real_timestamps: list[float] = []
    has_human_agent = False
    for msg in messages:
        raw_ts = msg.get("created_at")
        if isinstance(raw_ts, (int, float)) and raw_ts >= _REAL_EPOCH_MIN:
            real_timestamps.append(float(raw_ts))
        if message_speaker_label(msg) == "Atendente":
            has_human_agent = True

    if not has_signal or not real_timestamps:
        return None

    ref_now = float(now_ts) if now_ts is not None else time.time()
    days_inactive = max(0.0, (ref_now - max(real_timestamps)) / 86400.0)

    if days_inactive >= REPESCAGEM_STALE_DAYS and "04_repescagem" in by_code:
        target = by_code["04_repescagem"]
        return {
            "values": [target.name],
            "status_id": target.status_id,
            "pipeline_id": target.pipeline_id,
            "from_stage": current_stage.name,
            "from_status_id": current_stage.status_id,
            "confidence": 0.84,
            "source": "regra",
        }

    if (
        current_stage.code in ("entrada", "01_qualificacao_ia", "02_primeiro_atendimento")
        and has_human_agent
        and "03_duvida" in by_code
    ):
        target = by_code["03_duvida"]
        return {
            "values": [target.name],
            "status_id": target.status_id,
            "pipeline_id": target.pipeline_id,
            "from_stage": current_stage.name,
            "from_status_id": current_stage.status_id,
            "confidence": 0.82,
            "source": "regra",
        }

    return None


def stage_decision_from_answer(
    answer: dict[str, Any] | None,
    current_stage: StageInfo,
    targets: list[StageInfo],
) -> dict[str, Any] | None:
    """Converte a resposta da Laya sobre etapa em decisão validada e protegida por limiar."""
    if not answer or not targets:
        return None
    if answer.get("abstain") is True:
        return None
    choice = answer.get("choice")
    confidence = _effective_confidence(answer)
    if not choice or choice in (STAGE_KEEP_CURRENT, UNDECIDED):
        return None
    target = next((st for st in targets if st.name == choice), None)
    if not target:
        return None
    min_conf = STAGE_LOST_MIN_CONFIDENCE if target.code == "lost" else STAGE_MIN_CONFIDENCE
    is_vega_auto = answer.get("route") == "auto" and answer.get("abstain") is False
    if not is_vega_auto and confidence < min_conf:
        return None
    return {
        "values": [target.name],
        "status_id": target.status_id,
        "pipeline_id": target.pipeline_id,
        "from_stage": current_stage.name,
        "from_status_id": current_stage.status_id,
        "confidence": round(confidence, 3),
        "source": "modelo",
        **_vega_meta(answer),
    }


def can_apply_stage_transition(
    live_current_stage: StageInfo | None,
    target_stage: StageInfo | None,
    *,
    is_human_override: bool = False,
) -> bool:
    """Valida ao vivo antes do PATCH se a movimentação respeita o mesmo funil e travas de segurança."""
    if not live_current_stage or not target_stage:
        return False
    # Regra absoluta: nunca troca de pipeline e nunca mexe em lead já Ganho
    if live_current_stage.pipeline_id != target_stage.pipeline_id:
        return False
    if live_current_stage.status_id == target_stage.status_id:
        return False
    if live_current_stage.code == "won" or target_stage.code == "won":
        return False
    if is_human_override:
        # Correção humana explícita pode mover entre etapas válidas dentro do mesmo funil
        return target_stage.code in HUMAN_STAGE_TARGET_CODES
    allowed_codes = _ALLOWED_STAGE_TRANSITIONS.get(live_current_stage.code or "")
    return bool(allowed_codes and target_stage.code in allowed_codes)


# --- Dataset e Requisitos para Treino / Calibração Vega -----------------------


def vega_min_rows_for_question(num_options: int, folds: int = 5, calibrate: bool = True) -> int:
    """Espelha exatamente `VegaAgent.min_rows(questions)` do laya/vega.py."""
    fit_need = max(2 * folds, folds * max(num_options, 2))
    if not calibrate:
        return fit_need
    cal_need = max(10, math.ceil(fit_need * 0.25 / 0.75))
    return fit_need + cal_need


def build_stage_fit_question(stages_by_pipeline: dict[int, list[StageInfo]]) -> dict[str, Any] | None:
    """Monta a pergunta canônica de etapa para treino das heads no Vega."""
    best: list[StageInfo] = []
    target_set = set(HUMAN_STAGE_TARGET_CODES)
    for stages in (stages_by_pipeline or {}).values():
        matched = [st for st in stages if st.code in target_set]
        if len(matched) > len(best):
            best = matched
    if not best:
        return None
    criteria: dict[str, str] = {}
    for code in HUMAN_STAGE_TARGET_CODES:
        st = next((item for item in best if item.code == code), None)
        if st and code in _STAGE_CRITERIA:
            criteria[st.name] = _STAGE_CRITERIA[code]
    if not criteria:
        return None
    criteria[STAGE_KEEP_CURRENT] = "Ainda não há evidência clara para avançar de etapa; manter etapa atual."
    instructions = (
        f"{STAGE_QUESTION_PROMPT} "
        f"(Escolha uma etapa apenas se a conversa comprovar claramente a transição; caso contrário selecione '{STAGE_KEEP_CURRENT}')."
    )
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def build_vega_fit_dataset(
    feedback_rows: list[dict[str, Any]],
    specs: list[FieldSpec],
    stages_by_pipeline: dict[int, list[StageInfo]],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, dict[str, Any]]]:
    """Converte feedbacks do Bioma em `(rows, questions, field_stats)` para `POST /v1/fit`."""
    questions = build_questions(specs)
    stage_q = build_stage_fit_question(stages_by_pipeline)
    if stage_q:
        questions[STAGE_FIELD_KEY] = stage_q

    grouped: dict[int, dict[str, Any]] = {}
    counts: dict[str, int] = {key: 0 for key in questions}

    for row in feedback_rows:
        fkey = str(row.get("field_key") or "").strip()
        q = questions.get(fkey)
        if not q:
            continue
        state = str(row.get("transcript_excerpt") or "").strip()
        if not state:
            continue

        is_fp = bool(row.get("is_false_positive"))
        if is_fp:
            label = STAGE_KEEP_CURRENT if fkey == STAGE_FIELD_KEY else UNDECIDED
        else:
            vals = [str(v).strip() for v in (row.get("corrected_values") or []) if str(v).strip()]
            criteria = q.get("criteria") or {}
            label = next((v for v in vals if v in criteria), None)
            if not label:
                continue

        lead_id = int(row["lead_id"])
        entry = grouped.get(lead_id)
        if entry is None:
            entry = {"lead_id": lead_id, "state": state, "gold": {}}
            grouped[lead_id] = entry
        elif len(state) > len(entry["state"]):
            entry["state"] = state

        if fkey not in entry["gold"]:
            counts[fkey] = counts.get(fkey, 0) + 1
        entry["gold"][fkey] = label

    rows = [{"state": item["state"], "gold": item["gold"]} for item in grouped.values() if item["gold"]]
    stats: dict[str, dict[str, Any]] = {}
    for fkey, q in questions.items():
        n_opts = len(q.get("criteria") or {})
        min_needed = vega_min_rows_for_question(n_opts)
        cnt = counts.get(fkey, 0)
        stats[fkey] = {
            "count": cnt,
            "min_rows": min_needed,
            "options_count": n_opts,
            "ready": cnt >= min_needed,
        }
    return rows, questions, stats


def filter_ready_vega_dataset(
    rows: list[dict[str, Any]],
    questions: dict[str, Any],
    stats: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filtra apenas perguntas prontas (`ready=True`) garantindo `len(rows) >= min_rows`."""
    ready_keys = [
        k for k, st in stats.items() if st.get("ready") and k in questions
    ]
    if not ready_keys:
        return [], {}
    # Remove perguntas cujo requisito máximo excede o número total de linhas agrupadas válidas.
    ready_keys.sort(key=lambda k: stats[k]["min_rows"])
    selected: list[str] = []
    for k in ready_keys:
        candidate_keys = set(selected) | {k}
        candidate_rows = [
            {"state": r["state"], "gold": {gk: gv for gk, gv in r["gold"].items() if gk in candidate_keys}}
            for r in rows
            if any(gk in candidate_keys for gk in r["gold"])
        ]
        max_req = max(stats[ck]["min_rows"] for ck in candidate_keys)
        if len(candidate_rows) >= max_req:
            selected.append(k)
    if not selected:
        return [], {}
    sel_set = set(selected)
    filtered_questions = {k: questions[k] for k in selected}
    filtered_rows = [
        {"state": r["state"], "gold": {gk: gv for gk, gv in r["gold"].items() if gk in sel_set}}
        for r in rows
        if any(gk in sel_set for gk in r["gold"])
    ]
    return filtered_rows, filtered_questions

