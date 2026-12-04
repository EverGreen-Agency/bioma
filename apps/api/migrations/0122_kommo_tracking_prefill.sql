-- Texto que o site pré-preencheu no WhatsApp (sem o código invisível). Usado para
-- desempatar o casamento por horário quando há mais de um clique na mesma janela.
alter table kommo_tracking_sessions add column if not exists prefill_text text;

create index if not exists idx_kommo_tracking_sessions_unmatched
  on kommo_tracking_sessions (organization_id, created_at)
  where matched_lead_id is null;
