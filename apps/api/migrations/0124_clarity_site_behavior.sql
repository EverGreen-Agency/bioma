-- Microsoft Clarity: comportamento no site (rolagem, tempo de engajamento, cliques de
-- raiva/mortos, voltas rápidas) por página, canal, origem e dispositivo.
--
-- A Data Export API do Clarity só devolve os últimos 1 a 3 dias e aceita 10 chamadas por
-- dia por projeto. Não há histórico para buscar depois: o worker guarda um retrato por dia
-- (resposta bruta, por conjunto de dimensões) e o Bioma monta a série a partir daqui.

alter table performance_connections drop constraint if exists performance_connections_provider_check;
alter table performance_connections
  add constraint performance_connections_provider_check
  check (
    provider in (
      'google_ads',
      'ga4',
      'search_console',
      'gtm',
      'meta_ads',
      'linkedin_ads',
      'openai_ads',
      'instagram_organic',
      'google_business_profile',
      'google_adsense',
      'youtube_organic',
      'tiktok_organic',
      'tiktok_ads',
      'linkedin_organic',
      'rd_station_crm',
      'hubspot',
      'clarity'
    )
  );

create table if not exists workspace_clarity_snapshots (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references workspaces(id) on delete cascade,
  client_id uuid references clients(id) on delete cascade,
  project_id text not null,
  captured_on date not null,
  dimension_set text not null,
  num_of_days integer not null default 1,
  payload jsonb not null,
  created_at timestamptz not null default now(),
  unique (workspace_id, captured_on, dimension_set)
);

create index if not exists idx_workspace_clarity_snapshots_recent
  on workspace_clarity_snapshots (workspace_id, captured_on desc);
