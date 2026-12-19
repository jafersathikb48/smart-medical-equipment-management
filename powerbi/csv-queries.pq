// Power Query (M) that builds the report from the sample CSVs in data/,
// with no Dataverse environment. The tables and columns get the same names
// as in queries.pq, so measures.dax and the page design work unchanged.
// Steps: powerbi/csv-quickstart.md.
//
// Create a text parameter CsvFolder first (Home > Manage parameters), set to
// the full path of the data folder, ending with a backslash, for example
// C:\projects\smart-medical-equipment-management\data\

// ---- fnCsv  (query name: fnCsv)
// Reads data\<name>.csv, promotes headers and turns empty cells into nulls.
let
    fnCsv = (name as text) as table =>
        let
            Raw = Csv.Document(File.Contents(CsvFolder & name & ".csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
            Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars = true]),
            Nulls = Table.TransformColumns(Headers, {}, each if _ = "" then null else _)
        in
            Nulls
in
    fnCsv

// ---- fnUtc  (query name: fnUtc)
// The CSV timestamps are UTC ISO text such as 2026-12-14T07:21:00Z.
// This turns the listed columns into datetime values (UTC).
let
    fnUtc = (t as table, cols as list) as table =>
        Table.TransformColumns(t, List.Transform(cols, (c) =>
            {c, each if _ = null then null else DateTimeZone.RemoveZone(DateTimeZone.FromText(_)), type datetime}))
in
    fnUtc

// ---- Equipment
let
    Source = fnCsv("equipment"),
    Selected = Table.SelectColumns(Source, {
        "id", "sme_assettag", "sme_name", "sme_manufacturer", "sme_model", "sme_serialnumber",
        "sme_servicestatus", "sme_criticality", "sme_purchasedate", "sme_warrantyexpiry", "sme_lastservicedate",
        "sme_nextpmdue", "sme_category", "sme_department", "sme_location"}),
    Renamed = Table.RenameColumns(Selected, {
        {"id", "Equipment"}, {"sme_assettag", "Equipment ID"}, {"sme_name", "Display Name"},
        {"sme_manufacturer", "Manufacturer"}, {"sme_model", "Model"}, {"sme_serialnumber", "Serial Number"},
        {"sme_servicestatus", "Service Status"}, {"sme_criticality", "Criticality"}, {"sme_purchasedate", "Purchase Date"},
        {"sme_warrantyexpiry", "Warranty Expiry"}, {"sme_lastservicedate", "Last Service Date"}, {"sme_nextpmdue", "Next PM Due"},
        {"sme_category", "Category"}, {"sme_department", "Department"}, {"sme_location", "Location"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Purchase Date", type date}, {"Warranty Expiry", type date},
        {"Last Service Date", type date}, {"Next PM Due", type date}}, "en-US")
in
    Typed

// ---- Maintenance Requests
let
    Source = fnCsv("maintenancerequests"),
    Selected = Table.SelectColumns(Source, {
        "id", "sme_requestnumber", "sme_title", "sme_requesttype", "sme_priority", "sme_status",
        "sme_reportedon", "sme_duedate", "sme_assignedon", "sme_startedon", "sme_completedon", "sme_verifiedon",
        "sme_rootcause", "sme_downtimehours", "sme_escalationlevel", "sme_equipment", "sme_assignedtechnician"}),
    Renamed = Table.RenameColumns(Selected, {
        {"id", "Maintenance Request"}, {"sme_requestnumber", "Request Number"}, {"sme_title", "Title"},
        {"sme_requesttype", "Request Type"}, {"sme_priority", "Priority"}, {"sme_status", "Status"},
        {"sme_reportedon", "Reported On"}, {"sme_duedate", "Due Date"}, {"sme_assignedon", "Assigned On"},
        {"sme_startedon", "Started On"}, {"sme_completedon", "Completed On"}, {"sme_verifiedon", "Verified On"},
        {"sme_rootcause", "Root Cause"}, {"sme_downtimehours", "Downtime (hours)"}, {"sme_escalationlevel", "Escalation Level"},
        {"sme_equipment", "Equipment"}, {"sme_assignedtechnician", "Assigned Technician"}}),
    Times = fnUtc(Renamed, {"Reported On", "Due Date", "Assigned On", "Started On", "Completed On", "Verified On"}),
    Numbers = Table.TransformColumnTypes(Times, {{"Downtime (hours)", type number}, {"Escalation Level", Int64.Type}}, "en-US"),
    // The CSVs have no modified time; the latest change is the newest of the status timestamps.
    Modified = Table.AddColumn(Numbers, "Modified On", each List.Max({[Reported On], [Assigned On], [Started On], [Completed On], [Verified On]}), type datetime),
    ReportedDate = Table.AddColumn(Modified, "Reported Date", each DateTime.Date([Reported On]), type date)
in
    ReportedDate

// ---- Repair Costs
let
    Source = fnCsv("repaircosts"),
    Selected = Table.SelectColumns(Source, {"id", "sme_name", "sme_costtype", "sme_amount", "sme_incurredon", "sme_approvalstatus", "sme_maintenancerequest"}),
    Renamed = Table.RenameColumns(Selected, {{"id", "Repair Cost"}, {"sme_name", "Description"}, {"sme_costtype", "Cost Type"},
        {"sme_amount", "Amount"}, {"sme_incurredon", "Incurred On"}, {"sme_approvalstatus", "Approval Status"}, {"sme_maintenancerequest", "Maintenance Request"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Amount", Currency.Type}, {"Incurred On", type date}}, "en-US")
in
    Typed

// ---- Maintenance Schedules
let
    Source = fnCsv("maintenanceschedules"),
    Selected = Table.SelectColumns(Source, {"id", "sme_name", "sme_frequencydays", "sme_lastperformed", "sme_nextdue", "sme_reminderdays", "sme_isactive", "sme_equipment"}),
    Renamed = Table.RenameColumns(Selected, {{"id", "Maintenance Schedule"}, {"sme_name", "Name"}, {"sme_frequencydays", "Frequency (days)"},
        {"sme_lastperformed", "Last Performed"}, {"sme_nextdue", "Next Due"}, {"sme_reminderdays", "Reminder Days"},
        {"sme_isactive", "Active"}, {"sme_equipment", "Equipment"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Frequency (days)", Int64.Type}, {"Last Performed", type date}, {"Next Due", type date},
        {"Reminder Days", Int64.Type}, {"Active", type logical}}, "en-US")
in
    Typed

// ---- Technicians
let
    Source = fnCsv("technicians"),
    Selected = Table.SelectColumns(Source, {"id", "sme_name", "sme_employeeid", "sme_primaryskill", "sme_certificationlevel",
        "sme_isactive", "sme_onshift", "sme_maxopenassignments", "sme_openassignments"}),
    Renamed = Table.RenameColumns(Selected, {{"id", "Technician"}, {"sme_name", "Full Name"}, {"sme_employeeid", "Employee ID"},
        {"sme_primaryskill", "Primary Skill"}, {"sme_certificationlevel", "Certification Level"}, {"sme_isactive", "Active"},
        {"sme_onshift", "On Shift"}, {"sme_maxopenassignments", "Max Open Assignments"}, {"sme_openassignments", "Open Assignments"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"Active", type logical}, {"On Shift", type logical},
        {"Max Open Assignments", Int64.Type}, {"Open Assignments", Int64.Type}}, "en-US")
in
    Typed

// ---- Hospital Departments
let
    Source = fnCsv("hospitaldepartments"),
    Selected = Table.SelectColumns(Source, {"id", "sme_name", "sme_code", "sme_costcenter", "sme_manageremail"}),
    Renamed = Table.RenameColumns(Selected, {{"id", "Hospital Department"}, {"sme_name", "Name"}, {"sme_code", "Code"},
        {"sme_costcenter", "Cost Center"}, {"sme_manageremail", "Manager Email"}})
in
    Renamed

// ---- Equipment Categories
let
    Source = fnCsv("equipmentcategories"),
    Selected = Table.SelectColumns(Source, {"id", "sme_name", "sme_code", "sme_requiredskill", "sme_pmintervaldays"}),
    Renamed = Table.RenameColumns(Selected, {{"id", "Equipment Category"}, {"sme_name", "Name"}, {"sme_code", "Code"},
        {"sme_requiredskill", "Required Skill"}, {"sme_pmintervaldays", "PM Interval (days)"}}),
    Typed = Table.TransformColumnTypes(Renamed, {{"PM Interval (days)", Int64.Type}}, "en-US")
in
    Typed
