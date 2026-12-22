"""The sample data must load into the schema and obey the solution's own rules."""

import re
from collections import Counter
from datetime import date, datetime

from smem import rules

CSV_TABLE = {
    "equipmentcategories": "sme_equipmentcategory", "hospitaldepartments": "sme_hospitaldepartment",
    "equipmentlocations": "sme_equipmentlocation", "technicians": "sme_technician", "equipment": "sme_equipment",
    "maintenanceschedules": "sme_maintenanceschedule", "maintenancerequests": "sme_maintenancerequest",
    "maintenancehistory": "sme_maintenancehistory", "repairparts": "sme_repairpart", "repaircosts": "sme_repaircost",
    "approvalrecords": "sme_approvalrecord", "notifications": "sme_notification", "auditlogs": "sme_auditlog",
}
TODAY = date(2026, 12, 18)


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def test_every_table_has_data(data):
    assert set(data) == set(CSV_TABLE)
    assert all(len(rows) > 0 for rows in data.values())


def test_choice_labels_are_valid(data, tables, schema):
    for csv_name, logical in CSV_TABLE.items():
        t = tables[logical]
        for c in t.get("columns", []):
            if c["type"] not in ("Choice", "MultiSelectChoice"):
                continue
            opts = schema["choices"][c["choice"]]["options"]
            for row in data[csv_name]:
                for v in filter(None, row.get(c["logicalName"], "").split(";")):
                    assert v in opts, (csv_name, c["logicalName"], v)


def test_required_columns_are_filled(data, tables):
    for csv_name, logical in CSV_TABLE.items():
        t = tables[logical]
        req = [c["logicalName"] for c in t.get("columns", []) if c.get("required") and c["type"] not in ("Calculated", "Rollup")]
        req += [l["logicalName"] for l in t.get("lookups", []) if l.get("required")]
        for row in data[csv_name]:
            for col in req:
                assert row.get(col, "") != "", (csv_name, row["id"], col)


def test_lookups_resolve(data, tables):
    ids = {CSV_TABLE[k]: {r["id"] for r in v} for k, v in data.items()}
    for csv_name, logical in CSV_TABLE.items():
        for lk in tables[logical].get("lookups", []):
            if lk["target"] == "systemuser":
                continue
            for row in data[csv_name]:
                v = row.get(lk["logicalName"], "")
                if v:
                    assert v in ids[lk["target"]], (csv_name, lk["logicalName"], v)


def test_lengths_ranges_and_formats(data, tables):
    for csv_name, logical in CSV_TABLE.items():
        t = tables[logical]
        cols = {c["logicalName"]: c for c in t.get("columns", [])}
        for row in data[csv_name]:
            assert len(row[t["primaryName"]["logicalName"]]) <= t["primaryName"]["maxLength"]
            for name, c in cols.items():
                v = row.get(name, "")
                if not v:
                    continue
                if c["type"] in ("String", "Memo"):
                    assert len(v) <= c["maxLength"], (csv_name, name)
                    fmt = c.get("format")
                    if fmt == "email":
                        assert all(re.fullmatch(r"[^@\s;]+@[^@\s;]+\.[a-z]+", x) for x in v.split(";")), v
                    elif fmt:
                        assert re.fullmatch(fmt, v), (csv_name, name, v)
                if c["type"] in ("Integer", "Decimal", "Currency") and "min" in c:
                    assert c["min"] <= float(v) <= c["max"], (csv_name, name, v)


def test_alternate_keys_are_unique(data, tables):
    for csv_name, logical in CSV_TABLE.items():
        for k in tables[logical].get("alternateKeys", []):
            vals = [tuple(r[c].strip().upper() for c in k["columns"]) for r in data[csv_name]]
            dupes = [v for v, n in Counter(vals).items() if n > 1]
            assert not dupes, (k["name"], dupes[:3])


def test_business_rules_hold(data):
    for e in data["equipment"]:
        assert e["sme_warrantyexpiry"] >= e["sme_purchasedate"]
        assert e["sme_purchasedate"] <= TODAY.isoformat()
    for r in data["maintenancerequests"]:
        assert r["sme_duedate"] > r["sme_reportedon"]
        if r["sme_status"] in ("Completed", "Verified"):
            assert r["sme_resolutionnotes"]
            if r["sme_requesttype"] == "Breakdown":
                assert r["sme_rootcause"]
    for s in data["maintenanceschedules"]:
        assert s["sme_nextdue"] > s["sme_lastperformed"]


def test_no_two_open_requests_of_same_type_per_device(data):
    open_ = Counter((r["sme_equipment"], r["sme_requesttype"]) for r in data["maintenancerequests"] if r["sme_status"] in rules.OPEN_STATUSES)
    assert max(open_.values()) == 1


def test_status_timeline_is_consistent(data):
    for r in data["maintenancerequests"]:
        times = [r[k] for k in ("sme_reportedon", "sme_assignedon", "sme_startedon", "sme_completedon", "sme_verifiedon") if r[k]]
        assert times == sorted(times), r["sme_requestnumber"]
        if r["sme_status"] in ("Assigned", "In Progress", "Awaiting Parts", "Completed", "Verified"):
            assert r["sme_assignedtechnician"]


def test_workload_counter_matches_open_requests(data):
    for t in data["technicians"]:
        n = sum(1 for r in data["maintenancerequests"] if r["sme_assignedtechnician"] == t["id"] and r["sme_status"] in rules.OPEN_STATUSES)
        assert int(t["sme_openassignments"]) == n
        assert n <= int(t["sme_maxopenassignments"])


def test_equipment_status_follows_open_requests(data):
    open_by_eq = Counter(r["sme_equipment"] for r in data["maintenancerequests"] if r["sme_status"] in rules.OPEN_STATUSES)
    for e in data["equipment"]:
        if e["sme_servicestatus"] in ("Under Maintenance", "Out of Service"):
            assert open_by_eq[e["id"]] > 0, e["sme_name"]


def test_escalation_levels_follow_the_rule(data):
    now = datetime(2026, 12, 18, 8, 0)
    for r in data["maintenancerequests"]:
        expected = rules.escalation_level(r["sme_priority"], r["sme_status"], ts(r["sme_reportedon"]), now) \
            if r["sme_requesttype"] == "Breakdown" else 0
        assert int(r["sme_escalationlevel"]) == expected, r["sme_requestnumber"]


def test_costs_above_threshold_have_approvals(data):
    appr = {a["id"]: a for a in data["approvalrecords"]}
    for c in data["repaircosts"]:
        if float(c["sme_amount"]) > 5000:
            assert c["sme_approvalrecord"] in appr and c["sme_approvalstatus"] != "Not Required"
            assert appr[c["sme_approvalrecord"]]["sme_status"].replace("Escalated", "Pending") == c["sme_approvalstatus"] or \
                c["sme_approvalstatus"] == appr[c["sme_approvalrecord"]]["sme_status"]
        else:
            assert c["sme_approvalstatus"] == "Not Required"


def test_notification_dedupe_keys_unique(data):
    keys = [n["sme_dedupekey"] for n in data["notifications"]]
    assert len(keys) == len(set(keys))


def test_no_patient_or_real_contact_data(data):
    """Only the fictional example domain, no phone numbers outside the demo range, no patient fields."""
    text = "\n".join(",".join(r.values()) for rows in data.values() for r in rows)
    emails = set(re.findall(r"[\w.]+@[\w.]+", text))
    assert emails and all(e.endswith("@contosohospital.example") for e in emails)
    for word in ("patient name", "mrn", "date of birth", "diagnosis"):
        assert word not in text.lower()
    assert all(p.startswith("+91 80 4000 ") for p in (t["sme_phone"] for t in data["technicians"]))


def test_every_device_has_a_registration_record(data):
    reg = {h["sme_equipment"] for h in data["maintenancehistory"] if h["sme_eventtype"] == "Registration"}
    assert reg == {e["id"] for e in data["equipment"]}


def test_data_has_every_state_the_demo_needs(data):
    statuses = {r["sme_status"] for r in data["maintenancerequests"]}
    assert {"New", "Assigned", "In Progress", "Awaiting Parts", "Completed", "Verified", "Duplicate"} <= statuses
    assert {e["sme_servicestatus"] for e in data["equipment"]} == {"Available", "In Use", "Under Maintenance", "Out of Service", "Retired"}
    assert {a["sme_approvaltype"] for a in data["approvalrecords"]} == {"Repair Cost", "Replacement", "Maintenance"}
    assert any(int(r["sme_escalationlevel"]) == 3 for r in data["maintenancerequests"])
    assert any(n["sme_status"] == "Failed" for n in data["notifications"])


def test_faults_and_parts_match_the_device_category(data):
    """A breakdown describes a fault of that kind of device and uses its parts (no X-ray tube in an MRI scanner)."""
    import generate_sample_data as gen

    eq = {e["id"]: e for e in data["equipment"]}
    req = {r["id"]: r for r in data["maintenancerequests"]}
    for r in req.values():
        if r["sme_requesttype"] == "Breakdown":
            code = eq[r["sme_equipment"]]["category_code"]
            assert r["sme_description"].split(". ")[0] in gen.FAULTS[code], (r["sme_requestnumber"], code)
    for p in data["repairparts"]:
        code = eq[req[p["sme_maintenancerequest"]]["sme_equipment"]]["category_code"]
        assert (p["sme_name"], p["sme_partnumber"], int(float(p["sme_unitcost"]))) in gen.PARTS[code], (p["sme_name"], code)


def test_breakdown_history_status_before_follows_the_rule(data):
    req = {r["id"]: r for r in data["maintenancerequests"]}
    for h in data["maintenancehistory"]:
        if h["sme_eventtype"] == "Breakdown Repair":
            r = req[h["sme_maintenancerequest"]]
            assert h["sme_statusbefore"] == rules.equipment_status_after("Breakdown", r["sme_priority"], "New", "Available", 0)


def test_decided_two_approver_records_end_with_the_administrator(data):
    for a in data["approvalrecords"]:
        if a["sme_approvaltype"] == "Repair Cost" and a["sme_status"] in ("Approved", "Rejected") and \
                len(rules.approval_route("Repair Cost", float(a["sme_amount"]))) > 1:
            assert a["sme_approveremail"] == "hospital.admin@contosohospital.example" and a["sme_escalationlevel"] == "1"
