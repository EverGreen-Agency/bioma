-- Cache de transcrição/descrição de mídias enviadas por clientes no Kommo
-- (áudios, fotos e vídeos curtos) usadas na classificação pela Laya AI.

create table if not exists kommo_media_transcriptions (
  organization_id uuid not null references organizations(id) on delete cascade,
  message_key text not null,
  lead_id bigint not null,
  media_kind text not null,
  mime_type text,
  file_name text,
  extracted_text text,
  status text not null default 'ok',
  error text,
  created_at timestamptz not null default now(),
  primary key (organization_id, message_key)
);

create index if not exists kommo_media_transcriptions_lead_idx
  on kommo_media_transcriptions (organization_id, lead_id);
