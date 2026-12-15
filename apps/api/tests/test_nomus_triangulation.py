"""Testes unitários para o motor de conciliação / triangulação determinística Nomus ERP <-> Kommo CRM."""

from typing import Any
from unittest.mock import patch

from bioma_api.services.nomus_service import (
    clean_document_digits,
    compute_nomus_analytics,
    index_kommo_leads,
    normalize_client_name,
    normalize_email_address,
    normalize_phone_match_keys,
    reconcile_order_with_kommo,
    resolve_marketing_channel_from_lead,
)


def test_clean_document_digits():
    assert clean_document_digits("065.439.429-67") == "06543942967"
    assert clean_document_digits("66.581.935/0001-17") == "66581935000117"
    assert clean_document_digits("12345") is None
    assert clean_document_digits(None) is None


def test_normalize_phone_match_keys():
    keys = normalize_phone_match_keys("+55 (43) 8406-0200")
    assert "4384060200" in keys
    assert "br_43_84060200" in keys
    assert "5543984060200" in keys

    # Celular com nono dígito pareia com chave sem o nono dígito
    keys_9d = normalize_phone_match_keys("+55 11 98234-1122")
    assert "br_11_82341122" in keys_9d


def test_normalize_email_address():
    assert normalize_email_address("  Paulo.Rossato@Outlook.com ") == "paulo.rossato@outlook.com"
    assert normalize_email_address("invalid-email") is None
    assert normalize_email_address(None) is None


def test_resolve_marketing_channel():
    lead_google = {
        "utm": {"source": "google", "campaign": "Search Loupes"},
        "dims": {"origem": ["Google Ads"]},
    }
    assert resolve_marketing_channel_from_lead(lead_google) == "Google Ads (Search Loupes)"

    lead_meta = {
        "utm": {"source": "facebook", "campaign": "Instagram Stories"},
        "dims": {"origem": ["Meta Ads"]},
    }
    assert resolve_marketing_channel_from_lead(lead_meta) == "Meta Ads (Instagram Stories)"

    lead_whats = {
        "utm": {},
        "dims": {"origem": ["WhatsApp Indicação"]},
    }
    assert resolve_marketing_channel_from_lead(lead_whats) == "WhatsApp (Indicação Direta)"


def test_reconciliation_waterfall_tiers():
    leads = [
        {
            "id": 101,
            "documents": ["06543942967"],
            "phones": ["4384060200"],
            "emails": ["paulo@exemplo.com"],
            "utm": {"source": "google", "campaign": "Search"},
            "dims": {"uf": ["PR"]},
            "created_at": 1700000000,
        },
        {
            "id": 102,
            "documents": [],
            "phones": ["11999887766"],
            "emails": ["vanessa@exemplo.com"],
            "utm": {"source": "meta", "campaign": "Reels"},
            "dims": {"uf": ["SP"]},
            "created_at": 1700000000,
        },
        {
            "id": 103,
            "documents": [],
            "phones": [],
            "emails": ["contato@faria.com"],
            "utm": {},
            "dims": {"uf": ["RJ"]},
            "created_at": 1700000000,
        },
        {
            "id": 104,
            "documents": [],
            "phones": [],
            "emails": [],
            "name": "Dr. Fernando Silveira",
            "utm": {},
            "dims": {"uf": ["MG"]},
            "status_id": 142,
            "created_at": 1700000000,
        },
    ]
    indices = index_kommo_leads(leads)

    # Tier 1: Match por Documento
    cli_doc = {"cpf": "065.439.429-67", "nome": "Paulo Rossato", "uf": "PR"}
    st, lid, origem, method = reconcile_order_with_kommo(cli_doc, indices, 1700100000)
    assert st == "conciliado"
    assert lid == 101
    assert method == "cpf_cnpj"
    assert "Google Ads" in origem

    # Tier 2: Match por Telefone
    cli_tel = {"telefone": "+55 11 99988-7766", "nome": "Outro Nome", "uf": "SP"}
    st, lid, origem, method = reconcile_order_with_kommo(cli_tel, indices, 1700100000)
    assert st == "conciliado"
    assert lid == 102
    assert method == "telefone"
    assert "Meta Ads" in origem

    # Tier 3: Match por E-mail
    cli_em = {"email": " Contato@Faria.com ", "nome": "Cliente Sem Tel", "uf": "RJ"}
    st, lid, origem, method = reconcile_order_with_kommo(cli_em, indices, 1700100000)
    assert st == "conciliado"
    assert lid == 103
    assert method == "email"

    # Tier 4: Match por Nome e UF
    cli_nome = {"nome": "Fernando Silveira", "uf": "MG"}
    st, lid, origem, method = reconcile_order_with_kommo(cli_nome, indices, 1700100000)
    assert st == "conciliado"
    assert lid == 104
    assert method == "nome_territorio"

    # Fallback: Sem correspondência -> Venda Direta ERP
    cli_avulso = {"nome": "Desconhecido Sem Match", "uf": "AM"}
    st, lid, origem, method = reconcile_order_with_kommo(cli_avulso, indices, 1700100000)
    assert st == "direto_erp"
    assert lid is None
    assert method == "direto_erp"
    assert origem == "Venda Direta / Representante"


def test_compute_nomus_analytics_integration():
    mock_data = {
        "pedidos": [
            {
                "id": 1,
                "codigoPedido": "PD 0001",
                "valorTotal": "16.800,00",
                "idPessoaCliente": 10,
                "idPessoaVendedor": 161,
                "dataEmissao": "10/11/2026 10:00:00",
                "itensPedido": [{"observacoes": "Lupa Ergo HD", "quantidade": 1, "valorUnitario": "16.800,00"}],
            },
            {
                "id": 2,
                "codigoPedido": "PD 0002",
                "valorTotal": "5.000,00",
                "idPessoaCliente": 20,
                "idPessoaVendedor": 161,
                "dataEmissao": "10/11/2026 11:00:00",
                "itensPedido": [{"observacoes": "Acessórios", "quantidade": 1, "valorUnitario": "5.000,00"}],
            },
            # Pedido de vendedor Safety (ID 140) deve ser expurgado
            {
                "id": 3,
                "codigoPedido": "PD 0003",
                "valorTotal": "50,00",
                "idPessoaCliente": 30,
                "idPessoaVendedor": 140,
                "dataEmissao": "10/11/2026 12:00:00",
                "itensPedido": [],
            },
        ],
        "representantes": [{"id": 161, "nome": "Bruno Loupes"}, {"id": 140, "nome": "Victor Safety"}],
        "vendedores": [],
        "clients_cache": {
            10: {"id": 10, "nome": "Paulo Rossato", "cpf": "065.439.429-67", "uf": "PR", "telefone": "+55 43 84060200"},
            20: {"id": 20, "nome": "Cliente Balcão", "uf": "SP"},
        },
    }

    leads = [
        {
            "id": 9999,
            "documents": ["06543942967"],
            "utm": {"source": "google", "campaign": "Search Loupes"},
            "created_at": 1700000000,
        }
    ]

    with patch("bioma_api.services.nomus_service.get_cached_nomus_data", return_value=mock_data):
        res = compute_nomus_analytics(days=0, leads=leads, exclude_safety=True)

        assert res["pedidos_count"] == 2  # O pedido do Victor Safety foi expurgado
        assert res["faturamento_total"] == 21800.0
        assert res["triangulation"]["conciliated_orders_count"] == 1
        assert res["triangulation"]["conciliated_revenue"] == 16800.0
        assert res["triangulation"]["direct_orders_count"] == 1
        assert res["triangulation"]["direct_revenue"] == 5000.0

        audited = res["audited_orders"]
        assert len(audited) == 2
        order_conciliated = next(o for o in audited if o["codigo_pedido"] == "PD 0001")
        assert order_conciliated["status_triangulacao"] == "conciliado"
        assert order_conciliated["lead_id"] == 9999
        assert order_conciliated["match_method"] == "cpf_cnpj"
        assert "Google Ads" in order_conciliated["origem_canal"]

        order_direct = next(o for o in audited if o["codigo_pedido"] == "PD 0002")
        assert order_direct["status_triangulacao"] == "direto_erp"
        assert order_direct["lead_id"] is None
        assert order_direct["match_method"] == "direto_erp"


def test_nomus_reconcilia_razao_social_via_hash_e_ignora_lead_interno():
    from bioma_api.kommo_insights import compact_lead

    lead_interno = compact_lead(
        {
            "id": 5001,
            "created_at": 1700000000,
            "updated_at": 1700000000,
            "custom_fields_values": [
                {"field_name": "UF", "values": [{"value": "SP"}]},
            ],
            "_embedded": {
                "tags": [{"name": "UNIVET_INTERNO"}],
                "companies": [{"custom_fields_values": [{"field_code": "CNPJ", "values": [{"value": "99.999.999/0001-99"}]}]}],
            },
        }
    )
    lead_pj = compact_lead(
        {
            "id": 5002,
            "name": "Lead PJ Atendimento",
            "created_at": 1700000000,
            "updated_at": 1700000000,
            "custom_fields_values": [{"field_name": "UF", "values": [{"value": "MG"}]}],
            "_embedded": {
                "companies": [{"name": "Clinica Sorriso Mineiro Ltda"}],
            },
        }
    )

    indices = index_kommo_leads([lead_interno, lead_pj])
    assert "99999999000199" not in indices["by_doc"]

    st, lid, _orig, method = reconcile_order_with_kommo(
        client={"nome": "Dr. Joao", "razaoSocial": "Clinica Sorriso Mineiro Ltda", "uf": "MG"},
        indices=indices,
        order_ts=1700100000,
    )
    assert st == "conciliado"
    assert lid == 5002
    assert method == "nome_territorio"


def test_reconcile_desempata_por_representante_e_expoe_conciliados_por_rep():
    leads = [
        {"id": 801, "name": "Cliente MG", "status_id": 142, "created_at": 1700000000, "dims": {"uf": ["MG"], "representante": ["Odontosul"]}, "utm": {"source": "meta"}},
        {"id": 802, "name": "Cliente MG", "status_id": 142, "created_at": 1699900000, "dims": {"uf": ["MG"], "representante": ["Kau / MG"]}, "utm": {"source": "google"}},
    ]
    indices = index_kommo_leads(leads)
    st, lid, origem, method = reconcile_order_with_kommo(
        client={"nome": "Cliente MG", "uf": "MG"},
        indices=indices,
        order_ts=1700500000,
        order_val=12000.0,
        vendedor_nome="KAU - DK REPRESENTACOES LTDA",
    )
    assert st == "conciliado"
    assert lid == 802
    assert method == "nome_territorio"
    assert "Google Ads" in origem

    # Sem match por documento, telefone, e-mail ou Nome+UF: não concilia apenas por UF
    st_no, lid_no, _orig_no, method_no = reconcile_order_with_kommo(
        client={"nome": "Elisa Guimaraes", "uf": "MG"},
        indices=indices,
        order_ts=1700500000,
        order_val=14000.0,
        vendedor_nome="KAU - DK REPRESENTACOES LTDA",
    )
    assert st_no == "direto_erp"
    assert lid_no is None
    assert method_no == "direto_erp"

    mock_data = {
        "pedidos": [
            {"id": 10, "codigoPedido": "PD 10", "valorTotal": "10.000,00", "idPessoaCliente": 1, "idPessoaVendedor": 200, "dataEmissao": "10/11/2026 10:00:00", "itensPedido": []},
            {"id": 11, "codigoPedido": "PD 11", "valorTotal": "4.000,00", "idPessoaCliente": 2, "idPessoaVendedor": 200, "dataEmissao": "10/11/2026 11:00:00", "itensPedido": []},
        ],
        "representantes": [{"id": 200, "nome": "KAU - DK REPRESENTACOES LTDA"}],
        "vendedores": [],
        "clients_cache": {
            1: {"id": 1, "nome": "Dra. Ana", "uf": "MG", "cpf": "52998224725"},
            2: {"id": 2, "nome": "Balcao MG", "uf": "SP"},
        },
    }
    with patch("bioma_api.services.nomus_service.get_cached_nomus_data", return_value=mock_data):
        res = compute_nomus_analytics(days=0, leads=[{"id": 901, "documents": ["52998224725"], "utm": {}, "created_at": 1700000000}])
        rep = res["reps"][0]
        assert rep["pedidos"] == 2
        assert rep["conciliated_pedidos"] == 1
        assert rep["direct_pedidos"] == 1
        assert rep["conciliated_faturamento"] == 10000.0


def test_compute_nomus_analytics_retorna_todos_pedidos_sem_limite_60():
    pedidos = [
        {
            "id": i,
            "codigoPedido": f"PD {i:03d}",
            "valorTotal": "1.000,00",
            "idPessoaCliente": i,
            "idPessoaVendedor": 0,
            "dataEmissao": "10/11/2026 10:00:00",
            "itensPedido": [],
        }
        for i in range(1, 66)
    ]
    clients = {i: {"id": i, "nome": f"Cliente {i}", "uf": "SP"} for i in range(1, 66)}
    mock_data = {
        "pedidos": pedidos,
        "representantes": [],
        "vendedores": [],
        "clients_cache": clients,
    }
    with patch("bioma_api.services.nomus_service.get_cached_nomus_data", return_value=mock_data):
        res = compute_nomus_analytics(days=0, leads=[])
        assert res["pedidos_count"] == 65
        assert len(res["audited_orders"]) == 65


def test_nomus_loupes_exclui_mayara_safety_laser_e_rateia_servico_fiscal_287():
    mock_data = {
        "pedidos": [
            # Pedido de Mayara Galhardo (Safety) -> deve ser excluído
            {
                "id": 100,
                "codigoPedido": "PD 0100",
                "valorTotal": "3.500,00",
                "idPessoaCliente": 1,
                "idPessoaVendedor": 500,
                "dataEmissao": "10/11/2026 10:00:00",
                "itensPedido": [{"idProduto": 900, "quantidade": 2, "valorUnitario": "1.750,00"}],
            },
            # Pedido Loupes com item fiscal 287 (90%) + lupa física 3177 (10%) + item laser (ignorado)
            {
                "id": 101,
                "codigoPedido": "PD 0101",
                "valorTotal": "16.000,00",
                "idPessoaCliente": 2,
                "idPessoaVendedor": 161,
                "dataEmissao": "10/11/2026 11:00:00",
                "itensPedido": [
                    {"idProduto": 3177, "quantidade": 1, "valorUnitario": "1.600,00"},
                    {"idProduto": 287, "quantidade": 1, "valorUnitario": "14.400,00"},
                ],
            },
            # Pedido apenas com óculos de proteção laser (Safety) sob vendedor comum -> produto excluído
            {
                "id": 102,
                "codigoPedido": "PD 0102",
                "valorTotal": "1.200,00",
                "idPessoaCliente": 3,
                "idPessoaVendedor": 161,
                "dataEmissao": "10/11/2026 12:00:00",
                "itensPedido": [
                    {"idProduto": 901, "quantidade": 1, "valorUnitario": "1.200,00"},
                ],
            },
        ],
        "representantes": [
            {"id": 500, "nome": "Mayara Galhardo"},
            {"id": 161, "nome": "Bruno Loupes"},
        ],
        "vendedores": [],
        "clients_cache": {
            1: {"id": 1, "nome": "Cliente Safety", "uf": "SP"},
            2: {"id": 2, "nome": "Dra. Clara", "uf": "SP"},
            3: {"id": 3, "nome": "Clinica Laser", "uf": "RJ"},
        },
        "products_cache": {
            287: "SERVIÇO DE PERSONALIZAÇÃO ÓPTICA",
            3177: "LUPA PRISMATICA FLIP-UP MODELO HEADGEAR GREEN 6.0X400",
            900: "OCULOS SEG UNIVET CA 41234",
            901: "OCULOS PROTECAO LASER DIODO 810NM",
        },
    }
    with patch("bioma_api.services.nomus_service.get_cached_nomus_data", return_value=mock_data):
        res = compute_nomus_analytics(days=0, leads=[], exclude_safety=True)
        # Mayara excluída; PD 0101 e PD 0102 ficam nos pedidos ou apenas Loupes (PD 0101)
        assert "Mayara Galhardo" not in res["orders_by_vendor"]
        labels = [p["label"] for p in res["top_products"]]
        assert "SERVIÇO DE PERSONALIZAÇÃO ÓPTICA" not in labels
        assert not any("LASER" in lbl.upper() or "SEG" in lbl.upper() for lbl in labels)
        prism = next((p for p in res["top_products"] if "Prismática" in p["label"]), None)
        assert prism is not None
        assert prism["valor_estimado"] == 16000.0
        assert prism["quantidade"] == 1





