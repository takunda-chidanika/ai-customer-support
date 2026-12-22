"""Notifications for the bell, worked out from tickets, messages and events (no queue)."""

from app.repository.database import connect

WINDOW_DAYS = 14


ITEMS = """
with items as (
  select 'escalation' as kind,
         'Escalated: ' || coalesce(nullif(subject, ''), '(no subject)') as title,
         coalesce(nullif(customer_email, ''), customer_phone) || coalesce(' - proposed: ' || proposed_action, '') as detail,
         '/tickets/' || id as link,
         updated_at as at
  from tickets where status = 'escalated'
  union all
  select 'assigned',
         'Assigned to you: #' || id || ' ' || coalesce(nullif(subject, ''), '(no subject)'),
         coalesce(nullif(customer_email, ''), customer_phone),
         '/tickets/' || id,
         assigned_at
  from tickets where status = 'escalated' and assigned_to = %(uid)s and assigned_at is not null
  union all
  select 'customer-reply',
         'Customer replied: ' || coalesce(nullif(t.subject, ''), '(no subject)'),
         coalesce(nullif(t.customer_email, ''), t.customer_phone)
           || case when t.assigned_to = %(uid)s then ' (assigned to you)' else '' end,
         '/tickets/' || t.id,
         m.created_at
  from messages m join tickets t on t.id = m.ticket_id
  where m.direction = 'in' and t.status in ('escalated', 'closed')
    and m.created_at > (select min(created_at) from messages f
                        where f.ticket_id = t.id and f.direction = 'in')
  union all
  select 'failed',
         'An email failed to process',
         coalesce(error, 'Unknown error') || ' (attempt ' || attempts || ')',
         '/events',
         coalesce(processed_at, created_at)
  from events where status = 'failed'
), recent as (
  select *, (%(seen)s::timestamptz is null or at > %(seen)s::timestamptz) as unread
  from items where at >= now() - make_interval(days => %(days)s)
)
"""


def list_for_user(user_id: int, limit: int = 20) -> dict:
    with connect() as conn:
        seen = conn.execute(
            "select notifications_seen_at from users where id = %s", (user_id,)
        ).fetchone()["notifications_seen_at"]
        params = {"seen": seen, "days": WINDOW_DAYS, "limit": limit, "uid": user_id}
        items = conn.execute(ITEMS + "select * from recent order by at desc limit %(limit)s", params).fetchall()
        unread = conn.execute(ITEMS + "select count(*) as n from recent where unread", params).fetchone()["n"]
    return {"unread_count": unread, "items": items, "seen_at": seen}


def mark_seen(user_id: int) -> None:
    with connect() as conn:
        conn.execute("update users set notifications_seen_at = now() where id = %s", (user_id,))
