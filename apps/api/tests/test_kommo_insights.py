"""Painel de dados reais do Kommo (`bioma_api.kommo_insights`).

Fixam as duas regras que dão sentido ao painel: nenhum dado pessoal sobrevive à
compactação, e os números do recorte batem com os leads que caem na janela.
"""

from bioma_api.kommo_insights import (
    LOST_STATUS_ID,
    WON_STATUS_ID,
    build_dashboard,
    compact_lead,
    compact_pipelines,
)

DAY = 86400
NOW = 1_800_000_000.0

PIPELINES = compact_pipelines(
    [
        {
            "id": 1,
            "name": "Inbound",
            "is_main": True,
            "_embedded": {
                "statuses": [
                    {"id": 143, "name": "Venda perdida", "sort": 30},
                    {"id": 10, "name": "Primeiro atendimento", "sort": 10},
                    {"id": 142, "name": "Venda ganha", "sort": 20},
                ]
            },
        }
    ]
)


def raw_lead(lead_id, days_ago, status_id=10, price=0, fields=None, loss=None):
    lead = {
        "id": lead_id,
        "name": "Dr. Fulano de Tal",
        "created_at": int(NOW - days_ago * DAY),
        "updated_at": int(NOW - days_ago * DAY + 60),
        "closed_at": None,
        "pipeline_id": 1,
        "status_id": status_id,
        "price": price,
        "custom_fields_values": [
            {"field_name": name, "values": [{"value": v} for v in values]} for name, values in (fields or {}).items()
        ],
        "_embedded": {"loss_reason": [{"name": loss}] if loss else []},
    }
    return compact_lead(lead)


def test_compact_lead_descarta_dado_pessoal_e_normaliza_campos():
    lead = raw_lead(
        1,
        3,
        fields={
            "Origem do lead": ["Google Ads"],
            "Produto de Interesse": ["Galileana", "Fotóforo"],
            "UF": ["SP"],
            "utm_source": ["google"],
            "Data da visita/agendamento": [1799999999],
            "Resumo do atendimento": ["Ligou pedindo preço, CPF 000.000.000-00"],
            "Cidade": ["Campinas"],
        },
    )
    assert "name" not in lead
    assert lead["dims"] == {"origem": ["Google Ads"], "produto": ["Galileana", "Fotóforo"], "uf": ["SP"]}
    assert lead["utm"] == {"source": "google"}
    assert lead["has_visit"] is True
    assert "CPF" not in str(lead)


def test_recorte_por_periodo_e_periodo_anterior():
    leads = [raw_lead(i, days) for i, days in enumerate([1, 10, 29, 40, 55, 200])]
    dashboard = build_dashboard(leads, PIPELINES, 30, NOW)
    assert dashboard["totals"]["leads"] == 3
    assert dashboard["totals"]["leads_previous"] == 2
    assert dashboard["totals"]["leads_all_time"] == 6
    assert sum(bucket["leads"] for bucket in dashboard["timeline"]) == 3

    tudo = build_dashboard(leads, PIPELINES, 0, NOW)
    assert tudo["totals"]["leads"] == 6
    assert tudo["totals"]["leads_previous"] is None
    assert sum(bucket["leads"] for bucket in tudo["timeline"]) == 6


def test_funil_ordena_etapas_e_separa_ganho_e_perdido():
    leads = [
        raw_lead(1, 2),
        raw_lead(2, 2, status_id=WON_STATUS_ID, price=18000),
        raw_lead(3, 2, status_id=LOST_STATUS_ID, loss="Preço"),
        raw_lead(4, 2, price=9000),
    ]
    dashboard = build_dashboard(leads, PIPELINES, 30, NOW)
    stages = dashboard["pipelines"][0]["stages"]
    assert [stage["name"] for stage in stages] == ["Primeiro atendimento", "Venda ganha", "Venda perdida"]
    assert [stage["kind"] for stage in stages] == ["open", "won", "lost"]
    assert [stage["count"] for stage in stages] == [2, 1, 1]
    totals = dashboard["totals"]
    assert (totals["open"], totals["won"], totals["lost"]) == (2, 1, 1)
    assert totals["won_value"] == 18000
    assert totals["open_value"] == 9000
    assert dashboard["loss_reasons"] == [{"label": "Preço", "count": 1, "share": 1.0}]


def test_qualidade_mede_preenchimento_sobre_o_recorte():
    leads = [
        raw_lead(1, 1, fields={"Segmento": ["Dental"], "UF": ["SP"]}),
        raw_lead(2, 1, fields={"Segmento": ["Medical"]}),
        raw_lead(3, 1),
        raw_lead(4, 1, price=500),
    ]
    dashboard = build_dashboard(leads, PIPELINES, 30, NOW)
    quality = {row["key"]: row for row in dashboard["quality"]}
    assert (quality["segmento"]["filled"], quality["segmento"]["total"]) == (2, 4)
    assert quality["uf"]["filled"] == 1
    assert quality["valor"]["filled"] == 1
    assert quality["utm"]["filled"] == 0
    segmento = next(d for d in dashboard["dimensions"] if d["key"] == "segmento")
    assert {item["label"]: item["share"] for item in segmento["items"]} == {"Dental": 0.5, "Medical": 0.5}


def test_sem_leads_devolve_painel_vazio_sem_quebrar():
    dashboard = build_dashboard([], PIPELINES, 90, NOW)
    assert dashboard["totals"]["leads"] == 0
    assert dashboard["timeline"] == []
    assert dashboard["totals"]["last_lead_at"] is None
    assert dashboard["pipelines"][0]["leads"] == 0


def test_exclui_contatos_internos_e_tags_de_teste_do_dashboard():
    from bioma_api.univet_internal_contacts import match_internal_contact

    # Telefones da planilha da Bruna com e sem 9º dígito
    assert match_internal_contact(["+55 11 95038-2748"])["name"] == "BRUNO LUPAS"
    assert match_internal_contact(["31 99672-3305"])["name"] == "CARLOS"
    assert match_internal_contact(["4792320266"])["name"] == "PAULO"
    assert match_internal_contact(["11 99999-0000"]) is None

    interno_planilha = compact_lead(
        {
            "id": 101,
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": WON_STATUS_ID,
            "price": 15000,
            "_embedded": {
                "contacts": [{"custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "+55 11 92050-8321"}]}]}],
                "tags": [],
            },
        }
    )
    interno_tag = compact_lead(
        {
            "id": 102,
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": 10,
            "price": 0,
            "_embedded": {"tags": [{"name": "UNIVET_INTERNO"}]},
        }
    )
    teste_tag = compact_lead(
        {
            "id": 103,
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": 10,
            "price": 0,
            "_embedded": {"tags": [{"name": "TESTE_EG"}]},
        }
    )
    cliente_real = raw_lead(104, 1, status_id=WON_STATUS_ID, price=12000)

    dashboard = build_dashboard([interno_planilha, interno_tag, teste_tag, cliente_real], PIPELINES, 30, NOW)
    assert dashboard["totals"]["leads"] == 1
    assert dashboard["totals"]["leads_all_time"] == 1
    assert dashboard["totals"]["won"] == 1
    assert dashboard["totals"]["won_value"] == 12000.0
    assert dashboard["totals"]["excluded_internal"] == 3


def test_match_internal_contact_com_contatos_customizados():
    from bioma_api.univet_internal_contacts import match_internal_contact

    # Número que não está na seed oficial
    assert match_internal_contact(["11 99999-1234"]) is None

    # Com contato customizado adicionado pela operação
    extras = [{"name": "Eduardo EG Teste", "phone": "11 99999-1234"}]
    hit = match_internal_contact(["+55 11 99999-1234"], extra_contacts=extras)
    assert hit is not None
    assert hit["name"] == "Eduardo EG Teste"


def test_compact_lead_extrai_empresa_contato_tags_e_exclui_teste_maia():
    lead_empresa = compact_lead(
        {
            "id": 201,
            "name": "Lead Clínica Sorriso",
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": WON_STATUS_ID,
            "price": 10000,
            "_embedded": {
                "contacts": [
                    {
                        "id": 10,
                        "name": "Maria Silva",
                        "custom_fields_values": [
                            {"field_code": "CPF", "values": [{"value": "123.456.789-01"}]},
                        ],
                        "_embedded": {"tags": [{"name": "VIP"}]},
                    }
                ],
                "companies": [
                    {
                        "id": 20,
                        "name": "Clinica Sorriso Belo Horizonte Ltda",
                        "custom_fields_values": [
                            {"field_code": "CNPJ", "values": [{"value": "12.345.678/0001-99"}]},
                        ],
                    }
                ],
            },
        }
    )
    assert "name" not in lead_empresa
    assert "12345678901" in lead_empresa["documents"]
    assert "12345678000199" in lead_empresa["documents"]
    assert "VIP" in lead_empresa["tags"]
    assert len(lead_empresa["name_hashes"]) >= 2

    lead_teste_maia = compact_lead(
        {
            "id": 202,
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": 10,
            "price": 0,
            "_embedded": {
                "contacts": [
                    {"id": 11, "_embedded": {"tags": [{"name": "TESTE_MAIA"}]}},
                ]
            },
        }
    )
    lead_custom_extra = compact_lead(
        {
            "id": 203,
            "created_at": int(NOW - DAY),
            "updated_at": int(NOW - DAY),
            "pipeline_id": 1,
            "status_id": 10,
            "price": 0,
            "_embedded": {
                "contacts": [{"custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "11 99999-1234"}]}]}]
            },
        }
    )
    extras = [{"name": "Eduardo EG Teste", "phone": "11 99999-1234"}]
    dashboard = build_dashboard([lead_empresa, lead_teste_maia, lead_custom_extra], PIPELINES, 30, NOW, extra_contacts=extras)
    assert dashboard["totals"]["leads"] == 1
    assert dashboard["totals"]["excluded_internal"] == 2


def test_has_excluded_tag_aceita_variantes_de_teste():
    from bioma_api.univet_internal_contacts import has_excluded_tag

    assert has_excluded_tag(["TESTE"])
    assert has_excluded_tag(["teste_suporte"])
    assert has_excluded_tag(["TESTE-QA"])
    assert has_excluded_tag(["Teste Maia"])
    assert not has_excluded_tag(["VIP", "Recompra"])


def test_since_ts_e_serie_mensal_e_semanal_com_marco_eg():
    from datetime import date, datetime, timedelta, timezone

    from bioma_api.services.kommo_portal import _build_monthly_and_weekly_series

    brt = timezone(timedelta(hours=-3))
    dec15 = datetime(2026, 12, 15, 15, 0, tzinfo=brt).timestamp()
    since_sep28 = datetime(2026, 9, 28, 0, 0, tzinfo=brt).timestamp()

    lead_oct = compact_lead(
        {
            "id": 301,
            "created_at": int(datetime(2026, 10, 20, 12, 0, tzinfo=brt).timestamp()),
            "updated_at": int(datetime(2026, 10, 20, 12, 0, tzinfo=brt).timestamp()),
            "pipeline_id": 1,
            "status_id": 10,
        }
    )
    lead_pre = compact_lead(
        {
            "id": 300,
            "created_at": int(datetime(2026, 9, 10, 12, 0, tzinfo=brt).timestamp()),
            "updated_at": int(datetime(2026, 9, 10, 12, 0, tzinfo=brt).timestamp()),
            "pipeline_id": 1,
            "status_id": 10,
        }
    )
    dash = build_dashboard([lead_pre, lead_oct], PIPELINES, 0, dec15, since_ts=since_sep28)
    assert dash["totals"]["leads"] == 1
    assert dash["timeline"][0]["start_ts"] == int(since_sep28)

    daily_media = [
        {"date": date(2026, 9, 20), "google_spend": 0.0, "meta_spend": 500.0, "impressions": 1000, "clicks": 50, "google_conv": 0.0, "meta_leads": 0},
        {"date": date(2026, 9, 29), "google_spend": 100.0, "meta_spend": 200.0, "impressions": 2000, "clicks": 100, "google_conv": 5.0, "meta_leads": 10},
        {"date": date(2026, 11, 10), "google_spend": 300.0, "meta_spend": 400.0, "impressions": 4000, "clicks": 200, "google_conv": 15.0, "meta_leads": 20},
        {"date": date(2026, 12, 10), "google_spend": 250.0, "meta_spend": 350.0, "impressions": 3000, "clicks": 180, "google_conv": 12.0, "meta_leads": 25},
    ]
    orders = [
        {"ts": datetime(2026, 10, 22, 10, 0, tzinfo=brt).timestamp(), "valor": 15000.0, "conciliated": True},
        {"ts": datetime(2026, 11, 15, 10, 0, tzinfo=brt).timestamp(), "valor": 22000.0, "conciliated": False},
    ]
    monthly, weekly = _build_monthly_and_weekly_series(
        [lead_pre, lead_oct],
        set(),
        orders,
        daily_media,
        since_date=date(2026, 9, 28),
        now_ts=dec15,
    )
    assert len(monthly) == 3
    assert monthly[0]["short_label"] == "Set/Out"
    assert monthly[0]["spend"] == 300.0
    assert monthly[0]["nomus_orders"] == 1
    assert monthly[1]["short_label"] == "Nov"
    assert monthly[1]["spend"] == 700.0
    assert monthly[2]["is_partial"] is True
    assert monthly[2]["ads_leads"] == 37

    start_weeks = [w for w in weekly if w["is_eg_start_week"]]
    assert len(start_weeks) == 1
    assert start_weeks[0]["key"] == "2026-09-28"
    assert weekly[0]["is_eg_operation"] is False
    assert weekly[0]["is_learning_phase"] is False
    assert weekly[0]["spend"] == 0.0
    assert any((not w["is_eg_operation"]) and w["spend"] == 500.0 for w in weekly)
    assert start_weeks[0]["is_learning_phase"] is True
    assert start_weeks[0]["leads_gen_spend"] == 300.0
    assert weekly[-1]["is_learning_phase"] is False


def test_classify_campaign_strategy_e_etiquetas():
    from datetime import date

    from bioma_api.services.kommo_portal import _classify_campaign_strategy

    s_learn, tag_learn = _classify_campaign_strategy(
        "[29/09] LEADS | COLD | EXPLORATION | BR",
        platform="meta_ads",
        leads=23,
        first_date=date(2026, 9, 29),
    )
    assert s_learn == "leads"
    assert "Curva inicial" in tag_learn

    s_leads, tag_leads = _classify_campaign_strategy(
        "02 | LEADS | COLD | WEBSITE | ICP DENTAL",
        platform="meta_ads",
        leads=230,
        first_date=date(2026, 10, 19),
    )
    assert s_leads == "leads"
    assert "19/10" in tag_leads

    s_reach_dez, tag_dez = _classify_campaign_strategy(
        "05 | TRAFFIC | IG GROWTH | BR |",
        platform="meta_ads",
        leads=0,
        first_date=date(2026, 11, 30),
    )
    assert s_reach_dez == "reach_eg"
    assert "Entrou em Nov" in tag_dez or "30/11" in tag_dez

    s_leg, tag_leg = _classify_campaign_strategy(
        "TABUSE",
        platform="meta_ads",
        leads=0,
        first_date=date(2026, 8, 15),
        last_date=date(2026, 12, 15),
    )
    assert s_leg == "legacy"
    assert "redução" in tag_leg




