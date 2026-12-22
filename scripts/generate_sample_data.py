"""Generate the demonstration data set.

Writes one CSV per Dataverse table to data/. The data covers one fictional hospital
("Contoso Hospital") over the twelve months before --today. Manufacturers,
models, people and email addresses are invented; there is no patient data.

Requests are replayed in time order through smem.rules, so technician
assignment, due dates, escalation levels, approvals and equipment status in
the data follow the same rules as the flows.

Usage:  python scripts/generate_sample_data.py [--today 2026-12-18] [--seed 7]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from smem import rules  # noqa: E402

NS = uuid.UUID("6f1c2a52-6a0e-4b8e-9d1e-5c7b1f0f2d11")
DOMAIN = "contosohospital.example"


def gid(*parts: object) -> str:
    return str(uuid.uuid5(NS, "|".join(map(str, parts))))


CATEGORIES = [
    # code, name, skill, criticality, PM days, (manufacturer, model, typical cost)
    ("VENT", "Ventilator", "Life Support", "Critical", 90, [("Adatum Respiratory", "AeroVent 700", 28000), ("Contoso Medical", "BreathePro V5", 31000)]),
    ("PMON", "Patient Monitor", "Patient Monitoring", "High", 180, [("Contoso Medical", "VitalView M12", 9000), ("Fabrikam Biomed", "CardioSense 8", 7600)]),
    ("DEFIB", "Defibrillator", "Life Support", "Critical", 90, [("Fabrikam Biomed", "PulseGuard D3", 12500), ("Litware Clinical", "RhythmAid AED", 3400)]),
    ("INFP", "Infusion Pump", "Infusion", "High", 180, [("Tailspin Diagnostics", "FlowSure IP2", 3200), ("Contoso Medical", "DoseRight 400", 3900)]),
    ("US", "Ultrasound System", "Imaging", "Medium", 180, [("Northwind Imaging", "SonoClear 5", 42000), ("Fabrikam Biomed", "EchoLine U7", 38000)]),
    ("CT", "CT Scanner", "Imaging", "Critical", 90, [("Northwind Imaging", "HelixScan 128", 950000)]),
    ("MRI", "MRI Scanner", "Imaging", "Critical", 90, [("Northwind Imaging", "MagnaView 1.5T", 1400000)]),
    ("XRAY", "Digital X-Ray", "Imaging", "High", 180, [("Northwind Imaging", "RadiaDR 40", 160000), ("Litware Clinical", "MobiRay M2", 85000)]),
    ("ECG", "ECG Machine", "Patient Monitoring", "Medium", 365, [("Litware Clinical", "TraceECG 12", 5200)]),
    ("ANES", "Anaesthesia Workstation", "Surgical", "Critical", 90, [("Adatum Respiratory", "SomnaStation A9", 65000)]),
    ("AUTOC", "Autoclave", "Sterilisation", "High", 90, [("Tailspin Diagnostics", "SteriCycle 300", 48000)]),
    ("BGA", "Blood Gas Analyser", "Laboratory", "High", 90, [("Tailspin Diagnostics", "GasPoint 3", 21000)]),
    ("INCUB", "Infant Incubator", "Life Support", "Critical", 120, [("Adatum Respiratory", "NeoNest I4", 24000)]),
    ("ESU", "Electrosurgical Unit", "Surgical", "High", 180, [("Litware Clinical", "CautoMax 300", 18000)]),
]

DEPARTMENTS = [
    # code, name, building, floor, cost centre, {category: count}
    ("ICU", "Intensive Care Unit", "North Block", 3, "CC-3100", {"VENT": 8, "PMON": 10, "INFP": 10, "DEFIB": 2, "BGA": 1}),
    ("ED", "Emergency Department", "South Block", 0, "CC-1100", {"PMON": 6, "DEFIB": 3, "INFP": 5, "VENT": 2, "ECG": 2, "US": 1}),
    ("RAD", "Radiology", "Diagnostic Centre", 0, "CC-2200", {"CT": 1, "MRI": 1, "XRAY": 3, "US": 2}),
    ("CARD", "Cardiology", "North Block", 2, "CC-3200", {"ECG": 3, "PMON": 4, "DEFIB": 2, "US": 1}),
    ("OT", "Operating Theatres", "South Block", 2, "CC-4100", {"ANES": 5, "ESU": 5, "PMON": 5, "INFP": 4}),
    ("NICU", "Neonatal Intensive Care", "Women and Children", 1, "CC-5100", {"INCUB": 8, "VENT": 3, "PMON": 4, "INFP": 4}),
    ("LAB", "Clinical Laboratory", "Diagnostic Centre", 1, "CC-2300", {"BGA": 2}),
    ("ONC", "Oncology", "East Wing", 2, "CC-6100", {"INFP": 6, "PMON": 2}),
    ("WARD", "General Medical Wards", "East Wing", 3, "CC-6200", {"PMON": 4, "INFP": 6, "ECG": 1, "DEFIB": 1}),
    ("CSSD", "Central Sterile Services", "Service Block", -1, "CC-7100", {"AUTOC": 3}),
]

TECHNICIANS = [
    # name, primary, secondary, certification, on shift, max open
    ("Arjun Raghavan", "Life Support", ["Patient Monitoring"], "Level III", True, 6),
    ("Meera Iyer", "Imaging", ["General Biomedical"], "Level III", True, 5),
    ("Daniel Okafor", "Patient Monitoring", ["Infusion"], "Level II", True, 7),
    ("Kavya Nair", "Infusion", ["Patient Monitoring"], "Level II", True, 7),
    ("Rahul Menon", "Surgical", ["Sterilisation"], "Level II", False, 6),
    ("Sofia Alvarez", "Laboratory", ["General Biomedical"], "Level II", True, 6),
    ("Vikram Shetty", "Imaging", ["Surgical"], "Level II", False, 5),
    ("Ananya Krishnan", "Life Support", ["Infusion"], "Level II", True, 6),
    ("Thomas Mathew", "Sterilisation", ["Laboratory"], "Level I", True, 6),
    ("Priya Subramaniam", "Patient Monitoring", ["Life Support"], "Level I", False, 6),
    ("Hassan Qureshi", "General Biomedical", ["Infusion", "Patient Monitoring"], "Level I", True, 8),
    ("Lakshmi Pillai", "Surgical", ["Life Support"], "Level III", False, 5),
    ("Marcus Chen", "Life Support", ["Surgical"], "Level I", False, 6),
    ("Fatima Sheikh", "Infusion", ["General Biomedical"], "Level I", True, 7),
]

# Faults and parts are per device category, so a ventilator never gets an
# X-ray tube. List lengths and part prices are part of the seeded data set:
# changing them changes every generated number, including docs/expected-kpis.md.
FAULTS = {
    "VENT": ["Expiratory flow sensor fails calibration at start-up", "Disconnection alarm does not sound in alarm test",
             "Unit shuts down after 20 minutes on internal battery", "Measured FiO2 8% below set value", "Touchscreen unresponsive in lower half"],
    "DEFIB": ["Fails daily self-test with charge error", "Charge to 200 J takes longer than 10 seconds",
              "Battery indicator drops to empty after two shocks", "ECG trace noisy through pads", "Printer does not record event summary"],
    "INCUB": ["Air temperature 1.5 C above set point", "Skin temperature probe alarm with probe attached",
              "Humidifier reservoir low alarm when full", "Airflow alarm and fan noise", "Canopy latch does not hold"],
    "PMON": ["SpO2 module shows intermittent signal loss", "NIBP cuff fails to inflate", "Display flickers and resets to home screen",
             "ECG lead-off alarm with leads connected", "Battery does not hold charge beyond 30 minutes"],
    "ECG": ["Lead-off alarm with all ten leads connected", "Baseline wander on every lead", "Thermal printer prints faded traces",
            "Battery does not hold charge beyond 30 minutes", "Display flickers and resets to home screen"],
    "INFP": ["Occlusion alarm triggered with free-flowing line", "Door latch does not lock the cassette", "Rate accuracy outside 5% in check",
             "Keypad buttons stick", "Air-in-line sensor gives false alarms"],
    "US": ["Probe shows dead elements at edge of image", "Image freezes during live scanning", "Workstation fails to send images to PACS",
           "Over-temperature warning and loud cooling fan", "Trackball does not move the cursor"],
    "CT": ["Ring artefacts across axial images", "Gantry rotation error during warm-up", "Workstation fails to send images to PACS",
           "Tube cooling temperature warning", "Patient table stops during helical scan"],
    "MRI": ["Image artefacts traced to the head coil", "Helium level reading dropping faster than normal", "Workstation fails to send images to PACS",
            "Chiller temperature warning", "Patient table does not move into the bore"],
    "XRAY": ["Image artefacts across detector panel", "Detector loses wireless connection", "Workstation fails to send images to PACS",
             "Tube housing temperature warning", "Collimator light does not switch on"],
    "ANES": ["Fails leak test at the pre-use machine check", "Oxygen flush valve sticks open", "Vaporiser interlock not engaging",
             "Ventilator bellows does not reach set tidal volume", "CO2 absorber canister leaks"],
    "ESU": ["Return electrode alarm with pad attached", "Foot pedal intermittent", "Output power below set value in test",
            "Error code at power-on self-test", "Activation tone not audible"],
    "AUTOC": ["Chamber does not reach 134 C", "Door seal leaking steam", "Cycle aborts in drying phase", "Printer not recording cycle data"],
    "BGA": ["Calibration fails on pH electrode", "Sample probe blocked", "Reagent pack not recognised", "Results drift against QC material"],
}

PARTS = {
    "VENT": [("Expiratory flow sensor", "FS-220", 420), ("Internal battery pack 14.4V", "BP-144", 310), ("Oxygen sensor cell", "OC-90", 260), ("Main control board", "MCB-7", 3900)],
    "DEFIB": [("Therapy cable", "TC-22", 420), ("Battery pack 14.4V", "BP-144", 310), ("ECG patient cable", "EC-90", 260), ("High-voltage capacitor board", "HV-7", 3900)],
    "INCUB": [("Air temperature sensor", "AT-22", 420), ("Backup battery 12V", "BB-12", 310), ("Skin temperature probe", "ST-90", 260), ("Heater control board", "HC-7", 3900)],
    "PMON": [("SpO2 sensor cable", "SC-11", 85), ("NIBP pump", "NP-3", 190), ("LCD panel 12in", "LCD-12", 640), ("Battery pack 10.8V", "BP-108", 150)],
    "ECG": [("10-lead patient cable", "LC-10", 85), ("Thermal print head", "TH-3", 190), ("LCD panel 10in", "LCD-10", 640), ("Battery pack 10.8V", "BP-108", 150)],
    "INFP": [("Door latch kit", "DL-2", 60), ("Keypad membrane", "KM-4", 45), ("Air sensor", "AS-1", 120), ("Pump mechanism", "PM-9", 780)],
    "US": [("Beamformer board", "BF-43", 18500), ("Main processing unit", "MP-150", 42000), ("Cooling fan assembly", "CF-6", 2100),
           ("Convex transducer probe", "UP-5C", 6400), ("Trackball assembly", "TB-12", 3200)],
    "CT": [("Detector module", "DM-43", 18500), ("X-ray tube", "XT-150", 42000), ("Cooling pump", "CP-6", 2100),
           ("High-voltage cable", "HV-64", 6400), ("Gantry slip ring brush set", "SR-12", 3200)],
    "MRI": [("Head and neck RF coil", "RC-43", 18500), ("Cryogen cold head", "CH-150", 42000), ("Chiller water pump", "WP-6", 2100),
            ("Gradient amplifier module", "GA-64", 6400), ("Patient table drive motor", "TM-12", 3200)],
    "XRAY": [("Flat panel detector", "DP-43", 18500), ("X-ray tube", "XT-150", 42000), ("Collimator lamp and motor kit", "CL-6", 2100),
             ("High-voltage generator board", "HG-64", 6400), ("Detector battery and charger", "DB-12", 3200)],
    "ANES": [("Vaporiser interlock", "VI-3", 540), ("Breathing system flow sensor", "BF-2", 230), ("Gas mixer valve", "GM-8", 980), ("Ventilator bellows assembly", "VB-1", 1350)],
    "ESU": [("Return electrode monitor board", "RE-3", 540), ("Foot pedal", "FP-2", 230), ("High-frequency output transformer", "HF-8", 980), ("Output relay board", "OR-1", 1350)],
    "AUTOC": [("Door seal gasket", "DG-300", 280), ("Heating element", "HE-9", 1650), ("Thermal printer", "TP-2", 210)],
    "BGA": [("pH electrode", "PH-3", 690), ("Sample probe", "SP-7", 340), ("Reagent valve block", "RV-2", 1120)],
}

ROOT_CAUSES = ["Wear and Tear", "User Error", "Electrical Fault", "Software Fault", "Physical Damage", "Calibration Drift", "Unknown"]


def slug(name: str) -> str:
    return name.lower().replace(" ", ".")


def build(today: date, seed: int) -> dict[str, list[dict]]:
    rnd = random.Random(seed)
    now = datetime.combine(today, time(8, 0))
    start = now - timedelta(days=365)
    data: dict[str, list[dict]] = {k: [] for k in (
        "equipmentcategories", "hospitaldepartments", "equipmentlocations", "technicians", "equipment",
        "maintenanceschedules", "maintenancerequests", "maintenancehistory", "repairparts", "repaircosts",
        "approvalrecords", "notifications", "auditlogs")}

    cats = {}
    for code, name, skill, crit, pm, models in CATEGORIES:
        row = {"id": gid("cat", code), "sme_name": name, "sme_code": code, "sme_defaultcriticality": crit,
               "sme_pmintervaldays": pm, "sme_requiredskill": skill,
               "sme_description": f"{name} fleet. Serviced by technicians with {skill} skill."}
        data["equipmentcategories"].append(row)
        cats[code] = (row, models)

    depts, locs = {}, {}
    for code, name, building, floor, cc, _ in DEPARTMENTS:
        mgr = f"{code.lower()}.manager@{DOMAIN}"
        row = {"id": gid("dept", code), "sme_name": name, "sme_code": code, "sme_costcenter": cc,
               "sme_manageremail": mgr, "sme_businessunitname": f"Contoso Hospital - {name}"}
        data["hospitaldepartments"].append(row)
        depts[code] = row
        locs[code] = []
        for i in range(1, 4):
            room = f"{floor if floor >= 0 else 'B'}{i:02d}"
            lc = f"{building.split()[0][:5].upper()}-{code}-{100 * max(floor, 0) + i:03d}"
            lrow = {"id": gid("loc", code, i), "sme_name": f"{name} - Room {room}", "sme_locationcode": lc,
                    "sme_building": building, "sme_floor": floor, "sme_room": room, "sme_department": row["id"],
                    "department_code": code}
            data["equipmentlocations"].append(lrow)
            locs[code].append(lrow)

    techs: dict[str, rules.Technician] = {}
    for i, (name, prim, sec, cert, shift, mx) in enumerate(TECHNICIANS, start=1):
        tid = gid("tech", i)
        techs[tid] = rules.Technician(tid, name, prim, tuple(sec), cert, True, shift, 0, mx)
        data["technicians"].append({"id": tid, "sme_name": name, "sme_employeeid": f"TECH-{1000 + i}",
                                    "sme_email": f"{slug(name)}@{DOMAIN}", "sme_phone": f"+91 80 4000 {2100 + i}",
                                    "sme_primaryskill": prim, "sme_secondaryskills": ";".join(sec),
                                    "sme_certificationlevel": cert, "sme_isactive": True, "sme_onshift": shift,
                                    "sme_maxopenassignments": mx, "sme_openassignments": 0})

    equipment, n = [], 0
    for dcode, _dname, *_rest, mix in DEPARTMENTS:
        for ccode, count in mix.items():
            crow, models = cats[ccode]
            for k in range(count):
                n += 1
                manu, model, cost = models[k % len(models)]
                purchased = today - timedelta(days=rnd.randint(200, 3400))
                warranty_years = 2 if cost < 20000 else 5
                eq = {"id": gid("eq", n), "sme_assettag": f"MEQ-{n:05d}",
                      "sme_name": f"{crow['sme_name']} {dcode}-{k + 1:02d}",
                      "sme_serialnumber": f"{manu.split()[0][:3].upper()}-{ccode}-{rnd.randint(100000, 999999)}",
                      "sme_manufacturer": manu, "sme_model": model, "sme_purchasedate": purchased.isoformat(),
                      "sme_purchasecost": round(cost * rnd.uniform(0.92, 1.08), -1),
                      "sme_warrantyexpiry": (purchased + timedelta(days=365 * warranty_years)).isoformat(),
                      "sme_servicestatus": "Available", "sme_criticality": crow["sme_defaultcriticality"],
                      "sme_lastservicedate": "", "sme_nextpmdue": "",
                      "sme_category": crow["id"], "sme_department": depts[dcode]["id"],
                      "sme_location": rnd.choice(locs[dcode])["id"],
                      "category_code": ccode, "department_code": dcode, "required_skill": crow["sme_requiredskill"],
                      "pm_days": crow["sme_pmintervaldays"]}
                equipment.append(eq)
    # A few devices in use and one retired, to show every status.
    for eq in rnd.sample(equipment, 18):
        eq["sme_servicestatus"] = "In Use"
    retired = [e for e in equipment if e["category_code"] == "INFP"][0]
    retired["sme_servicestatus"] = "Retired"

    # Preventive schedules: last performed somewhere inside one interval, so some are now overdue.
    schedules = {}
    for eq in equipment:
        if eq["sme_servicestatus"] == "Retired":
            continue
        days = eq["pm_days"]
        last = today - timedelta(days=rnd.randint(int(days * 0.15), int(days * 1.12)))
        s = {"id": gid("sch", eq["id"]), "sme_name": f"PM - {eq['sme_name']}", "sme_frequencydays": days,
             "sme_lastperformed": last.isoformat(), "sme_nextdue": rules.next_pm_due(last, days).isoformat(),
             "sme_reminderdays": 14 if days >= 180 else 7, "sme_lastreminderon": "",
             "sme_tasklist": "Visual inspection; electrical safety test; performance verification against manufacturer checklist; clean and label.",
             "sme_isactive": True, "sme_equipment": eq["id"]}
        schedules[eq["id"]] = s

    # Requests over the year, replayed in time order.
    events = []
    active = [e for e in equipment if e["sme_servicestatus"] != "Retired"]
    kinds = ["Breakdown", "Preventive", "Calibration", "Inspection"]
    for _ in range(300):
        t = start + timedelta(minutes=rnd.randint(0, 365 * 24 * 60))
        events.append((t, rnd.choices(kinds, [58, 30, 8, 4])[0], rnd.choice(active), None))
    # The last week is busier, so the dashboard has open work in every state.
    for _ in range(26):
        t = now - timedelta(minutes=rnd.randint(30, 7 * 24 * 60))
        events.append((t, rnd.choices(kinds, [65, 25, 7, 3])[0], rnd.choice(active), None))
    # Fixed cases: critical breakdowns of different ages, and a critical
    # anaesthesia fault while no surgical technician is on shift (stays unassigned).
    by_cat = lambda c: [e for e in active if e["category_code"] == c]
    for hours, code, prio in ((1.5, "ANES", "Critical"), (3, "VENT", "Critical"), (11, "INCUB", "Critical"),
                              (19, "DEFIB", "Critical"), (30, "CT", "Critical"), (6, "PMON", "High")):
        events.append((now - timedelta(hours=hours), "Breakdown", rnd.choice(by_cat(code)), prio))
    events.sort(key=lambda e: e[0])

    requests, open_by_tech = [], {tid: [] for tid in techs}
    reporters = [f"nurse.{d.lower()}@{DOMAIN}" for d, *_ in DEPARTMENTS]
    seq = 0
    for t, rtype, eq, forced in events:
        # Close work finished before this point so workload is right at assignment time.
        for tid, lst in open_by_tech.items():
            lst[:] = [r for r in lst if r["_finish"] > t]
            techs[tid].open_assignments = len(lst)
        if forced:
            priority = forced
        elif rtype == "Breakdown":
            crit = eq["sme_criticality"]
            priority = rnd.choices(["Critical", "High", "Medium", "Low"],
                                   [50, 35, 12, 3] if crit == "Critical" else [8, 37, 40, 15])[0]
        else:
            priority = "Medium" if rtype != "Inspection" else "Low"
        seq += 1
        # Requests still open at time t (their stored status is the final one, so pass "Assigned").
        open_then = [{"equipment_id": x["sme_equipment"], "request_type": x["sme_requesttype"], "status": "Assigned",
                      "sme_requestnumber": x["sme_requestnumber"]} for x in requests if x["_open_at"](t)]
        dup = rules.is_duplicate_request(eq["id"], rtype, open_then)
        due = rules.due_date_for(priority, t)
        skill = eq["required_skill"]
        # On-shift flags only describe today; for the past, everyone counts as on shift.
        if t > now - timedelta(hours=12):
            pool = list(techs.values())
        else:
            pool = [rules.Technician(**{**x.__dict__, "on_shift": True}) for x in techs.values()]
        res = rules.assign_technician(skill, priority, pool)
        r = {"id": gid("req", seq), "sme_requestnumber": f"MR-{t:%y%m}-{seq:05d}",
             "sme_title": f"{rtype}: {eq['sme_name']}", "sme_requesttype": rtype, "sme_priority": priority,
             "sme_status": "New", "sme_reportedon": t, "sme_duedate": due, "sme_equipment": eq["id"],
             "sme_assignedtechnician": "", "sme_assignedon": "", "sme_startedon": "", "sme_completedon": "",
             "sme_verifiedon": "", "sme_rootcause": "", "sme_downtimehours": "", "sme_escalationlevel": 0,
             "sme_lastescalatedon": "", "sme_progressnotes": "", "sme_resolutionnotes": "",
             "sme_schedule": schedules.get(eq["id"], {}).get("id", "") if rtype == "Preventive" else "",
             "reported_by": rnd.choice(reporters) if rtype == "Breakdown" else f"biomed.lead@{DOMAIN}",
             "sme_description": (rnd.choice(FAULTS[eq["category_code"]]) + ". Reported by ward staff; device tagged and removed from use."
                                 if rtype == "Breakdown" else
                                 f"Scheduled {rtype.lower()} as per manufacturer service manual and hospital PM policy."),
             "sme_assignmentnote": res.reason, "equipment_name": eq["sme_name"], "department_code": eq["department_code"],
             "_finish": datetime.max}
        if dup:
            r["sme_status"] = "Duplicate"
            r["sme_assignmentnote"] = f"Duplicate of {dup['sme_requestnumber']}"
            r["_open_at"] = lambda _t: False
            requests.append(r)
            continue
        if res.technician:
            tech = res.technician
            tid = tech.id
            assigned = t + timedelta(minutes=rnd.randint(1, 4))
            started = assigned + timedelta(hours={"Critical": 0.7, "High": 2, "Medium": 10, "Low": 30}[priority] * rnd.uniform(0.4, 1.6))
            work = timedelta(hours=rnd.uniform(1.5, 9) if rtype == "Breakdown" else rnd.uniform(0.8, 3))
            if rtype == "Breakdown" and rnd.random() < 0.18:
                work += timedelta(hours=rnd.uniform(24, 96))  # waited for parts
            if t > now - timedelta(days=7):
                # Recent work queues behind other jobs and waits for parts more often.
                started += timedelta(hours={"Critical": 1, "High": 6, "Medium": 30, "Low": 60}[priority] * rnd.uniform(0.5, 2.5))
                work *= rnd.uniform(2, 5)
                if rtype == "Breakdown" and rnd.random() < 0.35:
                    work += timedelta(hours=rnd.uniform(48, 120))
            if forced:
                # Fixed cases stay open: the 3 h one has started, the older ones are stuck.
                age = (now - t).total_seconds() / 3600
                started = t + timedelta(hours=0.8 if age < 4 else age + 1 if age < 12 else 1.5)
                work = timedelta(hours=80)
            completed = started + work
            verified = completed + timedelta(hours=rnd.uniform(1, 20))
            r.update(sme_assignedtechnician=tid, sme_assignedon=assigned, _finish=completed)
            if completed <= now:
                r.update(sme_status="Verified" if verified <= now else "Completed", sme_startedon=started,
                         sme_completedon=completed, sme_verifiedon=verified if verified <= now else "",
                         sme_downtimehours=round((completed - t).total_seconds() / 3600, 2),
                         sme_resolutionnotes=("Replaced faulty component, ran full performance and electrical safety checks; device returned to service."
                                              if rtype == "Breakdown" else "Checklist completed; all readings within manufacturer tolerance."),
                         sme_rootcause=rnd.choice(ROOT_CAUSES) if rtype == "Breakdown" else "")
            elif started <= now:
                r.update(sme_status=rnd.choice(["In Progress", "In Progress", "Awaiting Parts"]), sme_startedon=started,
                         sme_progressnotes="Fault reproduced on bench. Diagnostics running.")
            else:
                r["sme_status"] = "Assigned"
            open_by_tech[tid].append(r)
            techs[tid].open_assignments = len(open_by_tech[tid])
        r["_open_at"] = (lambda rr: (lambda when: rr["sme_reportedon"] <= when < rr["_finish"]))(r)
        requests.append(r)

    # Escalation levels as SME-EscalateCriticalBreakdowns would have left them.
    for r in requests:
        if r["sme_requesttype"] == "Breakdown" and r["sme_status"] in rules.OPEN_STATUSES:
            lvl = rules.escalation_level(r["sme_priority"], r["sme_status"], r["sme_reportedon"], now)
            if lvl:
                r["sme_escalationlevel"] = lvl
                r["sme_lastescalatedon"] = now - timedelta(minutes=rnd.randint(5, 25))

    # Equipment status and dates from the requests.
    eq_by_id = {e["id"]: e for e in equipment}
    for r in requests:
        eq = eq_by_id[r["sme_equipment"]]
        if r["sme_status"] in ("Completed", "Verified"):
            done = r["sme_completedon"].date().isoformat()
            if done > (eq["sme_lastservicedate"] or ""):
                eq["sme_lastservicedate"] = done
            if r["sme_requesttype"] == "Preventive" and eq["id"] in schedules:
                s = schedules[eq["id"]]
                if done > s["sme_lastperformed"]:
                    s["sme_lastperformed"] = done
                    s["sme_nextdue"] = rules.next_pm_due(r["sme_completedon"].date(), s["sme_frequencydays"]).isoformat()
    for eq in equipment:
        opens = [r for r in requests if r["sme_equipment"] == eq["id"] and r["sme_status"] in rules.OPEN_STATUSES]
        status = eq["sme_servicestatus"]
        for r in sorted(opens, key=lambda x: x["sme_reportedon"]):
            status = rules.equipment_status_after(r["sme_requesttype"], r["sme_priority"], r["sme_status"], status, len(opens) - 1)
        eq["sme_servicestatus"] = status
        if eq["id"] in schedules:
            eq["sme_nextpmdue"] = schedules[eq["id"]]["sme_nextdue"]
            if not eq["sme_lastservicedate"]:
                eq["sme_lastservicedate"] = schedules[eq["id"]]["sme_lastperformed"]

    # PM reminders already sent today for schedules inside their window.
    for s in schedules.values():
        nd = date.fromisoformat(s["sme_nextdue"])
        if rules.pm_reminder_due(nd, s["sme_reminderdays"], None, today):
            s["sme_lastreminderon"] = today.isoformat()

    # Parts, costs, approvals and history for finished work.
    tech_rate = 45.0
    for r in requests:
        eq = eq_by_id[r["sme_equipment"]]
        if r["sme_status"] not in ("Completed", "Verified", "In Progress", "Awaiting Parts"):
            continue
        hours = float(r["sme_downtimehours"] or 2)
        labour = round(min(hours, 10) * tech_rate, 2)
        cost_rows = [("Labour", f"Technician time ({min(hours, 10):.1f} h)", labour)]
        if r["sme_requesttype"] == "Breakdown" and r["sme_status"] != "In Progress":
            opts = PARTS[eq["category_code"]]
            # Expensive parts mostly on expensive devices.
            if eq["sme_purchasecost"] < 100000:
                opts = [p for p in opts if p[2] < 10000]
            k = rnd.choice([1, 1, 1, 2])
            parts_total = 0.0
            for j, (pname, pno, unit) in enumerate(rnd.sample(opts, k)):
                qty = 1 if unit > 500 else rnd.randint(1, 2)
                data["repairparts"].append({"id": gid("part", r["id"], j), "sme_name": pname, "sme_partnumber": pno,
                                            "sme_quantity": qty, "sme_unitcost": unit, "sme_linetotal": qty * unit,
                                            "sme_supplier": eq["sme_manufacturer"], "sme_maintenancerequest": r["id"]})
                parts_total += qty * unit
            cost_rows.append(("Parts", "Replacement parts", parts_total))
            if eq["sme_purchasecost"] > 100000 and rnd.random() < 0.5:
                cost_rows.append(("Vendor Service", "Manufacturer field engineer visit", rnd.choice([1800, 2400, 3600])))
        for j, (ctype, desc, amount) in enumerate(cost_rows):
            cid = gid("cost", r["id"], j)
            route = rules.approval_route("Repair Cost", amount)
            appr_status = "Not Required"
            appr_id = ""
            if route:
                appr_id = gid("appr", cid)
                asked = (r["sme_startedon"] or r["sme_reportedon"]) + timedelta(hours=1)
                pending = r["sme_status"] in ("In Progress", "Awaiting Parts") or asked > now - timedelta(hours=30)
                rejected = not pending and rnd.random() < 0.08
                level = 1 if (not pending and rnd.random() < 0.2) else 0
                status = "Pending" if pending else ("Rejected" if rejected else "Approved")
                appr_status = {"Pending": "Pending", "Rejected": "Rejected", "Approved": "Approved"}[status]
                # A decided two-approver record ends with the administrator (smem.rules.approval_after_answer).
                if not pending and len(route) > 1:
                    level = 1
                approver = f"{eq['department_code'].lower()}.manager@{DOMAIN}" if level == 0 else f"hospital.admin@{DOMAIN}"
                data["approvalrecords"].append({
                    "id": appr_id, "sme_name": f"Repair cost approval - {r['sme_requestnumber']}", "sme_approvaltype": "Repair Cost",
                    "sme_status": status, "sme_amount": amount,
                    "sme_justification": f"{desc} for {eq['sme_name']} ({eq['sme_model']}). Device is {eq['sme_criticality'].lower()} criticality; repair restores it to service.",
                    "sme_requestedon": asked, "sme_duedate": asked + timedelta(hours=48),
                    "sme_respondedon": "" if pending else asked + timedelta(hours=rnd.uniform(2, 60) if level else rnd.uniform(1, 40)),
                    "sme_approveremail": approver, "sme_comments": "" if pending else ("Approved. Proceed with repair." if not rejected else "Rejected: get a second vendor quote first."),
                    "sme_escalationlevel": level, "sme_flowrunid": "", "sme_equipment": eq["id"],
                    "sme_maintenancerequest": r["id"], "requested_by": f"biomed.lead@{DOMAIN}"})
            data["repaircosts"].append({"id": cid, "sme_name": desc, "sme_costtype": ctype, "sme_amount": amount,
                                        "sme_incurredon": (r["sme_completedon"] or now).date().isoformat(),
                                        "sme_approvalstatus": appr_status, "sme_maintenancerequest": r["id"],
                                        "sme_approvalrecord": appr_id})
        if r["sme_status"] in ("Completed", "Verified"):
            total = sum(c[2] for c in cost_rows)
            etype = {"Breakdown": "Breakdown Repair", "Preventive": "Preventive Maintenance",
                     "Calibration": "Calibration", "Inspection": "Inspection"}[r["sme_requesttype"]]
            data["maintenancehistory"].append({
                "id": gid("hist", r["id"]), "sme_name": f"{etype} - {r['sme_requestnumber']}", "sme_eventtype": etype,
                "sme_eventdate": r["sme_completedon"], "sme_details": r["sme_resolutionnotes"],
                # What SME-UpdateEquipmentStatus set when the request was raised.
                "sme_statusbefore": rules.equipment_status_after(r["sme_requesttype"], r["sme_priority"], "New", "Available", 0),
                "sme_statusafter": "Available", "sme_downtimehours": r["sme_downtimehours"], "sme_cost": round(total, 2),
                "sme_equipment": eq["id"], "sme_maintenancerequest": r["id"], "sme_technician": r["sme_assignedtechnician"]})

    # Two replacement requests and one maintenance approval, all open, to show those types.
    old = sorted((e for e in equipment if e["sme_servicestatus"] != "Retired"), key=lambda e: e["sme_purchasedate"])
    for i, eq in enumerate(old[:2]):
        amount = round(eq["sme_purchasecost"] * 1.12, -2)
        route = rules.approval_route("Replacement", amount)
        data["approvalrecords"].append({
            "id": gid("repl", eq["id"]), "sme_name": f"Replacement - {eq['sme_name']}", "sme_approvaltype": "Replacement",
            "sme_status": "Pending" if i == 0 else "Escalated", "sme_amount": amount,
            "sme_justification": f"{eq['sme_model']} purchased {eq['sme_purchasedate']} is past its service life; repeated breakdowns and parts no longer stocked.",
            "sme_requestedon": now - timedelta(hours=20 if i == 0 else 70), "sme_duedate": now + timedelta(hours=28) if i == 0 else now - timedelta(hours=22),
            "sme_respondedon": "", "sme_approveremail": f"{eq['department_code'].lower()}.manager@{DOMAIN}" if i == 0 else f"hospital.admin@{DOMAIN}",
            "sme_comments": "", "sme_escalationlevel": 0 if i == 0 else len(route), "sme_flowrunid": "",
            "sme_equipment": eq["id"], "sme_maintenancerequest": "", "requested_by": f"biomed.lead@{DOMAIN}"})
    mri = [e for e in equipment if e["category_code"] == "MRI"][0]
    data["approvalrecords"].append({
        "id": gid("maint", mri["id"]), "sme_name": f"Planned downtime - {mri['sme_name']} coil upgrade", "sme_approvaltype": "Maintenance",
        "sme_status": "Pending", "sme_amount": "", "sme_justification": "Vendor firmware and coil upgrade needs 6 hours of scanner downtime on Sunday morning.",
        "sme_requestedon": now - timedelta(hours=5), "sme_duedate": now + timedelta(hours=43), "sme_respondedon": "",
        "sme_approveremail": f"biomed.lead@{DOMAIN}", "sme_comments": "", "sme_escalationlevel": 0, "sme_flowrunid": "",
        "sme_equipment": mri["id"], "sme_maintenancerequest": "", "requested_by": f"rad.manager@{DOMAIN}"})

    # Registration history for every device.
    for eq in equipment:
        data["maintenancehistory"].append({
            "id": gid("reg", eq["id"]), "sme_name": f"Registered {eq['sme_assettag']}", "sme_eventtype": "Registration",
            "sme_eventdate": datetime.combine(date.fromisoformat(eq["sme_purchasedate"]), time(10, 0)),
            "sme_details": f"Commissioned and acceptance tested. Serial {eq['sme_serialnumber']}.", "sme_statusbefore": "",
            "sme_statusafter": "Available", "sme_downtimehours": "", "sme_cost": "", "sme_equipment": eq["id"],
            "sme_maintenancerequest": "", "sme_technician": ""})

    # Notifications and audit entries for the last few days.
    tname = {t.id: t for t in techs.values()}
    recent = [r for r in requests if r["sme_reportedon"] > now - timedelta(days=4)]
    for r in recent:
        if r["sme_assignedtechnician"]:
            t = tname[r["sme_assignedtechnician"]]
            key = rules.notification_key("ASSIGN", r["id"], r["sme_assignedtechnician"])
            data["notifications"].append({
                "id": gid("ntf", key), "sme_name": f"New assignment {r['sme_requestnumber']} ({r['sme_priority']})",
                "sme_dedupekey": key, "sme_channel": "Teams", "sme_type": "Assignment", "sme_status": "Sent",
                "sme_recipient": f"{slug(t.name)}@{DOMAIN}", "sme_body": f"{r['sme_title']} is assigned to you. Due {r['sme_duedate']:%d %b %H:%M}.",
                "sme_senton": r["sme_assignedon"], "sme_error": "", "sme_relatedrequest": r["id"], "sme_relatedequipment": r["sme_equipment"]})
            data["auditlogs"].append({
                "id": gid("aud", key), "sme_name": f"Assigned {r['sme_requestnumber']} to {t.name}", "sme_eventtype": "Assignment",
                "sme_severity": "Info", "sme_tablename": "sme_maintenancerequest", "sme_recordid": r["id"], "sme_actor": "SME-AssignTechnician",
                "sme_details": json.dumps({"rule": r["sme_assignmentnote"], "priority": r["sme_priority"]}), "sme_flowname": "SME-AssignTechnician",
                "sme_flowrunid": f"08585{int(hashlib.sha1(key.encode()).hexdigest(), 16) % 10**15:015d}", "sme_occurredon": r["sme_assignedon"]})
        if r["sme_escalationlevel"]:
            key = rules.notification_key(f"ESC{r['sme_escalationlevel']}", r["id"], today)
            data["notifications"].append({
                "id": gid("ntf", key), "sme_name": f"Escalation level {r['sme_escalationlevel']}: {r['sme_requestnumber']}",
                "sme_dedupekey": key, "sme_channel": "Teams", "sme_type": "Escalation", "sme_status": "Sent",
                "sme_recipient": "Biomedical Engineering / Alerts", "sme_body": f"{r['sme_priority']} breakdown {r['sme_title']} is still {r['sme_status'].lower()}.",
                "sme_senton": r["sme_lastescalatedon"], "sme_error": "", "sme_relatedrequest": r["id"], "sme_relatedequipment": r["sme_equipment"]})
    for s in schedules.values():
        if s["sme_lastreminderon"] == today.isoformat():
            key = rules.notification_key("PMREMINDER", s["id"], s["sme_nextdue"])
            eq = eq_by_id[s["sme_equipment"]]
            data["notifications"].append({
                "id": gid("ntf", key), "sme_name": f"PM due {s['sme_nextdue']}: {eq['sme_name']}", "sme_dedupekey": key,
                "sme_channel": "Email", "sme_type": "PM Reminder", "sme_status": "Sent",
                "sme_recipient": f"{eq['department_code'].lower()}.manager@{DOMAIN};biomed.lead@{DOMAIN}",
                "sme_body": f"Preventive maintenance for {eq['sme_name']} is due on {s['sme_nextdue']}.",
                "sme_senton": now - timedelta(hours=2), "sme_error": "", "sme_relatedrequest": "", "sme_relatedequipment": eq["id"]})
    # One failed delivery and its error log, to show the failure path.
    data["notifications"].append({
        "id": gid("ntf", "fail1"), "sme_name": "Daily equipment report", "sme_dedupekey": rules.notification_key("DAILYREPORT", "all", today - timedelta(days=2)),
        "sme_channel": "Teams", "sme_type": "Report", "sme_status": "Failed", "sme_recipient": "Biomedical Engineering / Alerts",
        "sme_body": "", "sme_senton": "", "sme_error": "Teams PostMessageToConversation returned 429 after 4 retries; email copy was sent.",
        "sme_relatedrequest": "", "sme_relatedequipment": ""})
    data["auditlogs"].append({
        "id": gid("aud", "fail1"), "sme_name": "SME-DailyWeeklyReports: Teams post failed", "sme_eventtype": "Flow Error",
        "sme_severity": "Warning", "sme_tablename": "", "sme_recordid": "", "sme_actor": "SME-DailyWeeklyReports",
        "sme_details": json.dumps({"action": "Post_report_to_Teams", "status": 429, "retries": 4, "fallback": "email sent"}),
        "sme_flowname": "SME-DailyWeeklyReports", "sme_flowrunid": "08584921733215550001",
        "sme_occurredon": datetime.combine(today - timedelta(days=2), time(18, 1))})

    # Final technician workload from today's open requests.
    for row in data["technicians"]:
        row["sme_openassignments"] = sum(1 for r in requests if r["sme_assignedtechnician"] == row["id"] and r["sme_status"] in rules.OPEN_STATUSES)

    for eq in equipment:
        data["equipment"].append({k: v for k, v in eq.items() if k not in ("required_skill", "pm_days")})
    data["maintenanceschedules"] = list(schedules.values())
    for r in requests:
        data["maintenancerequests"].append({k: v for k, v in r.items() if not k.startswith("_")})
    return data


def fmt(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.2f}"
    return v


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--today", default="2026-12-18")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    today = date.fromisoformat(args.today)
    data = build(today, args.seed)
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    for name, rows in data.items():
        cols = list(dict.fromkeys(k for r in rows for k in r))
        with open(out / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")  # LF, as committed
            w.writeheader()
            for r in rows:
                w.writerow({k: fmt(r.get(k, "")) for k in cols})
        print(f"{name:22s} {len(rows):5d} rows")


if __name__ == "__main__":
    main()
