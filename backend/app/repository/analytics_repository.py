"""Aggregates for the analytics dashboard and the staff assistant. SQL does the counting."""

from app.config.settings import settings
from app.repository.database import connect

# "Needed a person": escalated now, or closed by a colleague.
NEEDED_PERSON = "status in ('escalated', 'closed')"


def summary(days: int) -> dict:
    params = {"days": days, "tz": settings.timezone}
    with connect() as conn:
        kpis = conn.execute(
            f"""
            with window_tickets as (
              select * from tickets where created_at >= now() - make_interval(days => %(days)s)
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
              (select count(*) from events where created_at >= now() - make_interval(days => %(days)s)
                 and status = 'processed') as emails_handled,
              (select count(*) from window_tickets t where status = 'answered'
                 and t.id not in (select ticket_id from human_replies)) as answered_by_ai,
              (select count(*) from window_tickets where {NEEDED_PERSON}) as needed_person,
              (select count(*) from tickets where status = 'escalated') as open_escalations,
              (select count(*) from tickets
                 where closed_at >= now() - make_interval(days => %(days)s)) as closed,
              (select count(*) from events where created_at >= now() - make_interval(days => %(days)s)
                 and status = 'failed') as failed_events,
              (select percentile_cont(0.5) within group (order by minutes)
                 from first_response) as median_first_response_minutes,
              (select percentile_cont(0.5) within group (
                 order by extract(epoch from closed_at - created_at) / 3600)
                 from tickets where closed_at >= now() - make_interval(days => %(days)s))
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
             and m.created_at >= now() - make_interval(days => %(days)s)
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
                where created_at >= now() - make_interval(days => %(days)s) and {where}
                group by 1 order by 2 desc, 1
                """,
                params,
            ).fetchall()

        events = conn.execute(
            """
            select status as name, count(*) as value from events
            where created_at >= now() - make_interval(days => %(days)s)
            group by 1 order by 2 desc
            """,
            params,
        ).fetchall()

        top_customers = conn.execute(
            """
            select customer_email as name, count(*) as value from tickets
            where created_at >= now() - make_interval(days => %(days)s)
            group by 1 order by 2 desc, 1 limit 5
            """,
            params,
        ).fetchall()

        by_category = breakdown("category")
        by_status = breakdown("status")
        proposed_actions = breakdown("proposed_action", "proposed_action is not null")

        needs_attention = conn.execute(
            """
            select id, subject, customer_email, category, proposed_action, updated_at,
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
        "proposed_actions": proposed_actions,
        "events": events,
        "top_customers": top_customers,
        "needs_attention": needs_attention,
    }


def window_tickets(days: int) -> list[dict]:
    """Every ticket created in the window, for the trend and SLA figures."""
    with connect() as conn:
        return conn.execute(
            "select * from tickets where created_at >= now() - make_interval(days => %s) order by created_at",
            (days,),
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
