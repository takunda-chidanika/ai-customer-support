"""The business-hours clock. Run: uv run python -m pytest tests/unit -q"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.service.sla_service import Calendar, Rules, _clock_state, business_minutes, due_at

TZ = ZoneInfo("Africa/Harare")
WEEK = {d: (time(8), time(17)) for d in range(1, 6)} | {6: (time(8), time(13))}
CAL = Calendar(hours=WEEK, holidays={date(2026, 12, 22)}, tz=TZ)


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=TZ)


def test_within_one_day():
    assert business_minutes(at(21, 9), at(21, 11, 30), CAL) == 150


def test_before_opening_and_after_closing_do_not_count():
    assert business_minutes(at(21, 6), at(21, 8, 30), CAL) == 30
    assert business_minutes(at(21, 16), at(21, 20), CAL) == 60


def test_holiday_is_skipped():
    # Mon 21 Dec 16:00 -> Wed 23 Dec 09:00: 1 h Monday, Tuesday is Unity Day, 1 h Wednesday.
    assert business_minutes(at(21, 16), at(23, 9), CAL) == 120


def test_weekend_and_saturday_half_day():
    # Fri 18 Dec 16:00 -> Mon 21 Dec 09:00: 1 h Fri + 5 h Sat + Sunday closed + 1 h Mon.
    assert business_minutes(at(18, 16), at(21, 9), CAL) == 420


def test_due_at_rolls_over_closed_days():
    # 4 business hours from Mon 21 Dec 15:00: 2 h Monday, Tuesday holiday, 2 h Wednesday -> 10:00.
    assert due_at(at(21, 15), 240, CAL) == at(23, 10).astimezone(UTC)


def test_due_at_from_a_closed_time_starts_at_opening():
    # Sunday evening -> Monday 08:00 + 30 min.
    assert due_at(at(20, 19), 30, CAL) == at(21, 8, 30).astimezone(UTC)


@pytest.mark.parametrize("minutes", [1, 45, 240, 600, 2000])
def test_due_at_and_business_minutes_agree(minutes):
    start = at(18, 14, 20)
    assert business_minutes(start, due_at(start, minutes, CAL), CAL) == pytest.approx(minutes)


def test_no_open_hours_returns_none():
    assert due_at(at(21, 9), 30, Calendar(hours={}, tz=TZ)) is None


def test_clock_states():
    rules = Rules(CAL, 75, {})
    start = at(21, 9)
    state = lambda now, stop=None: _clock_state(start, stop, 60, rules, now)["state"]  # noqa: E731
    assert state(at(21, 9, 30)) == "on_track"
    assert state(at(21, 9, 50)) == "at_risk"
    assert state(at(21, 10, 30)) == "overdue"
    assert state(at(21, 12), stop=at(21, 9, 59)) == "met"
    assert state(at(21, 12), stop=at(21, 10, 1)) == "breached"
    # Overnight does not count: started 16:30, now 08:20 next working day -> 50 min used.
    late = _clock_state(at(21, 16, 30), None, 60, rules, at(23, 8, 20))
    assert late["used_minutes"] == 50 and late["state"] == "at_risk"
    assert late["due_at"] == (at(23, 8, 30)).astimezone(UTC)
    assert timedelta(0) < late["due_at"] - at(23, 8, 20)
