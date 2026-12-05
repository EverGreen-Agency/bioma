"""Ponte de origem dos leads: site -> WhatsApp -> Kommo, gravando UTMs nos campos do lead.

Por que existe: o Kommo não preenche sozinho as UTMs de quem chega pelo WhatsApp. Nem o
Salesbot nem o Automatize enxergam a URL que a pessoa visitou antes de clicar no `wa.me`,
e o anúncio Click-to-WhatsApp da Meta não carrega UTM nenhuma.

Três caminhos, nesta ordem, para cada lead que o webhook do Kommo avisa:

1. **REF do site** — cada clique num botão de WhatsApp do site gera um código curto
   (`UV` + 6 caracteres), grava as UTMs / click IDs da visita em `kommo_tracking_sessions`
   e vai no texto inicial da conversa (`[REF: UV7K3M9Q]`). Achando o código nas mensagens
   do cliente, o Bioma recupera a visita exata.
2. **Click-to-WhatsApp da Meta** — sem REF, procura o *referral* do anúncio no que o Kommo
   devolve do lead e das mensagens (`referral`, `ad_id`, `ctwa_clid`, `source_url`...) e casa
   com os criativos sincronizados da Meta (`workspace_ad_creatives`) para achar a campanha.
3. **UTMs já preenchidas** — lead do formulário do site já chega com os campos preenchidos;
   só registra a origem.

Regra de escrita igual à da classificação: só preenche campo vazio, e campo de lista só com
opção que já existe. Nada é sobrescrito no Kommo.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from typing import Any, Iterable
from uuid import UUID

import httpx
from fastapi import HTTPException, status

from bioma_api import kommo_insights, lead_classifier, univet_internal_contacts
from bioma_api.crypto import decrypt_secret, encrypt_secret, require_encryption_configured
from bioma_api.db import connect
from bioma_api.repositories import kommo as kommo_repo
from bioma_api.repositories import kommo_tracking as tracking_repo

logger = logging.getLogger(__name__)

REF_CODE_RE = re.compile(r"^UV[0-9A-Z]{6}$")
_REF_IN_TEXT_RE = re.compile(r"\bREF\W{0,3}(UV[0-9A-Z]{6})\b", re.IGNORECASE)

# Código invisível: o site esconde o REF na mensagem inicial do WhatsApp em caracteres de
# largura zero (U+200B = bit 0, U+200C = bit 1). São 7 símbolos de 5 bits: os 6 caracteres
# do código + 1 dígito verificador (soma dos índices mod 31). Mesmo alfabeto do site.
REF_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_ZW_BITS_RE = re.compile("[\u200b\u200c]{35}")
_INVISIBLE_CHARS_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")

# Casamento por horário: clique no site até 30 min antes (ou 2 min depois, relógio) da
# primeira mensagem do cliente.
TIME_WINDOW_BEFORE_SECONDS = 30 * 60
TIME_WINDOW_AFTER_SECONDS = 2 * 60

# Chaves aceitas do site (tudo o mais é descartado) e tamanho máximo de cada valor.
SESSION_KEYS = (
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "_fbc",
    "_fbp",
    "gclientid",
    "referrer",
    "ai_source",
    "landing_page",
)
_MAX_VALUE = 255

# chave interna -> (field_codes do Kommo, nomes aceitos). Os campos do grupo "Estatística"
# têm `code` (UTM_SOURCE, GCLID...) e tipo `tracking_data`; campos criados à mão só têm nome.
TRACKING_FIELDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "utm_source": (("UTM_SOURCE",), ("utm_source",)),
    "utm_medium": (("UTM_MEDIUM",), ("utm_medium",)),
    "utm_campaign": (("UTM_CAMPAIGN",), ("utm_campaign",)),
    "utm_content": (("UTM_CONTENT",), ("utm_content",)),
    "utm_term": (("UTM_TERM",), ("utm_term",)),
    "gclid": (("GCLID",), ("gclid",)),
    "gbraid": ((), ("gbraid",)),
    "wbraid": ((), ("wbraid",)),
    "fbclid": (("FBCLID",), ("fbclid",)),
    "_fbc": ((), ("_fbc", "fbc")),
    "_fbp": ((), ("_fbp", "fbp")),
    "gclientid": (("GCLIENTID",), ("gclientid",)),
    "referrer": (("REFERRER",), ("referrer", "utm_referrer")),
    "ctwa_clid": ((), ("ctwa_clid",)),
    "origem": ((), ("origem do lead", "origem")),
    # Preenchidos pelo próprio Kommo quando o lead vem de anúncio Click-to-WhatsApp da Meta.
    "meta_ad_id": (("META_AD_ID",), ("meta ads id do anuncio",)),
    "meta_campaign_id": (("META_CAMPAIGN_ID",), ("meta ads id da campanha",)),
    "meta_adset_id": (("META_ADSET_ID",), ("meta ads id do conjunto de anuncios",)),
    "meta_source": (("META_SOURCE",), ("meta ads fonte",)),
}
# Campos que o Bioma só lê (o Kommo preenche); nunca entram no PATCH.
READ_ONLY_KEYS = {"meta_ad_id", "meta_campaign_id", "meta_adset_id", "meta_source"}
TRACKING_LABELS = {
    "utm_source": "utm_source",
    "utm_medium": "utm_medium",
    "utm_campaign": "utm_campaign",
    "utm_content": "utm_content",
    "utm_term": "utm_term",
    "gclid": "gclid (Google)",
    "gbraid": "gbraid (Google iOS)",
    "wbraid": "wbraid (Google web→app)",
    "fbclid": "fbclid (Meta)",
    "_fbc": "_fbc (cookie Meta)",
    "_fbp": "_fbp (cookie Meta)",
    "gclientid": "gclientid (GA4)",
    "referrer": "referrer",
    "ctwa_clid": "ctwa_clid (Click-to-WhatsApp)",
    "origem": "Origem do lead",
    "meta_ad_id": "Meta Ads · ID do anúncio (Kommo)",
    "meta_campaign_id": "Meta Ads · ID da campanha (Kommo)",
    "meta_adset_id": "Meta Ads · ID do conjunto (Kommo)",
    "meta_source": "Meta Ads · fonte (Kommo)",
}
# Campos que, preenchidos, já dizem de onde o lead veio.
_ATTRIBUTION_KEYS = ("utm_source", "utm_campaign", "gclid", "fbclid", "ctwa_clid")

# Opções aceitas no campo de lista "Origem do lead" para cada origem detectada.
_ORIGIN_ALIASES = {
    "Meta Ads": ("meta ads", "meta", "facebook ads", "instagram ads", "facebook", "instagram", "anuncio meta"),
    "Google Ads": ("google ads", "google", "adwords"),
    "Site": ("site", "site univet", "formulario site", "website"),
}

FINAL_METHODS = {"ref", "site_horario", "meta_ctwa", "kommo_nativo"}
_MAX_ATTEMPTS = 6
_FIELDS_CACHE: dict[UUID, tuple[float, dict[str, dict[str, Any]], list[dict[str, Any]]]] = {}
_FIELDS_CACHE_TTL = 300.0


# --- Funções puras -------------------------------------------------------------


def clean_session_payload(raw: dict[str, Any]) -> tuple[str, dict[str, str], str | None, str | None, str | None]:
    """Valida o corpo enviado pelo site. Devolve (ref, atribuição, página, botão, texto inicial)."""
    ref = str(raw.get("ref") or "").strip().upper()
    if not REF_CODE_RE.match(ref):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Código REF inválido.")
    source = raw.get("attribution") if isinstance(raw.get("attribution"), dict) else raw
    attribution: dict[str, str] = {}
    for key in SESSION_KEYS:
        value = source.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            attribution[key] = str(value).strip()[:_MAX_VALUE]
    landing = str(raw.get("landing_page") or "").strip()[:_MAX_VALUE] or None
    button = str(raw.get("button") or "").strip()[:60] or None
    prefill = strip_invisible(str(raw.get("prefill") or "")).strip()[:300] or None
    return ref, attribution, landing, button, prefill


def resolve_tracking_fields(custom_fields: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Casa cada chave de tracking com o campo real do lead no Kommo (por `code`, depois por nome)."""
    fields = list(custom_fields)
    by_code = {str(f.get("code") or "").upper(): f for f in fields if f.get("code")}
    by_name = {kommo_insights.normalize(f.get("name")): f for f in fields if f.get("name")}
    resolved: dict[str, dict[str, Any]] = {}
    for key, (codes, names) in TRACKING_FIELDS.items():
        hit = next((by_code[c] for c in codes if c in by_code), None)
        if hit is None:
            hit = next((by_name[n] for n in names if n in by_name), None)
        if hit is None:
            continue
        resolved[key] = {
            "id": hit.get("id"),
            "name": hit.get("name"),
            "code": hit.get("code"),
            "type": hit.get("type"),
            "group_id": hit.get("group_id"),
            "enums": [
                {"id": e.get("id"), "value": e.get("value")}
                for e in (hit.get("enums") or [])
                if isinstance(e, dict) and e.get("id") is not None
            ],
        }
    return resolved


def filled_values(lead: dict[str, Any]) -> dict[int, str]:
    """`field_id -> primeiro valor` dos campos já preenchidos no lead."""
    out: dict[int, str] = {}
    for cf in lead.get("custom_fields_values") or []:
        fid = cf.get("field_id")
        values = [v.get("value") for v in cf.get("values") or [] if v.get("value") not in (None, "")]
        if isinstance(fid, int) and values:
            out[fid] = str(values[0])
    return out


def _match_enum(enums: list[dict[str, Any]], label: str) -> int | None:
    target = kommo_insights.normalize(label)
    aliases = [kommo_insights.normalize(a) for a in _ORIGIN_ALIASES.get(label, ())] or [target]
    normalized = [(e["id"], kommo_insights.normalize(e.get("value"))) for e in enums]
    for eid, value in normalized:
        if value == target:
            return eid
    for alias in aliases:
        for eid, value in normalized:
            if value == alias:
                return eid
    return None


def build_patch(
    field_map: dict[str, dict[str, Any]],
    lead: dict[str, Any],
    values: dict[str, str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Monta o PATCH só com campos vazios. Devolve (custom_fields_values, chaves gravadas)."""
    already = filled_values(lead)
    payload: list[dict[str, Any]] = []
    written: list[str] = []
    for key, raw_value in values.items():
        value = str(raw_value or "").strip()
        meta = field_map.get(key)
        if key in READ_ONLY_KEYS:
            continue
        if not value or not meta or not isinstance(meta.get("id"), int) or meta["id"] in already:
            continue
        if meta.get("type") in ("select", "multiselect", "radiobutton"):
            enum_id = _match_enum(meta.get("enums") or [], value)
            if enum_id is None:
                continue
            payload.append({"field_id": meta["id"], "values": [{"enum_id": enum_id}]})
        else:
            payload.append({"field_id": meta["id"], "values": [{"value": value[:_MAX_VALUE]}]})
        written.append(key)
    return payload, written


# utm_medium que indicam mídia paga (padrão combinado com o gestor de tráfego: paid_social / cpc).
PAID_MEDIUMS = ("cpc", "ppc", "paid", "paid_social", "paidsocial", "social_paid", "ads", "cpm", "ctwa", "display")
UTM_STANDARD = {"meta_medium": "paid_social", "google_medium": "cpc"}


def _is_paid_medium(medium: str) -> bool:
    m = kommo_insights.normalize(medium)
    return bool(m) and any(m == p or m.startswith(p) for p in PAID_MEDIUMS)


def infer_origin(attribution: dict[str, str]) -> str:
    """Opção de "Origem do lead" a partir da visita. Origem = aquisição, não o canal de conversa."""
    source = kommo_insights.normalize(attribution.get("utm_source"))
    medium = attribution.get("utm_medium") or ""
    if attribution.get("gclid") or attribution.get("gbraid") or attribution.get("wbraid") or "google" in source:
        return "Google Ads" if (attribution.get("gclid") or attribution.get("gbraid") or attribution.get("wbraid") or _is_paid_medium(medium) or not medium) else "Site"
    is_meta_source = any(t in source for t in ("meta", "facebook", "instagram")) or source in ("ig", "fb")
    if is_meta_source and medium and not _is_paid_medium(medium):
        # Link da bio, post, stories: Instagram/Facebook sem mídia paga.
        return "Instagram orgânico"
    if is_meta_source or attribution.get("fbclid"):
        return "Meta Ads"
    return "Site"


def meta_ad_from_kommo_fields(field_map: dict[str, dict[str, Any]], lead: dict[str, Any]) -> dict[str, str]:
    """Lê os campos nativos `META_*` que o Kommo preenche em leads de Click-to-WhatsApp."""
    current = filled_values(lead)
    out: dict[str, str] = {}
    for key, target in (("meta_ad_id", "ad_id"), ("meta_campaign_id", "campaign_id"), ("meta_adset_id", "adset_id")):
        fid = (field_map.get(key) or {}).get("id")
        if isinstance(fid, int) and current.get(fid):
            out[target] = current[fid]
    return out


def _message_text(message: dict[str, Any]) -> str:
    return str(message.get("text") or "")


def strip_invisible(text: str) -> str:
    return _INVISIBLE_CHARS_RE.sub("", text or "")


def encode_invisible_ref(ref: str) -> str:
    """Espelho do encoder do site (usado nos testes e para conferência)."""
    idx = [REF_ALPHABET.index(ch) for ch in ref[2:]]
    idx.append(sum(idx) % 31)
    bits = "".join(format(i, "05b") for i in idx)
    return "".join("\u200b" if b == "0" else "\u200c" for b in bits)


def decode_invisible_ref(text: str) -> str | None:
    """Acha o REF escondido em caracteres de largura zero; descarta se o verificador não bate."""
    for match in _ZW_BITS_RE.finditer(text or ""):
        bits = "".join("0" if ch == "\u200b" else "1" for ch in match.group(0))
        idx = [int(bits[i : i + 5], 2) for i in range(0, 35, 5)]
        if any(i >= len(REF_ALPHABET) for i in idx) or sum(idx[:6]) % 31 != idx[6]:
            continue
        return "UV" + "".join(REF_ALPHABET[i] for i in idx[:6])
    return None


def find_ref_code(messages: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """Procura o REF (invisível ou `REF: UVxxxxxx`) primeiro nas mensagens do cliente.

    Devolve (código, forma) com forma `invisivel` ou `visivel`.
    """
    ordered = sorted(messages, key=lambda m: m.get("created_at") or 0)
    customer = [m for m in ordered if lead_classifier.is_customer_message(m)]
    for group in (customer, ordered):
        for message in group:
            text = _message_text(message)
            hidden = decode_invisible_ref(text)
            if hidden:
                return hidden, "invisivel"
            match = _REF_IN_TEXT_RE.search(text)
            if match:
                return match.group(1).upper(), "visivel"
    return None, None


def first_customer_message(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    customer = [m for m in messages if lead_classifier.is_customer_message(m) and m.get("created_at")]
    return min(customer, key=lambda m: m["created_at"]) if customer else None


def _session_ts(session: dict[str, Any]) -> float:
    created = session.get("created_at")
    return created.timestamp() if hasattr(created, "timestamp") else float(created or 0)


def pick_session_by_time(
    sessions: list[dict[str, Any]], first_ts: float, first_text: str
) -> tuple[dict[str, Any] | None, str]:
    """Escolhe o clique do site que antecedeu a primeira mensagem. Só casa se não houver dúvida.

    Um único clique livre na janela -> casa. Vários -> desempata pelo texto inicial igual
    ao que o site pré-preencheu. Continuou ambíguo -> não casa (melhor vazio que errado).
    """
    candidates = [
        s
        for s in sessions
        if s.get("matched_lead_id") is None
        and first_ts - TIME_WINDOW_BEFORE_SECONDS <= _session_ts(s) <= first_ts + TIME_WINDOW_AFTER_SECONDS
    ]
    if not candidates:
        return None, "janela_vazia"
    if len(candidates) == 1:
        return candidates[0], "janela_unica"
    target = kommo_insights.normalize(strip_invisible(first_text))
    same_text = [
        s for s in candidates if s.get("prefill_text") and kommo_insights.normalize(s["prefill_text"]) == target
    ]
    if len(same_text) == 1:
        return same_text[0], "janela_texto"
    return None, f"janela_ambigua_{len(candidates)}"


_AD_KEYS = ("ad_id", "ctwa_clid", "source_url", "headline", "source_type")


def _walk(node: Any, path: tuple[str, ...], found: dict[str, Any], signals: set[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(node, dict):
        inside_referral = "referral" in path
        for key, value in node.items():
            k = str(key).lower()
            if k == "referral" and isinstance(value, dict):
                signals.add("referral")
            if k in _AD_KEYS and isinstance(value, (str, int)) and str(value).strip():
                found.setdefault(k, str(value).strip())
                signals.add(k)
            elif k == "source_id" and inside_referral and isinstance(value, (str, int)) and str(value).strip():
                # Dentro do referral da Meta, `source_id` é o ID do anúncio.
                found.setdefault("ad_id", str(value).strip())
                signals.add("referral.source_id")
            _walk(value, path + (k,), found, signals, depth + 1)
    elif isinstance(node, list):
        for item in node[:200]:
            _walk(item, path, found, signals, depth + 1)


def detect_meta_ad(lead: dict[str, Any], messages: list[dict[str, Any]]) -> tuple[dict[str, str], list[str]]:
    """Procura sinais de anúncio Click-to-WhatsApp da Meta no lead e nas mensagens.

    Devolve (dados do anúncio, sinais encontrados). Os dados podem vir vazios mesmo com
    sinais: o painel mostra os sinais para a equipe saber o que o Kommo está mandando.
    """
    found: dict[str, Any] = {}
    signals: set[str] = set()
    _walk(messages, (), found, signals)
    _walk({k: v for k, v in lead.items() if k != "custom_fields_values"}, (), found, signals)

    source_url = str(found.get("source_url") or "")
    is_meta_url = any(h in source_url for h in ("fb.me", "facebook.com", "instagram.com", "fb.com"))
    if found.get("source_type") and str(found["source_type"]).lower() != "ad" and not found.get("ad_id"):
        found.pop("source_type", None)
    is_ad = bool(found.get("ad_id") or found.get("ctwa_clid") or is_meta_url or str(found.get("source_type") or "").lower() == "ad")

    tags = [
        kommo_insights.normalize(t.get("name"))
        for t in ((lead.get("_embedded") or {}).get("tags") or [])
        if isinstance(t, dict)
    ]
    if any(t in ("facebook ads", "meta ads", "instagram ads", "ctwa", "anuncio meta") for t in tags):
        signals.add("tag")
        is_ad = True

    if not is_ad:
        return {}, sorted(signals)
    data = {k: str(found[k]) for k in ("ad_id", "ctwa_clid", "source_url", "headline") if found.get(k)}
    data["detected"] = "1"
    return data, sorted(signals)


def values_from_meta(ad: dict[str, str], creative: dict[str, Any] | None) -> dict[str, str]:
    values = {"utm_source": "meta", "utm_medium": UTM_STANDARD["meta_medium"], "origem": "Meta Ads"}
    campaign = (creative or {}).get("campaign_name") or (creative or {}).get("campaign_id") or ad.get("campaign_id")
    content = (creative or {}).get("ad_name") or ad.get("ad_id") or ad.get("headline")
    if campaign:
        values["utm_campaign"] = str(campaign)
    if content:
        values["utm_content"] = str(content)
    if ad.get("ctwa_clid"):
        values["ctwa_clid"] = ad["ctwa_clid"]
    return values


# --- Histórico de toques (funções puras) --------------------------------------------------

_META_TOKENS = ("meta", "facebook", "instagram")
_AI_TOKENS = ("chatgpt", "openai", "perplexity", "gemini", "copilot", "claude", "deepseek", "grok", "meta_ai")
_CLICK_KEYS = ("gclid", "gbraid", "wbraid", "fbclid", "fbc", "fbp", "ctwa_clid")


def build_touch(utm: dict[str, Any], ads: dict[str, Any], source: str) -> dict[str, Any] | None:
    """Um "toque" = um anúncio/campanha distinto. A chave ignora o que o Kommo mistura.

    Identidade: ID da campanha (ou nome da UTM) + ID do anúncio (ou utm_content). Assim o
    mesmo anúncio visto pelo Kommo, pelo site e pela gravação do Bioma vira um toque só.
    """
    utm = {k: str(v).strip() for k, v in (utm or {}).items() if v not in (None, "")}
    ads = {k: str(v).strip() for k, v in (ads or {}).items() if v not in (None, "")}
    src = kommo_insights.normalize(utm.get("source"))

    if ads.get("meta_ad_id") or ads.get("meta_campaign_id") or ads.get("fbclid") or ads.get("fbc") or ads.get("ctwa_clid") or any(
        t in src for t in _META_TOKENS
    ) or src in ("ig", "fb"):
        platform = "meta"
    elif ads.get("gclid") or ads.get("gbraid") or ads.get("wbraid") or "google" in src:
        platform = "google"
    elif ads.get("ai_source") or any(t in src for t in _AI_TOKENS):
        # GEO: visita mandada por assistente de IA (ChatGPT, Perplexity, Gemini...)
        platform = "ia"
    elif src:
        platform = "outro"
    else:
        return None

    campaign_name = utm.get("campaign")
    campaign_id = ads.get("meta_campaign_id")
    if not campaign_id and platform == "google" and campaign_name and campaign_name.isdigit():
        campaign_id = campaign_name
    ad_id = ads.get("meta_ad_id")
    click_ids = {k: ads[k] for k in _CLICK_KEYS if ads.get(k)}

    identity = campaign_id or kommo_insights.normalize(campaign_name)
    ad_identity = ad_id or kommo_insights.normalize(utm.get("content"))
    if not identity and not ad_identity:
        # Sem campanha: o próprio clique identifica o toque (ex.: só gclid).
        identity = next((click_ids[k] for k in ("gclid", "gbraid", "wbraid", "fbclid", "ctwa_clid") if k in click_ids), src or ads.get("ai_source", ""))
    raw_key = f"{platform}|{identity}|{ad_identity}"
    return {
        "key": hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:24],
        "platform": platform,
        "source": source,
        "campaign_id": campaign_id,
        "campaign_name": campaign_name if campaign_name != campaign_id else None,
        "adset_id": ads.get("meta_adset_id"),
        "ad_id": ad_id,
        "utm": {k: utm[k] for k in ("source", "medium", "campaign", "content", "term") if k in utm},
        "click_ids": click_ids,
    }


def touch_from_compact(compact: dict[str, Any]) -> dict[str, Any] | None:
    """Toque a partir do lead resumido (kommo_insights.compact_lead)."""
    return build_touch(compact.get("utm") or {}, compact.get("ads") or {}, "kommo")


def touch_from_session(attribution: dict[str, Any]) -> dict[str, Any] | None:
    """Toque a partir do clique no site (UTMs e click IDs da visita)."""
    utm = {k[4:]: attribution.get(k) for k in ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term")}
    ads = {
        "gclid": attribution.get("gclid"),
        "gbraid": attribution.get("gbraid"),
        "wbraid": attribution.get("wbraid"),
        "fbclid": attribution.get("fbclid"),
        "fbc": attribution.get("_fbc"),
        "fbp": attribution.get("_fbp"),
        "ai_source": attribution.get("ai_source"),
    }
    touch = build_touch(utm, ads, "site")
    if touch is None:
        # Visita direta/orgânica sem UTM: ainda é um toque do site.
        touch = {
            "key": hashlib.sha1(b"site|direto").hexdigest()[:24],
            "platform": "site",
            "source": "site",
            "campaign_id": None,
            "campaign_name": None,
            "adset_id": None,
            "ad_id": None,
            "utm": {},
            "click_ids": {k: v for k, v in (("fbp", attribution.get("_fbp")),) if v},
        }
    return touch


def campaign_keys_for_lead(lead: dict[str, Any], touch: dict[str, Any] | None) -> list[str]:
    """Chaves para casar o lead com campanhas de mídia (ID e nome), pelo modelo de atribuição."""
    keys: list[str] = []
    if touch:
        for value in (touch.get("campaign_id"), touch.get("campaign_name"), (touch.get("utm") or {}).get("campaign")):
            if value:
                keys.append(str(value).strip().lower())
    if not keys:
        for value in ((lead.get("utm") or {}).get("campaign"), (lead.get("ads") or {}).get("meta_campaign_id")):
            if value:
                keys.append(str(value).strip().lower())
    return list(dict.fromkeys(keys))


# --- Banco / Kommo -------------------------------------------------------------


def record_touch(conn, organization_id: UUID, lead_id: int, touch: dict[str, Any] | None, observed_at=None) -> bool:
    if not touch:
        return False
    return tracking_repo.upsert_touch(conn, organization_id, lead_id, touch, observed_at)


def record_touches_from_snapshot(conn, organization_id: UUID, compact_leads: list[dict[str, Any]]) -> int:
    """Na sincronização: grava o toque atual de cada lead. Lead sem histórico usa a data de criação."""
    from datetime import datetime, timezone

    known = tracking_repo.leads_with_touches(conn, organization_id)
    created = 0
    for compact in compact_leads:
        touch = touch_from_compact(compact)
        if not touch or not compact.get("id"):
            continue
        lead_id = int(compact["id"])
        observed = None
        if lead_id not in known and compact.get("created_at"):
            observed = datetime.fromtimestamp(int(compact["created_at"]), tz=timezone.utc)
        if tracking_repo.upsert_touch(conn, organization_id, lead_id, touch, observed):
            created += 1
            known.add(lead_id)
    return created


def _organization(conn, slug: str) -> dict:
    org = kommo_repo.find_organization_by_slug(conn, slug)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
    return org


def record_session(slug: str, raw: dict[str, Any]) -> dict:
    """Recebe do site o clique no WhatsApp com as UTMs da visita."""
    ref, attribution, landing, button, prefill = clean_session_payload(raw)
    user_agent = str(raw.get("client_user_agent") or "").strip()[:400] or None
    with connect() as conn:
        org = _organization(conn, slug)
        created = tracking_repo.insert_session(
            conn, org["id"], ref, attribution, landing, button, prefill, client_user_agent=user_agent
        )
    return {"ref": ref, "stored": created}


def _lead_fields(api, organization_id: UUID) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    from bioma_api.services import kommo_portal

    now = time.time()
    cached = _FIELDS_CACHE.get(organization_id)
    if cached and now - cached[0] < _FIELDS_CACHE_TTL:
        return cached[1], cached[2]
    raw = kommo_portal._list_custom_fields(api, "leads")
    mapping = resolve_tracking_fields(raw)
    _FIELDS_CACHE[organization_id] = (now, mapping, raw)
    return mapping, raw


def _find_creative(conn, organization_id: UUID, ad: dict[str, str]) -> dict[str, Any] | None:
    from bioma_api.services import kommo_portal

    org = {"id": organization_id}
    try:
        workspace_id, _client = kommo_portal._resolve_workspace_and_client(conn, org)
    except Exception:  # noqa: BLE001 - sem workspace não há criativo para casar
        return None
    if ad.get("ad_id"):
        row = conn.execute(
            """
            select ad_id, ad_name, campaign_id, campaign_name, headline
            from workspace_ad_creatives
            where workspace_id = %s and platform = 'meta_ads' and ad_id = %s
            limit 1
            """,
            (workspace_id, ad["ad_id"]),
        ).fetchone()
        if row:
            return dict(row)
    if ad.get("campaign_id"):
        row = conn.execute(
            """
            select null as ad_id, null as ad_name, campaign_id, campaign_name, null as headline
            from workspace_ad_creatives
            where workspace_id = %s and platform = 'meta_ads' and campaign_id = %s and campaign_name is not null
            limit 1
            """,
            (workspace_id, ad["campaign_id"]),
        ).fetchone()
        if row:
            return dict(row)
    if ad.get("headline"):
        rows = conn.execute(
            """
            select ad_id, ad_name, campaign_id, campaign_name, headline
            from workspace_ad_creatives
            where workspace_id = %s and platform = 'meta_ads' and headline is not null
            order by updated_at desc
            limit 300
            """,
            (workspace_id,),
        ).fetchall()
        target = kommo_insights.normalize(ad["headline"])
        for row in rows:
            if kommo_insights.normalize(row.get("headline")) == target:
                return dict(row)
    return None


def attribute_lead(api, organization_id: UUID, lead_id: int, lead: dict[str, Any] | None = None) -> dict[str, Any]:
    """Descobre a origem de um lead e grava os campos de tracking vazios no Kommo."""
    from bioma_api.services import kommo_portal

    field_map, _raw = _lead_fields(api, organization_id)
    if lead is None:
        lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
    current = filled_values(lead)

    contacts = (lead.get("_embedded") or {}).get("contacts") or []
    main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
    messages = kommo_portal._lead_messages(api, lead_id, main_contact.get("id") if main_contact else None)

    method = "sem_sinal"
    ref_code: str | None = None
    values: dict[str, str] = {}
    signals: list[str] = []

    ref_code, ref_form = find_ref_code(messages)
    session = None
    if ref_code:
        with connect() as conn:
            session = tracking_repo.get_session(conn, organization_id, ref_code)
        signals.append(f"ref_{ref_form}")
        if session:
            method = "ref"
            values = {k: v for k, v in (session.get("attribution") or {}).items() if k in TRACKING_FIELDS}
            values["origem"] = infer_origin(session.get("attribution") or {})
        else:
            signals.append("ref_sem_sessao")

    if method == "sem_sinal":
        ad = meta_ad_from_kommo_fields(field_map, lead)
        if ad:
            signals.append("kommo_meta_fields")
        else:
            ad, ad_signals = detect_meta_ad(lead, messages)
            signals.extend(ad_signals)
        if ad:
            with connect() as conn:
                creative = _find_creative(conn, organization_id, ad)
            method = "meta_ctwa"
            values = values_from_meta(ad, creative)
            if creative:
                signals.append("criativo_casado")

    if method == "sem_sinal":
        has_utm = any(field_map.get(k, {}).get("id") in current for k in _ATTRIBUTION_KEYS if k in field_map)
        if has_utm:
            method = "kommo_nativo"

    if method == "sem_sinal":
        # Código sumiu (cliente apagou/reescreveu a mensagem): casa pelo horário do clique no site.
        first = first_customer_message(messages)
        if first:
            first_ts = float(first["created_at"])
            with connect() as conn:
                sessions = tracking_repo.sessions_in_window(
                    conn,
                    organization_id,
                    first_ts - TIME_WINDOW_BEFORE_SECONDS,
                    first_ts + TIME_WINDOW_AFTER_SECONDS,
                )
            session, window_signal = pick_session_by_time(sessions, first_ts, _message_text(first))
            signals.append(window_signal)
            if session:
                method = "site_horario"
                ref_code = session["ref_code"]
                values = {k: v for k, v in (session.get("attribution") or {}).items() if k in TRACKING_FIELDS}
                values["origem"] = infer_origin(session.get("attribution") or {})

    payload, written = build_patch(field_map, lead, values)
    error = None
    if payload:
        try:
            api.request("PATCH", f"/api/v4/leads/{lead_id}", json={"custom_fields_values": payload})
        except httpx.HTTPError as exc:
            error = exc.response.text[:200] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:200]
            written = []

    with connect() as conn:
        tracking_repo.upsert_attribution(
            conn, organization_id, lead_id, method, ref_code, values, written, signals, error
        )
        if method in ("ref", "site_horario") and ref_code and not error:
            tracking_repo.mark_session_matched(conn, organization_id, ref_code, lead_id)
        if method in ("ref", "site_horario") and session:
            # O clique no site é um toque com horário exato (antes da conversa começar).
            record_touch(
                conn,
                organization_id,
                lead_id,
                touch_from_session(session.get("attribution") or {}),
                session.get("created_at"),
            )

    return {
        "lead_id": lead_id,
        "method": method,
        "ref_code": ref_code,
        "values": values,
        "fields_written": written,
        "signals": signals,
        "error": error,
    }


def _should_attempt(row: dict[str, Any] | None) -> bool:
    if not row:
        return True
    if row.get("method") in FINAL_METHODS and not row.get("error"):
        return False
    return int(row.get("attempts") or 0) < _MAX_ATTEMPTS


def attribute_leads(api, organization_id: UUID, lead_ids: Iterable[int], force: bool = False) -> list[dict[str, Any]]:
    """Roda a atribuição nos leads indicados (webhook ou reprocessamento manual)."""
    results: list[dict[str, Any]] = []
    for lead_id in lead_ids:
        if not force:
            with connect() as conn:
                row = tracking_repo.get_attribution(conn, organization_id, lead_id)
            if not _should_attempt(row):
                continue
        try:
            results.append(attribute_lead(api, organization_id, lead_id))
        except httpx.HTTPError as exc:
            logger.warning("Falha ao atribuir origem do lead %s: %s", lead_id, exc)
        except Exception:  # noqa: BLE001 - uma falha não pode derrubar o webhook
            logger.exception("Erro inesperado ao atribuir origem do lead %s", lead_id)
    return results


def process_webhook_leads(api, organization_id: UUID, lead_ids: Iterable[int]) -> None:
    """Para cada lead avisado pelo webhook: registra o toque atual, atribui a origem
    (se ainda não atribuída) e põe na fila as conversões de lead qualificado / venda."""
    from bioma_api.services import ad_conversions

    with connect() as conn:
        settings = tracking_repo.get_settings(conn, organization_id)
    for lead_id in lead_ids:
        try:
            lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
            compact = kommo_insights.compact_lead(lead)
            with connect() as conn:
                record_touch(conn, organization_id, lead_id, touch_from_compact(compact))
                row = tracking_repo.get_attribution(conn, organization_id, lead_id)
            if _should_attempt(row):
                attribute_lead(api, organization_id, lead_id, lead=lead)
                # A atribuição pode ter gravado UTMs: o toque do Kommo passa a refletir isso.
                lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
                compact = kommo_insights.compact_lead(lead)
            ad_conversions.enqueue_for_live_lead(api, organization_id, lead, compact, settings)
        except httpx.HTTPError as exc:
            logger.warning("Falha ao processar origem/conversão do lead %s: %s", lead_id, exc)
        except Exception:  # noqa: BLE001 - um lead com problema não derruba o webhook
            logger.exception("Erro inesperado no rastreamento do lead %s", lead_id)


def reprocess(slug: str, limit: int) -> dict:
    """Roda a atribuição nos leads externos mais recentes do snapshot (inclusive os já vistos)."""
    from bioma_api.services import kommo_portal

    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        if not snapshot:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Sincronize os leads do Kommo antes de reprocessar."
            )
        extra_contacts = kommo_portal._custom_internal_contacts_for_org(conn, org["id"])
        api = kommo_portal._api(conn, org["id"])
    leads = [
        lead
        for lead in (snapshot.get("leads") or [])
        if not univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
    ]
    lead_ids = [lead["id"] for lead in sorted(leads, key=lambda item: -(item.get("created_at") or 0))[:limit]]
    try:
        _FIELDS_CACHE.pop(org["id"], None)
        results = attribute_leads(api, org["id"], lead_ids, force=True)
    finally:
        api.close()
    summary: dict[str, int] = {}
    for item in results:
        summary[item["method"]] = summary.get(item["method"], 0) + 1
    return {
        "processed": len(results),
        "fields_written": sum(len(item["fields_written"]) for item in results),
        "by_method": summary,
    }


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key, value in list(out.items()):
        if hasattr(value, "isoformat"):
            out[key] = value.isoformat()
    out.pop("client_user_agent", None)
    return out


def field_coverage(leads: list[dict[str, Any]]) -> dict[str, int]:
    """Quantos leads do resumo sincronizado têm cada tipo de dado de origem (leitura pura)."""
    cov = {
        "total": len(leads),
        "utm_campaign": 0,
        "utm_source": 0,
        "meta_ad": 0,
        "meta_campaign": 0,
        "gclid": 0,
        "fbclid": 0,
        "origem": 0,
        "any": 0,
    }
    for lead in leads:
        utm = lead.get("utm") or {}
        ads = lead.get("ads") or {}
        flags = {
            "utm_campaign": bool(utm.get("campaign")),
            "utm_source": bool(utm.get("source")),
            "meta_ad": bool(ads.get("meta_ad_id")),
            "meta_campaign": bool(ads.get("meta_campaign_id")),
            "gclid": bool(ads.get("gclid") or ads.get("gbraid") or ads.get("wbraid")),
            "fbclid": bool(ads.get("fbclid") or ads.get("fbc")),
            "origem": bool((lead.get("dims") or {}).get("origem")),
        }
        for key, hit in flags.items():
            cov[key] += 1 if hit else 0
        cov["any"] += 1 if any(v for k, v in flags.items() if k != "origem") else 0
    return cov


ATTRIBUTION_MODELS = ("first_touch", "last_touch")


def _public_settings(row: dict[str, Any]) -> dict[str, Any]:
    """Remove o segredo criptografado da resposta e expõe apenas status e dica final."""
    data = dict(row or {})
    encrypted = data.pop("meta_capi_token_encrypted", None)
    meta = dict(data.get("meta_conversions") or {})
    token_hint: str | None = None
    if encrypted:
        try:
            plain = decrypt_secret(encrypted)
            if plain and len(plain) >= 4:
                token_hint = f"...{plain[-4:]}"
        except Exception:
            token_hint = None
    meta["has_token"] = bool(encrypted)
    meta["token_hint"] = token_hint
    data["meta_conversions"] = meta
    return _jsonable(data)


def save_settings(slug: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Salva modelo de atribuição, etapas de "qualificado" e destinos de conversão."""
    model = payload.get("attribution_model") if payload.get("attribution_model") in ATTRIBUTION_MODELS else "first_touch"
    qualified = sorted({int(x) for x in payload.get("qualified_status_ids") or [] if str(x).isdigit()})
    g = payload.get("google_conversions") or {}
    m = payload.get("meta_conversions") or {}

    def digits(value: Any) -> str:
        return "".join(ch for ch in str(value or "") if ch.isdigit())

    google = {
        "enabled": bool(g.get("enabled")),
        "customer_id": digits(g.get("customer_id")),
        "login_customer_id": digits(g.get("login_customer_id")),
        "qualified_action_id": digits(g.get("qualified_action_id")),
        "purchase_action_id": digits(g.get("purchase_action_id")),
        "qualified_name": str(g.get("qualified_name") or "").strip()[:120],
        "purchase_name": str(g.get("purchase_name") or "").strip()[:120],
    }
    meta = {
        "enabled": bool(m.get("enabled")),
        "pixel_id": digits(m.get("pixel_id")),
        "test_event_code": str(m.get("test_event_code") or "").strip()[:40],
    }
    raw_token = str(m.get("access_token") or "").strip()
    clear_token = bool(m.get("clear_token"))
    encrypted_token: str | None = None
    if raw_token and not clear_token:
        require_encryption_configured()
        encrypted_token = encrypt_secret(raw_token)

    with connect() as conn:
        org = _organization(conn, slug)
        saved = tracking_repo.save_settings(
            conn,
            org["id"],
            model,
            qualified,
            google,
            meta,
            meta_capi_token_encrypted=encrypted_token,
            clear_meta_capi_token=clear_token,
        )
    return _public_settings(saved)


def overview(slug: str) -> dict:
    """Tudo que a aba de rastreamento mostra: campos do Kommo, contadores e últimos eventos."""
    from bioma_api.services import kommo_portal

    from bioma_api.services import ad_conversions

    with connect() as conn:
        org = _organization(conn, slug)
        counters = tracking_repo.counters(conn, org["id"])
        attributions = [_jsonable(r) for r in tracking_repo.recent_attributions(conn, org["id"], 60)]
        sessions = [_jsonable(r) for r in tracking_repo.recent_sessions(conn, org["id"], 30)]
        touches = tracking_repo.lead_touches(conn, org["id"], [int(a["lead_id"]) for a in attributions])
        settings = _public_settings(tracking_repo.get_settings(conn, org["id"]))
        conversions = ad_conversions.summary(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = kommo_portal._custom_internal_contacts_for_org(conn, org["id"])
        try:
            subdomain, _token = kommo_portal.kommo_crm._credentials(conn, org["id"])
            api = kommo_portal._api(conn, org["id"])
        except HTTPException:
            subdomain, api = None, None

    fields: list[dict[str, Any]] = []
    total_lead_fields = 0
    fields_error = None
    if api is not None:
        try:
            _FIELDS_CACHE.pop(org["id"], None)
            mapping, raw = _lead_fields(api, org["id"])
            total_lead_fields = len(raw)
            for key, label in TRACKING_LABELS.items():
                meta = mapping.get(key)
                fields.append(
                    {
                        "key": key,
                        "label": label,
                        "found": meta is not None,
                        "field_id": meta.get("id") if meta else None,
                        "field_name": meta.get("name") if meta else None,
                        "field_code": meta.get("code") if meta else None,
                        "field_type": meta.get("type") if meta else None,
                        "group_id": meta.get("group_id") if meta else None,
                        "options": [e["value"] for e in (meta.get("enums") or [])] if meta else [],
                    }
                )
        except httpx.HTTPError as exc:
            fields_error = exc.response.text[:200] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:200]
        finally:
            api.close()

    for item in attributions:
        history = [_jsonable(t) for t in touches.get(int(item["lead_id"]), [])]
        item["touches"] = [
            {k: t.get(k) for k in ("platform", "source", "campaign_id", "campaign_name", "ad_id", "utm", "observed_at")}
            for t in history
        ]

    external = [
        lead
        for lead in ((snapshot or {}).get("leads") or [])
        if not univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
    ]
    pipelines = [
        {"id": p.get("id"), "name": p.get("name"), "statuses": [s for s in p.get("statuses") or [] if s.get("id") not in (142, 143)]}
        for p in ((snapshot or {}).get("pipelines") or [])
    ]
    return {
        "kommo_subdomain": subdomain,
        "total_lead_fields": total_lead_fields,
        "fields": fields,
        "fields_error": fields_error,
        "counters": counters,
        "attributions": attributions,
        "sessions": sessions,
        "coverage": field_coverage(external),
        "snapshot_synced_at": (snapshot or {}).get("fetched_at").isoformat()
        if snapshot and hasattr(snapshot.get("fetched_at"), "isoformat")
        else None,
        "settings": settings,
        "pipelines": pipelines,
        "conversions": conversions,
        "utm_standard": UTM_STANDARD,
    }
