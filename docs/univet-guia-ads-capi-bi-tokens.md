# Univet Loupes: Guia Definitivo de Meta CAPI, Google Ads (OCI/EC4L), Kommo (`LAB — Maia`), Sync Nomus ↔ Kommo e Tokens do BI

**Objetivo:** Fechar o ciclo completo de atribuição, retroalimentação de campanhas e integração de mídia no Bioma, combinando:
1. **Kommo CRM** (para anúncios de Click-to-WhatsApp, Instagram Direct e públicos dinâmicos de Segmentos);
2. **Site Univet / GTM** (para captura de `gclid`, `fbclid`, `_fbc`, `_fbp` e `utm_*`);
3. **Bioma + Nomus ERP** (para sincronizar o faturamento real do pedido ganho de volta para o Kommo e disparar conversões com valor real em `BRL` para Meta e Google Ads).

---

## 1. Arquitetura Ponta a Ponta (Fluxo Híbrido)

```mermaid
flowchart LR
    ADS["Meta Ads / Google Ads"] -->|Clique Site: gclid, fbclid, UTMs| SITE["Site Univet (GTM)"]
    ADS -->|Click-to-WhatsApp: CTWA_ID| WABA["WhatsApp Cloud API"]
    SITE -->|Form + Campos Ocultos| KOMMO["Kommo CRM"]
    WABA -->|Conversa + Tag BOT_INICIADO| KOMMO
    KOMMO -->|Etapa Qualificado / Visita| CAPI_MICRO["Micro-conversão: Meta CAPI (Kommo)"]
    KOMMO <-->|Triangulação determinística| BIOMA["Bioma Portal EG"]
    NOMUS["Nomus ERP (Pedido Faturado R$)"] -->|Valor real NF-e| BIOMA
    BIOMA -->|1. Atualiza lead.price no Kommo| KOMMO
    BIOMA -->|2. Envia Purchase BRL| META_CAPI["Meta Conversions API"]
    BIOMA -->|3. Envia OCI gclid + EC4L SHA-256| GOOGLE_ADS["Google Ads API"]
```

**Por que usar o modelo híbrido?**
- O **Meta CAPI nativo do Kommo** é imbatível para anúncios que caem direto no WhatsApp (`Click-to-WhatsApp` / `Instagram Direct`), pois já carrega o vínculo da conversa (`CTWA_ID`).
- Porém, o Kommo nativo **não enxerga o faturamento real do Nomus** e o card nativo de **Google Ads no Kommo** serve apenas para **Públicos (Customer Match)**, não para importar conversões offline por `gclid` com valor.
- Por isso, após a aprovação da triangulação **Nomus ↔ Kommo** no Bioma, o fluxo deve atualizar o campo `price` do lead no Kommo e disparar o evento `Purchase` / `Venda_Faturada` com o valor exato faturado.

---

## 2. Configurações Passo a Passo no Kommo CRM

### 2.1 Tela WhatsApp Business (`widget_page/whatsapp_cloud_api/hub/settings`) e Meta CAPI
No print da tela do WhatsApp Business:
1. No rodapé, clique em **Conecte o API de Conversões da Meta** (ou acesse **Configurações → Marketing e captura de leads → Anúncios e atribuição → Meta Conversions API**).
2. Conecte a mesma **Conta Business (BM)** onde estão o **Dataset/Pixel da Univet** e o **WABA (WhatsApp Business Account)**.
3. **O que NÃO se configura nessa tela:** API do Google Ads. A tela do WhatsApp Business é exclusiva de Meta + templates + bots. Para Google, só entra eventual rastreio de UTM via link.

### 2.2 Configuração do Funil `LAB — Maia` (para testar antes de levar ao `Univet Loupes | Inbound`)
Configure primeiro no funil **`LAB — Maia`** para validar com o seu número de teste (`TESTE_EG`) sem afetar o atendimento real:

1. **Tags de Controle (Configurações → Tags):**
   - `UNIVET_INTERNO` → Funcionários, Bruna, representantes (já mapeado no Bioma via lista dos 36 telefones).
   - `TESTE_EG` → Seu número pessoal de testes (permite testar o bot, mas o Bioma descarta do BI).
   - `BOT_INICIADO` → Evita que o menu inicial rode duas vezes no mesmo lead.

2. **Etapa de Entrada (`LAB — Maia`) → SalesBot de Triagem:**
   - Clique na etapa inicial → **Automatize → `+ Robô de vendas` (SalesBot)**:
   - **Condição de disparo (topo do gatilho):**
     - Executar **quando o lead entrar na etapa / mensagem recebida**;
     - **Condição obrigatória:** `Tags NÃO contém UNIVET_INTERNO` **E** `Tags NÃO contém BOT_INICIADO`. *(Obs.: não bloqueie `TESTE_EG` aqui para que você consiga testar!)*
   - **Bloco 1 do SalesBot:** Adicionar tag `BOT_INICIADO` imediatamente.
   - **Bloco 2 do SalesBot:** Menu de direcionamento (ex.: *1. Falar com consultor / equipe*, *2. Tirar dúvidas / catálogo com IA*).
   - **Bloco 3 (quando escolher IA):** Ação **`Lançar agente de IA`** (`+ Lançar agente de IA` no Automatize).
   - **Bloco 4 (quando escolher Humano):** Ação **`Parar agente de IA`** + criar tarefa para atendente.

3. **Etapa `Qualificado / Visita Agendada` (Micro-conversão):**
   - No **Automatize** da etapa → **`+ Conectar` Meta CAPI**:
     - Evento: **`Qualified Lead`** (ou `Lead`).
     - Condição: `Tags NÃO contém UNIVET_INTERNO` **E** `Tags NÃO contém TESTE_EG`.
     - Fonte: Dataset conectado ao WhatsApp Business.

4. **Etapa `Venda Ganha` (Macro-conversão para leads CTWA):**
   - No **Automatize** da etapa `Venda ganha` → **`+ Conectar` Meta CAPI**:
     - Evento: **`Purchase`**.
     - Valor: **campo `Preço` (`price`) do lead** + moeda **`BRL`**.
     - Condição: `Tags NÃO contém UNIVET_INTERNO` **E** `Tags NÃO contém TESTE_EG` **E** `Preço > 0`.
   - *Nota importante:* Como o Bioma/Nomus atualiza o `price` no Kommo após conciliar o pedido faturado, quando o card for movido para `Venda ganha` com o `price` preenchido (ou atualizado antes da movimentação), o CAPI já sobe com o valor real da NF-e.

### 2.3 Automatize: `Meta Ads` e `Google Ads` (Papel Exato)
Na tela do **Automatize** (Print 1):
- **`Meta Ads (+ Conectar)`:** Adiciona/remove o lead de um **Público Personalizado (Custom Audience)** ao entrar/sair da etapa. **Não é CAPI de conversão.**
- **`Google Ads (+ Conectar)`:** Adiciona/remove o lead de uma lista de **Customer Match** do Google Ads. **Não envia Offline Conversion Import (`gclid` + valor).** Exige que a conta Google Ads cumpra as políticas e histórico mínimo de gasto para Customer Match.

### 2.4 Função `Segmentos` (Beta) — 4 Receitas Prontas para a Univet
Acesse **Segmentos** no menu lateral esquerdo do Kommo (Print 2):
1. **Lookalike de Compradores Reais (Manual → Meta Ads):**
   - Filtro: `Etapa = Venda ganha` **E** `Tipo de atendimento = Venda nova` **E** `Tags ≠ UNIVET_INTERNO, TESTE_EG`.
   - Ação: Enviar para Meta Ads → Criar **Público Semelhante (1% a 3% Brasil)** dentro do Gerenciador de Anúncios.
2. **Exclusão de Verba Desperdiçada (Automatizado → Meta Ads & Google Ads):**
   - Filtro: `Tags contém UNIVET_INTERNO` **OU** `Tags contém TESTE_EG` **OU** `Etapa = Venda ganha`.
   - Ação: Sincronizar público e **excluir** esse público em todas as campanhas de captação (para não pagar clique de funcionário nem de quem já comprou).
3. **Recuperação de Orçamento / Abandono de Preço (Automatizado → Meta Ads):**
   - Filtro: `Solicitação inicial = Preço` **E** `Etapa em aberto há > 3 dias` **E** `Etapa ≠ Venda ganha / Perdido`.
   - Ação: Quando entra no segmento, exibe campanha de retargeting com prova social/depoimentos de cirurgiões; quando muda para Ganho/Perdido, sai do segmento automaticamente.
4. **Cross-sell de Fotóforo EOS (Manual → Meta Ads):**
   - Filtro: `Etapa = Venda ganha` **E** `Produto de interesse contém Galileana ou Prismática` **E** `Produto de interesse NÃO contém Fotóforo`.
   - Ação: Campanha exclusiva de iluminação frontal EOS para base já compradora.

---

## 3. Site Univet (GTM) + Google Ads (OCI & Enhanced Conversions for Leads)

Para cobrir 100% dos leads que vêm do Google Search/PMax e de formulários do site (onde o Kommo CAPI nativo de WhatsApp não alcança), siga estes **3 passos**:

### Passo 1 — Captura na Entrada (Site Univet via GTM)
1. **Campos customizados no Kommo (Configurações → Campos → Leads):**
   - Verificar/criar como `Texto`: `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, `gclid`, `fbclid`, `_fbc`, `_fbp`.
2. **Tag HTML Personalizada no GTM (Disparo: Todas as Páginas):**
   ```html
   <script>
   (function() {
     var params = new URLSearchParams(window.location.search);
     var keys = ['gclid', 'fbclid', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term'];
     keys.forEach(function(k) {
       var val = params.get(k);
       if (val) {
         localStorage.setItem('uv_' + k, val);
         document.cookie = 'uv_' + k + '=' + encodeURIComponent(val) + ';path=/;max-age=7776000;SameSite=Lax';
       }
     });
     if (params.get('fbclid') && !document.cookie.match(/(?:^|; )_fbc=/)) {
       var fbc = 'fb.1.' + Date.now() + '.' + params.get('fbclid');
       localStorage.setItem('uv__fbc', fbc);
     }
     var fbpMatch = document.cookie.match(/(?:^|; )_fbp=([^;]+)/);
     if (fbpMatch) localStorage.setItem('uv__fbp', decodeURIComponent(fbpMatch[1]));
   })();
   </script>
   ```
3. **Formulários do site:** Preencher campos ocultos (`gclid`, `fbclid`, `utm_source`, `utm_medium`, `utm_campaign`) lendo de `localStorage.getItem('uv_...')` antes do envio para o n8n/Kommo.
4. **Botões de WhatsApp do site:** Ao clicar, anexar discreto código de referência ou enviar o evento para o dataLayer / n8n associando o clique à sessão antes de abrir o `wa.me`.

### Passo 2 — Configuração no Google Ads (Conversões Offline)
1. No Google Ads, acesse **Metas → Conversões → Resumo → `+ Nova ação de conversão` → `Importação` → `CRMs, arquivos ou outras fontes de dados` → `Acompanhar conversões de cliques`**.
2. Crie **duas ações de conversão** (ambas em `BRL`):
   - `Univet_Visita_Agendada` (Conversão Secundária no início, ou Primária para dar tração; valor fixo simbólico ou 0).
   - `Univet_Venda_Faturada` (Conversão **Primária**, **Usar valores diferentes para cada conversão**, janela de clique de **90 dias**).
3. Em **Configurações de Conversões Otimizadas para Leads (Enhanced Conversions for Leads)**:
   - Ative **Conversões otimizadas para leads** usando **Google Tag Manager / Tag do Google** no site (capturando e-mail e telefone nos envios de formulário).
   - Assim, mesmo quando o `gclid` se perder (troca de dispositivo ou WhatsApp), o Google cruza pelo **hash SHA-256 do telefone E.164 e do e-mail**.

### Passo 3 — Disparo Server-Side (Bioma / n8n após Triangulação)
Quando a triangulação **Nomus ↔ Kommo** for validada e aprovada no Bioma:
1. **Sync de volta ao Kommo:** Atualizar `PATCH /api/v4/leads/{lead_id}` gravando `price = round(valor_faturado)` (e mover/confirmar etapa `Venda ganha` quando aplicável), mantendo o CRM alinhado com o ERP.
2. **Meta Conversions API (`POST https://graph.facebook.com/v21.0/{PIXEL_ID}/events`):**
   - `event_name`: `"Purchase"`
   - `event_id`: `"nomus_{codigo_pedido}"` *(garante deduplicação caso o Kommo também dispare!)*
   - `action_source`: `"system_generated"`
   - `user_data`: `em` (SHA-256), `ph` (E.164 `55119...` SHA-256), `fn`, `ln`, `fbc`, `fbp`
   - `custom_data`: `{"currency": "BRL", "value": 12500.00}`
3. **Google Ads API (`ConversionUploadService.UploadClickConversions`):**
   - `conversion_action`: `customers/{CUSTOMER_ID}/conversionActions/{ACTION_ID}`
   - `gclid`: se salvo no lead; caso ausente, `user_identifiers` com `hashed_email` e `hashed_phone_number` (SHA-256 E.164).
   - `conversion_date_time`, `conversion_value`, `currency_code: "BRL"`, `order_id: codigo_pedido`.

---

## 4. Checklist Completo de Tokens e IDs para Completar o BI Univet

Abaixo está tudo o que precisa ser preenchido para puxar 100% dos dados reais no Bioma (Painel v2 + Operação EG + Módulo de Performance):

| Plataforma | Variável / Campo | Onde Obter | Onde Configurar |
|---|---|---|---|
| **Meta Ads (Leitura BI)** | `META_ADS_ACCESS_TOKEN` | Business Manager → Usuários do Sistema → Gerar Token (`ads_read`, `read_insights`) | Railway (Worker `.env`) |
| **Meta Ads (Conta)** | `meta_ads_id` (`act_...`) | URL do Gerenciador de Anúncios (`act=123456...`) | Bioma → `/portal/univet/eg` ou Integrações |
| **Meta CAPI (Disparo)** | Pixel / Dataset ID + Token CAPI | Events Manager → Configurações do Dataset → Gerar token de acesso | Kommo (CAPI nativo) + Railway (Worker) |
| **Instagram Orgânico** | `INSTAGRAM_ACCESS_TOKEN` + `IG Business ID` | BM → Contas do Instagram (ID) + Token com `instagram_basic`, `instagram_manage_insights` | Railway (Worker `.env`) + Bioma UI |
| **Google Ads (Agência)** | `GOOGLE_ADS_DEVELOPER_TOKEN` + `GOOGLE_ADS_LOGIN_CUSTOMER_ID` | MCC EverGreen → Central de APIs (Developer Token) + ID da MCC (`111-222-3333`) | Railway (Worker `.env`) |
| **Google Service Account** | `GOOGLE_SERVICE_ACCOUNT_JSON` | GCP Console → IAM → Contas de Serviço → Chave JSON | Railway (Worker `.env`) |
| **Google Ads (Univet)** | `google_ads_id` (`123-456-7890`) | Topo do Google Ads da Univet (aceitar vínculo da MCC da EverGreen) | Bioma → `/portal/univet/eg` ou Integrações |
| **Google Analytics 4** | `Property ID` | GA4 → Administrador → Detalhes da Propriedade (dar acesso Leitor à Service Account) | Bioma → Integrações → Univet → GA4 |
| **Search Console** | `Propriedade` (`sc-domain:...`) | Search Console → Usuários e permissões (adicionar e-mail da Service Account) | Bioma → Integrações → Univet → Search Console |
| **Google Tag Manager** | `Container ID` (`GTM-XXXXXXX`) | GTM → Administrador → Acesso de leitura para Service Account | Bioma → Integrações → Univet → GTM |
| **Nomus ERP** | URL base + Chave REST | Nomus → Configuração Geral → Chave de acesso REST | Railway (API `.env`) |
| **Kommo CRM** | `subdomain` + Long-Lived Token | `univetloupes` + Token de longa duração da integração privada | Bioma → `/portal/univet/eg` |
| **Laya AI (Classificador)** | `DECISION_MODEL_API_KEY` + `DECISION_MODEL_NAME=laya-multilingual` | Painel TypeSafe / Servidor Laya compatível | Railway (API `.env`) |
| **Transcrição de Mídia** | `GEMINI_API_KEY` | Google AI Studio | Railway (API `.env`) |
