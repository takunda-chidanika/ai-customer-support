from app.dto.ai_dtos import Issue

# Steps where the reply goes to the customer, because they have to check or send something first.
CUSTOMER_STEPS = {"charge-check", "ask-details"}


def resolve_issue(issue: Issue) -> str:
    """Decide the next step for a reported problem. The model reports, Python decides."""
    step = next_step(issue)
    if step not in CUSTOMER_STEPS | {"escalate"} and not issue.order_number:
        return "ask-details"
    return step


def next_step(issue: Issue) -> str:
    if issue.product == "solar-kit":
        if issue.problem == "missing-accessory":
            return "deliver-part"
        if issue.problem == "battery-not-lasting":
            if not issue.charge_checked:
                return "charge-check"
            if issue.days_since_delivery is None:
                return "ask-details"
            return "replace-battery" if issue.days_since_delivery <= 30 else "collect-for-repair"
    if issue.product == "furniture":
        if issue.problem == "missing-hardware":
            return "deliver-hardware-kit"
        if issue.problem == "wrong-finish":
            return "exchange"
        if issue.problem == "damaged-frame":
            return "full-replacement"
        if issue.problem == "damaged-panels":
            if not issue.part_numbers:
                return "ask-details"
            return "deliver-panels" if len(issue.part_numbers) <= 2 else "full-replacement"
    # A damaged battery (a safety risk) and anything unexpected go to a person.
    return "escalate"
