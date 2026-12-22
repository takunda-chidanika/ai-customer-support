"""SMS notifications sent to customers (one-way)."""

from datetime import datetime

from app.repository.database import connect


def claim(ticket_id: int, kind: str, closed_at: datetime, to_phone: str, body: str) -> int | None:
    """Reserve the SMS for this close. None when it was already sent (one text per close)."""
    with connect() as conn:
        row = conn.execute(
            """
            insert into sms_notifications (ticket_id, kind, closed_at, to_phone, body)
            values (%s, %s, %s, %s, %s)
            on conflict (ticket_id, kind, closed_at) do nothing
            returning id
            """,
            (ticket_id, kind, closed_at, to_phone, body),
        ).fetchone()
        return row["id"] if row else None


def mark_sent(sms_id: int, twilio_sid: str, status: str) -> None:
    with connect() as conn:
        conn.execute("update sms_notifications set twilio_sid = %s, status = %s where id = %s",
                     (twilio_sid, status, sms_id))


def mark_failed(sms_id: int, error: str) -> None:
    with connect() as conn:
        conn.execute("update sms_notifications set status = 'failed', error = %s where id = %s",
                     (error[:300], sms_id))


def set_status(twilio_sid: str, status: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            "update sms_notifications set status = %s where twilio_sid = %s returning id",
            (status, twilio_sid),
        ).fetchone()
        return row is not None


def for_ticket(ticket_id: int) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            """
            select id, kind, to_phone, body, status, error, created_at
            from sms_notifications where ticket_id = %s order by created_at
            """,
            (ticket_id,),
        ).fetchall()
