"""The tickets table. A ticket starts from one Gmail thread and can gather more (ticket_threads)."""

from app.repository.database import connect
from app.util.email_parsing import normalize_subject


def upsert_ticket(gmail_thread_id: str, customer_email: str, subject: str) -> int:
    with connect() as conn:
        row = conn.execute(
            """
            insert into tickets (gmail_thread_id, customer_email, subject)
            values (%s, %s, %s)
            on conflict (gmail_thread_id) do update set updated_at = now()
            returning id
            """,
            (gmail_thread_id, customer_email, subject),
        ).fetchone()
        return row["id"]


def ticket_for_thread(gmail_thread_id: str) -> int | None:
    with connect() as conn:
        row = conn.execute(
            "select ticket_id from ticket_threads where gmail_thread_id = %s", (gmail_thread_id,)
        ).fetchone()
        return row["ticket_id"] if row else None


def touch(ticket_id: int) -> None:
    with connect() as conn:
        conn.execute("update tickets set updated_at = now() where id = %s", (ticket_id,))


def add_thread(ticket_id: int, gmail_thread_id: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            insert into ticket_threads (gmail_thread_id, ticket_id) values (%s, %s)
            on conflict (gmail_thread_id) do nothing
            """,
            (gmail_thread_id, ticket_id),
        )
        conn.execute("update tickets set updated_at = now() where id = %s", (ticket_id,))


def thread_ids(ticket_id: int) -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            "select gmail_thread_id from ticket_threads where ticket_id = %s order by added_at",
            (ticket_id,),
        ).fetchall()
        return [r["gmail_thread_id"] for r in rows]


def find_related(references: list[str], customer_email: str, subject: str) -> int | None:
    """The ticket a new Gmail thread belongs to, if any.

    1. The email answers a message we already hold (In-Reply-To / References).
    2. Same customer and same subject (ignoring Re:/Fwd:) on a ticket active in the last 30 days
       that was not closed more than 7 days ago.
    """
    with connect() as conn:
        if references:
            row = conn.execute(
                """
                select m.ticket_id from messages m join tickets t on t.id = m.ticket_id
                where m.rfc_message_id = any(%s) and t.gmail_thread_id not like 'demo-%%'
                order by m.created_at desc limit 1
                """,
                (references,),
            ).fetchone()
            if row:
                return row["ticket_id"]
        wanted = normalize_subject(subject)
        if not wanted:
            return None
        candidates = conn.execute(
            """
            select id, subject from tickets
            where lower(customer_email) = lower(%s) and gmail_thread_id not like 'demo-%%'
              and updated_at > now() - interval '30 days'
              and (closed_at is null or closed_at > now() - interval '7 days')
            order by updated_at desc
            """,
            (customer_email,),
        ).fetchall()
        for ticket in candidates:
            if normalize_subject(ticket["subject"]) == wanted:
                return ticket["id"]
        return None


def tickets_to_sync(days: int = 14) -> list[dict]:
    """Real tickets a colleague may be answering in Gmail: escalated, or recently active."""
    with connect() as conn:
        return conn.execute(
            """
            select id from tickets
            where gmail_thread_id not like 'demo-%%'
              and (status = 'escalated' or updated_at > now() - make_interval(days => %s))
              and status <> 'closed'
            """,
            (days,),
        ).fetchall()


def update_ticket(
    ticket_id: int, status: str, category: str | None = None, proposed_action: str | None = None
) -> None:
    with connect() as conn:
        conn.execute(
            """
            update tickets
            set escalated_at = case when %s = 'escalated' and status <> 'escalated' then now()
                                    else escalated_at end,
                status = %s, category = coalesce(%s, category),
                proposed_action = %s, updated_at = now(), closed_at = null, closed_by = null
            where id = %s
            """,
            (status, status, category, proposed_action, ticket_id),
        )


def get_ticket(ticket_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(
            """
            select t.*, u.full_name as closed_by_name,
                   (select count(*) from ticket_threads tt where tt.ticket_id = t.id) as thread_count
            from tickets t left join users u on u.id = t.closed_by
            where t.id = %s
            """,
            (ticket_id,),
        ).fetchone()


def close_ticket(ticket_id: int, user_id: int) -> None:
    with connect() as conn:
        conn.execute(
            """
            update tickets set status = 'closed', closed_at = now(), closed_by = %s,
                               updated_at = now()
            where id = %s
            """,
            (user_id, ticket_id),
        )


def set_status(ticket_id: int, status: str) -> None:
    """Set the status and clear the closing details (reopen, or answered without closing)."""
    with connect() as conn:
        conn.execute(
            """
            update tickets set status = %s, closed_at = null, closed_by = null, updated_at = now(),
                   escalated_at = case when %s = 'escalated' then now() else escalated_at end
            where id = %s
            """,
            (status, status, ticket_id),
        )


def list_tickets(limit: int = 500) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            "select * from tickets order by updated_at desc limit %s", (limit,)
        ).fetchall()


def search_tickets(query: str = "", status: str | None = None, limit: int = 15) -> list[dict]:
    """Tickets whose subject, customer or category contains the text, newest first."""
    with connect() as conn:
        return conn.execute(
            """
            select id, subject, customer_email, category, status, proposed_action, updated_at
            from tickets
            where (subject || ' ' || customer_email || ' ' || coalesce(category, ''))
                  ilike '%%' || %s || '%%'
              and (%s::text is null or status = %s)
            order by updated_at desc limit %s
            """,
            (query, status, status, limit),
        ).fetchall()
