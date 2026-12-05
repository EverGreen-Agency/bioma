-- Token da Meta Conversions API por organização (criptografado via Fernet).
-- Mantém credenciais específicas de cada cliente no banco em vez de variável global do worker.
alter table kommo_tracking_settings
  add column if not exists meta_capi_token_encrypted text;
