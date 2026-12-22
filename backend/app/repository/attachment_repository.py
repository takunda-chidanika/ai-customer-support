"""The attachments table: files stored on disk under MEDIA_DIR, one row each."""

from app.repository.database import connect

PUBLIC = ("id, message_id, ticket_id, direction, filename, content_type, size_bytes, source, "
          "ai_note, ai_note_status, created_at")


def add(message_id: int, ticket_id: int, direction: str, filename: str, content_type: str,
        size_bytes: int, sha256: str, storage_path: str, source: str, ai_note_status: str | None) -> dict:
    with connect() as conn:
        return conn.execute(
            f"""
            insert into attachments (message_id, ticket_id, direction, filename, content_type,
                                     size_bytes, sha256, storage_path, source, ai_note_status)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            returning {PUBLIC}, storage_path
            """,
            (message_id, ticket_id, direction, filename, content_type, size_bytes, sha256,
             storage_path, source, ai_note_status),
        ).fetchone()


def get(attachment_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(f"select {PUBLIC}, storage_path from attachments where id = %s",
                            (attachment_id,)).fetchone()


def for_ticket(ticket_id: int) -> list[dict]:
    with connect() as conn:
        return conn.execute(f"select {PUBLIC} from attachments where ticket_id = %s order by id",
                            (ticket_id,)).fetchall()


def for_message(message_id: int) -> list[dict]:
    with connect() as conn:
        return conn.execute(f"select {PUBLIC}, storage_path from attachments where message_id = %s order by id",
                            (message_id,)).fetchall()


def set_note(attachment_id: int, status: str, note: str | None = None) -> None:
    with connect() as conn:
        conn.execute("update attachments set ai_note_status = %s, ai_note = %s where id = %s",
                     (status, note, attachment_id))
