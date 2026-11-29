-- Contatos internos adicionais cadastrados pela Operação EG
-- Permite que administradores adicionem nomes e números de telefone (ex: testes, novos colaboradores)
-- para expurgo do painel do BI e aplicação da tag UNIVET_INTERNO no Kommo CRM.

create table if not exists kommo_internal_contacts (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id) on delete cascade,
  name text not null,
  phone text not null,
  created_at timestamptz not null default now()
);

create index if not exists kommo_internal_contacts_org_idx
  on kommo_internal_contacts (organization_id);
