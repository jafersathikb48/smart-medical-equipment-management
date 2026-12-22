"""Write the Power BI semantic model (TMDL) from powerbi/csv-queries.pq and powerbi/measures.dax.

    python scripts/build_powerbi_model.py [data-folder]

data-folder is the CsvFolder parameter, the full path of data/ ending with a
backslash (default C:\\projects\\smart-medical-equipment-management\\data\\).
Run it after changing a query or a measure, then open powerbi/SmartMedical.pbip.
"""
import pathlib
import re
import sys

repo = pathlib.Path(__file__).resolve().parent.parent
out = repo / "powerbi/SmartMedical.SemanticModel/definition"
csv_folder = sys.argv[1] if len(sys.argv) > 1 else "C:\\projects\\smart-medical-equipment-management\\data\\"

pq = (repo / "powerbi/csv-queries.pq").read_text(encoding="utf-8")
blocks = {}
for m in re.finditer(r"^// ---- ([^\n(]+?)\s*(?:\(.*?\))?\n(.*?)(?=^// ---- |\Z)", pq, re.S | re.M):
    name, body = m.group(1).strip(), m.group(2)
    body = "\n".join(l for l in body.splitlines() if not (l.startswith("//")))
    blocks[name] = body.strip()

T = "\t"
def indent(text, n):
    return "\n".join((T * n + l) if l.strip() else "" for l in text.splitlines())

def q(name):
    return f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) or name == "Date" else name

# column types: anything not listed is text
types = {
    "Equipment": {"Purchase Date": "date", "Warranty Expiry": "date", "Last Service Date": "date", "Next PM Due": "date"},
    "Maintenance Requests": {**{c: "datetime" for c in ["Reported On", "Due Date", "Assigned On", "Started On", "Completed On", "Verified On", "Modified On"]},
                             "Downtime (hours)": "double", "Escalation Level": "int64", "Reported Date": "date"},
    "Repair Costs": {"Amount": "decimal", "Incurred On": "date"},
    "Maintenance Schedules": {"Frequency (days)": "int64", "Last Performed": "date", "Next Due": "date", "Reminder Days": "int64", "Active": "boolean"},
    "Technicians": {"Active": "boolean", "On Shift": "boolean", "Max Open Assignments": "int64", "Open Assignments": "int64"},
    "Hospital Departments": {},
    "Equipment Categories": {"PM Interval (days)": "int64"},
}
keys = {"Equipment": "Equipment", "Maintenance Requests": "Maintenance Request", "Repair Costs": "Repair Cost",
        "Maintenance Schedules": "Maintenance Schedule", "Technicians": "Technician",
        "Hospital Departments": "Hospital Department", "Equipment Categories": "Equipment Category"}
hidden = {"Equipment": ["Equipment", "Category", "Department", "Location"],
          "Maintenance Requests": ["Maintenance Request", "Equipment", "Assigned Technician"],
          "Repair Costs": ["Repair Cost", "Maintenance Request"], "Maintenance Schedules": ["Maintenance Schedule", "Equipment"],
          "Technicians": ["Technician"], "Hospital Departments": ["Hospital Department"], "Equipment Categories": ["Equipment Category"]}

def columns_of(body):
    renamed = re.findall(r'\{"[^"]+",\s*"([^"]+)"\}', re.search(r"Table\.RenameColumns\(Selected, \{(.*?)\}\)", body, re.S).group(1))
    extra = re.findall(r'Table\.AddColumn\([^,]+, "([^"]+)"', body)
    return renamed + extra

def column(name, dt, is_hidden=False, key=False):
    tmdl_type = {"date": "dateTime", "datetime": "dateTime", "double": "double", "int64": "int64",
                 "decimal": "decimal", "boolean": "boolean"}.get(dt, "string")
    lines = [f"{T}column {q(name)}", f"{T*2}dataType: {tmdl_type}"]
    if dt == "date": lines.append(f"{T*2}formatString: Short Date")
    if dt == "datetime": lines.append(f"{T*2}formatString: General Date")
    if dt == "decimal": lines.append(f"{T*2}formatString: #,0")
    if is_hidden: lines.append(f"{T*2}isHidden")
    if key: lines.append(f"{T*2}isKey")
    lines.append(f"{T*2}summarizeBy: none")
    lines.append(f"{T*2}sourceColumn: {name}")
    return "\n".join(lines)

(out / "tables").mkdir(parents=True, exist_ok=True)
for f in (out / "tables").glob("*.tmdl"): f.unlink()

def write_table(name, cols, m_body, extra=""):
    parts = [f"table {q(name)}", extra.rstrip()] if extra else [f"table {q(name)}"]
    parts += cols
    parts.append(f"{T}partition {q(name)} = m\n{T*2}mode: import\n{T*2}source =\n{indent(m_body, 4)}")
    (out / "tables" / f"{name}.tmdl").write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8", newline="\n")

for name, ty in types.items():
    body = blocks[name]
    cols = [column(c, ty.get(c, "text"), c in hidden[name], c == keys[name]) for c in columns_of(body)]
    write_table(name, cols, body)

# Date table in Power Query, so no calculated-table columns are needed
date_m = """let
    Dates = List.Dates(#date(2025, 12, 1), Duration.Days(#date(2027, 12, 31) - #date(2025, 12, 1)) + 1, #duration(1, 0, 0, 0)),
    Base = Table.FromList(Dates, Splitter.SplitByNothing(), type table [Date = date]),
    Month = Table.AddColumn(Base, "Month", each Date.StartOfMonth([Date]), type date),
    Label = Table.AddColumn(Month, "Month Label", each Date.ToText([Date], "MMM yyyy", "en-US"), type text),
    Year = Table.AddColumn(Label, "Year", each Date.Year([Date]), Int64.Type)
in
    Year"""
date_cols = [column("Date", "date", key=True),
             column("Month", "date").replace("formatString: Short Date", "formatString: mmm yyyy"),
             column("Month Label", "text").replace(f"{T*2}summarizeBy", f"{T*2}sortByColumn: Month\n{T*2}summarizeBy"),
             column("Year", "int64")]
write_table("Date", date_cols, date_m, extra=f"{T}dataCategory: Time")

# Measures
dax = (repo / "powerbi/measures.dax").read_text(encoding="utf-8")
fmt = {"Availability Rate": "0.0%", "Maintenance Completion Rate": "0.0%", "PM Compliance": "0.0%",
       "Under Warranty %": "0.0%", "Technician Utilisation": "0.0%", "Maintenance Expenditure": "#,0",
       "Pending Approval Amount": "#,0", "Cost per Breakdown": "#,0", "MTTR (h)": "0.0",
       "Breakdowns 3M Avg": "0.0"}
measures, cur = [], None
for line in dax.splitlines():
    if line.strip().startswith("//"): continue
    m = re.match(r"^(\S.*?)\s*=\s*$", line)
    if m:
        cur = [m.group(1), []]; measures.append(cur)
    elif cur is not None:
        cur[1].append(line)
mlines = []
for name, body in measures:
    text = "\n".join(body).strip("\n")
    mlines.append(f"{T}measure {q(name)} =\n{indent(text, 3)}")
    f = fmt.get(name, "0" if name not in ("Availability Colour", "Last Refresh") else None)
    if f: mlines[-1] += f"\n{T*2}formatString: {f}"
mcol = f"{T}column Value\n{T*2}dataType: int64\n{T*2}isHidden\n{T*2}summarizeBy: none\n{T*2}sourceColumn: Value"
write_table("KPIs", mlines + [mcol], "let\n    Source = #table(type table [Value = Int64.Type], {})\nin\n    Source")

# Shared queries and the parameter
exprs = [f'expression CsvFolder = "{csv_folder}" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]\n{T}annotation PBI_ResultType = Text']
for fn in ("fnCsv", "fnUtc"):
    exprs.append(f"expression {fn} =\n{indent(blocks[fn], 2)}\n\n{T}annotation PBI_ResultType = Function")
(out / "expressions.tmdl").write_text("\n\n".join(exprs) + "\n", encoding="utf-8", newline="\n")

rels = [("Equipment", "Category", "Equipment Categories", "Equipment Category", True),
        ("Equipment", "Department", "Hospital Departments", "Hospital Department", True),
        ("Maintenance Requests", "Equipment", "Equipment", "Equipment", True),
        ("Maintenance Requests", "Assigned Technician", "Technicians", "Technician", True),
        ("Maintenance Requests", "Reported Date", "Date", "Date", True),
        ("Repair Costs", "Maintenance Request", "Maintenance Requests", "Maintenance Request", True),
        ("Repair Costs", "Incurred On", "Date", "Date", False),
        ("Maintenance Schedules", "Equipment", "Equipment", "Equipment", True)]
rl = []
for i, (ft, fc, tt, tc, active) in enumerate(rels, 1):
    r = f"relationship rel{i:02d}\n"
    if not active: r += f"{T}isActive: false\n"
    r += f"{T}fromColumn: {q(ft)}.{q(fc)}\n{T}toColumn: {q(tt)}.{q(tc)}"
    rl.append(r)
(out / "relationships.tmdl").write_text("\n\n".join(rl) + "\n", encoding="utf-8", newline="\n")

# Row-level security, as described in powerbi/semantic-model.md. Members are added in the Power BI service.
(out / "roles").mkdir(exist_ok=True)
for f in (out / "roles").glob("*.tmdl"): f.unlink()
roles = {"All equipment": None,
         "My department": ("Hospital Departments", "'Hospital Departments'[Manager Email] = USERPRINCIPALNAME()")}
for name, perm in roles.items():
    text = f"role {q(name)}\n{T}modelPermission: read\n"
    if perm:
        text += f"\n{T}tablePermission {q(perm[0])} = {perm[1]}\n"
    (out / "roles" / f"{name}.tmdl").write_text(text, encoding="utf-8", newline="\n")

model = (out / "model.tmdl").read_text(encoding="utf-8")
model = re.sub(r"\nref table .*", "", model).rstrip() + "\n"
model = model.replace("__PBI_TimeIntelligenceEnabled = 1", "__PBI_TimeIntelligenceEnabled = 0")
order = list(types) + ["Date", "KPIs"]
model = re.sub(r"\n{3,}", "\n\n", model)
model = model.replace("ref cultureInfo en-US", "\n".join(f"ref table {q(t)}" for t in order) + "\n\nref cultureInfo en-US")
(out / "model.tmdl").write_text(model, encoding="utf-8", newline="\n")
print("tables:", len(order), "measures:", len(measures), "relationships:", len(rels))
