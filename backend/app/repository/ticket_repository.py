"""The tickets table. A ticket starts from one Gmail thread and can gather more (ticket_threads).

Every row is a conversation. kind says whether it is an enquiry (answered by the assistant, no
colleague needed) or a ticket (it needed a colleague). An enquiry becomes a ticket for good.
"""

# Turn an enquiry into a ticket in the same UPDATE (as a SET fragment).
PROMOTE = "kind = 'ticket', promoted_at = coalesce(promoted_at, now())"
KINDS = ("enquiry", "ticket")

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
                kind = case when %s = 'escalated' then 'ticket' else kind end,
                promoted_at = case when %s = 'escalated' then coalesce(promoted_at, now())
                                   else promoted_at end,
                status = %s, category = coalesce(%s, category),
                proposed_action = %s, updated_at = now(), closed_at = null, closed_by = null,
                closed_reason = null
            where id = %s
            """,
            (status, status, status, status, category, proposed_action, ticket_id),
        )


def get_ticket(ticket_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(
            """
            select t.*, u.full_name as closed_by_name, a.full_name as assigned_to_name,
                   (select count(*) from ticket_threads tt where tt.ticket_id = t.id) as thread_count
            from tickets t left join users u on u.id = t.closed_by
                 left join users a on a.id = t.assigned_to
            where t.id = %s
            """,
            (ticket_id,),
        ).fetchone()


def close_ticket(ticket_id: int, user_id: int) -> None:
    with connect() as conn:
        conn.execute(
            """
            update tickets set status = 'closed', closed_at = now(), closed_by = %s,
                               closed_reason = 'colleague', updated_at = now()
            where id = %s
            """,
            (user_id, ticket_id),
        )


def set_status(ticket_id: int, status: str) -> None:
    """Set the status and clear the closing details (reopen, or answered without closing).
    Only staff call this, so the conversation becomes a ticket."""
    with connect() as conn:
        conn.execute(
            f"""
            update tickets set status = %s, closed_at = null, closed_by = null, closed_reason = null,
                   updated_at = now(), {PROMOTE},
                   escalated_at = case when %s = 'escalated' then now() else escalated_at end
            where id = %s
            """,
            (status, status, ticket_id),
        )


def promote(ticket_id: int) -> bool:
    """Make an enquiry a ticket. False when it already was one."""
    with connect() as conn:
        return conn.execute(
            f"update tickets set {PROMOTE}, updated_at = now() where id = %s and kind = 'enquiry'",
            (ticket_id,),
        ).rowcount == 1


def list_tickets(limit: int = 500, kind: str | None = "ticket") -> list[dict]:
    """Newest first. kind 'ticket' or 'enquiry'; None lists every conversation."""
    with connect() as conn:
        return conn.execute(
            """
            select t.*, a.full_name as assigned_to_name
            from tickets t left join users a on a.id = t.assigned_to
            where %s::text is null or t.kind = %s
            order by t.updated_at desc limit %s
            """,
            (kind, kind, limit),
        ).fetchall()


def search_tickets(query: str = "", status: str | None = None, limit: int = 15) -> list[dict]:
    """Tickets whose subject, customer or category contains the text, newest first."""
    with connect() as conn:
        return conn.execute(
            """
            select id, subject, coalesce(nullif(customer_email, ''), customer_phone) as customer_email, channel, category, status, proposed_action, updated_at
            from tickets
            where (subject || ' ' || customer_email || ' ' || coalesce(customer_phone, '') || ' ' || channel
                   || ' ' || coalesce(category, ''))
                  ilike '%%' || %s || '%%'
              and (%s::text is null or status = %s)
            order by updated_at desc limit %s
            """,
            (query, status, status, limit),
        ).fetchall()


def open_whatsapp_ticket(phone: str) -> dict | None:
    with connect() as conn:
        return conn.execute(
            """
            select * from tickets
            where channel = 'whatsapp' and customer_phone = %s and status <> 'closed'
            """,
            (phone,),
        ).fetchone()


def open_or_create_whatsapp_ticket(phone: str, subject: str) -> tuple[dict, bool]:
    """The number's open WhatsApp ticket, or a new one. Returns (ticket, created)."""
    with connect() as conn:
        created = conn.execute(
            """
            insert into tickets (channel, customer_phone, customer_email, subject)
            values ('whatsapp', %s, '', %s)
            on conflict (customer_phone) where channel = 'whatsapp' and status <> 'closed' do nothing
            returning *
            """,
            (phone, subject),
        ).fetchone()
    if created:
        return created, True
    ticket = open_whatsapp_ticket(phone)
    touch(ticket["id"])
    return ticket, False


def expire_stale(days: int) -> list[dict]:
    """Close answered tickets where we spoke last and the customer has been quiet for `days`.

    Escalated tickets never expire: they wait for a colleague.
    """
    if days <= 0:
        return []
    with connect() as conn:
        return conn.execute(
            """
            update tickets t set status = 'closed', closed_at = now(), closed_by = null,
                   closed_reason = 'expired', updated_at = now()
            where t.status = 'answered'
              and (select m.direction from messages m where m.ticket_id = t.id
                   order by m.created_at desc, m.id desc limit 1) = 'out'
              and (select max(m.created_at) from messages m where m.ticket_id = t.id)
                  < now() - make_interval(days => %s)
            returning t.*
            """,
            (days,),
        ).fetchall()


def set_subject(ticket_id: int, subject: str) -> None:
    with connect() as conn:
        conn.execute("update tickets set subject = %s where id = %s", (subject[:200], ticket_id))


def assign(ticket_id: int, user_id: int | None, only_from: int | None | str = "any") -> dict | None:
    """Give the ticket to a user (None: unassign) and restart the reminder clock.

    only_from guards against races: "any" assigns whatever the current assignee; None assigns
    only an unassigned ticket (or one whose assignee is no longer active); an id assigns only if
    that user still has it. Returns the updated row, or None when the guard did not match.
    """
    guard, params = "", [user_id, user_id, ticket_id]
    if only_from is None:
        guard = (" and (assigned_to is null or assigned_to not in"
                 " (select id from users where active))")
    elif only_from != "any":
        guard = " and assigned_to = %s"
        params.append(only_from)
    with connect() as conn:
        return conn.execute(
            f"""
            update tickets set assigned_to = %s,
                   assigned_at = case when %s::bigint is null then null else now() end,
                   reminded_at = null
            where id = %s{guard}
            returning *
            """,
            params,
        ).fetchone()


def escalated_without_assignee() -> list[dict]:
    with connect() as conn:
        return conn.execute(
            """
            select id from tickets
            where status = 'escalated'
              and (assigned_to is null or assigned_to not in (select id from users where active))
            order by escalated_at nulls first, id
            """
        ).fetchall()


def waiting_assignments() -> list[dict]:
    """Escalated, assigned tickets that no colleague has answered since they were assigned."""
    with connect() as conn:
        return conn.execute(
            """
            select t.id, t.subject, t.channel, t.assigned_to, t.assigned_at, t.reminded_at,
                   coalesce(nullif(t.customer_email, ''), t.customer_phone) as customer,
                   u.email as assignee_email, u.full_name as assignee_name, u.last_seen_at
            from tickets t join users u on u.id = t.assigned_to
            where t.status = 'escalated' and t.assigned_at is not null and u.active
              and not exists (select 1 from messages m where m.ticket_id = t.id
                              and m.source = 'dashboard' and m.created_at > t.assigned_at)
            order by t.assigned_at
            """
        ).fetchall()


def mark_reminded(ticket_id: int) -> None:
    with connect() as conn:
        conn.execute("update tickets set reminded_at = now() where id = %s", (ticket_id,))
