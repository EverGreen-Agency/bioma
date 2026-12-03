-- Configurações editoriais do BI Executivo por organização:
-- funis visíveis em Dados Reais, leituras manuais/curadas do período
-- e último relatório analítico gerado por IA.

create table if not exists kommo_portal_settings (
  organization_id uuid primary key references organizations(id) on delete cascade,
  hidden_pipeline_ids jsonb not null default '[]'::jsonb,
  insights_mode text not null default 'hybrid',
  manual_insights jsonb not null default '[]'::jsonb,
  latest_ai_report jsonb,
  updated_at timestamptz not null default now()
);
