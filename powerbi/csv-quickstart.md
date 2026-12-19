# Build the Power BI report from the sample CSVs

This builds the report in the free Power BI Desktop from the CSV files in
`data/`. You need no Dataverse environment, no work account and no Power BI
licence. The tables and columns get the same names as the Dataverse version,
so `measures.dax` and the page design in [semantic-model.md](semantic-model.md)
work unchanged. Later you can point the same report at Dataverse with
`queries.pq`.

## Quickest: open the finished project

The report is already built as a Power BI project, `SmartMedical.pbip`.

1. Install **Power BI Desktop** from the Microsoft Store (free). You can close
   the sign-in dialog.
2. Clone the repository to `C:\projects\smart-medical-equipment-management`.
3. Open `powerbi\SmartMedical.pbip` and select **Refresh**.

If you cloned somewhere else, select **Transform data > Edit parameters**, set
`CsvFolder` to your `data` folder with a trailing backslash, then refresh.
This route was checked in Power BI Desktop 2.161 (December 2026).

## Or build it yourself

The steps below build the same report by hand, which is a good way to learn
the model. They have not been followed end to end in Power BI Desktop; if a
step fails, note the error message and the step it happened in.

About 45 to 60 minutes the first time.

## 1. Install and get the files

1. Install **Power BI Desktop** from the Microsoft Store (Windows only, free).
   When it asks you to sign in, you can close the dialog: building and saving
   a report locally needs no account.
2. Clone or download this repository, for example to
   `C:\projects\smart-medical-equipment-management`.

## 2. Optional: move the sample data to today's date

Some measures compare with `TODAY()` or `NOW()`: Overdue PM, Overdue Requests,
PM Compliance and Under Warranty %. The sample data is dated 18 December 2026.
Open the report later and those cards drift away from
[expected-kpis.md](../docs/expected-kpis.md), while the rest still match.

To line them up again, regenerate the data for today (Python 3.10+):

```powershell
pip install -r requirements.txt
python scripts/generate_sample_data.py --today 2027-01-15
python scripts/kpi_report.py --today 2027-01-15
```

Use the actual date. This rewrites `data/` and
`docs/expected-kpis.md`. Don't commit those changes unless you mean to.

## 3. Load the tables

1. Open Power BI Desktop and select **Blank report**.
2. **File > Options and settings > Options > Current file > Data Load**:
   untick **Autodetect new relationships after data is loaded**. Several
   tables have a column called `Name`, and Power BI would otherwise join
   them.
3. **Home > Transform data** opens the Power Query editor.
4. **Home > Manage parameters > New parameter**:
   - Name: `CsvFolder`
   - Type: Text
   - Current value: the full path of the `data` folder **with a trailing
     backslash**, for example `C:\projects\smart-medical-equipment-management\data\`
5. Create the queries from [csv-queries.pq](csv-queries.pq). For each block
   in that file:
   1. **Home > New source > Blank query**.
   2. **Home > Advanced editor**, delete what is there and paste the block
     (from its `let` to its last line).
   3. Rename the query (right-click > Rename) to the name in the block's
      `// ----` heading.

   Create them in this order:

   | # | Query name |
   |---|---|
   | 1 | `fnCsv` |
   | 2 | `fnUtc` |
   | 3 | `Equipment` |
   | 4 | `Maintenance Requests` |
   | 5 | `Repair Costs` |
   | 6 | `Maintenance Schedules` |
   | 7 | `Technicians` |
   | 8 | `Hospital Departments` |
   | 9 | `Equipment Categories` |
6. Click each table query and check the preview shows rows, not errors.
   Expected row counts:

   | Query | Rows |
   |---|---|
   | Equipment | 130 |
   | Maintenance Requests | 332 |
   | Repair Costs | 514 |
   | Maintenance Schedules | 129 |
   | Technicians | 14 |
   | Hospital Departments | 10 |
   | Equipment Categories | 14 |
7. **Home > Close & Apply**.

## 4. Date table

1. **Modeling > New table** and paste:

   ```dax
   Date =
   ADDCOLUMNS (
       CALENDAR ( DATE ( 2025, 12, 1 ), DATE ( 2027, 12, 31 ) ),
       "Month", DATE ( YEAR ( [Date] ), MONTH ( [Date] ), 1 ),
       "Month Label", FORMAT ( [Date], "mmm yyyy" ),
       "Year", YEAR ( [Date] )
   )
   ```
2. Select the `Date` table, then **Table tools > Mark as date table** and
   choose the `Date` column.
3. Select the `Month Label` column and use **Column tools > Sort by column >
   Month**, so months sort by date and not alphabetically.

## 5. Relationships

Open **Model view** (the third icon on the left). Create each relationship by
dragging the first column onto the second. All are many-to-one with a single
cross-filter direction.

| From (many) | To (one) | Active |
|---|---|---|
| Equipment[Category] | Equipment Categories[Equipment Category] | yes |
| Equipment[Department] | Hospital Departments[Hospital Department] | yes |
| Maintenance Requests[Equipment] | Equipment[Equipment] | yes |
| Maintenance Requests[Assigned Technician] | Technicians[Technician] | yes |
| Maintenance Requests[Reported Date] | Date[Date] | yes |
| Repair Costs[Maintenance Request] | Maintenance Requests[Maintenance Request] | yes |
| Repair Costs[Incurred On] | Date[Date] | **no**: untick "Make this relationship active" |
| Maintenance Schedules[Equipment] | Equipment[Equipment] | yes |

## 6. Measures

1. **Home > Enter data**, name the table `KPIs`, then select **Load**.
   (Power BI reserves the name `Measures`.)
   This makes a home for the measures.
2. For each measure in [measures.dax](measures.dax): select the `KPIs`
   table, then **New measure**, paste one measure (name, `=` and formula), and
   press Enter. Skip the `//` comment lines.

   Faster alternative: in **DAX query view** (the fourth icon on the left),
   write `DEFINE` and then each measure as
   `MEASURE KPIs[Total Equipment] = ...`, and add `EVALUATE {1}` at the end.
   Run it, then choose **Update model with changes**.
3. Delete the placeholder `Column1` from the `KPIs` table.
4. Set the formats (Measure tools > Format):

   | Format | Measures |
   |---|---|
   | Percentage, 1 decimal | Availability Rate, Maintenance Completion Rate, PM Compliance, Under Warranty %, Technician Utilisation |
   | Whole number, thousands separator | Maintenance Expenditure, Pending Approval Amount, Cost per Breakdown |
   | Decimal, 1 place | MTTR (h) |

## 7. Pages

Build the five pages described in [semantic-model.md](semantic-model.md#pages).
Overview, Breakdowns and Expenditure are enough for screenshots.

**Overview**
- Eight **Card** visuals: Total Equipment, Availability Rate, Open Requests,
  Critical Alerts, Overdue PM, Maintenance Completion Rate, PM Compliance,
  MTTR (h).
- A **Stacked bar chart**: Y-axis `Hospital Departments[Name]`, X-axis
  `Total Equipment`, Legend `Equipment[Service Status]`.

**Breakdowns**
- A **Line and clustered column chart**: X-axis `Date[Month]`, columns
  `Breakdowns`, line `Breakdowns 3M Avg`.
- A **Bar chart** of `Breakdowns` by `Equipment Categories[Name]`.
- A **Bar chart** of `Breakdowns` by `Maintenance Requests[Root Cause]`.

**Expenditure**
- A **Column chart** of `Maintenance Expenditure` by `Date[Month]`.
- A **Donut** of `Maintenance Expenditure` by `Repair Costs[Cost Type]`.
- A **Card** for `Pending Approval Amount`.

**Every page**
- **Slicers** for `Hospital Departments[Name]` and `Equipment Categories[Name]`.

Colours: one colour for single-series charts, and reserve red, amber and green
for status. Give every chart a title saying what it shows.

## 8. Check the numbers

With no slicers set, the Overview cards should equal
[docs/expected-kpis.md](../docs/expected-kpis.md). With the committed data,
that is:

| Card | Expected |
|---|---|
| Total Equipment | 129 |
| Availability Rate | 89.1% |
| Open Requests | 22 |
| Critical Alerts | 7 |
| Overdue PM | 15 |
| Maintenance Completion Rate | 93.3% |
| PM Compliance | 98.6% |
| MTTR (h) | 28.9 |

The date-dependent cards follow the note in step 2.

If a card differs, check first that relationships were not auto-detected
(step 3.2), then the measure text. A difference that remains is a real
mismatch between `measures.dax` and `smem/kpis.py`, and should be fixed in
both.

## 9. Save and take screenshots

1. **File > Save as** `powerbi/SmartMedicalEquipment.pbix`. The repo's
   `.gitignore` excludes `.pbix` files; to commit it, remove that line or use
   `git add -f`.
2. For each page, use **View > Focus mode** off and the **Page view > Fit to
   page** setting, then take a screenshot with the Windows Snipping Tool
   (Win + Shift + S).
3. Save them as `docs/screenshots/powerbi-overview.png`,
   `powerbi-breakdowns.png` and `powerbi-expenditure.png`.
4. Add them to a Screenshots section in the README, labelled "Power BI
   Desktop, built from the sample CSVs in `data/`". In
   [docs/blockers.md](../docs/blockers.md), change the Power BI row to say the
   report was built from CSVs but is not yet connected to Dataverse.

## Later: switch to Dataverse

When an environment exists: load the sample data into it, then in Power Query
replace the body of each table query with the matching block from
[queries.pq](queries.pq), and set the `EnvironmentUrl` parameter.
Relationships, measures and pages stay as they are.
