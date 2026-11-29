-- Feedback humano sobre classificações da Laya AI para curadoria e fine-tuning RLCD.
create table if not exists kommo_classification_feedback (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id) on delete cascade,
  lead_id bigint not null,
  field_key text not null,
  predicted_values jsonb not null default '[]'::jsonb,
  predicted_confidence double precision,
  predicted_source text,
  corrected_values jsonb not null default '[]'::jsonb,
  is_false_positive boolean not null default false,
  transcript_excerpt text,
  note text,
  created_at timestamptz not null default now(),
  unique (organization_id, lead_id, field_key)
);

create index if not exists kommo_classification_feedback_org_idx
  on kommo_classification_feedback (organization_id, created_at desc);
