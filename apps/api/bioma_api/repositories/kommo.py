from uuid import UUID

from psycopg.types.json import Jsonb


def get_config_public(conn, organization_id: UUID):
    return conn.execute(
        "select subdomain, updated_at from kommo_integrations where organization_id = %s",
        (organization_id,),
    ).fetchone()


def get_integration(conn, organization_id: UUID):
    return conn.execute(
        """
        select id, organization_id, client_id, client_secret, access_token, refresh_token, subdomain
        from kommo_integrations
        where organization_id = %s
        """,
        (organization_id,),
    ).fetchone()


def list_integrations(conn):
    return conn.execute(
        """
        select id, organization_id, client_id, client_secret, access_token, refresh_token, subdomain
        from kommo_integrations
        """
    ).fetchall()


def upsert_integration(
    conn,
    organization_id: UUID,
    client_id: str,
    client_secret: str,
    access_token: str,
    subdomain: str,
) -> None:
    conn.execute(
        """
        insert into kommo_integrations (organization_id, client_id, client_secret, access_token, subdomain)
        values (%s, %s, %s, %s, %s)
        on conflict (organization_id) do update set
            client_id = excluded.client_id,
            client_secret = excluded.client_secret,
            access_token = excluded.access_token,
            subdomain = excluded.subdomain,
            updated_at = now()
        """,
        (organization_id, client_id, client_secret, access_token, subdomain),
    )


def update_tokens(conn, organization_id: UUID, access_token: str, refresh_token: str | None) -> None:
    conn.execute(
        """
        update kommo_integrations
        set access_token = %s,
            refresh_token = coalesce(%s, refresh_token),
            updated_at = now()
        where organization_id = %s
        """,
        (access_token, refresh_token, organization_id),
    )


def latest_metrics(conn, organization_id: UUID):
    return conn.execute(
        """
        select pipeline_id, pipeline_name, snapshot_date, total_leads, won_leads,
               lost_leads, active_leads, total_value, won_value
        from kommo_metrics_snapshots
        where organization_id = %s
          and snapshot_date = (
              select max(snapshot_date)
              from kommo_metrics_snapshots
              where organization_id = %s
          )
        order by pipeline_name asc
        """,
        (organization_id, organization_id),
    ).fetchall()


def upsert_crm_snapshot(
    conn,
    organization_id: UUID,
    subdomain: str,
    pipelines: list,
    leads: list,
    fetched_by: UUID,
) -> None:
    conn.execute(
        """
        insert into kommo_crm_snapshots (organization_id, subdomain, leads_count, pipelines, leads, fetched_by)
        values (%s, %s, %s, %s, %s, %s)
        on conflict (organization_id) do update set
            subdomain = excluded.subdomain,
            leads_count = excluded.leads_count,
            pipelines = excluded.pipelines,
            leads = excluded.leads,
            fetched_by = excluded.fetched_by,
            fetched_at = now()
        """,
        (organization_id, subdomain, len(leads), Jsonb(pipelines), Jsonb(leads), fetched_by),
    )


def get_crm_snapshot(conn, organization_id: UUID):
    return conn.execute(
        """
        select subdomain, leads_count, pipelines, leads, fetched_at
        from kommo_crm_snapshots
        where organization_id = %s
        """,
        (organization_id,),
    ).fetchone()


def update_snapshot_leads_status_price(
    conn,
    organization_id: UUID,
    updates: dict[int, tuple[int, int]],
) -> None:
    """Atualiza status_id e price no JSONB do snapshot para refletir vendas ganhas imediatas."""
    if not updates:
        return
    snap = conn.execute(
        "select leads from kommo_crm_snapshots where organization_id = %s",
        (organization_id,),
    ).fetchone()
    if not snap or not isinstance(snap.get("leads"), list):
        return
    changed = False
    new_leads = []
    for lead in snap["leads"]:
        lid = lead.get("id") if isinstance(lead, dict) else None
        if lid in updates:
            status_id, price = updates[lid]
            new_leads.append({**lead, "status_id": status_id, "price": price})
            changed = True
        else:
            new_leads.append(lead)
    if changed:
        conn.execute(
            "update kommo_crm_snapshots set leads = %s where organization_id = %s",
            (Jsonb(new_leads), organization_id),
        )


def update_snapshot_leads_segment(
    conn,
    organization_id: UUID,
    updates: dict[int, str | None],
) -> int:
    """Atualiza ou remove `dims['segmento']` no snapshot para refletir limpeza imediata sem ressincronizar tudo."""
    if not updates:
        return 0
    snap = conn.execute(
        "select leads from kommo_crm_snapshots where organization_id = %s",
        (organization_id,),
    ).fetchone()
    if not snap or not isinstance(snap.get("leads"), list):
        return 0
    touched = 0
    new_leads = []
    for lead in snap["leads"]:
        lid = lead.get("id") if isinstance(lead, dict) else None
        if lid in updates:
            dims = dict(lead.get("dims") or {})
            val = updates[lid]
            if val:
                dims["segmento"] = [val]
            else:
                dims.pop("segmento", None)
            new_leads.append({**lead, "dims": dims})
            touched += 1
        else:
            new_leads.append(lead)
    if touched:
        conn.execute(
            "update kommo_crm_snapshots set leads = %s where organization_id = %s",
            (Jsonb(new_leads), organization_id),
        )
    return touched


def cleanup_beauty_feedback(conn, organization_id: UUID) -> int:
    """Remove exemplos legados rotulados como Beauty do dataset de calibração."""
    cursor = conn.execute(
        """
        delete from kommo_classification_feedback
        where organization_id = %s
          and field_key = 'segmento'
          and (
            exists (select 1 from jsonb_array_elements_text(corrected_values) e where lower(e) = 'beauty')
            or exists (select 1 from jsonb_array_elements_text(predicted_values) e where lower(e) = 'beauty')
          )
        """,
        (organization_id,),
    )
    return getattr(cursor, "rowcount", 0)


def insert_dedup_run(conn, organization_id: UUID, requested_by: UUID, subdomain: str, report: dict):
    return conn.execute(
        """
        insert into kommo_dedup_runs
          (organization_id, requested_by, subdomain, contacts_scanned, clusters_count,
           duplicates_count, leads_to_reassign, report)
        values (%s, %s, %s, %s, %s, %s, %s, %s)
        returning id, created_at
        """,
        (
            organization_id,
            requested_by,
            subdomain,
            report.get("total_contacts_scanned", 0),
            report.get("duplicate_clusters_count", 0),
            report.get("total_duplicates_detected", 0),
            report.get("total_leads_to_reassign", 0),
            Jsonb(report),
        ),
    ).fetchone()


def list_dedup_runs(conn, organization_id: UUID, limit: int = 20):
    return conn.execute(
        """
        select run.id, run.subdomain, run.contacts_scanned, run.clusters_count, run.duplicates_count,
               run.leads_to_reassign, run.created_at, requester.display_name as requested_by_name
        from kommo_dedup_runs run
        left join users requester on requester.id = run.requested_by
        where run.organization_id = %s
        order by run.created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def get_dedup_run(conn, organization_id: UUID, run_id: UUID):
    return conn.execute(
        """
        select id, subdomain, contacts_scanned, clusters_count, duplicates_count,
               leads_to_reassign, report, created_at
        from kommo_dedup_runs
        where organization_id = %s and id = %s
        """,
        (organization_id, run_id),
    ).fetchone()


# --- Portal público por slug (painel v2 e portal EG) ---------------------------


def find_organization_by_slug(conn, slug: str):
    return conn.execute("select id, name, slug from organizations where slug = %s", (slug,)).fetchone()


def update_dedup_run_report(conn, run_id: UUID, report: dict, clusters_applied: int) -> None:
    conn.execute(
        "update kommo_dedup_runs set report = %s, clusters_applied = %s where id = %s",
        (Jsonb(report), clusters_applied, run_id),
    )


def latest_dedup_run(conn, organization_id: UUID):
    return conn.execute(
        """
        select id, subdomain, contacts_scanned, clusters_count, duplicates_count,
               leads_to_reassign, clusters_applied, created_at
        from kommo_dedup_runs
        where organization_id = %s
        order by created_at desc
        limit 1
        """,
        (organization_id,),
    ).fetchone()


def upsert_lead_classification(
    conn,
    organization_id: UUID,
    lead_id: int,
    status: str,
    engine: str,
    messages_count: int,
    fields: dict,
    fields_written: int,
    error: str | None,
    trigger: str,
) -> None:
    conn.execute(
        """
        insert into kommo_lead_classifications
          (organization_id, lead_id, status, engine, messages_count, fields, fields_written, error, trigger)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, lead_id) do update set
            status = excluded.status,
            engine = excluded.engine,
            messages_count = excluded.messages_count,
            fields = excluded.fields,
            fields_written = kommo_lead_classifications.fields_written + excluded.fields_written,
            error = excluded.error,
            trigger = excluded.trigger,
            classified_at = now()
        """,
        (organization_id, lead_id, status, engine, messages_count, Jsonb(fields), fields_written, error, trigger),
    )


def classified_lead_ids(conn, organization_id: UUID, include_simulated: bool) -> set[int]:
    """Leads que já saíram da fila. Um lead só simulado continua na fila de gravação."""
    rows = conn.execute(
        """
        select lead_id from kommo_lead_classifications
        where organization_id = %s and (%s or trigger <> 'simulacao')
        """,
        (organization_id, include_simulated),
    ).fetchall()
    return {row["lead_id"] for row in rows}


def get_lead_classification(conn, organization_id: UUID, lead_id: int):
    return conn.execute(
        "select classified_at, status, fields_written from kommo_lead_classifications where organization_id = %s and lead_id = %s",
        (organization_id, lead_id),
    ).fetchone()


def get_lead_classification_detail(conn, organization_id: UUID, lead_id: int):
    return conn.execute(
        """
        select lead_id, status, engine, messages_count, fields, fields_written, error, trigger, classified_at
        from kommo_lead_classifications
        where organization_id = %s and lead_id = %s
        """,
        (organization_id, lead_id),
    ).fetchone()


def update_lead_classification_applied(
    conn,
    organization_id: UUID,
    lead_id: int,
    fields: dict,
    fields_written: int,
) -> None:
    conn.execute(
        """
        update kommo_lead_classifications
        set status = 'gravado',
            fields = %s,
            fields_written = %s,
            classified_at = now()
        where organization_id = %s and lead_id = %s
        """,
        (Jsonb(fields), fields_written, organization_id, lead_id),
    )


def list_pending_suggested_lead_ids(
    conn,
    organization_id: UUID,
    limit: int,
    excluded_lead_ids: list[int] | None = None,
) -> list[int]:
    if excluded_lead_ids:
        rows = conn.execute(
            """
            select lead_id
            from kommo_lead_classifications
            where organization_id = %s
              and status in ('sugerido', 'classificado')
              and fields_written = 0
              and fields <> '{}'::jsonb
              and not (lead_id = any(%s))
            order by classified_at desc
            limit %s
            """,
            (organization_id, excluded_lead_ids, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            select lead_id
            from kommo_lead_classifications
            where organization_id = %s
              and status in ('sugerido', 'classificado')
              and fields_written = 0
              and fields <> '{}'::jsonb
            order by classified_at desc
            limit %s
            """,
            (organization_id, limit),
        ).fetchall()
    return [r["lead_id"] for r in rows]


def list_written_lead_ids(conn, organization_id: UUID, limit: int) -> list[int]:
    rows = conn.execute(
        """
        select lead_id
        from kommo_lead_classifications
        where organization_id = %s
          and (status = 'gravado' or fields_written > 0)
        order by classified_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()
    return [r["lead_id"] for r in rows]


def update_lead_classification_cleared(conn, organization_id: UUID, lead_id: int) -> None:
    conn.execute(
        """
        update kommo_lead_classifications
        set status = 'limpo',
            fields_written = 0,
            classified_at = now()
        where organization_id = %s and lead_id = %s
        """,
        (organization_id, lead_id),
    )


def delete_lead_classification(conn, organization_id: UUID, lead_id: int) -> int:
    cursor = conn.execute(
        "delete from kommo_lead_classifications where organization_id = %s and lead_id = %s",
        (organization_id, lead_id),
    )
    return getattr(cursor, "rowcount", 0)


def classification_summary(conn, organization_id: UUID, excluded_lead_ids: list[int] | None = None):
    if excluded_lead_ids:
        return conn.execute(
            """
            select count(*) as total,
                   count(*) filter (where trigger = 'simulacao') as simulated,
                   count(*) filter (where status in ('classificado', 'sugerido', 'gravado')) as classified,
                   count(*) filter (where status in ('sugerido', 'classificado') and fields_written = 0) as suggested,
                   count(*) filter (where status = 'gravado' or fields_written > 0) as written_leads,
                   count(*) filter (where status = 'aguardando_cliente') as waiting_customer,
                   count(*) filter (where status = 'sem_conversa') as without_conversation,
                   count(*) filter (where status = 'erro') as errors,
                   coalesce(sum(fields_written), 0) as fields_written,
                   max(classified_at) as last_at
            from kommo_lead_classifications
            where organization_id = %s and not (lead_id = any(%s))
            """,
            (organization_id, excluded_lead_ids),
        ).fetchone()
    return conn.execute(
        """
        select count(*) as total,
               count(*) filter (where trigger = 'simulacao') as simulated,
               count(*) filter (where status in ('classificado', 'sugerido', 'gravado')) as classified,
               count(*) filter (where status in ('sugerido', 'classificado') and fields_written = 0) as suggested,
               count(*) filter (where status = 'gravado' or fields_written > 0) as written_leads,
               count(*) filter (where status = 'aguardando_cliente') as waiting_customer,
               count(*) filter (where status = 'sem_conversa') as without_conversation,
               count(*) filter (where status = 'erro') as errors,
               coalesce(sum(fields_written), 0) as fields_written,
               max(classified_at) as last_at
        from kommo_lead_classifications
        where organization_id = %s
        """,
        (organization_id,),
    ).fetchone()


def list_lead_classifications(
    conn,
    organization_id: UUID,
    limit: int,
    offset: int,
    excluded_lead_ids: list[int] | None = None,
):
    if excluded_lead_ids:
        return conn.execute(
            """
            select lead_id, status, engine, messages_count, fields, fields_written, error, trigger, classified_at
            from kommo_lead_classifications
            where organization_id = %s and not (lead_id = any(%s))
            order by classified_at desc
            limit %s offset %s
            """,
            (organization_id, excluded_lead_ids, limit, offset),
        ).fetchall()
    return conn.execute(
        """
        select lead_id, status, engine, messages_count, fields, fields_written, error, trigger, classified_at
        from kommo_lead_classifications
        where organization_id = %s
        order by classified_at desc
        limit %s offset %s
        """,
        (organization_id, limit, offset),
    ).fetchall()


def list_all_lead_classifications(
    conn,
    organization_id: UUID,
    excluded_lead_ids: list[int] | None = None,
):
    """Lista todas as classificações da organização sem fatiamento SQL para filtro e ordenação estável por chegada."""
    if excluded_lead_ids:
        return conn.execute(
            """
            select lead_id, status, engine, messages_count, fields, fields_written, error, trigger, classified_at
            from kommo_lead_classifications
            where organization_id = %s and not (lead_id = any(%s))
            order by classified_at desc
            """,
            (organization_id, excluded_lead_ids),
        ).fetchall()
    return conn.execute(
        """
        select lead_id, status, engine, messages_count, fields, fields_written, error, trigger, classified_at
        from kommo_lead_classifications
        where organization_id = %s
        order by classified_at desc
        """,
        (organization_id,),
    ).fetchall()


def clear_lead_classifications(conn, organization_id: UUID) -> int:
    cursor = conn.execute(
        "delete from kommo_lead_classifications where organization_id = %s",
        (organization_id,),
    )
    return getattr(cursor, "rowcount", 0)



def get_webhook(conn, organization_id: UUID):
    return conn.execute(
        """
        select secret, kommo_webhook_id, destination, events, last_event_at, events_received, created_at
        from kommo_webhooks
        where organization_id = %s
        """,
        (organization_id,),
    ).fetchone()


def upsert_webhook(conn, organization_id: UUID, secret: str, kommo_webhook_id: int | None, destination: str, events: list[str]) -> None:
    conn.execute(
        """
        insert into kommo_webhooks (organization_id, secret, kommo_webhook_id, destination, events)
        values (%s, %s, %s, %s, %s)
        on conflict (organization_id) do update set
            secret = excluded.secret,
            kommo_webhook_id = excluded.kommo_webhook_id,
            destination = excluded.destination,
            events = excluded.events,
            created_at = now()
        """,
        (organization_id, secret, kommo_webhook_id, destination, events),
    )


def touch_webhook(conn, organization_id: UUID) -> None:
    conn.execute(
        "update kommo_webhooks set last_event_at = now(), events_received = events_received + 1 where organization_id = %s",
        (organization_id,),
    )


def get_media_transcriptions(conn, organization_id: UUID, message_keys: list[str]) -> dict[str, dict]:
    if not message_keys:
        return {}
    rows = conn.execute(
        """
        select message_key, media_kind, extracted_text, status
        from kommo_media_transcriptions
        where organization_id = %s
          and message_key = any(%s)
          and status in ('ok', 'skipped')
        """,
        (organization_id, message_keys),
    ).fetchall()
    return {row["message_key"]: dict(row) for row in rows}


def upsert_media_transcription(
    conn,
    organization_id: UUID,
    message_key: str,
    lead_id: int,
    media_kind: str,
    mime_type: str | None,
    file_name: str | None,
    extracted_text: str | None,
    status: str,
    error: str | None = None,
) -> None:
    conn.execute(
        """
        insert into kommo_media_transcriptions (
            organization_id, message_key, lead_id, media_kind, mime_type,
            file_name, extracted_text, status, error
        )
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, message_key) do update set
            media_kind = excluded.media_kind,
            mime_type = excluded.mime_type,
            file_name = excluded.file_name,
            extracted_text = excluded.extracted_text,
            status = excluded.status,
            error = excluded.error,
            created_at = now()
        """,
        (organization_id, message_key, lead_id, media_kind, mime_type, file_name, extracted_text, status, error),
    )


def upsert_classification_feedback(
    conn,
    organization_id: UUID,
    lead_id: int,
    field_key: str,
    predicted_values: list[str],
    predicted_confidence: float | None,
    predicted_source: str | None,
    corrected_values: list[str],
    is_false_positive: bool,
    transcript_excerpt: str | None,
    note: str | None,
) -> None:
    conn.execute(
        """
        insert into kommo_classification_feedback (
            organization_id, lead_id, field_key, predicted_values, predicted_confidence,
            predicted_source, corrected_values, is_false_positive, transcript_excerpt, note
        )
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, lead_id, field_key) do update set
            predicted_values = excluded.predicted_values,
            predicted_confidence = excluded.predicted_confidence,
            predicted_source = excluded.predicted_source,
            corrected_values = excluded.corrected_values,
            is_false_positive = excluded.is_false_positive,
            transcript_excerpt = coalesce(excluded.transcript_excerpt, kommo_classification_feedback.transcript_excerpt),
            note = excluded.note,
            created_at = now()
        """,
        (
            organization_id,
            lead_id,
            field_key,
            Jsonb(predicted_values),
            predicted_confidence,
            predicted_source,
            Jsonb(corrected_values),
            is_false_positive,
            transcript_excerpt,
            note,
        ),
    )


def update_lead_classification_fields(
    conn,
    organization_id: UUID,
    lead_id: int,
    fields: dict,
    new_status: str | None = None,
) -> None:
    if new_status is not None:
        conn.execute(
            """
            update kommo_lead_classifications
            set fields = %s, status = %s
            where organization_id = %s and lead_id = %s
            """,
            (Jsonb(fields), new_status, organization_id, lead_id),
        )
    else:
        conn.execute(
            """
            update kommo_lead_classifications
            set fields = %s
            where organization_id = %s and lead_id = %s
            """,
            (Jsonb(fields), organization_id, lead_id),
        )


def count_classification_feedback(
    conn,
    organization_id: UUID,
    excluded_lead_ids: list[int] | None = None,
) -> int:
    if excluded_lead_ids:
        row = conn.execute(
            "select count(*) as total from kommo_classification_feedback where organization_id = %s and not (lead_id = any(%s))",
            (organization_id, excluded_lead_ids),
        ).fetchone()
    else:
        row = conn.execute(
            "select count(*) as total from kommo_classification_feedback where organization_id = %s",
            (organization_id,),
        ).fetchone()
    return int(row["total"]) if row else 0


def insert_positive_classification_feedback_if_absent(
    conn,
    organization_id: UUID,
    lead_id: int,
    field_key: str,
    predicted_values: list[str],
    predicted_confidence: float | None,
    predicted_source: str | None,
    approved_values: list[str],
    transcript_excerpt: str | None,
    note: str = "aprovado_no_painel",
) -> bool:
    """Registra aprovação positiva no dataset RLCD apenas se não houver feedback/correção anterior."""
    cursor = conn.execute(
        """
        insert into kommo_classification_feedback (
            organization_id, lead_id, field_key, predicted_values, predicted_confidence,
            predicted_source, corrected_values, is_false_positive, transcript_excerpt, note
        )
        values (%s, %s, %s, %s, %s, %s, %s, false, %s, %s)
        on conflict (organization_id, lead_id, field_key) do nothing
        """,
        (
            organization_id,
            lead_id,
            field_key,
            Jsonb(predicted_values),
            predicted_confidence,
            predicted_source,
            Jsonb(approved_values),
            transcript_excerpt,
            note,
        ),
    )
    return getattr(cursor, "rowcount", 0) > 0


def count_classification_feedback_by_field(conn, organization_id: UUID) -> dict[str, int]:
    rows = conn.execute(
        """
        select field_key, count(*) as total
        from kommo_classification_feedback
        where organization_id = %s
          and coalesce(length(trim(transcript_excerpt)), 0) > 0
        group by field_key
        """,
        (organization_id,),
    ).fetchall()
    return {str(r["field_key"]): int(r["total"]) for r in rows}


def list_classification_feedback(
    conn,
    organization_id: UUID,
    limit: int = 5000,
    excluded_lead_ids: list[int] | None = None,
):
    if excluded_lead_ids:
        return conn.execute(
            """
            select id, lead_id, field_key, predicted_values, predicted_confidence,
                   predicted_source, corrected_values, is_false_positive, transcript_excerpt, note, created_at
            from kommo_classification_feedback
            where organization_id = %s and not (lead_id = any(%s))
            order by created_at desc
            limit %s
            """,
            (organization_id, excluded_lead_ids, limit),
        ).fetchall()
    return conn.execute(
        """
        select id, lead_id, field_key, predicted_values, predicted_confidence,
               predicted_source, corrected_values, is_false_positive, transcript_excerpt, note, created_at
        from kommo_classification_feedback
        where organization_id = %s
        order by created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def get_portal_settings(conn, organization_id: UUID) -> dict | None:
    try:
        return conn.execute(
            """
            select hidden_pipeline_ids, insights_mode, manual_insights, latest_ai_report, updated_at
            from kommo_portal_settings
            where organization_id = %s
            """,
            (organization_id,),
        ).fetchone()
    except Exception:
        return None


def upsert_portal_settings(
    conn,
    organization_id: UUID,
    *,
    hidden_pipeline_ids: list[int],
    insights_mode: str,
    manual_insights: list[dict],
) -> dict:
    return conn.execute(
        """
        insert into kommo_portal_settings (
            organization_id, hidden_pipeline_ids, insights_mode, manual_insights, updated_at
        )
        values (%s, %s, %s, %s, now())
        on conflict (organization_id) do update set
            hidden_pipeline_ids = excluded.hidden_pipeline_ids,
            insights_mode = excluded.insights_mode,
            manual_insights = excluded.manual_insights,
            updated_at = now()
        returning hidden_pipeline_ids, insights_mode, manual_insights, latest_ai_report, updated_at
        """,
        (organization_id, Jsonb(hidden_pipeline_ids), insights_mode, Jsonb(manual_insights)),
    ).fetchone()


def save_portal_ai_report(conn, organization_id: UUID, report: dict) -> dict:
    return conn.execute(
        """
        insert into kommo_portal_settings (
            organization_id, latest_ai_report, updated_at
        )
        values (%s, %s, now())
        on conflict (organization_id) do update set
            latest_ai_report = excluded.latest_ai_report,
            updated_at = now()
        returning hidden_pipeline_ids, insights_mode, manual_insights, latest_ai_report, updated_at
        """,
        (organization_id, Jsonb(report)),
    ).fetchone()


def get_background_job(conn, organization_id: UUID, job_name: str) -> dict | None:
    try:
        row = conn.execute(
            """
            select background_jobs -> %s as job
            from kommo_portal_settings
            where organization_id = %s
            """,
            (job_name, organization_id),
        ).fetchone()
    except Exception:
        return None
    if not row:
        return None
    job = row.get("job") if isinstance(row, dict) else None
    return dict(job) if isinstance(job, dict) else None


def upsert_background_job(conn, organization_id: UUID, job_name: str, payload: dict) -> dict:
    row = conn.execute(
        """
        insert into kommo_portal_settings (organization_id, background_jobs, updated_at)
        values (%s, jsonb_build_object(%s::text, %s), now())
        on conflict (organization_id) do update set
            background_jobs = coalesce(kommo_portal_settings.background_jobs, '{}'::jsonb)
                || jsonb_build_object(%s::text, %s),
            updated_at = now()
        returning background_jobs -> %s as job
        """,
        (organization_id, job_name, Jsonb(payload), job_name, Jsonb(payload), job_name),
    ).fetchone()
    job = row.get("job") if isinstance(row, dict) else None
    return dict(job) if isinstance(job, dict) else dict(payload)
