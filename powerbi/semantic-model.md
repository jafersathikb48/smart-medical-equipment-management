# Power BI semantic model and report

The report is built in Power BI Desktop from the files in this folder:

| File | What it holds |
|---|---|
| `csv-queries.pq` | Power Query that loads the sample CSVs from `data/` with the same table and column names |
| `csv-quickstart.md` | Step-by-step build in Power BI Desktop from the CSVs |
| `queries.pq` | Power Query for each table: connection, choice labels, display-name columns, types |
| `measures.dax` | Every measure used on the report pages |
| `semantic-model.md` | This file: tables, relationships and the page layout |

No `.pbix` is committed yet (see [docs/blockers.md](../docs/blockers.md)).
To build the report without a Dataverse environment, follow
[csv-quickstart.md](csv-quickstart.md), which loads the sample CSVs with
`csv-queries.pq`. [docs/expected-kpis.md](../docs/expected-kpis.md) gives the
numbers a correct build must show.

## Tables

Star schema with `Maintenance Requests` and `Repair Costs` as facts.

| Table | Role | Key |
|---|---|---|
| Equipment | dimension (also counted for availability) | Equipment |
| Equipment Categories | dimension | Equipment Category |
| Hospital Departments | dimension | Hospital Department |
| Technicians | dimension | Technician |
| Maintenance Requests | fact | Maintenance Request |
| Repair Costs | fact | Repair Cost |
| Maintenance Schedules | fact (snapshot) | Maintenance Schedule |
| Date | date table, marked as date table | Date |

## Relationships

All single direction, many-to-one.

| From (many) | To (one) | Active |
|---|---|---|
| Equipment[Category] | Equipment Categories[Equipment Category] | yes |
| Equipment[Department] | Hospital Departments[Hospital Department] | yes |
| Maintenance Requests[Equipment] | Equipment[Equipment] | yes |
| Maintenance Requests[Assigned Technician] | Technicians[Technician] | yes |
| Maintenance Requests[Reported Date] | Date[Date] | yes |
| Repair Costs[Maintenance Request] | Maintenance Requests[Maintenance Request] | yes |
| Repair Costs[Incurred On] | Date[Date] | no (use `USERELATIONSHIP` for cost by incurred month) |
| Maintenance Schedules[Equipment] | Equipment[Equipment] | yes |

## Row-level security

Two roles in the model, mirroring Dataverse:

- **All equipment** (Hospital Administrator, Biomedical Engineer): no filter.
- **My department** (Department Manager):
  `'Hospital Departments'[Manager Email] = USERPRINCIPALNAME()`.

Technicians do not get the report.

## Pages

1. **Overview**: cards for Total Equipment, Availability Rate, Open Requests,
   Critical Alerts, Overdue PM, Maintenance Completion Rate, PM Compliance and
   MTTR (h). Department-by-status stacked bar (Department-wise equipment status).
2. **Breakdowns**: Breakdowns by month (column) with Breakdowns 3M Avg (line);
   breakdowns by category and by root cause.
3. **Expenditure**: Maintenance Expenditure by month and by cost type;
   Pending Approval Amount card; Cost per Breakdown by category.
4. **Preventive maintenance**: PM Compliance gauge (target 95%), Overdue PM
   table with equipment and department, PM due in the next 30 days.
5. **Technicians**: Technician Open Assignments against Max Open Assignments
   (bullet bar), utilisation by primary skill, requests completed per technician.

Slicers on every page: Department, Category, Date (relative, default last 12 months).

## Refresh

Scheduled refresh every 2 hours in the Power BI service, through the
Dataverse connector with the report owner's organisational account. The
dashboard numbers in the app itself are live; the report is for trends.
