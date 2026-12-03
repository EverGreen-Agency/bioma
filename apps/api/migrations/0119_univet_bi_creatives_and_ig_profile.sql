-- Tabelas para criativos de mídia paga (Google Ads + Meta Ads) e resumo de perfil do Instagram Orgânico.
-- Usadas no painel executivo Univet (/portal/univet/v2) e sincronizadas pelo bioma-worker.

create table if not exists workspace_ad_creatives (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references workspaces(id) on delete cascade,
  client_id uuid references clients(id) on delete cascade,
  platform text not null,
  ad_id text not null,
  ad_name text not null,
  campaign_id text,
  campaign_name text,
  format text not null default 'imagem',
  status text,
  headline text,
  body text,
  thumbnail_url text,
  impressions bigint not null default 0,
  clicks bigint not null default 0,
  spend_cents bigint not null default 0,
  conversions integer not null default 0,
  leads integer not null default 0,
  revenue_cents bigint not null default 0,
  date_from date,
  date_to date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (workspace_id, platform, ad_id)
);

create index if not exists idx_workspace_ad_creatives_workspace_spend
  on workspace_ad_creatives (workspace_id, spend_cents desc);

create table if not exists workspace_instagram_account_snapshots (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references workspaces(id) on delete cascade,
  client_id uuid references clients(id) on delete cascade,
  ig_account_id text not null,
  username text,
  followers_count integer,
  media_count integer,
  profile_views_30d integer,
  website_clicks_30d integer,
  fetched_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (workspace_id, ig_account_id)
);
