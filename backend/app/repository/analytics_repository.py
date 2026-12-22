"""Aggregates for the analytics dashboard and the staff assistant. SQL does the counting."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.config.settings import settings
from app.repository.database import connect

# "Needed a person": escalated now, or closed by a colleague. A ticket auto-close closed after the
# assistant's answer (closed_reason 'expired') only needed a person if it was escalated on the way.
NEEDED_PERSON = ("(status = 'escalated' or (status = 'closed'"
                 " and (closed_reason is distinct from 'expired' or escalated_at is not null)))")
# Answered by the assistant alone: still answered, or answered then auto-closed, never escalated.
AI_ANSWERED = "(status = 'answered' or (closed_reason = 'expired' and escalated_at is null))"


def window_start(days: int) -> datetime:
    """Local midnight at the start of the window: today plus the days before it, whole days only,
    so the KPIs and every chart bucket count the same tickets."""
    today = datetime.now(ZoneInfo(settings.timezone)).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=days - 1)


def summary(days: int) -> dict:
    params = {"days": days, "tz": settings.timezone, "since": window_start(days)}
    with connect() as conn:
        kpis = conn.execute(
            f"""
            with window_tickets as (
              select * from tickets where created_at >= %(since)s
            ),
            human_replies as (
              select distinct ticket_id from messages where source in ('dashboard', 'gmail')
            ),
            first_response as (
              select t.id,
                     extract(epoch from min(o.created_at) - min(i.created_at)) / 60 as minutes
              from window_tickets t
              join messages i on i.ticket_id = t.id and i.direction = 'in'
              join messages o on o.ticket_id = t.id and o.direction = 'out'
              group by t.id
              having min(o.created_at) >= min(i.created_at)
            )
            select
              (select count(*) from window_tickets) as tickets,
              (select count(*) from window_tickets where kind = 'enquiry') as enquiries,
              (select count(*) from window_tickets where kind = 'ticket') as real_tickets,
              (select count(*) from events where created_at >= %(since)s
                 and status = 'processed') as emails_handled,
              (select count(*) from window_tickets t where {AI_ANSWERED}
                 and t.id not in (select ticket_id from human_replies)) as answered_by_ai,
              (select count(*) from window_tickets where {NEEDED_PERSON}) as needed_person,
              (select count(*) from tickets where status = 'escalated') as open_escalations,
              (select count(*) from tickets
                 where closed_at >= %(since)s) as closed,
              (select count(*) from events where created_at >= %(since)s
                 and status = 'failed') as failed_events,
              (select percentile_cont(0.5) within group (order by minutes)
                 from first_response) as median_first_response_minutes,
              (select percentile_cont(0.5) within group (
                 order by extract(epoch from closed_at - created_at) / 3600)
                 from tickets where closed_at >= %(since)s)
                as median_hours_to_close
            """,
            params,
        ).fetchone()

        daily = conn.execute(
            """
            with days as (
              select generate_series(
                (now() at time zone %(tz)s)::date - (%(days)s - 1),
                (now() at time zone %(tz)s)::date,
                interval '1 day')::date as day
            )
            select d.day,
                   count(t.id) filter (where t.status = 'answered') as answered,
                   count(t.id) filter (where t.status = 'escalated') as escalated,
                   count(t.id) filter (where t.status = 'closed') as closed,
                   count(t.id) filter (where t.status = 'open') as open
            from days d
            left join tickets t on (t.created_at at time zone %(tz)s)::date = d.day
            group by d.day order by d.day
            """,
            params,
        ).fetchall()

        hourly = conn.execute(
            """
            select h.hour, count(m.id) as emails
            from generate_series(0, 23) as h(hour)
            left join messages m
              on m.direction = 'in'
             and m.created_at >= %(since)s
             and extract(hour from m.created_at at time zone %(tz)s) = h.hour
            group by h.hour order by h.hour
            """,
            params,
        ).fetchall()

        def breakdown(column: str, where: str = "true") -> list[dict]:
            return conn.execute(
                f"""
                select coalesce({column}, 'none') as name, count(*) as value
                from tickets
                where created_at >= %(since)s and {where}
                group by 1 order by 2 desc, 1
                """,
                params,
            ).fetchall()

        events = conn.execute(
            """
            select status as name, count(*) as value from events
            where created_at >= %(since)s
            group by 1 order by 2 desc
            """,
            params,
        ).fetchall()

        top_customers = conn.execute(
            """
            select coalesce(nullif(customer_email, ''), customer_phone) as name, count(*) as value from tickets
            where created_at >= %(since)s
            group by 1 order by 2 desc, 1 limit 5
            """,
            params,
        ).fetchall()

        by_category = breakdown("category")
        by_status = breakdown("status")
        by_channel = breakdown("channel")
        proposed_actions = breakdown("proposed_action", "proposed_action is not null")

        needs_attention = conn.execute(
            """
            select id, subject, coalesce(nullif(customer_email, ''), customer_phone) as customer_email, category, proposed_action, updated_at,
                   round(extract(epoch from now() - updated_at) / 3600) as hours_waiting
            from tickets where status = 'escalated'
            order by updated_at limit 10
            """
        ).fetchall()

    return {
        "days": days,
        "kpis": kpis,
        "daily": daily,
        "hourly": hourly,
        "by_category": by_category,
        "by_status": by_status,
        "by_channel": by_channel,
        "proposed_actions": proposed_actions,
        "events": events,
        "top_customers": top_customers,
        "needs_attention": needs_attention,
    }


def window_tickets(days: int) -> list[dict]:
    """Every ticket created in the window, for the trend and SLA figures."""
    with connect() as conn:
        return conn.execute(
            "select * from tickets where created_at >= %s order by created_at",
            (window_start(days),),
        ).fetchall()


def human_reply_ticket_ids(ticket_ids: list[int]) -> set[int]:
    with connect() as conn:
        rows = conn.execute(
            "select distinct ticket_id from messages where source in ('dashboard', 'gmail') and ticket_id = any(%s)",
            (ticket_ids,),
        ).fetchall()
    return {row["ticket_id"] for row in rows}


def escalated_tickets() -> list[dict]:
    with connect() as conn:
        return conn.execute("select * from tickets where status = 'escalated'").fetchall()
