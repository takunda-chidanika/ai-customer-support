"""The users table: dashboard accounts. password_hash never leaves this layer and the services."""

from app.repository.database import connect

PUBLIC_COLUMNS = "id, email, full_name, role, active, created_at, updated_at"


def get_by_email(email: str) -> dict | None:
    """Includes password_hash, for checking a login."""
    with connect() as conn:
        return conn.execute("select * from users where lower(email) = lower(%s)", (email,)).fetchone()


def get_by_id(user_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(
            f"select {PUBLIC_COLUMNS} from users where id = %s", (user_id,)
        ).fetchone()


def list_users() -> list[dict]:
    with connect() as conn:
        return conn.execute(f"select {PUBLIC_COLUMNS} from users order by id").fetchall()


def create(email: str, full_name: str, password_hash: str, role: str) -> dict:
    with connect() as conn:
        return conn.execute(
            f"""
            insert into users (email, full_name, password_hash, role) values (%s, %s, %s, %s)
            returning {PUBLIC_COLUMNS}
            """,
            (email, full_name, password_hash, role),
        ).fetchone()


def update(user_id: int, full_name: str, role: str, active: bool, password_hash: str | None) -> dict | None:
    with connect() as conn:
        return conn.execute(
            f"""
            update users set full_name = %s, role = %s, active = %s,
              password_hash = coalesce(%s, password_hash), updated_at = now()
            where id = %s returning {PUBLIC_COLUMNS}
            """,
            (full_name, role, active, password_hash, user_id),
        ).fetchone()


def delete(user_id: int) -> bool:
    with connect() as conn:
        return conn.execute("delete from users where id = %s", (user_id,)).rowcount > 0


def count_active_admins() -> int:
    with connect() as conn:
        row = conn.execute(
            "select count(*) as n from users where role = 'admin' and active"
        ).fetchone()
        return row["n"]
