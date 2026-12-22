"""Business rules of the solution, written once in plain Python.

The Power Automate flows and the canvas app implement these same rules in
their own languages. Keeping a reference version here means the rules can be
unit tested without a Power Platform environment, the sample data is built
with exactly the logic the flows use. tests/test_rules.py covers every function.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

OPEN_STATUSES = frozenset({"New", "Assigned", "In Progress", "Awaiting Parts", "Awaiting Approval"})
CLOSED_STATUSES = frozenset({"Completed", "Verified", "Cancelled", "Duplicate"})
CERT_RANK = {"Level I": 1, "Level II": 2, "Level III": 3}

# Allowed request status changes. The canvas app only offers these, and
# SME-UpdateEquipmentStatus ignores anything else.
STATUS_TRANSITIONS = {
    "New": {"Assigned", "Cancelled", "Duplicate"},
    "Assigned": {"In Progress", "Cancelled", "New"},
    "In Progress": {"Awaiting Parts", "Awaiting Approval", "Completed"},
    "Awaiting Parts": {"In Progress"},
    "Awaiting Approval": {"In Progress", "Cancelled"},
    "Completed": {"Verified", "In Progress"},
    "Verified": set(),
    "Cancelled": set(),
    "Duplicate": set(),
}


@dataclass
class Technician:
    id: str
    name: str
    primary_skill: str
    secondary_skills: Sequence[str] = field(default_factory=tuple)
    certification: str = "Level I"
    is_active: bool = True
    on_shift: bool = True
    open_assignments: int = 0
    max_open_assignments: int = 6


@dataclass
class Assignment:
    technician: Technician | None
    reason: str


def assign_technician(required_skill: str, priority: str, technicians: Iterable[Technician]) -> Assignment:
    """Pick the technician for a new request.

    Same rule as flow SME-AssignTechnician:
      1. Only active technicians below their maximum open assignments.
      2. Critical requests also need the technician to be on shift.
      3. Primary-skill matches come before secondary-skill matches.
      4. Within a tier: fewest open assignments, then higher certification,
         then name (so the result never depends on query order).
    """
    pool = [t for t in technicians if t.is_active and t.open_assignments < t.max_open_assignments]
    if priority == "Critical":
        pool = [t for t in pool if t.on_shift]

    def order(t: Technician):
        return (t.open_assignments, -CERT_RANK.get(t.certification, 0), t.name)

    primary = sorted((t for t in pool if t.primary_skill == required_skill), key=order)
    if primary:
        return Assignment(primary[0], f"Primary skill {required_skill}, {primary[0].open_assignments} open")
    secondary = sorted((t for t in pool if required_skill in t.secondary_skills), key=order)
    if secondary:
        return Assignment(secondary[0], f"Secondary skill {required_skill}, {secondary[0].open_assignments} open")
    if priority == "Critical":
        return Assignment(None, f"No on-shift technician with {required_skill} skill and free capacity")
    return Assignment(None, f"No technician with {required_skill} skill and free capacity")


def due_date_for(priority: str, reported_on: datetime) -> datetime:
    """Target completion time by priority (the canvas app sets this on submit)."""
    hours = {"Critical": 8, "High": 24, "Medium": 72, "Low": 168}[priority]
    return reported_on + timedelta(hours=hours)


def is_duplicate_request(equipment_id: str, request_type: str, existing: Iterable[dict]) -> dict | None:
    """Return the open request that a new one would duplicate, if any.

    A request duplicates another when it is for the same equipment and of the
    same type while the other is still open. Checked in the app before submit
    and again in SME-AssignTechnician, which marks the later one Duplicate.
    """
    for r in existing:
        if r["equipment_id"] == equipment_id and r["request_type"] == request_type and r["status"] in OPEN_STATUSES:
            return r
    return None


def is_duplicate_equipment(manufacturer: str, serial: str, existing: Iterable[dict], ignore_id: str | None = None) -> bool:
    """Same rule as alternate key sme_ak_equipment_serial, case and space insensitive."""
    key = (manufacturer.strip().casefold(), serial.strip().upper())
    return any(
        (e["manufacturer"].strip().casefold(), e["serial_number"].strip().upper()) == key and e["id"] != ignore_id
        for e in existing
    )


def can_transition(current: str, new: str) -> bool:
    return new in STATUS_TRANSITIONS.get(current, set())


def equipment_status_after(request_type: str, request_priority: str, new_request_status: str,
                           current_equipment_status: str, other_open_requests: int) -> str:
    """Equipment service status after a request changes status.

    Same rule as flow SME-UpdateEquipmentStatus. A retired device is never
    brought back by a request.
    """
    if current_equipment_status == "Retired":
        return "Retired"
    if new_request_status in ("New", "Assigned"):
        if request_type == "Breakdown":
            return "Out of Service" if request_priority in ("Critical", "High") else "Under Maintenance"
        return current_equipment_status
    if new_request_status in ("In Progress", "Awaiting Parts", "Awaiting Approval", "Completed"):
        return "Under Maintenance"
    if new_request_status in ("Verified", "Cancelled", "Duplicate"):
        return "Under Maintenance" if other_open_requests > 0 else "Available"
    return current_equipment_status


def escalation_level(priority: str, status: str, reported_on: datetime, now: datetime,
                     response_hours: float = 2, resolve_hours: float = 8) -> int:
    """Escalation level a breakdown should be at now (0 to 3).

    Critical uses the configured hours, High uses double. Level 1 when it is
    still not started after the response time, 2 when unresolved after the
    resolve time, 3 when unresolved after twice the resolve time.
    """
    if priority not in ("Critical", "High") or status not in OPEN_STATUSES:
        return 0
    factor = 1 if priority == "Critical" else 2
    age = (now - reported_on).total_seconds() / 3600
    if age >= 2 * resolve_hours * factor:
        return 3
    if age >= resolve_hours * factor:
        return 2
    if age >= response_hours * factor and status in ("New", "Assigned"):
        return 1
    return 0


ESCALATION_RECIPIENTS = {
    1: ("biomed_lead",),
    2: ("biomed_lead", "department_manager"),
    3: ("biomed_lead", "department_manager", "hospital_admin"),
}


def should_escalate(current_level: int, computed_level: int) -> bool:
    """Escalate only upwards, so a level is announced once."""
    return computed_level > current_level


def approval_route(approval_type: str, amount: float, cost_threshold: float = 5000,
                   replacement_threshold: float = 25000) -> list[str]:
    """Ordered approvers for an approval record.

    Maintenance approvals go to the biomedical lead. Repair-cost and
    replacement approvals go to the department manager, and also to the
    hospital administrator above the replacement threshold.
    """
    if approval_type == "Maintenance":
        return ["biomed_lead"]
    if approval_type == "Repair Cost":
        if amount <= cost_threshold:
            return []
        return ["department_manager", "hospital_admin"] if amount > replacement_threshold else ["department_manager"]
    if approval_type == "Replacement":
        return ["department_manager", "hospital_admin"] if amount > replacement_threshold else ["department_manager"]
    raise ValueError(f"Unknown approval type {approval_type}")


def approval_after_answer(route: list[str], step: int, approved: bool) -> tuple[str, int]:
    """Record status and step after the approver at route[step] answers.

    A rejection is final. An approval is final only from the last approver on
    the route; before that the record stays Pending and moves to the next
    approver, so SME-ApplyApprovalDecision (which fires on Approved) never
    releases a cost that still needs the hospital administrator.
    """
    if not approved:
        return "Rejected", step
    if step + 1 < len(route):
        return "Pending", step + 1
    return "Approved", step


def approval_after_timeout(route: list[str], step: int) -> tuple[str | None, int]:
    """Who gets an approval that timed out at route[step], and the new escalation level.

    It moves to the next approver in the route; past the end it goes to the
    hospital administrator once, then stays Escalated for manual follow-up.
    """
    if step + 1 < len(route):
        return route[step + 1], step + 1
    if route and route[-1] != "hospital_admin":
        return "hospital_admin", step + 1
    return None, step + 1


def next_pm_due(last_performed: date, frequency_days: int) -> date:
    return last_performed + timedelta(days=frequency_days)


def pm_reminder_due(next_due: date, reminder_days: int, last_reminder_on: date | None, today: date) -> bool:
    """Send a PM reminder once the window opens, once per due date.

    Same rule as flow SME-PMReminders: today is inside [next_due - reminder_days,
    next_due] or past it, and no reminder was sent since the window opened.
    """
    window_start = next_due - timedelta(days=reminder_days)
    if today < window_start:
        return False
    return last_reminder_on is None or last_reminder_on < window_start


def notification_key(kind: str, record_id: str, day: date | str) -> str:
    """Dedupe key for sme_notification (alternate key sme_ak_notification_dedupe)."""
    return f"{kind.upper()}|{record_id}|{day}"
