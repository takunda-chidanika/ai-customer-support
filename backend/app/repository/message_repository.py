"""The messages table: every email in and out of a ticket."""

from datetime import datetime

from app.repository.database import connect

# Twilio's message states in the order they happen; failed/undelivered can come at any time.
ORDER = ["queued", "sending", "sent", "delivered", "read"]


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
    channel: str = "email",
    delivery_status: str | None = None,
) -> bool:
    """Save one email; True when it was new. Saving it again only fills in missing details,
    and a dashboard/assistant save wins over a sync that got there first (source 'gmail')."""
    with connect() as conn:
        row = conn.execute(
            """
            insert into messages (ticket_id, gmail_message_id, direction, from_address, body, sent_by,
                                  source, gmail_thread_id, rfc_message_id, created_at, channel,
                                  delivery_status)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()), %s, %s)
            on conflict (gmail_message_id) do update set
              gmail_thread_id = coalesce(messages.gmail_thread_id, excluded.gmail_thread_id),
              rfc_message_id = coalesce(messages.rfc_message_id, excluded.rfc_message_id),
              sent_by = coalesce(messages.sent_by, excluded.sent_by),
              source = case when messages.source = 'gmail' and excluded.source in ('dashboard', 'assistant')
                            then excluded.source else messages.source end
            returning (xmax = 0) as inserted
            """,
            (ticket_id, gmail_message_id, direction, from_address, body, sent_by, source,
             gmail_thread_id, rfc_message_id, at, channel, delivery_status),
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
            select m.*, u.full_name as sent_by_name,
                   coalesce((select json_agg(json_build_object(
                               'id', a.id, 'filename', a.filename, 'content_type', a.content_type,
                               'size_bytes', a.size_bytes, 'ai_note', a.ai_note,
                               'ai_note_status', a.ai_note_status) order by a.id)
                             from attachments a where a.message_id = m.id), '[]'::json) as attachments
            from messages m left join users u on u.id = m.sent_by
            where m.ticket_id = %s order by m.created_at, m.id
            """,
            (ticket_id,),
        ).fetchall()


def id_for(provider_id: str) -> int | None:
    """Our row id for a Gmail message id or Twilio SID."""
    with connect() as conn:
        row = conn.execute("select id from messages where gmail_message_id = %s", (provider_id,)).fetchone()
        return row["id"] if row else None


def append_note(message_id: int, note: str) -> None:
    """Add a line to a saved message, e.g. that a file was not accepted."""
    with connect() as conn:
        conn.execute("update messages set body = body || %s where id = %s", ("\n" + note, message_id))


def last_customer_message_at(ticket_id: int) -> datetime | None:
    with connect() as conn:
        row = conn.execute(
            "select max(created_at) as at from messages where ticket_id = %s and direction = 'in'",
            (ticket_id,),
        ).fetchone()
        return row["at"] if row else None


def set_delivery_status(provider_id: str, status: str) -> bool:
    """Twilio status callback for a WhatsApp message. True when it changed a message."""
    with connect() as conn:
        row = conn.execute(
            """
            update messages set delivery_status = %s
            where gmail_message_id = %s
              -- Callbacks can arrive out of order: never step back (delivered -> sent).
              and coalesce(array_position(%s::text[], delivery_status), 0)
                  <= coalesce(array_position(%s::text[], %s), 99)
            returning id
            """,
            (status, provider_id, ORDER, ORDER, status),
        ).fetchone()
        return row is not None
