"""The knowledge_base table, read by the support agent's tools."""

from app.repository.database import connect


def list_sections() -> list[str]:
    with connect() as conn:
        rows = conn.execute("select distinct section from knowledge_base order by section").fetchall()
        return [row["section"] for row in rows]


def get_section(section: str) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            "select title, content from knowledge_base where section = %s order by id",
            (section,),
        ).fetchall()


def list_all() -> list[dict]:
    with connect() as conn:
        return conn.execute("select * from knowledge_base order by section, id").fetchall()


def update_entry(entry_id: int, title: str, content: str) -> dict | None:
    with connect() as conn:
        return conn.execute(
            """
            update knowledge_base set title = %s, content = %s, updated_at = now()
            where id = %s returning *
            """,
            (title, content, entry_id),
        ).fetchone()


def create_entry(section: str, title: str, content: str) -> dict:
    """Raises psycopg.errors.UniqueViolation when the section already has this title."""
    with connect() as conn:
        return conn.execute(
            """
            insert into knowledge_base (section, title, content) values (%s, %s, %s)
            returning *
            """,
            (section, title, content),
        ).fetchone()


def get_entry(entry_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute("select * from knowledge_base where id = %s", (entry_id,)).fetchone()


def delete_entry(entry_id: int) -> bool:
    with connect() as conn:
        return conn.execute("delete from knowledge_base where id = %s", (entry_id,)).rowcount > 0
