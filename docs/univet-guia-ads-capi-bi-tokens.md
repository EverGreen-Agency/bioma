# Univet Loupes: Guia Auditado de Meta CAPI, Google Ads, Kommo CRM, Site (`site_univet_loupes`) e Tokens do BI

**Última revisão (fontes primárias):** 2026-12-01  
**Fontes verificadas:** Documentação oficial do Kommo (`kommo.com`), Meta Developers (`developers.facebook.com`, Graph API `v26.0`/`v27.0`) e auditoria direta do código de `c:\Users\Lenovo\Desktop\EG\site_univet_loupes\site\src`.

---

## 1. Correção Importante: Onde e Como Conectar no Kommo (Docs Oficiais)

> [!IMPORTANT]
> **Não existe** menu `Configurações → Marketing e captura de leads → Anúncios e atribuição` no Kommo. Todas as integrações de anúncios (**Meta CAPI**, **Meta Ads**, **Google Ads** e **Google Analytics**) são conectadas **diretamente pelos cards `+ Conectar` / `+ Adicionar` dentro de `Pipelines → Automatize`** (ou via `Segmentos` / `Salesbot`).

### Por que `Leads de Entrada` tem menos opções que `Venda Ganha` no `Automatize`?
- Na **`Etapa de Leads de Entrada`** (Incoming Leads), o Kommo limita os gatilhos à triagem/mídia (`Robô de vendas`, `Agente de IA`, `Meta CAPI`, `Meta Ads`, `Google Ads`, `Google Analytics`, `Tarefa`, `Webhook`, `Mudar etapa`, `Alterar usuário`).
- Nas **etapas seguintes do funil** (`01`..`08` e `Venda Ganha`), o Kommo libera também ações sobre leads já ativos (`Crie um lead`, `Enviar e-mail`, `Editar tags`, `Tarefas concluídas`, `Gerar formulário`, `Alterar campo`, `Deletar arquivos`).

---

## 2. O Que Cada Integração Nativa do Kommo Faz de Verdade (e Limites Oficiais)

| Card no `Automatize` | O que realmente faz (Doc Oficial Kommo) | Limitação crítica que você precisa saber |
|---|---|---|
| **`Meta CAPI (+ Conectar)`** | Envia eventos de conversão (`Qualified Lead`, `Purchase`, etc.) de volta à Meta via API de Conversões ao entrar numa etapa ou via Salesbot. O Dataset/Pixel é associado automaticamente pela Meta. | **1.** Para WhatsApp, **só dispara para leads vindos de anúncios Click-to-WhatsApp / Click-to-Message** (chat iniciado a partir de anúncio Meta). **Não cobre** leads que vieram do site (`univetloupes.com.br`) e clicaram no botão `wa.me`!<br>**2.** Para `Purchase`, exige valor preenchido no campo **`Venda` (`price`)** + **Moeda configurada** (*Configurações → Configurações do espaço de trabalho → Geral*), senão a Meta rejeita com erro `2804010`.<br>**3.** Nunca dispare o mesmo evento tanto na etapa do pipeline quanto no Salesbot (evita duplicidade).<br>**4.** Latência normal: até 30 min para entrega e até 24h para aparecer no Events Manager. |
| **`Meta Ads (+ Conectar)`** | Adiciona o lead em um **Público Personalizado (Custom Audience)** ao entrar na etapa e remove automaticamente ao sair. | **Não é CAPI de conversão.** Serve apenas para retargeting/exclusão de públicos (requer Business Manager, termos de Custom Audience aceitos e plano Pro+). |
| **`Google Ads (+ Conectar)`** | Adiciona/remove o lead em uma lista de **Customer Match** do Google Ads por etapa do funil. | **1. Não envia Offline Conversion Import (`gclid` + valor da venda).**<br>**2.** O Google exige **90 dias de conta + mais de US$ 50.000 de gasto vitalício** para liberar Customer Match completo. |
| **`Google Analytics (+ Adicionar)`** | Envia eventos de progressão de etapa do pipeline do Kommo para o **GA4** (e lê dados de GA4 de formulários compatíveis). | Só casa sessão web se o lead carregar `client_id` / dados de sessão do site. Para conversões offline com valor faturado do Nomus, o envio server-side (GA4 Measurement Protocol / Google Ads API) via Bioma/n8n é o caminho confiável. |

---

## 3. Como Configurar no Kommo Agora (`Univet Loupes | Inbound`)

### 3.1 Meta CAPI (para anúncios Click-to-WhatsApp / Instagram Direct)
1. Acesse **`Pipelines → Univet Loupes | Inbound → Automatize`**.
2. Nas etapas **`06 Representante`** *(encaminhado a representante externo)* **e** **`08 Aguardando visita SP`** *(encaminhado aos representantes internos de SP)*:
   - Clique em **`+ Adicionar gatilho` → `Meta CAPI` → `+ Conectar`** e autorize a Business Manager da Univet (selecionando Página, Instagram e WhatsApp Business).
   - Selecione o evento **`Qualified Lead`**.
   - **Condição obrigatória:** `Tags NÃO contém UNIVET_INTERNO` **E** `Tags NÃO contém TESTE_EG`.
   - *(O `07 Aguardando visita na região` pode ficar de fora se você quiser otimizar o Meta só para praças com atendimento imediato; e nunca adicione Meta CAPI em `05 Pós-Venda`.)*
3. Na etapa **`Venda Ganha`**:
   - Clique em **`+ Adicionar gatilho` → `Meta CAPI`**.
   - Selecione o evento **`Purchase`**.
   - **Condição obrigatória:** `Tags NÃO contém UNIVET_INTERNO` **E** `Tags NÃO contém TESTE_EG` **E** `Venda (price) > 0`.
   - Confirme antes em **Configurações → Configurações do espaço de trabalho → Geral** que a moeda está definida como **`BRL` (R$)**.

### 3.2 `Segmentos`: Manual vs. Automatizado (Qual escolher?)
Pela documentação oficial do Kommo, ambos têm filtros dinâmicos (os leads entram/saem conforme atendem as regras), mas a diferença está na **execução de ações**:

- **Manual** *(planos Advanced, Pro, Enterprise)*: apenas salva o filtro dinâmico, **sem ações automáticas**. Você usa para disparos pontuais ou para subir listas sob demanda.
- **Automatizado** *(planos Pro, Enterprise — limite de 10 por usuário)*: tem a aba **Ações**, que **sincroniza em tempo real** com **Meta Ads / Google Ads / Salesbot** assim que um lead entra ou sai do segmento.

**Qual escolher para a Univet:**
1. **`Automatizado` → Exclusão de Verba (Meta Ads):**
   - Condição: `Tags contém UNIVET_INTERNO` **OU** `Tags contém TESTE_EG` **OU** `Etapa = 05 Pós-Venda` **OU** `Etapa = Venda Ganha`.
   - Ação ao entrar: adicionar ao público de exclusão no Meta Ads (excluir esse público em todas as campanhas de captação).
2. **`Automatizado` → Retargeting Quente (Meta Ads):**
   - Condição: `Etapa = 03 Clientes em dúvida` **OU** `Etapa = 04 Repescagem` (e `Tags ≠ UNIVET_INTERNO, TESTE_EG`).
   - Ação ao entrar: adicionar ao público de retargeting (anúncios de prova social/professores). Quando o lead sair dessas etapas (avançar para `06`/`07`/`08`, `Venda Ganha` ou `Perdida`), o Kommo remove automaticamente.
3. **`Manual` → Lookalike de Compradores (Meta Ads):**
   - Condição: `Etapa = Venda Ganha` **E** `Tipo de atendimento = Venda nova` (e `Tags ≠ UNIVET_INTERNO, TESTE_EG`).
   - Uso: atualizar/enviar manualmente para o Meta Ads gerar **Público Semelhante (1% a 3% Brasil)**.

*(Atenção segundo a doc do Kommo: cuidado ao editar filtros de um segmento `Automatizado` já ativo, pois alterar condições pode disparar ações de entrada/saída em massa imediatamente.)*

---

## 4. Auditoria Real do Site (`Desktop\EG\site_univet_loupes`) e Alterações Propostas

### O que o site JÁ tem pronto (`site/src/`)
- **Meta Pixel + Meta CAPI Server-Side com deduplicação (`event_id`)**: já implementados em `site/src/lib/analytics.ts`, `site/src/lib/meta-capi.ts` (`v26.0`, válido em 2026 — atual é `v26.0`/`v27.0`) e `site/src/app/api/meta/events/route.ts`, cobrindo `ViewContent`, `Contact` (`click_whatsapp`) e `Lead` (`generate_lead`).
- **Google Ads Conversions (`gtag`)**: já configurado com `AW-18455953838` e labels separados para formulário (`generate_lead`) e WhatsApp (`click_whatsapp`).
- **Captura parcial de UTMs/Click IDs**: `site/src/lib/utm.ts` já captura `utm_*`, `gclid` e `fbclid` nas Landing Pages (`/lp/*`).

### 6 Gaps Reais Encontrados no Código (e Ações Propostas em Ordem de Prioridade)

| # | Prioridade | Arquivo no `site_univet_loupes` | Problema Encontrado no Código | Alteração Proposta |
|---|---|---|---|---|
| **1** | **P0 (Crítico)** | `site/src/actions/sendContact.ts` e `site/src/actions/sendLandingLead.ts` | Os formulários **só enviam e-mail pelo Resend** (`comercial@univetloupes.com.br`). **Não criam o lead no Kommo CRM** — então `gclid`, `fbclid`, `_fbc`, `_fbp` e `utm_*` morrem no e-mail e nunca chegam no funil nem na triangulação Nomus! | Ao validar o formulário no servidor, além do Resend, disparar um `POST` server-side para a API do Kommo (ou webhook n8n/Bioma) criando **Contato + Lead** no funil `Univet Loupes \| Inbound` já populando os campos `UF`, `Cidade`, `Origem = Site`, `utm_*`, `gclid`, `fbclid`, `gbraid`, `wbraid`, `_fbc` e `_fbp`. |
| **2** | **P0 (Crítico)** | `site/src/lib/utm.ts` + `site/src/components/analytics/AnalyticsScripts.tsx` | **a)** `utm.ts` salva só em `sessionStorage` (apaga ao fechar a aba).<br>**b)** Não captura `gbraid`/`wbraid` (iOS Google Ads) nem gera/salva `_fbc`/`_fbp`.<br>**c)** `captureCampaignParams()` só é chamado nas `/lp/*`, **não** globalmente na Home/páginas de produto! | Persistir em **`localStorage` + cookie (90 dias)** (mantendo primeiro toque ou último toque não-vazio), incluir `gbraid`, `wbraid`, `_fbc`, `_fbp`, e chamar `captureCampaignParams()` globalmente dentro do `useEffect` de `AnalyticsScripts.tsx` na entrada de qualquer página. |
| **3** | **P1 (Alto)** | `site/src/components/home/ContactFormSection.tsx` + `site/src/actions/sendContact.ts` | O formulário da Home ("Agende uma demonstração") **não chama `captureCampaignParams()`** nem envia `utm_*`/`gclid`/`fbclid`/`_fbc`/`_fbp` para o backend nem para o `trackEvent`. | Injetar `captureCampaignParams()` + cookies `_fbc`/`_fbp` no `FormData` antes de chamar `sendContactForm` (igual já existe em `LandingLeadForm.tsx`) e repassar para o Kommo + `trackEvent`. |
| **4** | **P1 (Alto)** | `site/src/lib/analytics.ts` + `ContactFormSection.tsx` + `LandingLeadForm.tsx` | **Falta Enhanced Conversions for Leads (EC4L) no Google Ads:** o site envia `user_data` (telefone/nome/cidade/UF) para o Meta CAPI, mas **não envia `gtag('set', 'user_data', ...)`** antes do `sendGoogleAdsConversion`. | Adicionar `gtag('set', 'user_data', { phone_number: '+55...', address: { city, region, country: 'BR' }, email })` antes de `sendGoogleAdsConversion(GOOGLE_ADS_LEAD_LABEL)` e considerar campo opcional de `email` nos formulários (aumenta drasticamente a taxa de match no Google EC4L e Meta CAPI). |
| **5** | **P1 (Alto)** | `site/src/components/analytics/AnalyticsScripts.tsx` (linha 98) | O script `gtag.js` tem a condição `{primaryGtagId && !gtmId && ...}`. Se você configurar `NEXT_PUBLIC_GTM_ID`, o site **para de carregar `gtag('config', 'AW-18455953838')`**, o que quebra silenciosamente `sendGoogleAdsConversion()` caso as tags de Google Ads não estejam replicadas dentro do GTM. | Decidir uma fonte única de verdade: ou manter `gtag.js` sempre carregado para `AW-18455953838` (removendo `!gtmId` para Google Ads e não duplicar no GTM), ou mover 100% dos disparos de conversão Google Ads para dentro do GTM via `dataLayer.push` sem depender de `window.gtag`. |
| **6** | **P2 (Médio)** | `site/src/components/WhatsAppButton.tsx`, `Footer.tsx`, `contato/page.tsx`, `AssistenciaClient.tsx` | Links `wa.me/5511997863652` têm texto fixo (`Olá! Gostaria de mais informações.`) sem contexto da página/campanha — quando cai no Kommo, a Laya e o BI não sabem se veio do Google Ads, Meta Ads ou SEO. | Criar um helper único `buildTrackedWhatsAppUrl(baseMessage, placement)` que lê os parâmetros salvos (`utm_source`/`utm_campaign`/`pathname`) e gera uma mensagem natural contextual (ou código curto de sessão/ref vinculado a um endpoint leve no Bioma que guarda `ref → gclid/fbclid/utm` para conciliar na chegada do webhook do Kommo!). |

---

## 5. Como Fecha o Ciclo Completo de Vendas Reais (Nomus → Kommo → Meta & Google)

Como o Meta CAPI nativo do Kommo só cobre **Click-to-WhatsApp** e o Google Ads nativo do Kommo só cobre **Customer Match**, o ciclo completo de atribuição com **valor real faturado** fecha assim:

1. **Leads de Click-to-WhatsApp (Meta):** Kommo `Meta CAPI` dispara `Qualified Lead` na etapa `06 Representante` (ou `07`/`08`) e `Purchase` na etapa `Venda Ganha` (assim que o Bioma gravar o `price` real do Nomus no lead).
2. **Leads de Site / Google Ads / Meta tráfego para site:**
   - Site captura `gclid`/`gbraid`/`fbclid`/`_fbc`/`_fbp`/`utm_*` e cria o lead no Kommo (Alterações #1 a #6 acima).
   - Quando a triangulação **Nomus ↔ Kommo** for validada no Bioma:
     - Bioma atualiza `lead.price` e confirma `Venda Ganha` no Kommo;
     - Bioma dispara **Meta CAPI `Purchase`** server-side com `event_id = "nomus_{codigo_pedido}"` (evita duplicidade com o Kommo!) e valor real em `BRL`;
     - Bioma dispara **Google Ads Offline Conversion Import** (`gclid`/`gbraid` + fallback **EC4L** via hash SHA-256 de telefone/e-mail) com valor real em `BRL`.

---

## 6. Checklist de Tokens e IDs para Completar o BI Univet

| Plataforma | Variável / Campo | Onde Obter | Onde Configurar |
|---|---|---|---|
| **Meta Ads (Leitura BI)** | `META_ADS_ACCESS_TOKEN` | Business Manager → Usuários do Sistema → Gerar Token (`ads_read`, `read_insights`) | Railway (Worker `.env`) |
| **Meta Ads (Conta)** | `meta_ads_id` (`act_...`) | URL do Gerenciador de Anúncios (`act=123456...`) | Bioma → `/portal/univet/eg` |
| **Meta CAPI (Site + Bioma)** | `META_CAPI_ACCESS_TOKEN` + `META_DATASET_ID` (`1002748186187301`) | Events Manager → Configurações do Dataset → Gerar token de acesso | Vercel (`site_univet_loupes`) + Railway (Worker) |
| **Instagram Orgânico** | `INSTAGRAM_ACCESS_TOKEN` + `IG Business ID` | BM → Contas do Instagram + Token (`instagram_basic`, `instagram_manage_insights`) | Railway (Worker `.env`) |
| **Google Ads (Agência)** | `GOOGLE_ADS_DEVELOPER_TOKEN` + `GOOGLE_ADS_LOGIN_CUSTOMER_ID` | MCC EverGreen → Central de APIs + ID da MCC | Railway (Worker `.env`) |
| **Google Service Account** | `GOOGLE_SERVICE_ACCOUNT_JSON` | GCP Console → IAM → Contas de Serviço → Chave JSON | Railway (Worker `.env`) |
| **Google Ads (Univet)** | `google_ads_id` (`123-456-7890`) | Topo do Google Ads da Univet (vínculo MCC EverGreen) | Bioma → `/portal/univet/eg` |
| **Google Analytics 4** | `Property ID` | GA4 → Administrador → Detalhes da Propriedade (Leitor p/ Service Account) | Bioma → Integrações → Univet → GA4 |
| **Search Console** | `Propriedade` (`sc-domain:...`) | Search Console → Usuários e permissões (Service Account) | Bioma → Integrações → Univet → Search Console |
| **Google Tag Manager** | `Container ID` (`GTM-XXXXXXX`) | GTM → Administrador → Leitura para Service Account | Bioma → Integrações → Univet → GTM |
| **Nomus ERP** | URL base + Chave REST | Nomus → Configuração Geral → Chave REST | Railway (API `.env`) |
| **Kommo CRM** | `subdomain` + Long-Lived Token | `univetloupes` + Token de longa duração | Bioma → `/portal/univet/eg` |
| **Laya AI (Classificador)** | `DECISION_MODEL_API_KEY` + `DECISION_MODEL_NAME=laya-multilingual` | Painel TypeSafe / Servidor Laya | Railway (API `.env`) |
| **Transcrição de Mídia** | `GEMINI_API_KEY` | Google AI Studio | Railway (API `.env`) |
