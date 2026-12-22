"""Counts for the stat cards above each table. One query per page."""

from app.repository.database import connect

QUERIES = {
    "tickets": """
        select count(*) filter (where status = 'escalated') as escalated,
               count(*) filter (where status = 'closed' and closed_at > now() - interval '7 days') as closed_week
        from tickets where kind = 'ticket'
    """,
    "enquiries": """
        select count(*) filter (where created_at > now() - interval '7 days') as week,
               count(*) filter (where kind = 'enquiry' and created_at > now() - interval '7 days'
                                and status in ('answered', 'closed')) as answered_week,
               count(*) filter (where kind = 'ticket' and created_at > now() - interval '7 days') as became_tickets,
               count(*) filter (where kind = 'enquiry' and closed_reason = 'expired'
                                and closed_at > now() - interval '7 days') as auto_closed
        from tickets
    """,
    "events": """
        select count(*) filter (where status = 'processed') as processed,
               count(*) filter (where status = 'skipped') as skipped,
               count(*) filter (where status = 'failed') as failed,
               (select max(created_at) from events) as last_email
        from events where created_at > now() - interval '7 days'
    """,
    "knowledge-base": """
        select count(*) as entries, count(distinct section) as sections,
               count(*) filter (where updated_at > now() - interval '30 days') as changed,
               max(updated_at) as last_change
        from knowledge_base
    """,
    "users": """
        select count(*) filter (where active) as active,
               count(*) filter (where active and role = 'admin') as admins,
               count(*) filter (where active and role = 'agent') as agents,
               count(*) filter (where not active) as inactive
        from users
    """,
    "audit": """
        select count(*) filter (where at >= date_trunc('day', now() at time zone 'Africa/Harare')
                                             at time zone 'Africa/Harare') as today,
               count(*) filter (where action = 'auth.login_failed' and at > now() - interval '7 days') as failed_logins,
               count(*) filter (where action not like 'auth.%%' and at > now() - interval '7 days') as changes,
               count(distinct actor_id) filter (where at > now() - interval '7 days') as people
        from audit_log
    """,
}


def counts(page: str) -> dict:
    with connect() as conn:
        return conn.execute(QUERIES[page]).fetchone()
