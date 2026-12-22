# Architecture

## Overview

```mermaid
flowchart LR
    subgraph Users
        ADM[Hospital Administrator]
        ENG[Biomedical Engineer]
        TEC[Maintenance Technician]
        MGR[Department Manager]
    end

    subgraph PowerApps[Power Apps]
        APP[Canvas app<br/>9 screens, Power Fx]
    end

    subgraph Dataverse
        direction TB
        SEC[Security roles<br/>business units<br/>column security]
        T1[(Equipment, Categories,<br/>Departments, Locations)]
        T2[(Requests, Schedules,<br/>History, Parts, Costs)]
        T3[(Approvals, Notifications,<br/>Audit Logs)]
    end

    subgraph Automate[Power Automate]
        F1[Assign technician]
        F2[Notify assignment]
        F3[PM reminders]
        F4[Escalate breakdowns]
        F5[Cost approval request]
        F6[Approval engine]
        F7[Apply decision]
        F8[Equipment status]
        F9[Overdue notices]
        F10[Daily / weekly report]
    end

    subgraph M365[Microsoft 365]
        OUT[Outlook]
        TEAMS[Teams]
        APR[Approvals]
    end

    PBI[Power BI report]

    Users --> APP
    APP <--> Dataverse
    Dataverse -- row created / updated --> F1 & F2 & F5 & F6 & F7 & F8
    F3 & F4 & F9 & F10 -- scheduled --> Dataverse
    Automate --> OUT & TEAMS
    F6 <--> APR
    Dataverse --> PBI
    MGR & ADM & ENG --> PBI
```

The canvas app reads and writes Dataverse directly. Everything that should
happen *because* a row changed (assignment, notifications, status updates,
approvals, history) runs in Power Automate on Dataverse triggers, so it
happens the same way whether the change came from the app, an import, the
Dataverse API or a model-driven form. Scheduled flows cover time-based work.

## Request lifecycle

```mermaid
stateDiagram-v2
    [*] --> New: reported in app
    New --> Duplicate: open request of same type exists
    New --> Assigned: SME-AssignTechnician
    New --> Cancelled
    Assigned --> InProgress: technician starts
    Assigned --> Cancelled
    InProgress --> AwaitingParts
    AwaitingParts --> InProgress
    InProgress --> AwaitingApproval: cost line above threshold
    AwaitingApproval --> InProgress: SME-ApplyApprovalDecision
    InProgress --> Completed: resolution recorded
    Completed --> InProgress: sent back
    Completed --> Verified: biomedical engineer
    Verified --> [*]
```

Equipment status follows the request (rule in `smem/rules.py`, flow
SME-UpdateEquipmentStatus): a critical or high breakdown takes the device out
of service at once, work in progress puts it under maintenance, and
verification returns it to Available only when no other request is open on it.

## Flows

| Flow | Trigger | What it does | Duplicate-trigger protection |
|---|---|---|---|
| SME-AssignTechnician | Request created with status New | Marks duplicates; picks a technician by skill, shift and workload; makes them owner; recounts workload | concurrency 1; re-reads the row and stops if already assigned |
| SME-NotifyAssignment | Assigned technician changes | Teams and email to technician; FYI to manager for critical/high | dedupe key `ASSIGN|request|technician` |
| SME-PMReminders | Daily 06:00 IST | Reminder once per due date when a schedule enters its window | key `PMREMINDER|schedule|due date` |
| SME-EscalateCriticalBreakdowns | Every 30 min | Levels 1-3 for critical/high breakdowns not started or not resolved in time | escalates only upwards; key per level |
| SME-RequestRepairCostApproval | Repair cost created above threshold | Creates approval record; pauses request | stops if cost already linked to an approval |
| SME-ProcessApprovalRecord | Approval record created | Outlook/Teams approval per approver, 48 h timeout, escalates to next approver then admin | stops unless Pending; re-reads before writing |
| SME-ApplyApprovalDecision | Approval status set to Approved/Rejected | Updates cost lines, resumes the request, writes history, tells requester | key `APPROVAL|record|status` |
| SME-UpdateEquipmentStatus | Request status changes | Equipment status, service dates, PM roll-forward, history, workload | concurrency 1; history written once per request; counts recomputed, never incremented |
| SME-OverdueMaintenance | Daily 07:00 IST | Overdue requests to technician and manager; overdue PM digest to the lead | key per request per day |
| SME-DailyWeeklyReports | Daily 18:00 IST | HTML report by email and Teams; adds a weekly section on Mondays | key per day |

Every flow:

- wraps its work in **Try** and **Catch** scopes. Catch collects the failed
  actions, writes an Audit Logs row with the flow name and run ID, posts a
  Teams alert and ends the run as Failed;
- retries every connector call 4 times with exponential back-off (10 s to 1 h),
  except the notification claim, whose failure means "already sent";
- keeps one bad item from stopping a loop: per-item scopes log a warning and
  the loop carries on;
- treats Teams as best effort where email also goes out, and records a
  failed Teams post on the notification row instead of failing the run.

## Security model

| | Administrator | Biomedical Engineer | Technician | Department Manager |
|---|---|---|---|---|
| Equipment | full (no delete of history) | create, edit | read | read own department |
| Purchase cost column | yes | yes | hidden (column security) | yes |
| Requests | full, no delete | full, no delete | create; edit own (owner) | create, read own department |
| Parts and costs | full | create, edit | add to own requests | read own department |
| Approvals | decide any | decide maintenance | none | decide own department |
| History, audit | read only | read only | history read only, no audit | history of own department |

- Departments are child **business units**; equipment and requests are owned
  by the department's owner team, so a BusinessUnit read depth limits a
  manager to their own department, and a Power BI RLS role does the same in
  the report.
- SME-AssignTechnician sets the technician as the request owner, which is
  what lets a technician (Write at User depth) update only their own work.
- Maintenance history and audit logs are append-only for every solution role;
  maintenance requests can never be deleted, only cancelled.
- The app hides what a role cannot do, but every rule is enforced by
  Dataverse, so the same limits apply through the API or any other client.
- Dataverse auditing is switched on for every table in addition to the
  business audit log.

## Design decisions

**Rules written once, in Python.** `smem/rules.py` is the reference version of
assignment, duplicate detection, status changes, escalation, approval routing
and PM reminders. The flows and the Power Fx follow it, the sample
data is generated by replaying a year of requests through it, and the tests
check the data against it. Without a tenant, this is what makes the logic
testable.

**Flows generated from code.** `flows/build_flows.py` writes the flow JSON. The
error handling, retry and dedupe parts are identical in all ten flows because
they come from the same helpers, and choice values come from the schema so
they cannot drift. A test fails if the committed JSON is out of date.

**Dedupe by alternate key.** A Notifications row with a unique Dedupe Key is
created before anything is sent. If a trigger fires twice or a run is
resubmitted, the second create fails on the key and the run stops quietly.
Notifications therefore double as a send log.

**Recount instead of increment.** Technician workload is recomputed from open
requests every time, so a doubled or retried run cannot drift the counter.

**Approvals in two flows.** The approval engine only records outcomes on the
approval row; a separate flow applies the outcome. A decision made in the
app, in Outlook or in Teams goes through the same code path, and the first
decision wins because every writer re-reads the row first. When an amount
also needs the hospital administrator, the department manager's approval is
not final: the row stays Pending and moves to the administrator, so the
cost is released only by the last approver (`smem.rules.approval_after_answer`).

**What is not here.** No plug-ins or PCF controls: everything is low-code, so
a Power Platform maker can maintain it. No real devices are integrated; the
equipment status is what technicians and flows record.
