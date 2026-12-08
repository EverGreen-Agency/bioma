-- Estado persistido de jobs em segundo plano por organização no Portal EG
-- (ex.: reavaliação de regras no servidor retomável entre sessões/restarts).

alter table kommo_portal_settings
  add column if not exists background_jobs jsonb not null default '{}'::jsonb;
