"""The messages table: every email in and out of a ticket."""

from datetime import datetime

from app.repository.database import connect


def save_message(
    ticket_id: int,
    gmail_message_id: str,
    direction: str,
    from_address: str,
    body: str,
    sent_by: int | None = None,
    *,
    source: str | None = None,
    gmail_thread_id: str | None = None,
    rfc_message_id: str | None = None,
    at: datetime | None = None,
) -> bool:
    """Save one email; True when it was new. Saving it again only fills in missing details,
    and a dashboard/assistant save wins over a sync that got there first (source 'gmail')."""
    with connect() as conn:
        row = conn.execute(
            """
            insert into messages (ticket_id, gmail_message_id, direction, from_address, body, sent_by,
                                  source, gmail_thread_id, rfc_message_id, created_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()))
            on conflict (gmail_message_id) do update set
              gmail_thread_id = coalesce(messages.gmail_thread_id, excluded.gmail_thread_id),
              rfc_message_id = coalesce(messages.rfc_message_id, excluded.rfc_message_id),
              sent_by = coalesce(messages.sent_by, excluded.sent_by),
              source = case when messages.source = 'gmail' and excluded.source in ('dashboard', 'assistant')
                            then excluded.source else messages.source end
            returning (xmax = 0) as inserted
            """,
            (ticket_id, gmail_message_id, direction, from_address, body, sent_by, source,
             gmail_thread_id, rfc_message_id, at),
        ).fetchone()
        return bool(row and row["inserted"])


def latest_customer_thread(ticket_id: int) -> str | None:
    """The Gmail thread of the customer's newest email on this ticket."""
    with connect() as conn:
        row = conn.execute(
            """
            select gmail_thread_id from messages
            where ticket_id = %s and direction = 'in' and gmail_thread_id is not null
            order by created_at desc, id desc limit 1
            """,
            (ticket_id,),
        ).fetchone()
        return row["gmail_thread_id"] if row else None


def list_messages(ticket_id: int) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            """
            select m.*, u.full_name as sent_by_name
            from messages m left join users u on u.id = m.sent_by
            where m.ticket_id = %s order by m.created_at, m.id
            """,
            (ticket_id,),
        ).fetchall()
