-- Histórico de toques, modelo de atribuição e fila de conversões para as plataformas.
--
-- kommo_lead_touchpoints: cada anúncio/campanha distinto observado num lead. O Kommo
-- sobrescreve (às vezes só em parte) os campos de Estatística quando o mesmo contato
-- clica em outro anúncio; aqui nada se perde e o BI escolhe primeiro ou último toque.
--
-- kommo_tracking_settings: modelo de atribuição do BI, etapas que contam como "lead
-- qualificado" e destinos das conversões (Google Ads via Data Manager, Meta via CAPI).
--
-- ad_conversion_events: fila de conversões (lead qualificado / venda) a devolver para
-- Google e Meta. O worker envia; o painel mostra status e exporta CSV do Google.

create table if not exists kommo_lead_touchpoints (
  organization_id uuid not null references organizations(id) on delete cascade,
  lead_id bigint not null,
  touch_key text not null,
  platform text not null,
  source text not null,
  campaign_id text,
  campaign_name text,
  adset_id text,
  ad_id text,
  utm jsonb not null default '{}'::jsonb,
  click_ids jsonb not null default '{}'::jsonb,
  observed_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  primary key (organization_id, lead_id, touch_key)
);

create index if not exists idx_kommo_lead_touchpoints_lead_time
  on kommo_lead_touchpoints (organization_id, lead_id, observed_at);

create table if not exists kommo_tracking_settings (
  organization_id uuid primary key references organizations(id) on delete cascade,
  attribution_model text not null default 'first_touch',
  qualified_status_ids jsonb not null default '[]'::jsonb,
  google_conversions jsonb not null default '{}'::jsonb,
  meta_conversions jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

create table if not exists ad_conversion_events (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id) on delete cascade,
  lead_id bigint not null,
  platform text not null,
  event_name text not null,
  transaction_id text not null,
  event_time timestamptz not null,
  value numeric(14, 2),
  currency text not null default 'BRL',
  click_ids jsonb not null default '{}'::jsonb,
  user_data jsonb not null default '{}'::jsonb,
  context jsonb not null default '{}'::jsonb,
  status text not null default 'pendente',
  attempts integer not null default 0,
  last_error text,
  response jsonb,
  sent_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, platform, event_name, lead_id)
);

create index if not exists idx_ad_conversion_events_pending
  on ad_conversion_events (status, platform)
  where status in ('pendente', 'erro');

-- Navegador do clique no site: exigido pela Meta para eventos de origem "website".
alter table kommo_tracking_sessions add column if not exists client_user_agent text;
