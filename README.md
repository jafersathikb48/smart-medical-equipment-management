<div align="center">

# Smart Medical Equipment Management

**Hospital equipment maintenance on Microsoft Power Platform. Breakdowns are reported in a canvas app, assigned to the right technician by skill, shift and workload, escalated when critical work is late, and costly repairs go through approvals, all on Dataverse with role-based security and Power BI KPIs.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE) ![Power Apps](https://img.shields.io/badge/Power%20Apps-Canvas-742774?style=flat-square&logo=powerapps&logoColor=white) ![Dataverse](https://img.shields.io/badge/Dataverse-13%20tables-0B556A?style=flat-square) ![Power Automate](https://img.shields.io/badge/Power%20Automate-10%20flows-0066FF?style=flat-square&logo=powerautomate&logoColor=white) ![Power BI](https://img.shields.io/badge/Power%20BI-DAX-F2C811?style=flat-square&logo=powerbi&logoColor=black) ![Python](https://img.shields.io/badge/Python-3.10--3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![Tests](https://img.shields.io/github/actions/workflow/status/jafersathikb48/smart-medical-equipment-management/tests.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=Tests)](https://github.com/jafersathikb48/smart-medical-equipment-management/actions/workflows/tests.yml) ![Status](https://img.shields.io/badge/Status-in%20development-orange?style=flat-square)

[Overview](#overview) · [Features](#features) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Getting Started](#getting-started) · [Usage](#usage) · [Testing](#testing) · [Roadmap](#roadmap) · [Limitations](#limitations)

</div>

---

## Overview

In many hospitals a broken infusion pump or ventilator is reported by phone, the biomedical team works out who is free, preventive maintenance lives in a spreadsheet, and nobody can say quickly how much of the equipment is actually available. Costly repairs wait in someone's inbox.

This solution puts the whole maintenance cycle on Dataverse. Staff report a breakdown in the canvas app, and a second report for a device that already has an open request is caught as a duplicate. A flow assigns a technician by skill, shift and current workload within seconds and messages them in Teams and Outlook. The equipment status follows the work: out of service for a critical fault, under maintenance during repair, available again only after an engineer verifies the fix. Critical breakdowns escalate in three levels if they are not started or resolved in time, repair costs above a threshold go to the department manager for approval with a 48-hour timeout, preventive maintenance reminders go out once per cycle, and Power BI shows availability, completion, breakdown trends, expenditure, PM compliance and technician workload.

The business rules are written once as a tested Python reference (`smem/rules.py`), and the flows, the app formulas and the sample data follow it. The flows are generated from code, so error handling, retries and duplicate protection are the same in all ten.

**Everything is built as source and checked by 198 automated tests. It has not been deployed to a Power Platform tenant yet**; [docs/blockers.md](docs/blockers.md) lists exactly what that leaves unverified (see [Roadmap](#roadmap)).

## Features

| Area | Capability |
|---|---|
| **Dashboard** | Total equipment, availability, open requests, critical alerts, overdue PM and recent requests; scoped to the user's department for managers and to their own work for technicians. |
| **Equipment** | Register, edit and search by name, asset tag, serial number, category, department, location and status. Warranty tracking, full maintenance history per device, and duplicate serial numbers blocked by a manufacturer + serial alternate key. |
| **Maintenance requests** | Breakdown, preventive, calibration and inspection requests. Priority sets the due date (critical 8 h, high 24 h, medium 72 h, low 7 days). Status flow New, Assigned, In Progress, Awaiting Parts, Awaiting Approval, Completed, Verified, with parts and labour costs per request. |
| **Technician assignment** | Primary skill before secondary, on shift for critical work, below capacity, then fewest open requests and highest certification. Workload is recounted from open work, never incremented. |
| **Preventive maintenance** | One schedule per device with interval and reminder window; the next due date rolls forward on completion; compliance and overdue lists. |
| **Escalation** | Critical and high breakdowns escalate in three levels: not started within the response time, not resolved in time, and twice over the resolve time. |
| **Approvals** | Repair cost, replacement and maintenance approvals routed by type and amount. Approve in the app, Teams or Outlook; after 48 h the approval moves to the hospital administrator; the first decision wins. |
| **Automation** | Ten flows: assignment, assignment notice, PM reminders, critical escalation, cost approval request, approval engine, decision handler, equipment status, overdue notices, and daily and weekly reports. |
| **Reliability** | Try and Catch scopes in every flow, an audit log row and a Teams alert on failure, exponential retry on every connector call, and dedupe keys so a repeated trigger never sends twice. |
| **Security** | Four roles: Hospital Administrator, Biomedical Engineer, Maintenance Technician and Department Manager. Departments are business units, technicians edit only requests they own, purchase cost is hidden by column security, and history and audit rows are append-only. |
| **Analytics** | Power BI model with DAX measures, five report pages and row-level security by department. Builds from Dataverse or, with no environment, from the sample CSVs. |
| **Sample data** | One year for a fictional 10-department hospital: 130 devices, 14 technicians, 332 requests, costs, parts, approvals and notifications, generated by replaying the business rules. No patient data. |
| **Deployment** | Python scripts create the schema, roles and data through the Dataverse Web API, with a dry-run mode. |

## Screenshots

Power BI Desktop, built from the sample CSVs in `data/` (`powerbi/SmartMedical.pbip`). The app and flows are not deployed yet, so there are no app screenshots.

**Overview:** availability, open requests, critical alerts, overdue PM, completion, PM compliance and MTTR, with equipment status by department.

![Power BI overview page](docs/screenshots/powerbi-overview.png)

**Breakdowns:** breakdowns by month with a 3-month average, by equipment category and by root cause.

![Power BI breakdowns page](docs/screenshots/powerbi-breakdowns.png)

<details>
<summary>Expenditure, preventive maintenance and technician pages</summary>

![Power BI expenditure page](docs/screenshots/powerbi-expenditure.png)

![Power BI preventive maintenance page](docs/screenshots/powerbi-preventive-maintenance.png)

![Power BI technicians page](docs/screenshots/powerbi-technicians.png)

</details>

## Tech Stack

| Layer | Technology |
|---|---|
| App | Power Apps canvas app (Power Fx, `.pa.yaml` source) |
| Data | Microsoft Dataverse: 13 tables, 18 choices, alternate keys, business rules, environment variables |
| Automation | Power Automate cloud flows with the Dataverse, Office 365 Outlook, Microsoft Teams and Approvals connectors |
| Analytics | Power BI (Power Query M, DAX, row-level security) |
| Security | Dataverse security roles, business units, owner teams, column security |
| Tooling | Python 3.10+ (PyYAML), Dataverse Web API, pytest, GitHub Actions |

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

Everything that should happen because a row changed runs in flows on Dataverse triggers, so it behaves the same whether the change came from the app, the API or an import. Scheduled flows cover time-based work. The request lifecycle, the flow table and the security model are in [docs/architecture.md](docs/architecture.md); every table and column is in [docs/data-model.md](docs/data-model.md).

### Project Structure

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
├── tests/                 # 198 tests
└── docs/                  # architecture, data model, deployment guide, testing, blockers
```

### Design decisions and trade-offs

- **Rules written once.** Without a tenant, the logic in flows and Power Fx cannot be unit tested, so it lives first in Python, and the tests check the flows and the sample data against it.
- **Flows generated from code.** The same helpers build every Try/Catch, retry policy and dedupe step, and choice values come from the schema, so they cannot drift. CI fails if the committed JSON is stale.
- **Dedupe by alternate key.** A Notifications row with a unique key is created before anything is sent; a repeated trigger fails on the key and stops quietly, and the table doubles as a send log.
- **Approvals in two flows.** One flow collects the decision and another applies it, so a decision made in the app, Outlook or Teams takes the same path.
- **Low-code only.** No plug-ins or PCF controls, so a Power Platform maker can maintain it.

## Getting Started

### Prerequisites

- Python 3.10 to 3.13
- To deploy: a Power Platform environment with Dataverse (the free [Power Apps Developer Plan](https://learn.microsoft.com/power-platform/developer/plan) works, with a work or school account), Microsoft 365 for Outlook, Teams and Approvals, and the Azure CLI
- For the report: Power BI Desktop (free, Windows)

### Installation

```bash
git clone https://github.com/jafersathikb48/smart-medical-equipment-management.git
cd smart-medical-equipment-management
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
```

### Configuration

The flows read these environment variables (all are in `dataverse/schema.yaml`):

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

## Usage

**Deploy to an environment** (full steps in [docs/deployment-guide.md](docs/deployment-guide.md)):

```bash
az login --allow-no-subscriptions
export DATAVERSE_TOKEN=$(az account get-access-token --resource https://<org>.crm.dynamics.com --query accessToken -o tsv)
python scripts/deploy_schema.py --url https://<org>.crm.dynamics.com
python scripts/deploy_security.py --url https://<org>.crm.dynamics.com
python scripts/load_sample_data.py --url https://<org>.crm.dynamics.com
```

Then paste the screens into Power Apps Studio, import the flows with their connection references, and turn the flows on after the data is loaded. Every script accepts `--dry-run`.

**Open the Power BI report without an environment:** clone to `C:\projects\smart-medical-equipment-management`, open `powerbi/SmartMedical.pbip` in Power BI Desktop and select **Refresh**. It loads the sample CSVs in `data/`. For another folder, change the `CsvFolder` parameter (Transform data > Edit parameters). [powerbi/csv-quickstart.md](powerbi/csv-quickstart.md) has the details.

**Other commands:**

| Task | Command |
|---|---|
| Regenerate sample data for another date | `python scripts/generate_sample_data.py --today 2027-01-15 --seed 7` |
| Recompute the expected KPI values | `python scripts/kpi_report.py --today 2027-01-15` |
| Rebuild the flow definitions after a change | `python flows/build_flows.py` |
| Rebuild the data model page | `python scripts/build_schema_docs.py` |
| Rebuild the Power BI model after changing a query or measure | `python scripts/build_powerbi_model.py` |
| Rebuild the Power BI report pages | `python scripts/build_powerbi_report.py` |

With the sample data, the report shows the values in [docs/expected-kpis.md](docs/expected-kpis.md): availability 89.1%, 22 open requests, 7 critical alerts, 15 overdue PM, completion rate 93.3%, PM compliance 98.6% and MTTR 28.9 h. Overdue PM depends on today's date, so it grows as the sample data ages.

## Testing

`python -m pytest` runs 198 tests:

- the business rules;
- the schema and security roles;
- every flow: action references, retry policies, error handling, duplicate protection, and columns and choice values against the schema;
- the integrity of the sample data;
- the canvas app source;
- the deployment plan and the KPIs.

GitHub Actions runs them on Python 3.10 and 3.13 and fails if the generated flows or docs are out of date. What these tests cannot cover, and the 14-step test plan for a live environment, are in [docs/testing.md](docs/testing.md).

## Roadmap

- [x] Dataverse schema, security roles and business rules
- [x] Canvas app source for all screens
- [x] Ten Power Automate flows with error handling, retry and duplicate protection
- [x] Power BI queries, measures, model and page design
- [x] Power BI report: five pages built in Power BI Desktop from the sample CSVs
- [x] Sample data, deployment scripts, tests and documentation
- [ ] Deploy to a Power Apps Developer environment, run the live test plan and add app screenshots
- [ ] Export as a managed solution with a deployment settings file
- [ ] Model-driven app for administrators; spare-parts inventory

## Limitations

- **The app and flows are not deployed or run in a tenant yet.** They are complete as source and checked statically, but have not been imported, compiled or executed. The Power BI report runs in Power BI Desktop on the sample CSVs and is not yet connected to Dataverse. See [docs/blockers.md](docs/blockers.md).
- Three computed columns and seven business rules are created by hand in the maker portal; the deployment guide lists them.
- Equipment status is what people and flows record; nothing reads from the devices.
- Not a medical device and has no clinical validation. All hospitals, people, manufacturers and equipment in the sample data are fictional, and no patient data is stored.

## License

Released under the [MIT License](LICENSE).

## Author

**Jafer Sathik B** · [@jafersathikb48](https://github.com/jafersathikb48)
