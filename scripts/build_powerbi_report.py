"""Write the five report pages (PBIR) of powerbi/SmartMedical.Report.

    python scripts/build_powerbi_report.py

Overview, Breakdowns, Expenditure, Preventive Maintenance and Technicians.
Page and visual names are hashes of their titles, so a rerun changes only what changed.
"""
import hashlib
import json
import pathlib
import shutil

defn = pathlib.Path(__file__).resolve().parent.parent / "powerbi/SmartMedical.Report/definition"
VS = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.16.0/schema.json"
PS = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.2.0/schema.json"
W, H, M, G = 1920, 1080, 24, 16


def uid(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def measure(name):
    return {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "KPIs"}}, "Property": name}},
            "queryRef": f"KPIs.{name}", "nativeQueryRef": name}


def col(table, name):
    return {"field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}},
            "queryRef": f"{table}.{name}", "nativeQueryRef": name}


def not_blank(table, column):
    return {"name": uid(table, column, "notblank"),
            "field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}},
            "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"Not": {"Expression": {"In": {
                           "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}}],
                           "Values": [[{"Literal": {"Value": "null"}}]]}}}}}]}}


def visual(page, key, vtype, box, roles, title=None, objects=None, sort=None, filters=None):
    x, y, w, h = box
    v = {"visualType": vtype, "query": {"queryState": {r: {"projections": p} for r, p in roles.items()}}}
    if sort:
        v["query"]["sortDefinition"] = {"sort": [{"field": sort[0]["field"], "direction": sort[1]}], "isDefaultSort": False}
    if objects:
        v["objects"] = objects
    if title:
        v["visualContainerObjects"] = {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{title}'"),
                                                                 "fontSize": lit("14D")}}]}
    v["drillFilterOtherVisuals"] = True
    out = {"$schema": VS, "name": uid(page, key),
           "position": {"x": x, "y": y, "z": 0, "height": h, "width": w, "tabOrder": 0}, "visual": v}
    if filters:
        out["filterConfig"] = {"filters": filters}
    return out


def card(page, name, box):
    return visual(page, name, "card", box, {"Values": [measure(name)]})


def slicers(page):
    dd = {"data": [{"properties": {"mode": lit("'Dropdown'")}}]}
    return [visual(page, "s-dept", "slicer", (M, M, 420, 86), {"Values": [col("Hospital Departments", "Name")]},
                   "Department", dd),
            visual(page, "s-cat", "slicer", (M + 420 + G, M, 420, 86), {"Values": [col("Equipment Categories", "Name")]},
                   "Equipment category", dd)]


def row(n, y, h, x0=M, width=W - 2 * M):
    w = (width - (n - 1) * G) / n
    return [(round(x0 + i * (w + G)), y, round(w), h) for i in range(n)]


TOP = M + 86 + G            # below the slicers
pages = {}

p = "Overview"
cards = ["Total Equipment", "Availability Rate", "Open Requests", "Critical Alerts",
         "Overdue PM", "Maintenance Completion Rate", "PM Compliance", "MTTR (h)"]
vs = slicers(p) + [card(p, c, b) for c, b in zip(cards, row(8, TOP, 150))]
y2 = TOP + 150 + G
vs.append(visual(p, "dept-status", "barChart", (M, y2, W - 2 * M, H - y2 - M),
                 {"Category": [col("Hospital Departments", "Name")], "Y": [measure("Total Equipment")],
                  "Series": [col("Equipment", "Service Status")]}, "Equipment by department and service status"))
pages[p] = vs

p = "Breakdowns"
vs = slicers(p) + [card(p, c, b) for c, b in zip(["Breakdowns", "MTTR (h)", "Critical Alerts", "Overdue Requests"], row(4, TOP, 130))]
y2 = TOP + 130 + G
h2 = (H - y2 - M - G) // 2
vs.append(visual(p, "by-month", "lineClusteredColumnComboChart", (M, y2, W - 2 * M, h2),
                 {"Category": [col("Date", "Month Label")], "Y": [measure("Breakdowns")], "Y2": [measure("Breakdowns 3M Avg")]},
                 "Breakdowns by month, with 3-month average"))
b1, b2 = row(2, y2 + h2 + G, h2)
vs.append(visual(p, "by-cat", "clusteredBarChart", b1, {"Category": [col("Equipment Categories", "Name")], "Y": [measure("Breakdowns")]},
                 "Breakdowns by equipment category", sort=(measure("Breakdowns"), "Descending")))
vs.append(visual(p, "by-cause", "clusteredBarChart", b2, {"Category": [col("Maintenance Requests", "Root Cause")], "Y": [measure("Breakdowns")]},
                 "Breakdowns by root cause (diagnosed)", sort=(measure("Breakdowns"), "Descending"),
                 filters=[not_blank("Maintenance Requests", "Root Cause")]))
pages[p] = vs

p = "Expenditure"
vs = slicers(p) + [card(p, c, b) for c, b in zip(["Maintenance Expenditure", "Pending Approval Amount", "Cost per Breakdown"], row(3, TOP, 130))]
y2 = TOP + 130 + G
h2 = (H - y2 - M - G) // 2
vs.append(visual(p, "spend-month", "clusteredColumnChart", (M, y2, W - 2 * M, h2),
                 {"Category": [col("Date", "Month Label")], "Y": [measure("Maintenance Expenditure")]}, "Maintenance expenditure by month"))
b1, b2 = row(2, y2 + h2 + G, h2)
vs.append(visual(p, "spend-type", "donutChart", b1, {"Category": [col("Repair Costs", "Cost Type")], "Y": [measure("Maintenance Expenditure")]},
                 "Expenditure by cost type"))
vs.append(visual(p, "cpb-cat", "clusteredBarChart", b2, {"Category": [col("Equipment Categories", "Name")], "Y": [measure("Cost per Breakdown")]},
                 "Cost per breakdown by equipment category", sort=(measure("Cost per Breakdown"), "Descending")))
pages[p] = vs

p = "Preventive Maintenance"
vs = slicers(p) + [card(p, c, b) for c, b in zip(["PM Compliance", "PM Due", "PM On Time", "Overdue PM"], row(4, TOP, 130))]
y2 = TOP + 130 + G
b1, b2 = row(2, y2, H - y2 - M)
vs.append(visual(p, "pm-cat", "clusteredBarChart", b1, {"Category": [col("Equipment Categories", "Name")], "Y": [measure("PM Due")]},
                 "Preventive maintenance due by equipment category", sort=(measure("PM Due"), "Descending")))
vs.append(visual(p, "pm-table", "tableEx", b2,
                 {"Values": [col("Maintenance Schedules", "Name"), col("Maintenance Schedules", "Next Due"),
                             col("Maintenance Schedules", "Frequency (days)")]},
                 "PM schedules by next due date", sort=(col("Maintenance Schedules", "Next Due"), "Ascending")))
pages[p] = vs

p = "Technicians"
vs = slicers(p) + [card(p, c, b) for c, b in zip(["Technician Open Assignments", "Technician Utilisation", "Completed Requests"], row(3, TOP, 130))]
y2 = TOP + 130 + G
b1, b2 = row(2, y2, H - y2 - M)
vs.append(visual(p, "tech-open", "clusteredBarChart", b1, {"Category": [col("Technicians", "Full Name")], "Y": [measure("Technician Open Assignments")]},
                 "Open assignments by technician", sort=(measure("Technician Open Assignments"), "Descending"),
                 filters=[not_blank("Technicians", "Full Name")]))
vs.append(visual(p, "tech-table", "tableEx", b2,
                 {"Values": [col("Technicians", "Full Name"), col("Technicians", "Primary Skill"), measure("Completed Requests"),
                             col("Technicians", "Max Open Assignments")]},
                 "Requests completed per technician", sort=(measure("Completed Requests"), "Descending")))
pages[p] = vs

pdir = defn / "pages"
shutil.rmtree(pdir)
pdir.mkdir()
order = []
for name, visuals in pages.items():
    pid = uid("page", name)
    order.append(pid)
    (pdir / pid / "visuals").mkdir(parents=True)
    (pdir / pid / "page.json").write_text(json.dumps({"$schema": PS, "name": pid, "displayName": name,
                                                       "displayOption": "FitToPage", "height": H, "width": W}, indent=2), encoding="utf-8", newline="\n")
    for v in visuals:
        (pdir / pid / "visuals" / v["name"]).mkdir()
        (pdir / pid / "visuals" / v["name"] / "visual.json").write_text(json.dumps(v, indent=2), encoding="utf-8", newline="\n")
(pdir / "pages.json").write_text(json.dumps({
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
    "pageOrder": order, "activePageName": order[0]}, indent=2), encoding="utf-8", newline="\n")
print({k: len(v) for k, v in pages.items()})
