"""The audit log: append-only (a database trigger refuses updates and deletes)."""

from datetime import datetime

from psycopg.types.json import Jsonb

from app.repository.database import connect


def record(actor_id: int | None, actor_label: str, action: str, entity_type: str | None,
           entity_id: str | None, summary: str, changes: dict | None, ip: str | None) -> None:
    with connect() as conn:
        conn.execute(
            """
            insert into audit_log (actor_id, actor_label, action, entity_type, entity_id, summary, changes, ip)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (actor_id, actor_label, action, entity_type, entity_id, summary,
             Jsonb(changes) if changes else None, ip),
        )


def search(*, actor_id: int | None = None, action: str | None = None, entity_type: str | None = None,
           entity_id: str | None = None, start: datetime | None = None, end: datetime | None = None,
           query: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    where = ["true"]
    params: dict = {"limit": limit, "offset": offset}
    for column, value in (("actor_id", actor_id), ("entity_type", entity_type), ("entity_id", entity_id)):
        if value is not None:
            where.append(f"{column} = %({column})s")
            params[column] = value
    if action:
        # "ticket" matches every ticket.* action, "ticket.closed" only that one.
        where.append("(action = %(action)s or action like %(action_prefix)s)")
        params |= {"action": action, "action_prefix": action + ".%"}
    if start:
        where.append("at >= %(start)s")
        params["start"] = start
    if end:
        where.append("at < %(end)s")
        params["end"] = end
    if query:
        where.append("(summary || ' ' || actor_label || ' ' || coalesce(entity_id, '')) ilike %(q)s")
        params["q"] = f"%{query}%"
    clause = " and ".join(where)
    with connect() as conn:
        total = conn.execute(f"select count(*) n from audit_log where {clause}", params).fetchone()["n"]
        rows = conn.execute(
            f"select * from audit_log where {clause} order by at desc, id desc "
            "limit %(limit)s offset %(offset)s",
            params,
        ).fetchall()
        actors = conn.execute(
            "select distinct on (actor_label) actor_id, actor_label from audit_log order by actor_label"
        ).fetchall()
    return {"total": total, "items": rows, "actors": actors}
