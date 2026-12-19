# Data model

Generated from `dataverse/schema.yaml` by `scripts/build_schema_docs.py`. Do not edit by hand.

## Relationships

```mermaid
erDiagram
    hospitaldepartment ||--o{ equipmentlocation : "department (restrict delete)"
    equipmentcategory ||--o{ equipment : "category (restrict delete)"
    hospitaldepartment ||--o{ equipment : "department (restrict delete)"
    equipmentlocation ||--o{ equipment : "location (restrict delete)"
    equipment ||--o{ maintenanceschedule : "equipment (cascade delete)"
    equipment ||--o{ maintenancerequest : "equipment (restrict delete)"
    technician |o--o{ maintenancerequest : "assignedtechnician (restrict delete)"
    maintenanceschedule |o--o{ maintenancerequest : "schedule (remove link)"
    equipment ||--o{ maintenancehistory : "equipment (restrict delete)"
    maintenancerequest |o--o{ maintenancehistory : "maintenancerequest (restrict delete)"
    technician |o--o{ maintenancehistory : "technician (restrict delete)"
    maintenancerequest ||--o{ repairpart : "maintenancerequest (restrict delete)"
    maintenancerequest ||--o{ repaircost : "maintenancerequest (restrict delete)"
    approvalrecord |o--o{ repaircost : "approvalrecord (remove link)"
    equipment ||--o{ approvalrecord : "equipment (restrict delete)"
    maintenancerequest |o--o{ approvalrecord : "maintenancerequest (restrict delete)"
    maintenancerequest |o--o{ notification : "relatedrequest (remove link)"
    equipment |o--o{ notification : "relatedequipment (remove link)"
```

Links to `systemuser` (managers, reporters, verifiers, technician accounts) are left out of the diagram.

## Equipment Category (`sme_equipmentcategory`)

Kind of device, with its default criticality, preventive maintenance interval and the skill needed to service it.

Ownership: OrganizationOwned. Primary column: `sme_name` (Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_code` | Code | String | yes | max 12; format `^[A-Z]{2,6}$` |
| `sme_defaultcriticality` | Default Criticality | Choice (Criticality) | yes |  |
| `sme_pmintervaldays` | PM Interval (days) | Integer | yes | 7 to 730 |
| `sme_requiredskill` | Required Skill | Choice (Technical Skill) | yes |  |
| `sme_description` | Description | Memo |  | max 2000 |

Alternate keys: `sme_ak_category_code` (sme_code)

## Hospital Department (`sme_hospitaldepartment`)

Clinical or support department. Each department maps to a child business unit so record access can follow it.

Ownership: OrganizationOwned. Primary column: `sme_name` (Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_code` | Code | String | yes | max 10; format `^[A-Z]{2,6}$` |
| `sme_costcenter` | Cost Centre | String | yes | max 20 |
| `sme_manageremail` | Manager Email | String | yes | max 200; format `email` |
| `sme_businessunitname` | Business Unit Name | String |  | max 160 |
| `sme_manager` | Manager | Lookup to `systemuser` |  | on delete: RemoveLink |

Alternate keys: `sme_ak_department_code` (sme_code)

## Equipment Location (`sme_equipmentlocation`)

A room or bay inside a department where equipment is kept.

Ownership: OrganizationOwned. Primary column: `sme_name` (Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_locationcode` | Location Code | String | yes | max 20; format `^[A-Z0-9]+-[A-Z0-9]+-[0-9]{3}$` |
| `sme_building` | Building | String | yes | max 60 |
| `sme_floor` | Floor | Integer | yes | -3 to 30 |
| `sme_room` | Room | String | yes | max 20 |
| `sme_department` | Department | Lookup to `sme_hospitaldepartment` | yes | on delete: Restrict |

Alternate keys: `sme_ak_location_code` (sme_locationcode)

## Technician (`sme_technician`)

Biomedical or maintenance technician profile with skills, shift and workload.

Ownership: UserOwned. Primary column: `sme_name` (Full Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_employeeid` | Employee ID | String | yes | max 12; format `^TECH-[0-9]{4}$` |
| `sme_email` | Email | String | yes | max 200; format `email` |
| `sme_phone` | Phone | String |  | max 30 |
| `sme_primaryskill` | Primary Skill | Choice (Technical Skill) | yes |  |
| `sme_secondaryskills` | Secondary Skills | MultiSelectChoice (Technical Skill) |  |  |
| `sme_certificationlevel` | Certification Level | Choice (Certification Level) | yes |  |
| `sme_isactive` | Active | Boolean | yes | default True |
| `sme_onshift` | On Shift | Boolean | yes | default False |
| `sme_maxopenassignments` | Max Open Assignments | Integer | yes | 1 to 20; default 6 |
| `sme_openassignments` | Open Assignments | Integer | yes | 0 to 100; default 0 |
| `sme_user` | User | Lookup to `systemuser` |  | on delete: RemoveLink |

Alternate keys: `sme_ak_technician_employeeid` (sme_employeeid); `sme_ak_technician_email` (sme_email)

## Equipment (`sme_equipment`)

A registered medical device. Owned by the department's owner team so department managers see only their own equipment.

Ownership: UserOwned. Primary column: `sme_name` (Display Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_assettag` | Equipment ID | AutoNumber | yes | `MEQ-{SEQNUM:5}` |
| `sme_serialnumber` | Serial Number | String | yes | max 50; format `^[A-Z0-9-]{5,50}$` |
| `sme_manufacturer` | Manufacturer | String | yes | max 100 |
| `sme_model` | Model | String | yes | max 100 |
| `sme_purchasedate` | Purchase Date | DateOnly | yes |  |
| `sme_purchasecost` | Purchase Cost | Currency |  | 0 to 50000000; column security |
| `sme_warrantyexpiry` | Warranty Expiry | DateOnly | yes |  |
| `sme_servicestatus` | Service Status | Choice (Service Status) | yes | default Available |
| `sme_criticality` | Criticality | Choice (Criticality) | yes |  |
| `sme_lastservicedate` | Last Service Date | DateOnly |  |  |
| `sme_nextpmdue` | Next PM Due | DateOnly |  |  |
| `sme_underwarranty` | Under Warranty | Calculated |  | `sme_warrantyexpiry >= Today()` |
| `sme_notes` | Notes | Memo |  | max 4000 |
| `sme_category` | Category | Lookup to `sme_equipmentcategory` | yes | on delete: Restrict |
| `sme_department` | Department | Lookup to `sme_hospitaldepartment` | yes | on delete: Restrict |
| `sme_location` | Location | Lookup to `sme_equipmentlocation` | yes | on delete: Restrict |

Alternate keys: `sme_ak_equipment_assettag` (sme_assettag); `sme_ak_equipment_serial` (sme_manufacturer, sme_serialnumber)

## Maintenance Schedule (`sme_maintenanceschedule`)

Preventive maintenance plan for one piece of equipment.

Ownership: UserOwned. Primary column: `sme_name` (Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_frequencydays` | Frequency (days) | Integer | yes | 7 to 730 |
| `sme_lastperformed` | Last Performed | DateOnly |  |  |
| `sme_nextdue` | Next Due | DateOnly | yes |  |
| `sme_reminderdays` | Reminder Days Before | Integer | yes | 1 to 60; default 7 |
| `sme_lastreminderon` | Last Reminder On | DateOnly |  |  |
| `sme_tasklist` | Task List | Memo | yes | max 4000 |
| `sme_isactive` | Active | Boolean | yes | default True |
| `sme_equipment` | Equipment | Lookup to `sme_equipment` | yes | on delete: Cascade |

Alternate keys: `sme_ak_schedule_equipment` (sme_equipment)

## Maintenance Request (`sme_maintenancerequest`)

Breakdown report or preventive, calibration or inspection work order.

Ownership: UserOwned. Primary column: `sme_title` (Title).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_requestnumber` | Request Number | AutoNumber | yes | `MR-{DATETIMEUTC:yyMM}-{SEQNUM:5}` |
| `sme_requesttype` | Request Type | Choice (Request Type) | yes |  |
| `sme_priority` | Priority | Choice (Priority) | yes |  |
| `sme_status` | Status | Choice (Request Status) | yes | default New |
| `sme_description` | Fault Description | Memo | yes | max 4000 |
| `sme_reportedon` | Reported On | DateTime | yes |  |
| `sme_duedate` | Due Date | DateTime | yes |  |
| `sme_assignedon` | Assigned On | DateTime |  |  |
| `sme_startedon` | Started On | DateTime |  |  |
| `sme_completedon` | Completed On | DateTime |  |  |
| `sme_verifiedon` | Verified On | DateTime |  |  |
| `sme_progressnotes` | Progress Notes | Memo |  | max 4000 |
| `sme_resolutionnotes` | Resolution Notes | Memo |  | max 4000 |
| `sme_rootcause` | Root Cause | Choice (Root Cause) |  |  |
| `sme_downtimehours` | Downtime (hours) | Decimal |  | 0 to 10000 |
| `sme_totalcost` | Total Cost | Rollup |  | `SUM(sme_repaircost.sme_amount)` |
| `sme_escalationlevel` | Escalation Level | Integer | yes | 0 to 3; default 0 |
| `sme_lastescalatedon` | Last Escalated On | DateTime |  |  |
| `sme_assignmentnote` | Assignment Note | String |  | max 300 |
| `sme_equipment` | Equipment | Lookup to `sme_equipment` | yes | on delete: Restrict |
| `sme_assignedtechnician` | Assigned Technician | Lookup to `sme_technician` |  | on delete: Restrict |
| `sme_schedule` | Maintenance Schedule | Lookup to `sme_maintenanceschedule` |  | on delete: RemoveLink |
| `sme_reportedby` | Reported By | Lookup to `systemuser` |  | on delete: RemoveLink |
| `sme_verifiedby` | Verified By | Lookup to `systemuser` |  | on delete: RemoveLink |

Alternate keys: `sme_ak_request_number` (sme_requestnumber)

## Maintenance History (`sme_maintenancehistory`)

Append-only service record. No role except System Administrator can change or delete it.

Ownership: OrganizationOwned. Primary column: `sme_name` (Summary).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_eventtype` | Event Type | Choice (History Event Type) | yes |  |
| `sme_eventdate` | Event Date | DateTime | yes |  |
| `sme_details` | Details | Memo |  | max 4000 |
| `sme_statusbefore` | Status Before | Choice (Service Status) |  |  |
| `sme_statusafter` | Status After | Choice (Service Status) |  |  |
| `sme_downtimehours` | Downtime (hours) | Decimal |  | 0 to 10000 |
| `sme_cost` | Cost | Currency |  | 0 to 50000000 |
| `sme_equipment` | Equipment | Lookup to `sme_equipment` | yes | on delete: Restrict |
| `sme_maintenancerequest` | Maintenance Request | Lookup to `sme_maintenancerequest` |  | on delete: Restrict |
| `sme_technician` | Technician | Lookup to `sme_technician` |  | on delete: Restrict |

## Repair Part (`sme_repairpart`)

Spare part used on a maintenance request.

Ownership: UserOwned. Primary column: `sme_name` (Part Name).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_partnumber` | Part Number | String | yes | max 40 |
| `sme_quantity` | Quantity | Integer | yes | 1 to 999 |
| `sme_unitcost` | Unit Cost | Currency | yes | 0 to 1000000 |
| `sme_linetotal` | Line Total | Calculated |  | `sme_quantity * sme_unitcost` |
| `sme_supplier` | Supplier | String |  | max 100 |
| `sme_maintenancerequest` | Maintenance Request | Lookup to `sme_maintenancerequest` | yes | on delete: Restrict |

## Repair Cost (`sme_repaircost`)

Cost line on a maintenance request. Lines over the approval threshold need approval.

Ownership: UserOwned. Primary column: `sme_name` (Description).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_costtype` | Cost Type | Choice (Cost Type) | yes |  |
| `sme_amount` | Amount | Currency | yes | 0 to 10000000 |
| `sme_incurredon` | Incurred On | DateOnly | yes |  |
| `sme_approvalstatus` | Approval Status | Choice (Cost Approval Status) | yes | default Not Required |
| `sme_maintenancerequest` | Maintenance Request | Lookup to `sme_maintenancerequest` | yes | on delete: Restrict |
| `sme_approvalrecord` | Approval Record | Lookup to `sme_approvalrecord` |  | on delete: RemoveLink |

## Approval Record (`sme_approvalrecord`)

One approval decision (maintenance, repair cost or equipment replacement) with its escalation trail.

Ownership: UserOwned. Primary column: `sme_name` (Title).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_approvaltype` | Approval Type | Choice (Approval Type) | yes |  |
| `sme_status` | Status | Choice (Approval Status) | yes | default Pending |
| `sme_amount` | Amount | Currency |  | 0 to 50000000 |
| `sme_justification` | Justification | Memo | yes | max 4000 |
| `sme_requestedon` | Requested On | DateTime | yes |  |
| `sme_duedate` | Respond By | DateTime | yes |  |
| `sme_respondedon` | Responded On | DateTime |  |  |
| `sme_approveremail` | Approver Email | String |  | max 200; format `email` |
| `sme_comments` | Approver Comments | Memo |  | max 4000 |
| `sme_escalationlevel` | Escalation Level | Integer | yes | 0 to 3; default 0 |
| `sme_flowrunid` | Flow Run ID | String |  | max 200 |
| `sme_equipment` | Equipment | Lookup to `sme_equipment` | yes | on delete: Restrict |
| `sme_maintenancerequest` | Maintenance Request | Lookup to `sme_maintenancerequest` |  | on delete: Restrict |
| `sme_requestedby` | Requested By | Lookup to `systemuser` |  | on delete: RemoveLink |

## Notification (`sme_notification`)

Every email, Teams message or in-app alert the solution sends. The dedupe key stops a retried or doubled trigger from sending twice.

Ownership: OrganizationOwned. Primary column: `sme_name` (Subject).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_dedupekey` | Dedupe Key | String | yes | max 200 |
| `sme_channel` | Channel | Choice (Notification Channel) | yes |  |
| `sme_type` | Type | Choice (Notification Type) | yes |  |
| `sme_status` | Status | Choice (Notification Status) | yes | default Queued |
| `sme_recipient` | Recipient | String | yes | max 400 |
| `sme_body` | Body | Memo |  | max 20000 |
| `sme_senton` | Sent On | DateTime |  |  |
| `sme_error` | Error | Memo |  | max 4000 |
| `sme_relatedrequest` | Related Request | Lookup to `sme_maintenancerequest` |  | on delete: RemoveLink |
| `sme_relatedequipment` | Related Equipment | Lookup to `sme_equipment` |  | on delete: RemoveLink |

Alternate keys: `sme_ak_notification_dedupe` (sme_dedupekey)

## Audit Log (`sme_auditlog`)

Business audit trail and flow error log. Complements Dataverse's built-in auditing, which is switched on for every table.

Ownership: OrganizationOwned. Primary column: `sme_name` (Summary).

| Column | Display name | Type | Required | Rules |
|---|---|---|---|---|
| `sme_eventtype` | Event Type | Choice (Audit Event) | yes |  |
| `sme_severity` | Severity | Choice (Severity) | yes | default Info |
| `sme_tablename` | Table | String |  | max 100 |
| `sme_recordid` | Record ID | String |  | max 100 |
| `sme_actor` | Actor | String | yes | max 200 |
| `sme_details` | Details (JSON) | Memo |  | max 100000 |
| `sme_flowname` | Flow Name | String |  | max 200 |
| `sme_flowrunid` | Flow Run ID | String |  | max 200 |
| `sme_occurredon` | Occurred On | DateTime | yes |  |

## Business rules

| Table | Rule | When | Then |
|---|---|---|---|
| `sme_equipment` | Warranty after purchase | `sme_warrantyexpiry < sme_purchasedate` | error on sme_warrantyexpiry: Warranty expiry must be on or after the purchase date. |
| `sme_equipment` | Purchase date not in future | `sme_purchasedate > Today` | error on sme_purchasedate: Purchase date cannot be in the future. |
| `sme_maintenancerequest` | Resolution needed to complete | `sme_status in (Completed, Verified) and sme_resolutionnotes is empty` | error on sme_resolutionnotes: Add resolution notes before completing the request. |
| `sme_maintenancerequest` | Root cause for breakdowns | `sme_requesttype = Breakdown and sme_status in (Completed, Verified) and sme_rootcause is empty` | error on sme_rootcause: Choose a root cause for a completed breakdown. |
| `sme_maintenancerequest` | Due date after report | `sme_duedate < sme_reportedon` | error on sme_duedate: Due date must be after the reported time. |
| `sme_maintenanceschedule` | Next due after last performed | `sme_nextdue <= sme_lastperformed` | error on sme_nextdue: Next due date must be after the last performed date. |
| `sme_approvalrecord` | Amount for cost approvals | `sme_approvaltype in (Repair Cost, Replacement) and sme_amount is empty` | error on sme_amount: Enter the amount to approve. |

## Choices

- **Criticality** (`sme_criticality`): Critical = 100000000, High = 100000001, Medium = 100000002, Low = 100000003
- **Technical Skill** (`sme_skill`): Imaging = 100000000, Life Support = 100000001, Patient Monitoring = 100000002, Infusion = 100000003, Laboratory = 100000004, Surgical = 100000005, Sterilisation = 100000006, General Biomedical = 100000007
- **Service Status** (`sme_servicestatus`): Available = 100000000, In Use = 100000001, Under Maintenance = 100000002, Out of Service = 100000003, Retired = 100000004
- **Request Type** (`sme_requesttype`): Breakdown = 100000000, Preventive = 100000001, Calibration = 100000002, Inspection = 100000003
- **Priority** (`sme_priority`): Critical = 100000000, High = 100000001, Medium = 100000002, Low = 100000003
- **Request Status** (`sme_requeststatus`): New = 100000000, Assigned = 100000001, In Progress = 100000002, Awaiting Parts = 100000003, Awaiting Approval = 100000004, Completed = 100000005, Verified = 100000006, Cancelled = 100000007, Duplicate = 100000008
- **Root Cause** (`sme_rootcause`): Wear and Tear = 100000000, User Error = 100000001, Electrical Fault = 100000002, Software Fault = 100000003, Physical Damage = 100000004, Calibration Drift = 100000005, Unknown = 100000006
- **Certification Level** (`sme_certification`): Level I = 100000000, Level II = 100000001, Level III = 100000002
- **History Event Type** (`sme_eventtype`): Breakdown Repair = 100000000, Preventive Maintenance = 100000001, Calibration = 100000002, Inspection = 100000003, Status Change = 100000004, Replacement = 100000005, Registration = 100000006
- **Cost Type** (`sme_costtype`): Labour = 100000000, Parts = 100000001, Vendor Service = 100000002, Shipping = 100000003, Other = 100000004
- **Cost Approval Status** (`sme_costapproval`): Not Required = 100000000, Pending = 100000001, Approved = 100000002, Rejected = 100000003
- **Approval Type** (`sme_approvaltype`): Maintenance = 100000000, Repair Cost = 100000001, Replacement = 100000002
- **Approval Status** (`sme_approvalstatus`): Pending = 100000000, Approved = 100000001, Rejected = 100000002, Escalated = 100000003, Cancelled = 100000004
- **Notification Channel** (`sme_channel`): Email = 100000000, Teams = 100000001, In App = 100000002
- **Notification Type** (`sme_notificationtype`): Assignment = 100000000, PM Reminder = 100000001, Escalation = 100000002, Approval Request = 100000003, Overdue = 100000004, Report = 100000005, Status Change = 100000006
- **Notification Status** (`sme_notificationstatus`): Queued = 100000000, Sent = 100000001, Failed = 100000002, Skipped = 100000003
- **Audit Event** (`sme_auditevent`): Create = 100000000, Update = 100000001, Status Change = 100000002, Approval = 100000003, Flow Error = 100000004, Security = 100000005, Assignment = 100000006
- **Severity** (`sme_severity`): Info = 100000000, Warning = 100000001, Error = 100000002

## Environment variables

| Name | Type | Default | Purpose |
|---|---|---|---|
| `sme_RepairCostApprovalThreshold` | Decimal | 5000 | Repair cost line amount (in the org currency) above which approval is needed |
| `sme_ReplacementApprovalThreshold` | Decimal | 25000 | Replacement amount above which the Hospital Administrator must also approve |
| `sme_ApprovalTimeoutHours` | Decimal | 48 | Hours before an unanswered approval is escalated |
| `sme_CriticalResponseHours` | Decimal | 2 | Hours a critical breakdown may stay unassigned or unstarted before escalation |
| `sme_CriticalResolveHours` | Decimal | 8 | Hours a critical breakdown may stay unresolved before escalation |
| `sme_BiomedLeadEmail` | String | biomed.lead@contosohospital.example | Biomedical engineering lead mailbox |
| `sme_AdminEmail` | String | hospital.admin@contosohospital.example | Hospital administrator mailbox |
| `sme_ReportRecipients` | String | biomed.lead@contosohospital.example;hospital.admin@contosohospital.example | Semicolon-separated recipients of the daily and weekly reports |
| `sme_TeamsGroupId` | String |  | Microsoft 365 group ID of the Biomedical Engineering team |
| `sme_TeamsChannelId` | String |  | Channel ID for alerts |
| `sme_AppUrl` | String |  | Play URL of the canvas app |
