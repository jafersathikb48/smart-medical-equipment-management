"""KPI definitions, matching the DAX measures in powerbi/measures.dax.

Each function takes the CSV rows from data/ (as dicts of strings) and returns
the value the Power BI report should show for the same data. They are used by
scripts/kpi_report.py to write docs/expected-kpis.md, which is the check list
for a Power BI build: load the sample data, compare the cards with that file.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from .rules import OPEN_STATUSES

EXCLUDED = {"Cancelled", "Duplicate"}


def load(data_dir: Path) -> dict[str, list[dict]]:
    out = {}
    for p in sorted(Path(data_dir).glob("*.csv")):
        with open(p, encoding="utf-8", newline="") as f:
            out[p.stem] = list(csv.DictReader(f))
    return out


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def availability_rate(equipment: list[dict]) -> float:
    """[Availability Rate] = Available or In Use / not retired."""
    active = [e for e in equipment if e["sme_servicestatus"] != "Retired"]
    ok = [e for e in active if e["sme_servicestatus"] in ("Available", "In Use")]
    return len(ok) / len(active)


def completion_rate(requests: list[dict]) -> float:
    """[Maintenance Completion Rate] = Completed or Verified / requests not cancelled or duplicate."""
    rel = [r for r in requests if r["sme_status"] not in EXCLUDED]
    return sum(r["sme_status"] in ("Completed", "Verified") for r in rel) / len(rel)


def pm_compliance(requests: list[dict], today: date) -> float:
    """[PM Compliance] = preventive requests done by their due date / preventive requests already due."""
    due = [r for r in requests if r["sme_requesttype"] == "Preventive" and r["sme_status"] not in EXCLUDED
           and _dt(r["sme_duedate"]).date() <= today]
    on_time = [r for r in due if r["sme_completedon"] and _dt(r["sme_completedon"]) <= _dt(r["sme_duedate"])]
    return len(on_time) / len(due) if due else 1.0


def overdue_pm(schedules: list[dict], today: date) -> int:
    return sum(1 for s in schedules if s["sme_isactive"] == "true" and date.fromisoformat(s["sme_nextdue"]) < today)


def open_requests(requests: list[dict]) -> int:
    return sum(r["sme_status"] in OPEN_STATUSES for r in requests)


def critical_alerts(requests: list[dict]) -> int:
    """Open critical breakdowns plus anything escalated."""
    return sum(1 for r in requests if r["sme_status"] in OPEN_STATUSES and
               ((r["sme_requesttype"] == "Breakdown" and r["sme_priority"] == "Critical") or int(r["sme_escalationlevel"] or 0) > 0))


def mttr_hours(requests: list[dict]) -> float:
    """[MTTR (h)] = mean hours from report to completion for completed breakdowns."""
    hrs = [(_dt(r["sme_completedon"]) - _dt(r["sme_reportedon"])).total_seconds() / 3600
           for r in requests if r["sme_requesttype"] == "Breakdown" and r["sme_completedon"]]
    return sum(hrs) / len(hrs)


def breakdowns_by_month(requests: list[dict]) -> dict[str, int]:
    c = Counter(r["sme_reportedon"][:7] for r in requests if r["sme_requesttype"] == "Breakdown" and r["sme_status"] not in EXCLUDED)
    return dict(sorted(c.items()))


def expenditure_by_month(costs: list[dict]) -> dict[str, float]:
    """[Maintenance Expenditure] counts cost lines that are approved or need no approval."""
    out: dict[str, float] = defaultdict(float)
    for c in costs:
        if c["sme_approvalstatus"] in ("Approved", "Not Required"):
            out[c["sme_incurredon"][:7]] += float(c["sme_amount"])
    return {k: round(v, 2) for k, v in sorted(out.items())}


def technician_workload(technicians: list[dict], requests: list[dict]) -> list[tuple[str, int, int]]:
    open_by = Counter(r["sme_assignedtechnician"] for r in requests if r["sme_status"] in OPEN_STATUSES and r["sme_assignedtechnician"])
    return sorted(((t["sme_name"], open_by[t["id"]], int(t["sme_maxopenassignments"])) for t in technicians), key=lambda x: (-x[1], x[0]))


def department_status(equipment: list[dict], departments: list[dict]) -> dict[str, Counter]:
    names = {d["id"]: d["sme_name"] for d in departments}
    out: dict[str, Counter] = defaultdict(Counter)
    for e in equipment:
        out[names[e["sme_department"]]][e["sme_servicestatus"]] += 1
    return dict(sorted(out.items()))
