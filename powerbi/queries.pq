// Power Query (M) for the Smart Medical Equipment report.
// Create a parameter EnvironmentUrl (text), e.g. "contoso-hospital.crm8.dynamics.com".
// Each table below is one query; the shared function turns choice columns into labels.

// ---- fnChoiceLabels
// The Dataverse connector (TDS endpoint) returns each choice column twice:
// the integer (sme_servicestatus) and its label (sme_servicestatusname).
// This keeps the label under the original column name.
let
    fnChoiceLabels = (t as table, cols as list) as table =>
        List.Accumulate(cols, t, (state, c) =>
            if List.Contains(Table.ColumnNames(state), c & "name")
            then Table.RenameColumns(Table.RemoveColumns(state, {c}), {{c & "name", c}})
            else state)
in
    fnChoiceLabels

// ---- Equipment
let
    Source = CommonDataService.Database(EnvironmentUrl),
    Equipment = Source{[Schema = "dbo", Item = "sme_equipment"]}[Data],
    Labels = fnChoiceLabels(Equipment, {"sme_servicestatus", "sme_criticality"}),
    Selected = Table.SelectColumns(Labels, {
        "sme_equipmentid", "sme_assettag", "sme_name", "sme_manufacturer", "sme_model", "sme_serialnumber",
        "sme_servicestatus", "sme_criticality", "sme_purchasedate", "sme_warrantyexpiry", "sme_lastservicedate",
        "sme_nextpmdue", "sme_category", "sme_department", "sme_location"}),
    Renamed = Table.RenameColumns(Selected, {
        {"sme_equipmentid", "Equipment"}, {"sme_assettag", "Equipment ID"}, {"sme_name", "Display Name"},
        {"sme_manufacturer", "Manufacturer"}, {"sme_model", "Model"}, {"sme_serialnumber", "Serial Number"},
        {"sme_servicestatus", "Service Status"}, {"sme_criticality", "Criticality"}, {"sme_purchasedate", "Purchase Date"},
        {"sme_warrantyexpiry", "Warranty Expiry"}, {"sme_lastservicedate", "Last Service Date"}, {"sme_nextpmdue", "Next PM Due"},
        {"sme_category", "Category"}, {"sme_department", "Department"}, {"sme_location", "Location"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Purchase Date", type date}, {"Warranty Expiry", type date},
        {"Last Service Date", type date}, {"Next PM Due", type date}})
in
    Typed

// ---- Maintenance Requests
let
    Source = CommonDataService.Database(EnvironmentUrl),
    Requests = Source{[Schema = "dbo", Item = "sme_maintenancerequest"]}[Data],
    Labels = fnChoiceLabels(Requests, {"sme_status", "sme_priority", "sme_requesttype", "sme_rootcause"}),
    Selected = Table.SelectColumns(Labels, {
        "sme_maintenancerequestid", "sme_requestnumber", "sme_title", "sme_requesttype", "sme_priority", "sme_status",
        "sme_reportedon", "sme_duedate", "sme_assignedon", "sme_startedon", "sme_completedon", "sme_verifiedon",
        "sme_rootcause", "sme_downtimehours", "sme_escalationlevel", "sme_equipment", "sme_assignedtechnician", "modifiedon"}),
    Renamed = Table.RenameColumns(Selected, {
        {"sme_maintenancerequestid", "Maintenance Request"}, {"sme_requestnumber", "Request Number"}, {"sme_title", "Title"},
        {"sme_requesttype", "Request Type"}, {"sme_priority", "Priority"}, {"sme_status", "Status"},
        {"sme_reportedon", "Reported On"}, {"sme_duedate", "Due Date"}, {"sme_assignedon", "Assigned On"},
        {"sme_startedon", "Started On"}, {"sme_completedon", "Completed On"}, {"sme_verifiedon", "Verified On"},
        {"sme_rootcause", "Root Cause"}, {"sme_downtimehours", "Downtime (hours)"}, {"sme_escalationlevel", "Escalation Level"},
        {"sme_equipment", "Equipment"}, {"sme_assignedtechnician", "Assigned Technician"}, {"modifiedon", "Modified On"}}),
    ReportedDate = Table.AddColumn(Renamed, "Reported Date", each DateTime.Date([Reported On]), type date)
in
    ReportedDate

// ---- Repair Costs
let
    Source = CommonDataService.Database(EnvironmentUrl),
    Costs = Source{[Schema = "dbo", Item = "sme_repaircost"]}[Data],
    Labels = fnChoiceLabels(Costs, {"sme_costtype", "sme_approvalstatus"}),
    Selected = Table.SelectColumns(Labels, {"sme_repaircostid", "sme_name", "sme_costtype", "sme_amount", "sme_incurredon", "sme_approvalstatus", "sme_maintenancerequest"}),
    Renamed = Table.RenameColumns(Selected, {{"sme_repaircostid", "Repair Cost"}, {"sme_name", "Description"}, {"sme_costtype", "Cost Type"},
        {"sme_amount", "Amount"}, {"sme_incurredon", "Incurred On"}, {"sme_approvalstatus", "Approval Status"}, {"sme_maintenancerequest", "Maintenance Request"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Amount", Currency.Type}, {"Incurred On", type date}})
in
    Typed

// ---- Maintenance Schedules, Technicians, Hospital Departments, Equipment Categories:
// same pattern (select, rename to display names, type dates). Columns used by the
// measures: Schedules[Active], Schedules[Next Due]; Technicians[Technician],
// Technicians[Full Name], Technicians[Max Open Assignments], Technicians[Primary Skill];
// Departments[Hospital Department], Departments[Name]; Categories[Equipment Category], Categories[Name].

// ---- Date (calculated table in DAX is simpler; shown here for completeness)
let
    Start = #date(Date.Year(Date.AddYears(DateTime.Date(DateTime.LocalNow()), -2)), 1, 1),
    Days = List.Dates(Start, Duration.Days(Date.EndOfYear(DateTime.Date(DateTime.LocalNow())) - Start) + 1, #duration(1, 0, 0, 0)),
    T = Table.FromList(Days, Splitter.SplitByNothing(), {"Date"}, null, ExtraValues.Error),
    Typed = Table.TransformColumnTypes(T, {{"Date", type date}}),
    Month = Table.AddColumn(Typed, "Month", each Date.StartOfMonth([Date]), type date),
    MonthLabel = Table.AddColumn(Month, "Month Label", each Date.ToText([Date], "MMM yyyy"), type text),
    Year = Table.AddColumn(MonthLabel, "Year", each Date.Year([Date]), Int64.Type)
in
    Year
