"""SLA rules. Everyone signed in can read them; only admins change them."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status

from app.dto.dashboard_dtos import HolidayIn, SlaRulesIn
from app.repository import knowledge_base_repository, sla_repository
from app.security.auth import require_role
from app.service.audit import audit
from app.service.sla_service import CLOCKS

router = APIRouter(prefix="/api/sla", tags=["sla"])


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _snapshot(rules: dict) -> dict:
    """The rules as plain JSON, for the audit log's before/after."""
    return {
        "at_risk_percent": rules["at_risk_percent"],
        "auto_close_days": rules.get("auto_close_days"),
        "auto_assign": rules.get("auto_assign"),
        "remind_after_minutes": rules.get("remind_after_minutes"),
        "reassign_after_minutes": rules.get("reassign_after_minutes"),
        "business_hours": [
            f"{h['weekday']}: {str(h['opens'])[:5]}-{str(h['closes'])[:5]}" for h in rules["business_hours"]
        ],
        "targets": [f"{t['clock']}{' / ' + t['section'] if t['section'] else ''}: {t['minutes']} min"
                    for t in sorted(rules["targets"], key=lambda t: (t["clock"], t["section"] or ""))],
    }


@router.get("", dependencies=[Depends(require_role("admin", "agent"))])
def get_rules() -> dict:
    return {**sla_repository.get_rules(), "sections": knowledge_base_repository.list_sections()}


@router.put("")
def replace_rules(rules: SlaRulesIn, user: dict = Depends(require_role("admin"))) -> dict:
    weekdays = [h.weekday for h in rules.business_hours]
    if len(weekdays) != len(set(weekdays)):
        raise _invalid("Each weekday can appear only once")
    for hours in rules.business_hours:
        if hours.opens >= hours.closes:
            raise _invalid("Opening time must be before closing time")
    if not rules.business_hours:
        raise _invalid("Open at least one day a week")
    sections = set(knowledge_base_repository.list_sections())
    seen = set()
    for target in rules.targets:
        if target.section is not None and target.section not in sections:
            raise _invalid(f"Unknown topic: {target.section}")
        key = (target.clock, target.section)
        if key in seen:
            raise _invalid("A topic can have only one target per clock")
        seen.add(key)
    missing = [clock for clock in CLOCKS if (clock, None) not in seen]
    if missing:
        raise _invalid("Every clock needs a default target")

    before = _snapshot(sla_repository.get_rules())
    sla_repository.replace_rules(
        rules.at_risk_percent,
        [h.model_dump() for h in rules.business_hours],
        [t.model_dump() for t in rules.targets],
        rules.auto_close_days,
        {"auto_assign": rules.auto_assign, "remind_after_minutes": rules.remind_after_minutes,
         "reassign_after_minutes": rules.reassign_after_minutes},
    )
    after = sla_repository.get_rules()
    audit(user, "sla.rules_updated", "Changed the SLA rules", entity_type="sla", before=before,
          after=_snapshot(after))
    return {**after, "sections": sorted(sections)}


@router.post("/holidays", status_code=status.HTTP_201_CREATED)
def add_holiday(holiday: HolidayIn, user: dict = Depends(require_role("admin"))) -> dict:
    added = sla_repository.add_holiday(holiday.day, holiday.name.strip())
    if added is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That day is already a holiday")
    audit(user, "sla.holiday_added", f"Added the holiday {added['name']} on {added['day']}",
          entity_type="sla", entity_id=str(added["day"]), after={"holiday": added["name"]})
    return added


@router.delete("/holidays/{day}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holiday(day: date, user: dict = Depends(require_role("admin"))) -> None:
    removed = sla_repository.delete_holiday(day)
    if removed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No holiday on that day")
    audit(user, "sla.holiday_removed", f"Removed the holiday {removed['name']} on {removed['day']}",
          entity_type="sla", entity_id=str(day), before={"holiday": removed["name"]})
