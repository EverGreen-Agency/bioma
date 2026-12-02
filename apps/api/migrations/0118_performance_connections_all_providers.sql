-- Atualiza a constraint de providers em `performance_connections` para incluir
-- `instagram_organic` e demais conectores adicionados após a migração 0041.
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
      'hubspot'
    )
  );
