# Setup and deployment guide

This guide takes the solution from this repository into a Power Platform
environment. It has not been run end to end against a live tenant yet (see
[blockers.md](blockers.md)); the scripts have been tested in dry-run mode.

## 1. Prerequisites

| Need | Notes |
|---|---|
| A Power Platform environment with Dataverse | The free [Power Apps Developer Plan](https://learn.microsoft.com/power-platform/developer/plan) works. It needs a work or school account. |
| Microsoft 365 mailbox and Teams | For the Outlook, Teams and Approvals connectors. A developer environment without them still runs everything except the messages. |
| Power BI Desktop | Free, Windows only. |
| Python 3.10+ | `pip install -r requirements.txt` |
| Azure CLI | Only to get a Dataverse token for the scripts: `az login --allow-no-subscriptions` |
| Power Platform CLI (optional) | `pac` for exporting the solution afterwards |

## 2. Create the schema

```powershell
az login --allow-no-subscriptions
$env:DATAVERSE_TOKEN = az account get-access-token --resource https://<org>.crm.dynamics.com --query accessToken -o tsv
python scripts/deploy_schema.py --url https://<org>.crm.dynamics.com
```

The script creates the publisher (`sme`), the solution
`SmartMedicalEquipment`, 18 global choices, 13 tables, their columns,
23 lookup relationships, 10 alternate keys and 11 environment variables, then
publishes. It skips anything that already exists, so it can be run again.

Then, in the maker portal, add the three computed columns it lists at the end
(`sme_underwarranty`, `sme_linetotal`, `sme_totalcost`) and the seven
business rules from [data-model.md](data-model.md#business-rules).

Set the environment variable values (Solutions > Smart Medical Equipment >
Environment variables): mailbox addresses, the Teams group and channel IDs,
and the app URL once the app exists.

## 3. Security

```powershell
python scripts/deploy_security.py --url https://<org>.crm.dynamics.com
```

Creates the four roles with their table privileges. Then, by hand:

1. Create one child business unit per department (Settings > Users +
   permissions > Business units) and an owner team in each.
2. Create the column security profile **SME Financial Fields** for
   `sme_equipment.sme_purchasecost` and add the Administrator, Engineer and
   Manager users or teams.
3. Assign roles to users. Department managers go in their department's
   business unit.
4. Create an application user for the flows (Settings > Application users)
   with System Administrator in this environment only.

## 4. Sample data (before the flows)

```powershell
python scripts/load_sample_data.py --url https://<org>.crm.dynamics.com
```

Upserts about 1,900 rows by GUID. Load it **before** turning the flows on, or
every historical request triggers assignment and notifications. Regenerate
the data for a different "today" with
`python scripts/generate_sample_data.py --today 2027-01-15`.

## 5. Canvas app

1. Create a blank canvas app (tablet layout) in the solution, named
   **Smart Medical Equipment**.
2. Add the data sources listed at the top of `app/src/App.pa.yaml`.
3. Open App > Advanced settings and paste the `OnStart` and `OnError`
   formulas from `App.pa.yaml`.
4. For each `app/src/scr*.pa.yaml`: add a blank screen with the same name,
   then copy the YAML under the screen's `Children:` and use **Paste** on the
   screen in the tree view (Power Apps Studio accepts pasted YAML controls).
   Set the screen's `OnVisible` and `Fill` from the file.
5. If Studio reports a control version mismatch, it updates the control on
   paste; check the screen afterwards.
6. Save, publish, share with the four security role groups, and put the play
   URL into `sme_AppUrl`.

Alternatively, with Power Apps CLI tooling that supports `.pa.yaml`
source, pack `app/src` into an `.msapp` and import it.

## 6. Flows

1. In the solution, create the connection references
   `sme_DataverseConnection`, `sme_OutlookConnection`, `sme_TeamsConnection`
   and `sme_ApprovalsConnection`, using the application user (Dataverse) and
   a service mailbox account (Outlook, Teams, Approvals).
2. Create each flow from `flows/definitions/*.json`. The quickest way is to
   put the JSON into an exported solution's `Workflows/` folder and import
   the solution with `pac solution import`; or rebuild each flow in the
   designer using the JSON as the specification.
3. Turn on the flows after the sample data is loaded.
4. Check: create a breakdown in the app, and within a minute the request
   should be Assigned, the technician should have a Teams message, and the
   equipment should be Out of Service or Under Maintenance.

## 7. Power BI

1. Power BI Desktop > Get data > Dataverse, environment URL from step 2.
2. Create the queries in `powerbi/queries.pq` (set the `EnvironmentUrl`
   parameter), the relationships in `powerbi/semantic-model.md`, and paste
   `powerbi/measures.dax` into a Measures table.
3. Build the five pages described in `semantic-model.md`.
4. Compare with [expected-kpis.md](expected-kpis.md): with the sample data
   loaded, the cards must show the same values.
5. Publish, add the "My department" RLS role, schedule refresh.

## 8. Moving to test and production

1. Export the solution as **managed** from the development environment:
   `pac solution export --name SmartMedicalEquipment --managed`.
2. Import into test and production with a deployment settings file that sets
   environment variable values and connection references per environment.
3. Do not load sample data outside development.

## Rollback

Import the previous managed solution version. Maintenance history and audit
rows are never deleted by the solution, so a rollback does not lose records.
