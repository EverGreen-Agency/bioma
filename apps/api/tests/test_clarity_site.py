"""Clarity: leitura da Data Export API, junção de dias, IA (GEO) e leituras por página."""

from bioma_api.services import clarity_site as cs
from bioma_api.services import kommo_tracking

# Formato do exemplo oficial (counts como string, percentual como número) + dimensão URL.
PAYLOAD = [
    {
        "metricName": "Traffic",
        "information": [
            {"totalSessionCount": "120", "totalBotSessionCount": "3", "distantUserCount": "100",
             "PagesPerSessionPercentage": 1.5, "URL": "https://www.univetloupes.com.br/dental?utm_source=meta"},
            {"totalSessionCount": "30", "URL": "https://www.univetloupes.com.br/dental/"},
            {"totalSessionCount": "50", "URL": "https://www.univetloupes.com.br/"},
        ],
    },
    {"metricName": "Scroll Depth", "information": [{"averageScrollDepth": 62.5, "URL": "https://www.univetloupes.com.br/dental"}]},
    {"metricName": "QuickbackClick", "information": [{"sessionsWithMetricPercentage": 20, "subTotal": "24", "URL": "https://www.univetloupes.com.br/dental"}]},
]


def test_normalize_path_e_ai_platform():
    assert cs.normalize_path("https://www.univetloupes.com.br/Dental/?x=1#top") == "/dental"
    assert cs.normalize_path("https://www.univetloupes.com.br") == "/"
    assert cs.ai_platform("chatgpt.com") == "ChatGPT"
    assert cs.ai_platform("www.perplexity.ai") == "Perplexity"
    assert cs.ai_platform("google") is None


def test_parse_snapshot_le_metricas_e_guarda_campos_brutos():
    rows = cs.parse_snapshot(PAYLOAD, ("URL",))
    dental = rows[("https://www.univetloupes.com.br/dental",)]
    assert dental["scroll_depth"] == 62.5 and dental["quickback_pct"] == 20 and dental["quickbacks"] == 24
    com_query = rows[("https://www.univetloupes.com.br/dental?utm_source=meta",)]
    assert com_query["sessions"] == 120 and com_query["bot_sessions"] == 3
    assert com_query["raw_fields"]["Traffic.totalSessionCount"] == 120
    assert cs.parse_snapshot({"erro": "x"}, ("URL",)) == {}


def test_merge_rows_soma_contagens_e_pondera_medias():
    merged = cs.merge_rows([{"sessions": 100, "scroll_depth": 50}, {"sessions": 300, "scroll_depth": 70}])
    assert merged["sessions"] == 400 and merged["scroll_depth"] == 65.0 and merged["days"] == 2


def test_merge_by_day_junta_urls_do_mesmo_caminho_no_mesmo_dia():
    rows = [
        {"sessions": 120, "_day": "d1", "raw_fields": {}},
        {"sessions": 30, "_day": "d1", "raw_fields": {}},
        {"sessions": 50, "_day": "d2", "raw_fields": {}},
    ]
    merged = cs._merge_by_day(rows)
    assert merged["sessions"] == 200 and merged["days"] == 2


def test_page_opportunities_aponta_seo_conteudo_e_conversao():
    notes = cs.page_opportunities(
        [
            {"path": "/lupas", "sessions": 80, "quickback_pct": 25, "whatsapp_clicks": 0,
             "search": {"clicks": 1, "impressions": 400}},
        ]
    )
    kinds = {n["kind"] for n in notes}
    assert kinds == {"seo", "conteudo", "conversao"}


def test_toque_vindo_de_ia_vira_plataforma_ia():
    touch = kommo_tracking.touch_from_session({"utm_source": "chatgpt.com", "ai_source": "chatgpt"})
    assert touch["platform"] == "ia"
    so_referrer = kommo_tracking.touch_from_session({"ai_source": "perplexity"})
    assert so_referrer["platform"] == "ia" and so_referrer["key"]
