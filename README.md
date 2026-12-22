# Smart Medical Equipment Management

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE) ![Power Apps](https://img.shields.io/badge/Power%20Apps-Canvas-742774?style=flat-square&logo=powerapps&logoColor=white) ![Dataverse](https://img.shields.io/badge/Dataverse-13%20tables-0B556A?style=flat-square) ![Power Automate](https://img.shields.io/badge/Power%20Automate-10%20flows-0066FF?style=flat-square&logo=powerautomate&logoColor=white) ![Power BI](https://img.shields.io/badge/Power%20BI-DAX-F2C811?style=flat-square&logo=powerbi&logoColor=black) ![Python](https://img.shields.io/badge/Python-3.10--3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![Tests](https://img.shields.io/github/actions/workflow/status/jafersathikb48/smart-medical-equipment-management/tests.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=Tests)](https://github.com/jafersathikb48/smart-medical-equipment-management/actions/workflows/tests.yml) ![Status](https://img.shields.io/badge/Status-in%20development-orange?style=flat-square)

Hospital equipment maintenance on Microsoft Power Platform. Staff report breakdowns in a canvas app, a flow assigns the right technician by skill, shift and workload, late critical work gets escalated, and expensive repairs go through approvals. It all runs on Dataverse with role-based security, and Power BI shows the KPIs.

In a lot of hospitals, a broken infusion pump or ventilator gets reported by phone, the biomedical team figures out who's free, preventive maintenance lives in a spreadsheet, and nobody can quickly say how much equipment is actually available. Costly repairs sit in someone's inbox. This project moves that whole cycle onto Dataverse.

**Where it stands:** 210 automated tests pass, and the Power BI report runs in Power BI Desktop on the sample data. The app and flows haven't been deployed to a Power Platform tenant yet. [docs/blockers.md](docs/blockers.md) lists what that leaves unverified.

## How it works

A staff member reports a breakdown in the app. If the device already has an open request, the new one is caught as a duplicate. Within seconds a flow picks a technician and messages them in Teams and Outlook. It prefers a primary skill over a secondary one, requires the technician to be on shift for critical work and below capacity, and then goes for the fewest open requests and highest certification. Workload is always recounted from open work rather than incremented, so it can't drift.

Priority sets the due date: 8 hours for critical, 24 for high, 72 for medium and 7 days for low. Requests can be breakdowns, preventive maintenance, calibration or inspections, and move through New, Assigned, In Progress, Awaiting Parts, Awaiting Approval, Completed and Verified, with parts and labour costs tracked per request.

The equipment status follows the work. A critical fault takes the device out of service, it's under maintenance during the repair, and it only becomes available again once an engineer verifies the fix.

Critical and high breakdowns escalate in three steps: when work hasn't started within the response time, when it isn't resolved in time, and when it's run to twice the resolve time. Repair costs over a threshold go to the department manager for approval, and large amounts go on to the hospital administrator. Approvals can be answered in the app, Teams or Outlook, the first decision wins, and after 48 hours an unanswered approval moves to the administrator.

Each device has one preventive maintenance schedule with an interval and a reminder window. Reminders go out once per cycle and the next due date rolls forward when the work is done.

The dashboard shows total equipment, availability, open requests, critical alerts, overdue PM and pending approvals. Dataverse security scopes it to the manager's own department, and technicians land on their own requests. Equipment can be registered, edited and searched by name, asset tag, serial number, category, department, location and status, with warranty tracking and full maintenance history. A manufacturer + serial alternate key blocks duplicate serial numbers.

There are ten flows: assignment, assignment notice, PM reminders, critical escalation, cost approval request, approval engine, decision handler, equipment status, overdue notices, and daily and weekly reports. Every one of them has Try and Catch scopes that write an audit log row and post a Teams alert on failure, exponential retry on every connector call, and a dedupe key so a repeated trigger never sends twice.

Security uses four roles: Hospital Administrator, Biomedical Engineer, Maintenance Technician and Department Manager. Departments are business units, technicians can only edit requests they own, purchase cost is hidden with column security, and history and audit rows are append-only.

The Power BI model has DAX measures, five report pages and row-level security by department. It can build from Dataverse or, without an environment, from the sample CSVs. The sample data is one year of a fictional 10-department hospital (130 devices, 14 technicians, 332 requests, plus costs, parts, approvals and notifications), generated by replaying the business rules. There's no patient data. Python scripts create the schema, roles and data through the Dataverse Web API, with a dry-run mode.

### Screenshots

These are from Power BI Desktop, built from the sample CSVs in `data/` (`powerbi/SmartMedical.pbip`). Since the app and flows aren't deployed yet, there are no app screenshots.

The overview page: availability, open requests, critical alerts, overdue PM, completion, PM compliance and MTTR, with equipment status by department.

![Power BI overview page](docs/screenshots/powerbi-overview.png)

Breakdowns by month with a 3-month average, by equipment category and by root cause:

![Power BI breakdowns page](docs/screenshots/powerbi-breakdowns.png)

<details>
<summary>Expenditure, preventive maintenance and technician pages</summary>

![Power BI expenditure page](docs/screenshots/powerbi-expenditure.png)

![Power BI preventive maintenance page](docs/screenshots/powerbi-preventive-maintenance.png)

![Power BI technicians page](docs/screenshots/powerbi-technicians.png)

</details>

## Architecture

```mermaid
flowchart LR
    U[Administrators, engineers,<br/>technicians, managers] --> APP[Canvas app]
    APP <--> DV[(Dataverse<br/>13 tables + security)]
    DV -- row events --> F1[Assignment, notices,<br/>approvals, status flows]
    SCH[Schedules] --> F2[PM reminders, escalation,<br/>overdue, reports]
    F1 & F2 <--> DV
    F1 & F2 --> M365[Outlook, Teams,<br/>Approvals]
    DV --> PBI[Power BI]
```

Anything that should happen because a row changed runs in a flow on a Dataverse trigger, so it behaves the same whether the change came from the app, the API or an import. Scheduled flows handle the time-based work. The request lifecycle, the flow table and the security model are in [docs/architecture.md](docs/architecture.md), and every table and column is in [docs/data-model.md](docs/data-model.md).

Built with a Power Apps canvas app (Power Fx, `.pa.yaml` source), Dataverse (13 tables, 18 choices, alternate keys, business rules, environment variables), Power Automate cloud flows using the Dataverse, Office 365 Outlook, Microsoft Teams and Approvals connectors, and Power BI (Power Query M, DAX, row-level security). The tooling is Python 3.10+ with PyYAML, the Dataverse Web API, pytest, ruff and GitHub Actions.

```text
smart-medical-equipment-management/
├── app/src/               # canvas app source, one .pa.yaml per screen
├── dataverse/
│   ├── schema.yaml        # tables, choices, keys, business rules, environment variables
│   └── security-roles.yaml
├── flows/
│   ├── build_flows.py     # generates the flow definitions
│   └── definitions/       # ten flow JSON files
├── powerbi/               # Power BI project (SmartMedical.pbip), Power Query, DAX measures, model notes
├── smem/                  # reference business rules and KPI definitions
├── scripts/               # sample data generator, Dataverse deployment scripts, doc generators
├── data/                  # sample data, one CSV per table
├── tests/                 # 210 tests
└── docs/                  # architecture, data model, deployment guide, testing, blockers
```

### Why it's built this way

Without a tenant there's no way to unit test logic that lives in flows and Power Fx. So the business rules are written once in Python (`smem/rules.py`), and the tests check the flows and the sample data against that reference.

The flows are generated from code. The same helpers build every Try/Catch, retry policy and dedupe step, and choice values are read from the schema, so the ten flows can't drift apart. CI fails if the committed JSON is out of date.

Duplicate sends are prevented with an alternate key. Before anything is sent, a Notifications row with a unique key is created. A repeated trigger fails on that key and stops quietly, and the table doubles as a send log.

Approvals are split across two flows: one collects the decision and the other applies it, so a decision from the app, Outlook or Teams takes the same path.

It's deliberately low-code, with no plug-ins or PCF controls, so a Power Platform maker can keep it running.

## Running it

You need Python 3.10 to 3.13. To deploy, you also need a Power Platform environment with Dataverse (the free [Power Apps Developer Plan](https://learn.microsoft.com/power-platform/developer/plan) works with a work or school account), Microsoft 365 for Outlook, Teams and Approvals, and the Azure CLI. For the report you need Power BI Desktop (free, Windows only).

```bash
git clone https://github.com/jafersathikb48/smart-medical-equipment-management.git
cd smart-medical-equipment-management
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
```

### Opening the report without an environment

Clone to `C:\projects\smart-medical-equipment-management`, open `powerbi/SmartMedical.pbip` in Power BI Desktop and click **Refresh**. It loads the sample CSVs from `data/`. If you cloned somewhere else, change the `CsvFolder` parameter (Transform data > Edit parameters). More in [powerbi/csv-quickstart.md](powerbi/csv-quickstart.md).

With the sample data, the report should show the values in [docs/expected-kpis.md](docs/expected-kpis.md): availability 89.1%, 22 open requests, 7 critical alerts, 15 overdue PM, completion rate 93.3%, PM compliance 98.6% and MTTR 28.9 h. Overdue PM depends on today's date, so it goes up as the sample data gets older.

### Deploying to an environment

The full steps are in [docs/deployment-guide.md](docs/deployment-guide.md). In short:

```bash
az login --allow-no-subscriptions
export DATAVERSE_TOKEN=$(az account get-access-token --resource https://<org>.crm.dynamics.com --query accessToken -o tsv)
python scripts/deploy_schema.py --url https://<org>.crm.dynamics.com
python scripts/deploy_security.py --url https://<org>.crm.dynamics.com
python scripts/load_sample_data.py --url https://<org>.crm.dynamics.com
```

Each script takes `--dry-run`. After that, paste the screens into Power Apps Studio, import the flows with their connection references, and turn the flows on once the data is loaded.

The flows read these environment variables (all defined in `dataverse/schema.yaml`):

| Variable | Default | Purpose |
|---|---|---|
| `sme_RepairCostApprovalThreshold` | `5000` | Repair cost above which approval is needed |
| `sme_ReplacementApprovalThreshold` | `25000` | Amount above which the administrator also approves |
| `sme_ApprovalTimeoutHours` | `48` | Hours before an approval escalates |
| `sme_CriticalResponseHours` | `2` | Time to start a critical breakdown before escalation |
| `sme_CriticalResolveHours` | `8` | Time to resolve a critical breakdown |
| `sme_AdminEmail`, `sme_BiomedLeadEmail`, `sme_ReportRecipients` | | Mail recipients |
| `sme_TeamsGroupId`, `sme_TeamsChannelId` | | Team and channel for alerts and reports |
| `sme_AppUrl` | | Play URL of the canvas app, used in messages |

### Other commands

```bash
python scripts/generate_sample_data.py --today 2027-01-15 --seed 7   # sample data for another date
python scripts/kpi_report.py --today 2027-01-15                      # recompute the expected KPIs
python flows/build_flows.py                                          # rebuild the flow definitions
python scripts/build_schema_docs.py                                  # rebuild the data model page
python scripts/build_powerbi_model.py                                # rebuild the Power BI model after changing a query or measure
python scripts/build_powerbi_report.py                               # rebuild the Power BI report pages
```

## Tests

`python -m pytest` runs 210 tests. They cover the business rules, the schema and security roles, and every flow (action references, retry policies, error handling, duplicate protection, and columns and choice values checked against the schema). They also check the sample data's integrity, the canvas app source, the deployment plan, the Dataverse client, the KPIs and the Power BI row-level security roles, and that every JSON, YAML and CSV file in the repo parses.

GitHub Actions lints with ruff, runs the tests on Python 3.10 to 3.13, and fails if the generated flows, docs, Power BI project or sample data are out of date. What the tests can't cover, plus a 14-step test plan for a live environment, is in [docs/testing.md](docs/testing.md).

## Limitations

The app and flows haven't been deployed or run in a tenant yet. They're complete as source and checked statically, but they haven't been imported, compiled or executed. The Power BI report runs in Desktop on the sample CSVs and isn't connected to Dataverse yet. [docs/blockers.md](docs/blockers.md) has the details.

Three computed columns and seven business rules have to be created by hand in the maker portal; the deployment guide lists them.

Equipment status is whatever people and flows record. Nothing reads from the devices themselves.

This isn't a medical device and has no clinical validation. Every hospital, person, manufacturer and piece of equipment in the sample data is fictional, and no patient data is stored.

## License

[MIT](LICENSE). Made by [Jafer Sathik B](https://github.com/jafersathikb48).
