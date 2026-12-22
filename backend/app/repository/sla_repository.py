"""SLA rules: the at-risk warning, business hours, public holidays and targets."""

from datetime import date

from app.repository.database import connect


def get_rules() -> dict:
    with connect() as conn:
        settings = conn.execute(
            "select at_risk_percent, auto_close_days, auto_assign, remind_after_minutes,"
            " reassign_after_minutes, updated_at from sla_settings where id = 1"
        ).fetchone()
        hours = conn.execute("select weekday, opens, closes from business_hours order by weekday").fetchall()
        holidays = conn.execute("select day, name from holidays order by day").fetchall()
        targets = conn.execute(
            "select id, clock, section, minutes from sla_targets order by clock, section nulls first"
        ).fetchall()
    return {
        "at_risk_percent": settings["at_risk_percent"],
        "auto_close_days": settings["auto_close_days"],
        "auto_assign": settings["auto_assign"],
        "remind_after_minutes": settings["remind_after_minutes"],
        "reassign_after_minutes": settings["reassign_after_minutes"],
        "updated_at": settings["updated_at"],
        "business_hours": hours,
        "holidays": holidays,
        "targets": targets,
    }


def replace_rules(at_risk_percent: int, hours: list[dict], targets: list[dict],
                  auto_close_days: int | None = None, assignment: dict | None = None) -> None:
    """Replace the warning level, the week's hours and every target in one transaction."""
    with connect() as conn, conn.transaction():
        conn.execute(
            """
            update sla_settings set at_risk_percent = %s,
                   auto_close_days = coalesce(%s, auto_close_days),
                   auto_assign = coalesce(%s, auto_assign),
                   remind_after_minutes = coalesce(%s, remind_after_minutes),
                   reassign_after_minutes = coalesce(%s, reassign_after_minutes),
                   updated_at = now()
            where id = 1
            """,
            (at_risk_percent, auto_close_days, (assignment or {}).get("auto_assign"),
             (assignment or {}).get("remind_after_minutes"), (assignment or {}).get("reassign_after_minutes")),
        )
        conn.execute("delete from business_hours")
        for row in hours:
            conn.execute(
                "insert into business_hours (weekday, opens, closes) values (%s, %s, %s)",
                (row["weekday"], row["opens"], row["closes"]),
            )
        conn.execute("delete from sla_targets")
        for row in targets:
            conn.execute(
                "insert into sla_targets (clock, section, minutes) values (%s, %s, %s)",
                (row["clock"], row["section"], row["minutes"]),
            )


def add_holiday(day: date, name: str) -> dict | None:
    """None when that day is already a holiday."""
    with connect() as conn:
        return conn.execute(
            "insert into holidays (day, name) values (%s, %s) on conflict do nothing returning day, name",
            (day, name),
        ).fetchone()


def delete_holiday(day: date) -> dict | None:
    with connect() as conn:
        return conn.execute("delete from holidays where day = %s returning day, name", (day,)).fetchone()


def auto_close_days() -> int:
    """Answered tickets close after this many quiet days; 0 = never."""
    with connect() as conn:
        return conn.execute("select auto_close_days from sla_settings where id = 1").fetchone()["auto_close_days"]


def assignment_settings() -> dict:
    with connect() as conn:
        return conn.execute(
            "select auto_assign, remind_after_minutes, reassign_after_minutes from sla_settings where id = 1"
        ).fetchone()
