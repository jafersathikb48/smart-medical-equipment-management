# Blockers and what is not done

This project was built without access to a Power Platform tenant. This page
lists exactly what that blocks, so nothing in the repository is mistaken for
something that has been deployed or run.

| Component | State | Blocker | What it takes to finish |
|---|---|---|---|
| Dataverse schema | Defined in `dataverse/schema.yaml`; deployment script tested in dry-run mode only | No Dataverse environment | Run `deploy_schema.py` against an environment ([guide](deployment-guide.md#2-create-the-schema)) |
| Calculated and rollup columns (3) | Defined, not created | The Web API cannot create their formulas reliably; they are made in the maker portal | 5 minutes in the maker portal |
| Business rules (7) | Defined in the schema, also enforced in the app and flows | Business rules are created in the designer, not through the API | Create in the table designer |
| Security roles | Defined; script tested in dry-run mode only | No environment | Run `deploy_security.py` |
| Business units, owner teams, column security profile, application user | Documented | Need a tenant admin | Manual steps in the guide |
| Canvas app | Source in `app/src/*.pa.yaml`; parsed and checked statically | Not opened in Power Apps Studio; formulas not compiled | Paste into Studio, fix any version prompts |
| Power Automate flows (10) | JSON definitions; checked statically | Not imported, never run; Outlook, Teams and Approvals connections need a Microsoft 365 account | Import with connection references; run the live test plan in [testing.md](testing.md) |
| Power BI report | Measures, queries for Dataverse and for the sample CSVs, model and page layout written | No `.pbix`: Power BI Desktop was not available | Build in Power BI Desktop from the CSVs ([steps](../powerbi/csv-quickstart.md)) |
| Screenshots | None yet | Power Apps screenshots need a tenant; Power BI screenshots need Power BI Desktop | Build the report from the CSVs ([powerbi/csv-quickstart.md](../powerbi/csv-quickstart.md)); app screenshots after deployment |
| Live test results | None | No tenant | Run the 14 scenarios in [testing.md](testing.md#test-plan-for-a-live-environment) |

What *has* been run: the reference rules, the sample data generator, the KPI
calculations, the flow builder, the schema documentation generator, the
deployment scripts in dry-run mode, and the 198 automated tests.

## Licensing notes

- The **Power Apps Developer Plan** is free and includes Dataverse, canvas
  apps and Power Automate with standard and premium connectors, for
  development and testing only. It requires a work or school account.
- **Dataverse** is a premium connector: production users need a Power Apps
  Premium or per-app licence.
- The **Approvals** connector needs Microsoft 365; approvals appear in
  Teams and Outlook only for users with those licences.
- Sharing a Power BI report needs Power BI Pro or Premium per user, or a
  Fabric capacity; Power BI Desktop is free.

## Scope notes

- This is not a medical device and has no clinical validation. It records
  maintenance of equipment; it does not read from devices or affect patient
  care. No patient data is stored or needed.
- All organisations, people, manufacturers and devices in the sample data
  are fictional.
