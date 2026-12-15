-- Breakdowns de audiência de mídia paga (Google Ads + Meta Ads): desempenho por estado (UF) e demografia (idade e gênero).
-- Alimenta o BI executivo e o Relatório de Marketing da Univet.

create table if not exists workspace_ads_audience_breakdowns (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references workspaces(id) on delete cascade,
  client_id uuid references clients(id) on delete cascade,
  platform text not null,
  window_days integer not null default 30,
  breakdown_type text not null,
  dimension_key text not null,
  dimension_label text not null,
  impressions bigint not null default 0,
  clicks bigint not null default 0,
  spend_cents bigint not null default 0,
  conversions integer not null default 0,
  leads integer not null default 0,
  date_from date,
  date_to date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (workspace_id, platform, window_days, breakdown_type, dimension_key)
);

create index if not exists idx_workspace_ads_audience_breakdowns_lookup
  on workspace_ads_audience_breakdowns (workspace_id, window_days, breakdown_type, spend_cents desc);
