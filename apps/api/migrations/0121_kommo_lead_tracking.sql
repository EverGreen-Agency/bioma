-- Ponte de origem dos leads (site -> WhatsApp -> Kommo).
--
-- kommo_tracking_sessions: cada clique em um botão de WhatsApp do site gera um código
-- curto (REF) com as UTMs / click IDs da visita. O código vai no texto inicial do wa.me.
--
-- kommo_lead_attributions: resultado da leitura de origem de cada lead do Kommo
-- (REF encontrado na conversa, anúncio Click-to-WhatsApp da Meta, UTMs já preenchidas
-- pelo próprio Kommo ou nenhum sinal) e quais campos o Bioma gravou no lead.

create table if not exists kommo_tracking_sessions (
  organization_id uuid not null references organizations(id) on delete cascade,
  ref_code text not null,
  attribution jsonb not null default '{}'::jsonb,
  landing_page text,
  button text,
  created_at timestamptz not null default now(),
  matched_lead_id bigint,
  matched_at timestamptz,
  primary key (organization_id, ref_code)
);

create index if not exists idx_kommo_tracking_sessions_recent
  on kommo_tracking_sessions (organization_id, created_at desc);

create table if not exists kommo_lead_attributions (
  organization_id uuid not null references organizations(id) on delete cascade,
  lead_id bigint not null,
  method text not null,
  ref_code text,
  attribution jsonb not null default '{}'::jsonb,
  fields_written jsonb not null default '[]'::jsonb,
  signals jsonb not null default '[]'::jsonb,
  attempts integer not null default 1,
  error text,
  attributed_at timestamptz not null default now(),
  primary key (organization_id, lead_id)
);

create index if not exists idx_kommo_lead_attributions_recent
  on kommo_lead_attributions (organization_id, attributed_at desc);
