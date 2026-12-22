# Testing

## What was tested, and how

Everything below runs offline with `python -m pytest`. None of it runs in a
Power Platform tenant; what that leaves untested is listed in
[blockers.md](blockers.md).

| Suite | Tests | What it checks |
|---|---|---|
| `tests/test_rules.py` | 32 | Reference business rules: technician assignment (skill tiers, workload, certification, shift for critical, capacity, order independence), duplicate requests and equipment, status transitions and equipment status, escalation levels 1-3, approval routing, two-approver outcome and timeout, PM due dates and reminder once per cycle |
| `tests/test_schema.py` | 20 | All 13 tables, `sme_` naming, column types, choice values in the publisher range, lookups to real tables, history protected from parent deletes, alternate keys for duplicate protection, required fields, business rules referring to real columns, environment variables used by flows declared; four security roles covering every table with valid depths, history and audit append-only, requests never deleted, technician and manager scoping, column security profile |
| `tests/test_flows.py` | 107 | All 10 flows present; committed JSON equals builder output; per flow: unique action names, `runAfter` only to siblings and without cycles, no Terminate inside loops, Try/Catch with audit logging and failed status, exponential retry on every connector call except dedupe claims, connection references declared, parameters declared, Dataverse entity sets and columns exist in the schema, duplicate-trigger protection on row triggers; choice values valid; assignment ordering equals the reference rule; approval timeout and escalation wiring; an approval from the first of two approvers keeps the record Pending (the expression is evaluated against the reference rule); the daily report counts from midnight India time |
| `tests/test_sample_data.py` | 20 | Choice labels valid, required columns filled, every lookup resolves, lengths, ranges and formats, alternate keys unique, business rules hold, at most one open request per device and type, timestamps in order, workload counters and equipment status consistent with open requests, escalation levels match the rule, costs above threshold linked to approvals, no patient fields, only the fictional `contosohospital.example` domain, coverage of every status the demo needs; faults and spare parts belong to the device category; breakdown history status follows the equipment rule; decided two-approver costs end with the administrator |
| `tests/test_canvas_app.py` | 17 | Every `.pa.yaml` parses, one screen per file, unique control names, known control versions, every property is a formula, navigation targets exist, every screen has the nav bar, referenced controls exist, data sources are solution tables, role gating in `OnStart`, validation messages present, manager approval above the replacement threshold not final, every `Patch` wrapped in error handling |
| `tests/test_deploy_and_kpis.py` | 11 | Schema deployment plan creates every choice, table, column, lookup and key in dependency order; entity set names agree between scripts and flows; secured column flagged; privilege names and depths; loader payloads; KPI functions and edge cases; a DAX measure for every required KPI; `expected-kpis.md` matches the data; the Dataverse client refuses plain HTTP and parses Retry-After; Power BI row-level security roles |
| `tests/test_files.py` | 3 | Every JSON (flows, Power BI project), YAML and CSV file parses; CSV rows match their header |

## Result

Run on 22 December 2026, Windows 11, Python 3.13.17, PyYAML 6.0.5, pytest 9.2.0, ruff 0.17.8:

```text
$ ruff check .
All checks passed!
$ python -m pytest -q
210 passed in 3.20s
```

The same lint and tests run on every push in GitHub Actions (`.github/workflows/tests.yml`,
Python 3.10 to 3.13 on Ubuntu).

## Dry runs of the deployment scripts

Run against a placeholder URL with `--dry-run`, so no request left the machine:

| Script | Result |
|---|---|
| `deploy_schema.py` | 179 Web API calls planned; 3 computed columns listed for manual creation |
| `deploy_security.py` | 4 roles: Administrator 83, Biomedical Engineer 55, Technician 33, Department Manager 25 privileges |
| `load_sample_data.py` | 1,929 rows across 13 tables, parents before children |

## Manual checks

- The flow JSON was reviewed against the Logic Apps workflow definition
  language for action types, `runAfter`, scopes, `Until` limits and the
  approval timeout.
- **Power BI report, 19 December 2026.** `powerbi/SmartMedical.pbip` was opened
  in Power BI Desktop 2.161 and refreshed from the sample CSVs. All 9 tables
  loaded without errors. With no slicers set, the Overview cards showed 129
  equipment, 89.1% availability, 22 open requests, 7 critical alerts, 93.3%
  completion, 98.6% PM compliance, MTTR 28.9 h and 16 overdue PM. These match
  `smem/kpis.py` for that date (`python scripts/kpi_report.py --today 2026-12-19`).
  Overdue PM is 15 in `expected-kpis.md`, which is dated a day earlier.
  The check found three measure bugs, now fixed in `measures.dax`:
  - the equipment counts overrode a visual's own status filter, so status
    breakdowns were wrong;
  - `Breakdowns 3M Avg` averaged per day and ran past the data;
  - `Pending Approval Amount` showed blank instead of 0.

## Test plan for a live environment

These are the checks to run once the solution is deployed (none have been run yet):

| # | Scenario | Expected |
|---|---|---|
| 1 | Engineer reports a critical breakdown on an Available device | Request Assigned within 1 min to an on-shift technician with the skill; equipment Out of Service; Teams and email to technician; FYI to department manager |
| 2 | Report a second breakdown on the same device | App blocks it; if created through the API, the flow marks it Duplicate and links the original |
| 3 | No on-shift technician has the skill | Request stays New, admin alerted, audit log row |
| 4 | Critical request left New for 2 h 30 min | Escalation level 1 email and Teams post, once |
| 5 | Add a repair cost of 8,000 | Approval record, request Awaiting Approval, manager gets an approval in Teams and Outlook |
| 6 | Manager does not answer for 48 h | Approval reassigned to the hospital administrator, status Escalated |
| 7 | Approve in Teams; then add a cost of 30,000 and approve it as the manager | Cost lines Approved, request back to In Progress, requester informed, history row; the 30,000 record stays Pending with the hospital administrator until they approve |
| 8 | Technician completes, engineer verifies | Equipment Available, last service date set, PM schedule rolled forward if preventive, workload recounted |
| 9 | Technician opens another technician's request | Read only; save rejected by Dataverse |
| 10 | Department manager opens Equipment | Only their department's equipment listed |
| 11 | Technician opens an equipment record | Purchase cost hidden |
| 12 | Resubmit a notification flow run | No second message (dedupe key conflict, run ends Succeeded) |
| 13 | Break the Outlook connection and trigger a flow | Run Failed, audit log Error row with run ID, Teams alert to admins |
| 14 | Power BI with sample data | Cards equal `expected-kpis.md` |
