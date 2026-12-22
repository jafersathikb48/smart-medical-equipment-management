"""Build the Power Automate flow definitions.

Each flow is written here with small helpers and saved to
flows/definitions/<FlowName>.json in the format a solution stores a cloud
flow (Workflows/<name>.json: connectionReferences + Logic Apps definition).
Writing them in code keeps the shared parts identical across flows:

  * Try / Catch scopes: a failure writes an Audit Logs row (flow name, run id,
    failed action and error) and posts a Teams alert, then ends the run as
    Failed so it shows in the run history.
  * Retry policy: every connector call retries 4 times, exponential back-off
    from 10 s, except calls whose failure means "already done" (the claims).
  * Duplicate-trigger protection: notification flows first create a
    Notifications row whose Dedupe Key is an alternate key. A second run for
    the same event fails that create with a duplicate-key error and stops
    quietly. Record flows re-read the row and stop if the work is done.
    Assignment and equipment-status flows run one at a time
    (trigger concurrency 1) so counts and statuses never race.

Choice values come from dataverse/schema.yaml so the numbers cannot drift.

Usage:  python flows/build_flows.py
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = yaml.safe_load((ROOT / "dataverse" / "schema.yaml").read_text(encoding="utf-8"))
OUT = ROOT / "flows" / "definitions"


def ch(choice: str, label: str) -> int:
    return SCHEMA["choices"][choice]["options"][label]


def es(logical: str) -> str:
    """Entity set name, as deploy_schema.py sets it."""
    return logical[:-1] + "ies" if logical.endswith("y") else logical + "s"


OPEN = [ch("requeststatus", s) for s in ("New", "Assigned", "In Progress", "Awaiting Parts", "Awaiting Approval")]
OPEN_IN = "Microsoft.Dynamics.CRM.In(PropertyName='sme_status',PropertyValues=[" + ",".join(f"'{v}'" for v in OPEN) + "])"
CRIT, HIGH = ch("priority", "Critical"), ch("priority", "High")
BREAKDOWN, PREVENTIVE = ch("requesttype", "Breakdown"), ch("requesttype", "Preventive")

RETRY = {"type": "exponential", "count": 4, "interval": "PT10S", "minimumInterval": "PT5S", "maximumInterval": "PT1H"}
NO_RETRY = {"type": "none"}

CONNS = {
    "dv": ("shared_commondataserviceforapps", "sme_DataverseConnection"),
    "outlook": ("shared_office365", "sme_OutlookConnection"),
    "teams": ("shared_teams", "sme_TeamsConnection"),
    "approvals": ("shared_approvals", "sme_ApprovalsConnection"),
}

ENV = {e["schemaName"]: e for e in SCHEMA["environmentVariables"]}


def env(name: str) -> str:
    return f"parameters('{name} ({name})')"


# ---------------------------------------------------------------- actions

def _op(conn: str, op: str, params: dict, after=None, retry=RETRY, kind="OpenApiConnection", extra=None) -> dict:
    api, ref = CONNS[conn]
    a = {
        "type": kind,
        "inputs": {
            "host": {"connectionName": api, "operationId": op, "apiId": f"/providers/Microsoft.PowerApps/apis/{api}"},
            "parameters": params,
            "authentication": "@parameters('$authentication')",
        },
        "runAfter": after or {},
    }
    if retry is not None and kind == "OpenApiConnection":
        a["inputs"]["retryPolicy"] = retry
    if extra:
        a.update(extra)
    return a


def ok(*names: str) -> dict:
    return {n: ["Succeeded"] for n in names}


def dv_list(entity, filt=None, select=None, orderby=None, top=None, expand=None, after=None, fetch=None):
    p = {"entityName": es(entity)}
    if filt:
        p["$filter"] = filt
    if select:
        p["$select"] = select
    if orderby:
        p["$orderby"] = orderby
    if top:
        p["$top"] = top
    if expand:
        p["$expand"] = expand
    if fetch:
        p = {"entityName": es(entity), "fetchXml": fetch}
    return _op("dv", "ListRecords", p, after)


def dv_get(entity, rid, select=None, expand=None, after=None):
    p = {"entityName": es(entity), "recordId": rid}
    if select:
        p["$select"] = select
    if expand:
        p["$expand"] = expand
    return _op("dv", "GetItem", p, after)


def dv_update(entity, rid, item: dict, after=None):
    p = {"entityName": es(entity), "recordId": rid}
    p.update({f"item/{k}": v for k, v in item.items()})
    return _op("dv", "UpdateRecord", p, after)


def dv_create(entity, item: dict, after=None, retry=RETRY):
    p = {"entityName": es(entity)}
    p.update({f"item/{k}": v for k, v in item.items()})
    return _op("dv", "CreateRecord", p, after, retry=retry)


def email(to, subject, body, importance="Normal", after=None):
    return _op("outlook", "SendEmailV2", {"emailMessage/To": to, "emailMessage/Subject": subject,
                                          "emailMessage/Body": body, "emailMessage/Importance": importance}, after)


def teams_chat(to, body, after=None):
    return _op("teams", "PostMessageToConversation", {"poster": "Flow bot", "location": "Chat with Flow bot",
                                                       "body/recipient": to, "body/messageBody": body}, after)


def teams_channel(body, after=None):
    return _op("teams", "PostMessageToConversation", {
        "poster": "Flow bot", "location": "Channel",
        "body/recipient/groupId": f"@{env('sme_TeamsGroupId')}",
        "body/recipient/channelId": f"@{env('sme_TeamsChannelId')}",
        "body/messageBody": body}, after)


def compose(value, after=None):
    return {"type": "Compose", "inputs": value, "runAfter": after or {}}


def terminate(status="Succeeded", after=None, message=None):
    inp = {"runStatus": status}
    if message and status == "Failed":
        inp["runError"] = {"code": "SMEFlowError", "message": message}
    return {"type": "Terminate", "inputs": inp, "runAfter": after or {}}


def cond(expression, yes: dict, no: dict | None = None, after=None):
    return {"type": "If", "expression": expression, "actions": yes, "else": {"actions": no or {}}, "runAfter": after or {}}


def scope(actions: dict, after=None):
    return {"type": "Scope", "actions": actions, "runAfter": after or {}}


def foreach(items, actions: dict, after=None, concurrency=1):
    return {"type": "Foreach", "foreach": items, "actions": _loop_claims(actions), "runAfter": after or {},
            "runtimeConfiguration": {"concurrency": {"repetitions": concurrency}}}


def _loop_claims(actions: dict) -> dict:
    """Rewrite claims for use inside a loop, where Terminate is not allowed.

    Inside a Foreach the claim becomes: look the dedupe key up first, and only
    if it is not there create the row and do the work, all inside one
    condition. The alternate key still rejects a race between two runs.
    """
    if "Claim_notification" in actions:
        names = list(actions)
        i = names.index("Claim_notification")
        pre = {k: actions[k] for k in names[:i]}
        claim_action = dict(actions["Claim_notification"])
        key = claim_action["inputs"]["parameters"]["item/sme_dedupekey"]
        work = {k: v for k, v in actions.items() if k not in pre and k not in ("Claim_notification", "Stop_if_already_sent")}
        claim_after = claim_action["runAfter"]
        claim_action["runAfter"] = {}
        actions = {
            **pre,
            "Find_sent": dv_list("sme_notification", filt=f"sme_dedupekey eq '{key}'", select="sme_notificationid", top=1, after=claim_after),
            "If_not_sent_yet": cond({"equals": ["@length(outputs('Find_sent')?['body/value'])", 0]},
                                    {"Claim_notification": claim_action, **work}, after=ok("Find_sent")),
        }
    out = {}
    for k, a in actions.items():
        a = dict(a)
        if a.get("type") in ("Scope", "Foreach", "Until") and "actions" in a and k != "If_not_sent_yet":
            a["actions"] = _loop_claims(a["actions"])
        if a.get("type") == "If" and k != "If_not_sent_yet":
            a["actions"] = _loop_claims(a["actions"])
            a["else"] = {"actions": _loop_claims(a["else"]["actions"])}
        out[k] = a
    return out


def init_var(name, typ, value, after=None):
    return {"type": "InitializeVariable", "inputs": {"variables": [{"name": name, "type": typ, "value": value}]}, "runAfter": after or {}}


def set_var(name, value, after=None):
    return {"type": "SetVariable", "inputs": {"name": name, "value": value}, "runAfter": after or {}}


def audit(summary, event="Create", severity="Info", table="", record="", details="", after=None):
    return dv_create("sme_auditlog", {
        "sme_name": summary, "sme_eventtype": ch("auditevent", event), "sme_severity": ch("severity", severity),
        "sme_tablename": table, "sme_recordid": record, "sme_actor": "@{workflow()?['tags']?['flowDisplayName']}",
        "sme_details": details, "sme_flowname": "@{workflow()?['tags']?['flowDisplayName']}",
        "sme_flowrunid": "@{workflow()?['run']?['name']}", "sme_occurredon": "@{utcNow()}"}, after)


def claim(key_expr, subject, ntype, channel, recipient, request_id="", equipment_id="", after=None, tag="") -> dict:
    """Create the Notifications row whose dedupe key makes a repeat run stop.

    Returns two actions: the create (no retry, so a duplicate fails at once)
    and a check that ends the run quietly when the key already existed.
    """
    item = {"sme_name": subject, "sme_dedupekey": key_expr, "sme_type": ch("notificationtype", ntype),
            "sme_channel": ch("channel", channel), "sme_status": ch("notificationstatus", "Queued"),
            "sme_recipient": recipient}
    if request_id:
        item["sme_relatedrequest@odata.bind"] = f"/{es('sme_maintenancerequest')}({request_id})"
    if equipment_id:
        item["sme_relatedequipment@odata.bind"] = f"/{es('sme_equipment')}({equipment_id})"
    c = f"Claim_notification{tag}"
    return {
        c: dv_create("sme_notification", item, after, retry=NO_RETRY),
        f"Stop_if_already_sent{tag}": cond(
            {"or": [{"equals": [f"@outputs('{c}')?['statusCode']", 412]},
                    {"equals": [f"@outputs('{c}')?['statusCode']", 409]},
                    {"contains": [f"@string(outputs('{c}')?['body'])", "0x80060892"]}]},
            {f"Already_sent_for_this_event{tag}": terminate("Succeeded")},
            {f"Claim_failed_for_another_reason{tag}": terminate("Failed", message="Could not create the notification row")},
            after={c: ["Failed"]}),
    }


def mark_sent(after, status="Sent", error=""):
    item = {"sme_status": ch("notificationstatus", status), "sme_senton": "@{utcNow()}"}
    if error:
        item["sme_error"] = error
    return dv_update("sme_notification", "@outputs('Claim_notification')?['body/sme_notificationid']", item, after)


def try_catch(actions: dict, context: str) -> dict:
    """Wrap a flow's actions in Try and Catch scopes."""
    return {
        "Try": scope(actions),
        "Catch": scope({
            "Failed_actions": {"type": "Query", "inputs": {"from": "@result('Try')", "where": "@equals(item()?['status'], 'Failed')"}, "runAfter": {}},
            "Log_error": audit(f"{context}: run failed", event="Flow Error", severity="Error",
                               details="@{string(body('Failed_actions'))}", after=ok("Failed_actions")),
            "Alert_team": teams_channel(f"<b>{context}</b> failed. Run @{{workflow()?['run']?['name']}}. "
                                        "Details are in Audit Logs.", after={"Log_error": ["Succeeded", "Failed"]}),
            "End_as_failed": terminate("Failed", after={"Alert_team": ["Succeeded", "Failed", "Skipped"]},
                                       message=f"{context} failed; see Audit Logs"),
        }, after={"Try": ["Failed", "TimedOut"]}),
    }


# ---------------------------------------------------------------- triggers

def dv_trigger(entity, message: int, filtering=None, filterexpr=None, concurrency=None, conditions=None):
    """message: 1 create, 2 delete, 3 update, 4 create or update. Scope 4 = organisation."""
    p = {"subscriptionRequest/message": message, "subscriptionRequest/entityname": entity,
         "subscriptionRequest/scope": 4}
    if filtering:
        p["subscriptionRequest/filteringattributes"] = filtering
    if filterexpr:
        p["subscriptionRequest/filterexpression"] = filterexpr
    t = _op("dv", "SubscribeWebhookTrigger", p, kind="OpenApiConnectionWebhook", retry=None)
    t.pop("runAfter")
    if concurrency:
        t["runtimeConfiguration"] = {"concurrency": {"runs": concurrency}}
    if conditions:
        t["conditions"] = [{"expression": c} for c in conditions]
    return {"When_a_row_changes": t}


def recurrence(freq, interval, hours=None, minutes=None, weekdays=None):
    sched = {}
    if hours is not None:
        sched["hours"] = hours
    if minutes is not None:
        sched["minutes"] = minutes
    if weekdays:
        sched["weekDays"] = weekdays
    r = {"frequency": freq, "interval": interval, "timeZone": "India Standard Time"}
    if sched:
        r["schedule"] = sched
    return {"Recurrence": {"type": "Recurrence", "recurrence": r}}


# ---------------------------------------------------------------- envelope

def flow(name: str, description: str, triggers: dict, actions: dict, conns: list[str], envs: list[str]) -> dict:
    params = {"$connections": {"defaultValue": {}, "type": "Object"},
              "$authentication": {"defaultValue": {}, "type": "SecureObject"}}
    for e in envs:
        d = ENV[e]
        params[f"{e} ({e})"] = {"defaultValue": d["default"], "type": "Float" if d["type"] == "Decimal" else "String",
                                "metadata": {"schemaName": e, "description": d["description"]}}
    refs = {CONNS[c][0]: {"runtimeSource": "embedded",
                          "connection": {"connectionReferenceLogicalName": CONNS[c][1]},
                          "api": {"name": CONNS[c][0]}} for c in conns}
    return {
        "name": name,
        "description": description,
        "properties": {
            "connectionReferences": refs,
            "definition": {
                "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
                "contentVersion": "1.0.0.0",
                "parameters": params,
                "triggers": triggers,
                "actions": actions,
                "outputs": {},
            },
            "templateName": "",
        },
        "schemaVersion": "1.0.0.0",
    }


T = "triggerOutputs()?['body/{}']"
REQ_ID = "@triggerOutputs()?['body/sme_maintenancerequestid']"


def f_assign() -> dict:
    tech_filter = ("sme_isactive eq true and sme_openassignments lt sme_maxopenassignments and {skill}"
                   "@{if(equals(outputs('Get_request')?['body/sme_priority'], " + str(CRIT) + "), ' and sme_onshift eq true', '')}")
    order = "sme_openassignments asc,sme_certificationlevel desc,sme_name asc"
    skill = "@{body('Get_equipment')?['sme_category']?['sme_requiredskill']}"
    chosen = "outputs('Chosen_technician')"
    actions = {
        "Get_request": dv_get("sme_maintenancerequest", REQ_ID),
        # Idempotency: a retried or doubled trigger finds the request already handled.
        "Stop_if_already_handled": cond(
            {"or": [{"not": {"equals": ["@outputs('Get_request')?['body/sme_status']", ch("requeststatus", "New")]}},
                    {"not": {"equals": ["@outputs('Get_request')?['body/_sme_assignedtechnician_value']", "@null"]}}]},
            {"Already_handled": terminate("Succeeded")}, after=ok("Get_request")),
        "Get_equipment": dv_get("sme_equipment", "@outputs('Get_request')?['body/_sme_equipment_value']",
                                expand="sme_category($select=sme_requiredskill,sme_name),sme_department($select=sme_name,sme_manageremail)",
                                after=ok("Stop_if_already_handled")),
        "Find_open_duplicate": dv_list(
            "sme_maintenancerequest",
            filt=("_sme_equipment_value eq @{outputs('Get_request')?['body/_sme_equipment_value']} and "
                  "sme_requesttype eq @{outputs('Get_request')?['body/sme_requesttype']} and "
                  f"{OPEN_IN} and sme_maintenancerequestid ne @{{outputs('Get_request')?['body/sme_maintenancerequestid']}} and "
                  "createdon le @{outputs('Get_request')?['body/createdon']}"),
            select="sme_requestnumber", top=1, after=ok("Get_equipment")),
        "Mark_duplicate_if_found": cond(
            {"greater": ["@length(outputs('Find_open_duplicate')?['body/value'])", 0]},
            {
                "Set_status_duplicate": dv_update("sme_maintenancerequest", REQ_ID, {
                    "sme_status": ch("requeststatus", "Duplicate"),
                    "sme_assignmentnote": "Duplicate of @{first(outputs('Find_open_duplicate')?['body/value'])?['sme_requestnumber']}"}),
                "Log_duplicate": audit("Request @{outputs('Get_request')?['body/sme_requestnumber']} marked duplicate",
                                       event="Status Change", table="sme_maintenancerequest", record=REQ_ID,
                                       after=ok("Set_status_duplicate")),
                "Stop_duplicate": terminate("Succeeded", after=ok("Log_duplicate")),
            }, after=ok("Find_open_duplicate")),
        "List_primary_skill": dv_list("sme_technician", filt=tech_filter.replace("{skill}", f"sme_primaryskill eq {skill}"),
                                      orderby=order, top=1, select="sme_name,sme_email,_sme_user_value,sme_openassignments",
                                      after=ok("Mark_duplicate_if_found")),
        "List_secondary_skill": dv_list("sme_technician",
                                        filt=tech_filter.replace("{skill}", f"Microsoft.Dynamics.CRM.ContainValues(PropertyName='sme_secondaryskills',PropertyValues=['{skill}'])"),
                                        orderby=order, top=1, select="sme_name,sme_email,_sme_user_value,sme_openassignments",
                                        after=ok("Mark_duplicate_if_found")),
        "Chosen_technician": compose("@coalesce(first(outputs('List_primary_skill')?['body/value']), first(outputs('List_secondary_skill')?['body/value']))",
                                     after=ok("List_primary_skill", "List_secondary_skill")),
        "Assign_or_report_no_capacity": cond(
            {"equals": [f"@{chosen}", "@null"]},
            {
                "Note_no_capacity": dv_update("sme_maintenancerequest", REQ_ID, {
                    "sme_assignmentnote": "No @{if(equals(outputs('Get_request')?['body/sme_priority'], " + str(CRIT) + "), 'on-shift ', '')}"
                                          "technician with the required skill and free capacity"}),
                "Alert_no_capacity": teams_channel(
                    "<b>Unassigned @{outputs('Get_request')?['body/sme_requestnumber']}</b>: no technician with "
                    "@{body('Get_equipment')?['sme_category']?['sme_name']} skill has capacity. Please assign manually.",
                    after=ok("Note_no_capacity")),
                "Email_lead_no_capacity": email(f"@{{{env('sme_BiomedLeadEmail')}}}",
                                                "Unassigned request @{outputs('Get_request')?['body/sme_requestnumber']}",
                                                "<p>@{outputs('Get_request')?['body/sme_title']} could not be assigned automatically. "
                                                "Open the app to assign a technician.</p>", "High", after=ok("Note_no_capacity")),
            },
            {
                "Assign_request": dv_update("sme_maintenancerequest", REQ_ID, {
                    "sme_assignedtechnician@odata.bind": f"/{es('sme_technician')}(@{{{chosen}?['sme_technicianid']}})",
                    "sme_status": ch("requeststatus", "Assigned"), "sme_assignedon": "@{utcNow()}",
                    "sme_assignmentnote": "Auto-assigned: @{if(empty(outputs('List_primary_skill')?['body/value']), 'secondary', 'primary')} skill, "
                                          "@{" + chosen + "?['sme_openassignments']} open before this"}),
                # Ownership gives the technician Write on the request (security role, User depth).
                "Make_technician_owner": cond(
                    {"not": {"equals": [f"@{chosen}?['_sme_user_value']", "@null"]}},
                    {"Set_owner": dv_update("sme_maintenancerequest", REQ_ID,
                                            {"ownerid@odata.bind": f"/systemusers(@{{{chosen}?['_sme_user_value']}})"})},
                    after=ok("Assign_request")),
                "Count_open_for_technician": dv_list("sme_maintenancerequest",
                                                     filt=f"_sme_assignedtechnician_value eq @{{{chosen}?['sme_technicianid']}} and {OPEN_IN}",
                                                     select="sme_maintenancerequestid", after=ok("Assign_request")),
                "Update_workload": dv_update("sme_technician", f"@{{{chosen}?['sme_technicianid']}}",
                                             {"sme_openassignments": "@length(outputs('Count_open_for_technician')?['body/value'])"},
                                             after=ok("Count_open_for_technician")),
                "Log_assignment": audit("Assigned @{outputs('Get_request')?['body/sme_requestnumber']} to @{" + chosen + "?['sme_name']}",
                                        event="Assignment", table="sme_maintenancerequest", record=REQ_ID,
                                        details="@{string(" + chosen + ")}", after=ok("Update_workload")),
            }, after=ok("Chosen_technician")),
    }
    return flow("SME-AssignTechnician",
                "Assigns a technician to each new maintenance request by skill, shift and workload, and marks duplicates.",
                dv_trigger("sme_maintenancerequest", 1, concurrency=1,
                           conditions=[f"@equals({T.format('sme_status')}, {ch('requeststatus', 'New')})"]),
                try_catch(actions, "SME-AssignTechnician"), ["dv", "teams", "outlook"], ["sme_BiomedLeadEmail", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_notify_assignment() -> dict:
    tech = "outputs('Get_technician')?['body/{}']"
    req = "outputs('Get_request')?['body/{}']"
    msg = ("<b>New assignment @{" + req.format("sme_requestnumber") + "}</b> (@{" + req.format("sme_priority@OData.Community.Display.V1.FormattedValue") + "})<br>"
           "@{" + req.format("sme_title") + "}<br>Location: @{outputs('Get_equipment')?['body/sme_location']?['sme_name']}<br>"
           "Due: @{formatDateTime(" + req.format("sme_duedate") + ", 'dd MMM HH:mm')} UTC<br>"
           "<a href=\"@{" + env("sme_AppUrl") + "}\">Open in the app</a>")
    actions = {
        "Get_request": dv_get("sme_maintenancerequest", REQ_ID),
        "Get_technician": dv_get("sme_technician", "@outputs('Get_request')?['body/_sme_assignedtechnician_value']", after=ok("Get_request")),
        "Get_equipment": dv_get("sme_equipment", "@outputs('Get_request')?['body/_sme_equipment_value']",
                                expand="sme_location($select=sme_name),sme_department($select=sme_manageremail)", after=ok("Get_request")),
    }
    actions.update(claim("ASSIGN|@{outputs('Get_request')?['body/sme_maintenancerequestid']}|@{outputs('Get_technician')?['body/sme_technicianid']}",
                         "New assignment @{outputs('Get_request')?['body/sme_requestnumber']}", "Assignment", "Teams",
                         "@{" + tech.format("sme_email") + "}", request_id="@{outputs('Get_request')?['body/sme_maintenancerequestid']}",
                         after=ok("Get_technician", "Get_equipment")))
    actions.update({
        "Teams_to_technician": teams_chat("@{" + tech.format("sme_email") + "}", msg, after=ok("Claim_notification")),
        "Email_to_technician": email("@{" + tech.format("sme_email") + "}", "Assigned: @{" + req.format("sme_requestnumber") + "} @{" + req.format("sme_title") + "}",
                                     msg, "@{if(equals(" + req.format("sme_priority") + f", {CRIT}), 'High', 'Normal')}}", after=ok("Claim_notification")),
        # Managers hear about critical and high work on their equipment.
        "Inform_manager_if_urgent": cond(
            {"or": [{"equals": ["@" + req.format("sme_priority"), CRIT]}, {"equals": ["@" + req.format("sme_priority"), HIGH]}]},
            {"Email_department_manager": email("@{outputs('Get_equipment')?['body/sme_department']?['sme_manageremail']}",
                                               "FYI: @{" + req.format("sme_requestnumber") + "} assigned to @{" + tech.format("sme_name") + "}", msg)},
            after=ok("Claim_notification")),
        "Mark_sent": mark_sent({"Teams_to_technician": ["Succeeded"], "Email_to_technician": ["Succeeded"]}),
        # Teams failing is not fatal when the email went out: record it and finish.
        "Mark_partly_failed": mark_sent({"Teams_to_technician": ["Failed", "TimedOut"]}, status="Failed",
                                        error="Teams message failed after retries; email was sent if it shows Succeeded in this run."),
    })
    return flow("SME-NotifyAssignment", "Tells the technician (Teams and email) and, for urgent work, the department manager about each assignment.",
                dv_trigger("sme_maintenancerequest", 3, filtering="sme_assignedtechnician",
                           conditions=[f"@not(equals({T.format('_sme_assignedtechnician_value')}, null))"]),
                try_catch(actions, "SME-NotifyAssignment"), ["dv", "teams", "outlook"], ["sme_AppUrl", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_pm_reminders() -> dict:
    item = "items('For_each_schedule')"
    per_item = {
        "Remind_one_schedule": scope({
            "Get_equipment": dv_get("sme_equipment", f"@{item}?['_sme_equipment_value']",
                                    expand="sme_department($select=sme_name,sme_manageremail)"),
            **claim(f"PMREMINDER|@{{{item}?['sme_maintenancescheduleid']}}|@{{{item}?['sme_nextdue']}}",
                    "PM due @{" + item + "?['sme_nextdue']}: @{outputs('Get_equipment')?['body/sme_name']}", "PM Reminder", "Email",
                    "@{outputs('Get_equipment')?['body/sme_department']?['sme_manageremail']};@{" + env("sme_BiomedLeadEmail") + "}",
                    equipment_id=f"@{{{item}?['_sme_equipment_value']}}", after=ok("Get_equipment")),
            "Send_reminder": email("@{outputs('Get_equipment')?['body/sme_department']?['sme_manageremail']};@{" + env("sme_BiomedLeadEmail") + "}",
                                   "Preventive maintenance due @{formatDateTime(" + item + "?['sme_nextdue'], 'dd MMM yyyy')}: @{outputs('Get_equipment')?['body/sme_name']}",
                                   "<p><b>@{outputs('Get_equipment')?['body/sme_name']}</b> (@{outputs('Get_equipment')?['body/sme_assettag']}) "
                                   "is due for preventive maintenance on @{formatDateTime(" + item + "?['sme_nextdue'], 'dd MMM yyyy')}.</p>"
                                   "<p>Tasks: @{" + item + "?['sme_tasklist']}</p><p>Please plan downtime with the ward. "
                                   "A biomedical engineer creates the work order from the PM Schedules screen.</p>",
                                   after=ok("Claim_notification")),
            "Record_reminder_date": dv_update("sme_maintenanceschedule", f"@{item}?['sme_maintenancescheduleid']",
                                              {"sme_lastreminderon": "@{formatDateTime(utcNow(), 'yyyy-MM-dd')}"}, after=ok("Send_reminder")),
            "Mark_sent": mark_sent(ok("Send_reminder")),
        }),
        # One bad schedule must not stop the others: log it and carry on.
        "Log_schedule_error": audit("PM reminder failed for schedule @{" + item + "?['sme_name']}", event="Flow Error", severity="Warning",
                                    table="sme_maintenanceschedule", record=f"@{{{item}?['sme_maintenancescheduleid']}}",
                                    details="@{string(result('Remind_one_schedule'))}", after={"Remind_one_schedule": ["Failed", "TimedOut"]}),
    }
    actions = {
        "List_active_schedules": dv_list("sme_maintenanceschedule",
                                         filt="sme_isactive eq true and sme_nextdue le @{formatDateTime(addDays(utcNow(), 60), 'yyyy-MM-dd')}",
                                         select="sme_name,sme_nextdue,sme_reminderdays,sme_lastreminderon,sme_tasklist,_sme_equipment_value"),
        # Same rule as smem.rules.pm_reminder_due: inside the window and not yet reminded for this due date.
        "Due_for_reminder": {"type": "Query", "runAfter": ok("List_active_schedules"), "inputs": {
            "from": "@outputs('List_active_schedules')?['body/value']",
            "where": "@and(lessOrEquals(addDays(item()?['sme_nextdue'], mul(-1, item()?['sme_reminderdays']), 'yyyy-MM-dd'), formatDateTime(utcNow(), 'yyyy-MM-dd')), "
                     "or(equals(item()?['sme_lastreminderon'], null), less(item()?['sme_lastreminderon'], addDays(item()?['sme_nextdue'], mul(-1, item()?['sme_reminderdays']), 'yyyy-MM-dd'))))"}},
        "For_each_schedule": foreach("@body('Due_for_reminder')", per_item, after=ok("Due_for_reminder"), concurrency=5),
    }
    return flow("SME-PMReminders", "Daily at 06:00: emails the department manager and biomedical lead once per due date when preventive maintenance comes into its reminder window.",
                recurrence("Day", 1, hours=["6"], minutes=[0]), try_catch(actions, "SME-PMReminders"),
                ["dv", "outlook", "teams"], ["sme_BiomedLeadEmail", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_escalate() -> dict:
    item = "items('For_each_breakdown')"
    age = f"div(sub(ticks(utcNow()), ticks({item}?['sme_reportedon'])), 36000000000.0)"
    factor = f"if(equals({item}?['sme_priority'], {CRIT}), 1, 2)"
    resp = f"mul(float({env('sme_CriticalResponseHours')}), {factor})"
    resolve = f"mul(float({env('sme_CriticalResolveHours')}), {factor})"
    not_started = f"or(equals({item}?['sme_status'], {ch('requeststatus', 'New')}), equals({item}?['sme_status'], {ch('requeststatus', 'Assigned')}))"
    level = (f"@if(greaterOrEquals({age}, mul(2, {resolve})), 3, if(greaterOrEquals({age}, {resolve}), 2, "
             f"if(and(greaterOrEquals({age}, {resp}), {not_started}), 1, 0)))")
    lvl = "outputs('Escalation_level')"
    recipients = ("@{" + env("sme_BiomedLeadEmail") + "}@{if(greaterOrEquals(" + lvl + ", 2), concat(';', outputs('Get_equipment')?['body/sme_department']?['sme_manageremail']), '')}"
                  "@{if(equals(" + lvl + ", 3), concat(';', " + env("sme_AdminEmail") + "), '')}")
    per_item = {
        "Escalation_level": compose(level),
        # Only upwards, so each level is announced once (smem.rules.should_escalate).
        "Escalate_if_higher": cond({"greater": [f"@{lvl}", f"@{item}?['sme_escalationlevel']"]}, {
            "Get_equipment": dv_get("sme_equipment", f"@{item}?['_sme_equipment_value']",
                                    expand="sme_department($select=sme_name,sme_manageremail),sme_location($select=sme_name)"),
            **claim(f"ESC@{{{lvl}}}|@{{{item}?['sme_maintenancerequestid']}}|level",
                    "Escalation level @{" + lvl + "}: @{" + item + "?['sme_requestnumber']}", "Escalation", "Teams", recipients,
                    request_id=f"@{{{item}?['sme_maintenancerequestid']}}", equipment_id=f"@{{{item}?['_sme_equipment_value']}}",
                    after=ok("Get_equipment")),
            "Raise_level": dv_update("sme_maintenancerequest", f"@{item}?['sme_maintenancerequestid']",
                                     {"sme_escalationlevel": f"@{lvl}", "sme_lastescalatedon": "@{utcNow()}"}, after=ok("Claim_notification")),
            "Alert_channel": teams_channel("<b>Escalation level @{" + lvl + "}</b>: @{" + item + "?['sme_requestnumber']} "
                                           "@{" + item + "?['sme_title']} at @{outputs('Get_equipment')?['body/sme_location']?['sme_name']} "
                                           "is still @{" + item + "?['sme_status@OData.Community.Display.V1.FormattedValue']} after "
                                           "@{formatNumber(" + age + ", '0.0')} h.", after=ok("Raise_level")),
            "Email_escalation": email(recipients, "Escalation L@{" + lvl + "}: @{" + item + "?['sme_requestnumber']} @{outputs('Get_equipment')?['body/sme_name']}",
                                      "<p>A @{" + item + "?['sme_priority@OData.Community.Display.V1.FormattedValue']} breakdown has not been resolved in time.</p>"
                                      "<p>@{" + item + "?['sme_title']}<br>Department: @{outputs('Get_equipment')?['body/sme_department']?['sme_name']}<br>"
                                      "Reported: @{" + item + "?['sme_reportedon']} UTC</p>", "High", after=ok("Raise_level")),
            "Mark_sent": mark_sent({"Alert_channel": ["Succeeded", "Failed"], "Email_escalation": ["Succeeded"]}),
            "Log_escalation": audit("Escalated @{" + item + "?['sme_requestnumber']} to level @{" + lvl + "}", event="Status Change",
                                    severity="Warning", table="sme_maintenancerequest", record=f"@{{{item}?['sme_maintenancerequestid']}}",
                                    after=ok("Raise_level")),
        }, after=ok("Escalation_level")),
    }
    actions = {
        "List_open_urgent_breakdowns": dv_list(
            "sme_maintenancerequest",
            filt=(f"sme_requesttype eq {BREAKDOWN} and {OPEN_IN} and (sme_priority eq {CRIT} or sme_priority eq {HIGH}) and "
                  f"sme_escalationlevel lt 3 and sme_reportedon le @{{addHours(utcNow(), mul(-1, int({env('sme_CriticalResponseHours')})))}}"),
            select="sme_requestnumber,sme_title,sme_priority,sme_status,sme_reportedon,sme_escalationlevel,_sme_equipment_value"),
        "For_each_breakdown": foreach("@outputs('List_open_urgent_breakdowns')?['body/value']", per_item,
                                      after=ok("List_open_urgent_breakdowns"), concurrency=1),
    }
    return flow("SME-EscalateCriticalBreakdowns", "Every 30 minutes: escalates critical and high breakdowns that are not started or not resolved in time (levels 1-3).",
                recurrence("Minute", 30), try_catch(actions, "SME-EscalateCriticalBreakdowns"), ["dv", "teams", "outlook"],
                ["sme_CriticalResponseHours", "sme_CriticalResolveHours", "sme_BiomedLeadEmail", "sme_AdminEmail", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_cost_approval() -> dict:
    cost_id = "@triggerOutputs()?['body/sme_repaircostid']"
    actions = {
        "Get_cost": dv_get("sme_repaircost", cost_id),
        "Stop_if_already_requested": cond({"not": {"equals": ["@outputs('Get_cost')?['body/_sme_approvalrecord_value']", "@null"]}},
                                          {"Already_requested": terminate("Succeeded")}, after=ok("Get_cost")),
        "Get_request": dv_get("sme_maintenancerequest", "@outputs('Get_cost')?['body/_sme_maintenancerequest_value']", after=ok("Stop_if_already_requested")),
        "Get_equipment": dv_get("sme_equipment", "@outputs('Get_request')?['body/_sme_equipment_value']",
                                expand="sme_department($select=sme_manageremail)", after=ok("Get_request")),
        "Create_approval_record": dv_create("sme_approvalrecord", {
            "sme_name": "Repair cost approval - @{outputs('Get_request')?['body/sme_requestnumber']}",
            "sme_approvaltype": ch("approvaltype", "Repair Cost"), "sme_status": ch("approvalstatus", "Pending"),
            "sme_amount": "@outputs('Get_cost')?['body/sme_amount']",
            "sme_justification": "@{outputs('Get_cost')?['body/sme_name']} for @{outputs('Get_equipment')?['body/sme_name']} "
                                 "(@{outputs('Get_equipment')?['body/sme_model']}), above the approval limit of @{" + env("sme_RepairCostApprovalThreshold") + "}.",
            "sme_requestedon": "@{utcNow()}", "sme_duedate": "@{addHours(utcNow(), int(" + env("sme_ApprovalTimeoutHours") + "))}",
            "sme_approveremail": "@{outputs('Get_equipment')?['body/sme_department']?['sme_manageremail']}", "sme_escalationlevel": 0,
            "sme_equipment@odata.bind": f"/{es('sme_equipment')}(@{{outputs('Get_request')?['body/_sme_equipment_value']}})",
            "sme_maintenancerequest@odata.bind": f"/{es('sme_maintenancerequest')}(@{{outputs('Get_request')?['body/sme_maintenancerequestid']}})",
        }, after=ok("Get_equipment")),
        "Link_cost_to_approval": dv_update("sme_repaircost", cost_id, {
            "sme_approvalstatus": ch("costapproval", "Pending"),
            "sme_approvalrecord@odata.bind": f"/{es('sme_approvalrecord')}(@{{outputs('Create_approval_record')?['body/sme_approvalrecordid']}})"},
            after=ok("Create_approval_record")),
        "Pause_request_if_in_progress": cond(
            {"or": [{"equals": ["@outputs('Get_request')?['body/sme_status']", ch("requeststatus", "In Progress")]},
                    {"equals": ["@outputs('Get_request')?['body/sme_status']", ch("requeststatus", "Awaiting Parts")]}]},
            {"Set_awaiting_approval": dv_update("sme_maintenancerequest", "@outputs('Get_request')?['body/sme_maintenancerequestid']",
                                                {"sme_status": ch("requeststatus", "Awaiting Approval")})},
            after=ok("Link_cost_to_approval")),
        "Log_request": audit("Approval requested for @{outputs('Get_cost')?['body/sme_amount']} on @{outputs('Get_request')?['body/sme_requestnumber']}",
                             event="Approval", table="sme_repaircost", record=cost_id, after=ok("Link_cost_to_approval")),
    }
    return flow("SME-RequestRepairCostApproval", "Creates an approval record when a repair cost line is above the threshold and pauses the request.",
                dv_trigger("sme_repaircost", 1, conditions=[f"@greater(float({T.format('sme_amount')}), float({env('sme_RepairCostApprovalThreshold')}))"]),
                try_catch(actions, "SME-RequestRepairCostApproval"), ["dv", "teams"],
                ["sme_RepairCostApprovalThreshold", "sme_ApprovalTimeoutHours", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_process_approval() -> dict:
    rid = "@triggerOutputs()?['body/sme_approvalrecordid']"
    rec = "outputs('Get_record')?['body/{}']"
    cur = "outputs('Reread_after_answer')?['body/sme_status']"
    pending_or_escalated = lambda o: {"or": [{"equals": [f"@{o}", ch("approvalstatus", "Pending")]}, {"equals": [f"@{o}", ch("approvalstatus", "Escalated")]}]}
    step_actions = {
        "Set_current_approver": dv_update("sme_approvalrecord", rid, {
            "sme_approveremail": "@{variables('route')[variables('step')]}", "sme_escalationlevel": "@variables('step')",
            "sme_duedate": "@{addHours(utcNow(), 48)}"}),
        # Timeout is fixed at 48 h here (a timeout cannot read an environment variable); sme_ApprovalTimeoutHours sets the due date shown in the app.
        "Wait_for_approval": _op("approvals", "StartAndWaitForAnApproval", {
            "approvalType": "Basic",
            "WebhookApprovalCreationInput/title": "@{" + rec.format("sme_name") + "}",
            "WebhookApprovalCreationInput/assignedTo": "@{variables('route')[variables('step')]}",
            "WebhookApprovalCreationInput/details": "Type: @{" + rec.format("sme_approvaltype@OData.Community.Display.V1.FormattedValue") + "}\n"
                                                    "Amount: @{" + rec.format("sme_amount") + "}\n\n@{" + rec.format("sme_justification") + "}",
            "WebhookApprovalCreationInput/itemLink": "@{" + env("sme_AppUrl") + "}",
            "WebhookApprovalCreationInput/itemLinkDescription": "Open in Smart Medical Equipment",
            "WebhookApprovalCreationInput/enableNotifications": True,
            "WebhookApprovalCreationInput/enableReassignment": True,
        }, after=ok("Set_current_approver"), kind="OpenApiConnectionWebhook", retry=None, extra={"limit": {"timeout": "PT48H"}}),
        # Answered in Outlook/Teams: write it back unless someone already decided in the app.
        # Same rule as smem.rules.approval_after_answer: an approval from anyone but the last approver
        # keeps the record Pending, because SME-ApplyApprovalDecision acts on Approved straight away.
        "Reread_after_answer": dv_get("sme_approvalrecord", rid, select="sme_status", after=ok("Wait_for_approval")),
        "Record_answer": cond(pending_or_escalated(cur), {
            "Write_outcome": dv_update("sme_approvalrecord", rid, {
                "sme_status": "@if(not(equals(body('Wait_for_approval')?['outcome'], 'Approve')), " + str(ch("approvalstatus", "Rejected")) + ", "
                              "if(less(add(variables('step'), 1), length(variables('route'))), " + str(ch("approvalstatus", "Pending")) + ", "
                              + str(ch("approvalstatus", "Approved")) + "))",
                "sme_respondedon": "@{utcNow()}",
                "sme_comments": "@{first(body('Wait_for_approval')?['responses'])?['comments']}",
                "sme_approveremail": "@{first(body('Wait_for_approval')?['responses'])?['responder']?['email']}"}),
            # Approved but a second approver is on the route (amount above the replacement threshold): keep going.
            "Next_or_done": cond({"and": [{"equals": ["@body('Wait_for_approval')?['outcome']", "Approve"]},
                                          {"less": ["@add(variables('step'), 1)", "@length(variables('route'))"]}]},
                                 {"Go_to_next_approver": {"type": "IncrementVariable", "inputs": {"name": "step", "value": 1}, "runAfter": {}}},
                                 {"Done_after_answer": set_var("decided", True)}, after=ok("Write_outcome")),
        }, {"Decided_in_app": set_var("decided", True)}, after=ok("Reread_after_answer")),
        # No answer in 48 h: move to the next approver, or to the administrator once (smem.rules.approval_after_timeout).
        "Reread_after_timeout": dv_get("sme_approvalrecord", rid, select="sme_status", after={"Wait_for_approval": ["TimedOut", "Failed"]}),
        "Escalate_or_stop": cond(pending_or_escalated("outputs('Reread_after_timeout')?['body/sme_status']"), {
            "Add_admin_if_route_ends": cond(
                {"and": [{"equals": ["@add(variables('step'), 1)", "@length(variables('route'))"]},
                         {"not": {"equals": ["@last(variables('route'))", f"@{env('sme_AdminEmail')}"]}}]},
                {"Append_admin": {"type": "AppendToArrayVariable", "inputs": {"name": "route", "value": f"@{env('sme_AdminEmail')}"}, "runAfter": {}}}),
            "Next_step": {"type": "IncrementVariable", "inputs": {"name": "step", "value": 1}, "runAfter": ok("Add_admin_if_route_ends")},
            "Mark_escalated": dv_update("sme_approvalrecord", rid, {"sme_status": ch("approvalstatus", "Escalated")}, after=ok("Next_step")),
            "Alert_escalation": teams_channel("Approval <b>@{" + rec.format("sme_name") + "}</b> got no answer in 48 h and was escalated.",
                                              after=ok("Mark_escalated")),
            "Log_timeout": audit("Approval @{" + rec.format("sme_name") + "} escalated after timeout", event="Approval", severity="Warning",
                                 table="sme_approvalrecord", record=rid, after=ok("Mark_escalated")),
        }, {"Already_decided": set_var("decided", True)}, after=ok("Reread_after_timeout")),
    }
    actions = {
        "Get_record": dv_get("sme_approvalrecord", rid, expand="sme_equipment($select=sme_name;$expand=sme_department($select=sme_manageremail))"),
        "Stop_if_not_pending": cond({"not": {"equals": ["@" + rec.format("sme_status"), ch("approvalstatus", "Pending")]}},
                                    {"Not_pending": terminate("Succeeded")}, after=ok("Get_record")),
        # Route, same as smem.rules.approval_route.
        "Manager_email": compose("@outputs('Get_record')?['body/sme_equipment']?['sme_department']?['sme_manageremail']", after=ok("Stop_if_not_pending")),
        "Init_route": init_var("route", "Array",
                               f"@if(equals({rec.format('sme_approvaltype')}, {ch('approvaltype', 'Maintenance')}), createArray({env('sme_BiomedLeadEmail')}), "
                               f"if(greater(float(coalesce({rec.format('sme_amount')}, 0)), float({env('sme_ReplacementApprovalThreshold')})), "
                               f"createArray(outputs('Manager_email'), {env('sme_AdminEmail')}), createArray(outputs('Manager_email'))))",
                               after=ok("Manager_email")),
        "Init_step": init_var("step", "Integer", 0, after=ok("Init_route")),
        "Init_decided": init_var("decided", "Boolean", False, after=ok("Init_step")),
        "Until_decided": {"type": "Until", "expression": "@or(variables('decided'), greaterOrEquals(variables('step'), length(variables('route'))))",
                          "limit": {"count": 5, "timeout": "P12D"}, "actions": step_actions, "runAfter": ok("Init_decided")},
        "Follow_up_if_undecided": cond({"not": {"equals": ["@variables('decided')", True]}}, {
            "Email_follow_up": email(f"@{{{env('sme_AdminEmail')}}};@{{{env('sme_BiomedLeadEmail')}}}",
                                     "Approval needs follow-up: @{" + rec.format("sme_name") + "}",
                                     "<p>No approver answered @{" + rec.format("sme_name") + "} after every escalation step. It stays Escalated in the app.</p>", "High"),
        }, after=ok("Until_decided")),
    }
    return flow("SME-ProcessApprovalRecord", "Runs each approval through Outlook/Teams approvals with a 48-hour timeout per approver and escalation to the next approver.",
                dv_trigger("sme_approvalrecord", 1), try_catch(actions, "SME-ProcessApprovalRecord"), ["dv", "approvals", "teams", "outlook"],
                ["sme_BiomedLeadEmail", "sme_AdminEmail", "sme_ReplacementApprovalThreshold", "sme_AppUrl", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_apply_decision() -> dict:
    rid = "@triggerOutputs()?['body/sme_approvalrecordid']"
    approved = f"equals(triggerOutputs()?['body/sme_status'], {ch('approvalstatus', 'Approved')})"
    rec = "outputs('Get_record')?['body/{}']"
    actions = {
        "Get_record": dv_get("sme_approvalrecord", rid),
        **claim("APPROVAL|@{triggerOutputs()?['body/sme_approvalrecordid']}|@{triggerOutputs()?['body/sme_status']}",
                "Approval decided: @{" + rec.format("sme_name") + "}", "Status Change", "Email", "@{" + rec.format("sme_approveremail") + "}",
                after=ok("Get_record")),
        "By_type": {"type": "Switch", "expression": "@" + rec.format("sme_approvaltype"), "runAfter": ok("Claim_notification"), "cases": {
            "Repair_cost": {"case": ch("approvaltype", "Repair Cost"), "actions": {
                "List_linked_costs": dv_list("sme_repaircost", filt="_sme_approvalrecord_value eq @{triggerOutputs()?['body/sme_approvalrecordid']}", select="sme_repaircostid"),
                "Set_cost_status": foreach("@outputs('List_linked_costs')?['body/value']", {
                    "Update_cost": dv_update("sme_repaircost", "@items('Set_cost_status')?['sme_repaircostid']",
                                             {"sme_approvalstatus": f"@if({approved}, {ch('costapproval', 'Approved')}, {ch('costapproval', 'Rejected')})"})},
                    after=ok("List_linked_costs")),
                "Get_request": dv_get("sme_maintenancerequest", "@" + rec.format("_sme_maintenancerequest_value"), after=ok("Set_cost_status")),
                "Pending_costs_left": dv_list("sme_repaircost",
                                              filt="_sme_maintenancerequest_value eq @{" + rec.format("_sme_maintenancerequest_value") + "} and sme_approvalstatus eq " + str(ch("costapproval", "Pending")),
                                              select="sme_repaircostid", after=ok("Get_request")),
                "Resume_request": cond({"and": [{"equals": ["@outputs('Get_request')?['body/sme_status']", ch("requeststatus", "Awaiting Approval")]},
                                                {"equals": ["@length(outputs('Pending_costs_left')?['body/value'])", 0]}]},
                                       {"Back_to_in_progress": dv_update("sme_maintenancerequest", "@outputs('Get_request')?['body/sme_maintenancerequestid']", {
                                           "sme_status": ch("requeststatus", "In Progress"),
                                           "sme_progressnotes": "@{outputs('Get_request')?['body/sme_progressnotes']}\n@{formatDateTime(utcNow(), 'dd MMM HH:mm')} "
                                                                "Cost @{if(" + approved + ", 'approved', 'rejected')}: @{" + rec.format("sme_comments") + "}"})},
                                       after=ok("Pending_costs_left")),
            }},
            "Replacement": {"case": ch("approvaltype", "Replacement"), "actions": {
                "History_replacement": cond(approved, {"Write_history": dv_create("sme_maintenancehistory", {
                    "sme_name": "Replacement approved: @{" + rec.format("sme_name") + "}", "sme_eventtype": ch("eventtype", "Replacement"),
                    "sme_eventdate": "@{utcNow()}", "sme_cost": "@" + rec.format("sme_amount"),
                    "sme_details": "Approved by @{" + rec.format("sme_approveremail") + "}. @{" + rec.format("sme_comments") + "}",
                    "sme_equipment@odata.bind": f"/{es('sme_equipment')}(@{{{rec.format('_sme_equipment_value')}}})"})}),
            }},
        }, "default": {"actions": {}}},
        "Tell_requester": email("@{" + rec.format("sme_approveremail") + "};@{" + env("sme_BiomedLeadEmail") + "}",
                                "@{if(" + approved + ", 'Approved', 'Rejected')}: @{" + rec.format("sme_name") + "}",
                                "<p>@{" + rec.format("sme_name") + "} was @{if(" + approved + ", 'approved', 'rejected')}.</p><p>@{" + rec.format("sme_comments") + "}</p>",
                                after=ok("By_type")),
        "Mark_sent": mark_sent(ok("Tell_requester")),
        "Log_decision": audit("@{" + rec.format("sme_name") + "} @{if(" + approved + ", 'approved', 'rejected')}", event="Approval",
                              table="sme_approvalrecord", record=rid, after=ok("By_type")),
    }
    return flow("SME-ApplyApprovalDecision", "Applies an approval decision, whether made in the app, Outlook or Teams: cost status, request status and history.",
                dv_trigger("sme_approvalrecord", 3, filtering="sme_status", conditions=[
                    f"@or(equals({T.format('sme_status')}, {ch('approvalstatus', 'Approved')}), equals({T.format('sme_status')}, {ch('approvalstatus', 'Rejected')}))"]),
                try_catch(actions, "SME-ApplyApprovalDecision"), ["dv", "outlook", "teams"], ["sme_BiomedLeadEmail", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_update_equipment() -> dict:
    req = "outputs('Get_request')?['body/{}']"
    st = req.format("sme_status")
    rs = lambda s: ch("requeststatus", s)
    ss = lambda s: ch("servicestatus", s)
    others = "length(outputs('Other_open_requests')?['body/value'])"
    cur_eq = "outputs('Get_equipment')?['body/sme_servicestatus']"
    # Same rule as smem.rules.equipment_status_after.
    new_status = (
        f"@if(equals({cur_eq}, {ss('Retired')}), {ss('Retired')}, "
        f"if(or(equals({st}, {rs('New')}), equals({st}, {rs('Assigned')})), "
        f"if(equals({req.format('sme_requesttype')}, {BREAKDOWN}), if(or(equals({req.format('sme_priority')}, {CRIT}), equals({req.format('sme_priority')}, {HIGH})), {ss('Out of Service')}, {ss('Under Maintenance')}), {cur_eq}), "
        f"if(or(equals({st}, {rs('In Progress')}), equals({st}, {rs('Awaiting Parts')}), equals({st}, {rs('Awaiting Approval')}), equals({st}, {rs('Completed')})), {ss('Under Maintenance')}, "
        f"if(or(equals({st}, {rs('Verified')}), equals({st}, {rs('Cancelled')}), equals({st}, {rs('Duplicate')})), if(greater({others}, 0), {ss('Under Maintenance')}, {ss('Available')}), {cur_eq}))))"
    )
    verified = {"equals": ["@" + st, rs("Verified")]}
    actions = {
        "Get_request": dv_get("sme_maintenancerequest", REQ_ID),
        "Get_equipment": dv_get("sme_equipment", "@" + req.format("_sme_equipment_value"), after=ok("Get_request")),
        "Other_open_requests": dv_list("sme_maintenancerequest",
                                       filt="_sme_equipment_value eq @{" + req.format("_sme_equipment_value") + "} and " + OPEN_IN +
                                            " and sme_maintenancerequestid ne @{" + req.format("sme_maintenancerequestid") + "}",
                                       select="sme_maintenancerequestid", after=ok("Get_request")),
        "New_equipment_status": compose(new_status, after=ok("Get_equipment", "Other_open_requests")),
        "Change_status_if_different": cond({"not": {"equals": ["@outputs('New_equipment_status')", "@" + cur_eq]}}, {
            "Update_equipment_status": dv_update("sme_equipment", "@" + req.format("_sme_equipment_value"),
                                                 {"sme_servicestatus": "@outputs('New_equipment_status')"}),
            "History_status_change": dv_create("sme_maintenancehistory", {
                "sme_name": "Status @{outputs('Get_equipment')?['body/sme_servicestatus@OData.Community.Display.V1.FormattedValue']} to new status by @{" + req.format("sme_requestnumber") + "}",
                "sme_eventtype": ch("eventtype", "Status Change"), "sme_eventdate": "@{utcNow()}",
                "sme_statusbefore": "@" + cur_eq, "sme_statusafter": "@outputs('New_equipment_status')",
                "sme_equipment@odata.bind": f"/{es('sme_equipment')}(@{{{req.format('_sme_equipment_value')}}})",
                "sme_maintenancerequest@odata.bind": f"/{es('sme_maintenancerequest')}(@{{{req.format('sme_maintenancerequestid')}}})"},
                after=ok("Update_equipment_status")),
        }, after=ok("New_equipment_status")),
        # On verification: service dates, PM schedule roll-forward, and one history record per request.
        "On_verified": cond(verified, {
            "Existing_history": dv_list("sme_maintenancehistory",
                                        filt="_sme_maintenancerequest_value eq @{" + req.format("sme_maintenancerequestid") + "} and sme_eventtype ne " + str(ch("eventtype", "Status Change")),
                                        select="sme_maintenancehistoryid", top=1),
            "Total_cost": dv_list("sme_repaircost", fetch=(
                "<fetch aggregate='true'><entity name='sme_repaircost'><attribute name='sme_amount' alias='total' aggregate='sum'/>"
                "<filter><condition attribute='sme_maintenancerequest' operator='eq' value='@{" + req.format("sme_maintenancerequestid") + "}'/>"
                "<condition attribute='sme_approvalstatus' operator='ne' value='" + str(ch("costapproval", "Rejected")) + "'/></filter></entity></fetch>")),
            "Write_history_once": cond({"equals": ["@length(outputs('Existing_history')?['body/value'])", 0]}, {
                "Create_history": dv_create("sme_maintenancehistory", {
                    "sme_name": "@{" + req.format("sme_requesttype@OData.Community.Display.V1.FormattedValue") + "} - @{" + req.format("sme_requestnumber") + "}",
                    "sme_eventtype": f"@if(equals({req.format('sme_requesttype')}, {BREAKDOWN}), {ch('eventtype', 'Breakdown Repair')}, "
                                     f"if(equals({req.format('sme_requesttype')}, {PREVENTIVE}), {ch('eventtype', 'Preventive Maintenance')}, "
                                     f"if(equals({req.format('sme_requesttype')}, {ch('requesttype', 'Calibration')}), {ch('eventtype', 'Calibration')}, {ch('eventtype', 'Inspection')})))",
                    "sme_eventdate": "@{coalesce(" + req.format("sme_completedon") + ", utcNow())}",
                    "sme_details": "@{" + req.format("sme_resolutionnotes") + "}",
                    "sme_downtimehours": "@" + req.format("sme_downtimehours"),
                    "sme_cost": "@coalesce(first(outputs('Total_cost')?['body/value'])?['total'], 0)",
                    "sme_equipment@odata.bind": f"/{es('sme_equipment')}(@{{{req.format('_sme_equipment_value')}}})",
                    "sme_maintenancerequest@odata.bind": f"/{es('sme_maintenancerequest')}(@{{{req.format('sme_maintenancerequestid')}}})",
                    "sme_technician@odata.bind": f"/{es('sme_technician')}(@{{{req.format('_sme_assignedtechnician_value')}}})"}),
            }, after=ok("Existing_history", "Total_cost")),
            "Set_last_service_date": dv_update("sme_equipment", "@" + req.format("_sme_equipment_value"),
                                               {"sme_lastservicedate": "@{formatDateTime(coalesce(" + req.format("sme_completedon") + ", utcNow()), 'yyyy-MM-dd')}"}),
            "Roll_schedule_forward": cond({"and": [{"equals": ["@" + req.format("sme_requesttype"), PREVENTIVE]},
                                                   {"not": {"equals": ["@" + req.format("_sme_schedule_value"), "@null"]}}]}, {
                "Get_schedule": dv_get("sme_maintenanceschedule", "@" + req.format("_sme_schedule_value"), select="sme_frequencydays"),
                "Next_due": compose("@{addDays(formatDateTime(coalesce(" + req.format("sme_completedon") + ", utcNow()), 'yyyy-MM-dd'), outputs('Get_schedule')?['body/sme_frequencydays'], 'yyyy-MM-dd')}",
                                    after=ok("Get_schedule")),
                "Update_schedule": dv_update("sme_maintenanceschedule", "@" + req.format("_sme_schedule_value"), {
                    "sme_lastperformed": "@{formatDateTime(coalesce(" + req.format("sme_completedon") + ", utcNow()), 'yyyy-MM-dd')}",
                    "sme_nextdue": "@{outputs('Next_due')}", "sme_lastreminderon": None}, after=ok("Next_due")),
                "Update_equipment_next_pm": dv_update("sme_equipment", "@" + req.format("_sme_equipment_value"),
                                                      {"sme_nextpmdue": "@{outputs('Next_due')}"}, after=ok("Update_schedule")),
            }, after=ok("Set_last_service_date")),
        }, after=ok("Change_status_if_different")),
        # Recount, never increment: safe however many times the flow runs.
        "Recount_workload": cond({"not": {"equals": ["@" + req.format("_sme_assignedtechnician_value"), "@null"]}}, {
            "Open_for_technician": dv_list("sme_maintenancerequest",
                                           filt="_sme_assignedtechnician_value eq @{" + req.format("_sme_assignedtechnician_value") + "} and " + OPEN_IN,
                                           select="sme_maintenancerequestid"),
            "Update_workload": dv_update("sme_technician", "@" + req.format("_sme_assignedtechnician_value"),
                                         {"sme_openassignments": "@length(outputs('Open_for_technician')?['body/value'])"}, after=ok("Open_for_technician")),
        }, after=ok("On_verified")),
    }
    return flow("SME-UpdateEquipmentStatus", "Keeps equipment status, service dates, PM schedules, history and technician workload in step with request status.",
                dv_trigger("sme_maintenancerequest", 4, filtering="sme_status", concurrency=1),
                try_catch(actions, "SME-UpdateEquipmentStatus"), ["dv", "teams"], ["sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_overdue() -> dict:
    item = "items('For_each_overdue')"
    per_item = {
        "Notify_one": scope({
            "Get_details": dv_get("sme_maintenancerequest", f"@{item}?['sme_maintenancerequestid']",
                                  expand="sme_assignedtechnician($select=sme_name,sme_email),sme_equipment($select=sme_name;$expand=sme_department($select=sme_manageremail))"),
            **claim(f"OVERDUE|@{{{item}?['sme_maintenancerequestid']}}|@{{formatDateTime(utcNow(), 'yyyy-MM-dd')}}",
                    "Overdue: @{" + item + "?['sme_requestnumber']}", "Overdue", "Email",
                    "@{coalesce(outputs('Get_details')?['body/sme_assignedtechnician']?['sme_email'], " + env("sme_BiomedLeadEmail") + ")}",
                    request_id=f"@{{{item}?['sme_maintenancerequestid']}}", after=ok("Get_details")),
            "Email_overdue": email("@{coalesce(outputs('Get_details')?['body/sme_assignedtechnician']?['sme_email'], " + env("sme_BiomedLeadEmail") + ")};"
                                   "@{outputs('Get_details')?['body/sme_equipment']?['sme_department']?['sme_manageremail']}",
                                   "Overdue: @{" + item + "?['sme_requestnumber']} @{" + item + "?['sme_title']}",
                                   "<p>This request was due @{formatDateTime(" + item + "?['sme_duedate'], 'dd MMM yyyy HH:mm')} UTC and is still "
                                   "@{" + item + "?['sme_status@OData.Community.Display.V1.FormattedValue']}.</p>", after=ok("Claim_notification")),
            "Mark_sent": mark_sent(ok("Email_overdue")),
        }),
        "Log_item_error": audit("Overdue notice failed for @{" + item + "?['sme_requestnumber']}", event="Flow Error", severity="Warning",
                                details="@{string(result('Notify_one'))}", after={"Notify_one": ["Failed", "TimedOut"]}),
    }
    actions = {
        "List_overdue_requests": dv_list("sme_maintenancerequest", filt=f"{OPEN_IN} and sme_duedate lt @{{utcNow()}}",
                                         select="sme_requestnumber,sme_title,sme_duedate,sme_status", orderby="sme_duedate asc"),
        "For_each_overdue": foreach("@outputs('List_overdue_requests')?['body/value']", per_item, after=ok("List_overdue_requests"), concurrency=5),
        "List_overdue_pm": dv_list("sme_maintenanceschedule",
                                   filt="sme_isactive eq true and sme_nextdue lt @{formatDateTime(utcNow(), 'yyyy-MM-dd')}",
                                   select="sme_name,sme_nextdue", orderby="sme_nextdue asc"),
        "Overdue_pm_table": {"type": "Table", "runAfter": ok("List_overdue_pm"), "inputs": {
            "from": "@outputs('List_overdue_pm')?['body/value']", "format": "HTML",
            "columns": [{"header": "Schedule", "value": "@item()?['sme_name']"}, {"header": "Was due", "value": "@item()?['sme_nextdue']"}]}},
        "Send_pm_digest_if_any": cond({"greater": ["@length(outputs('List_overdue_pm')?['body/value'])", 0]}, {
            **claim("OVERDUEPM|all|@{formatDateTime(utcNow(), 'yyyy-MM-dd')}", "Overdue preventive maintenance digest", "Overdue", "Email",
                    "@{" + env("sme_BiomedLeadEmail") + "}", tag="_digest"),
            "Email_pm_digest": email("@{" + env("sme_BiomedLeadEmail") + "}",
                                     "@{length(outputs('List_overdue_pm')?['body/value'])} preventive maintenance schedules are overdue",
                                     "<p>These schedules are past their due date and need a work order:</p>@{body('Overdue_pm_table')}",
                                     after=ok("Claim_notification_digest")),
            "Mark_digest_sent": dv_update("sme_notification", "@outputs('Claim_notification_digest')?['body/sme_notificationid']",
                                          {"sme_status": ch("notificationstatus", "Sent"), "sme_senton": "@{utcNow()}"}, after=ok("Email_pm_digest")),
        }, after=ok("Overdue_pm_table")),
    }
    return flow("SME-OverdueMaintenance", "Daily at 07:00: emails technicians and managers about overdue requests and the biomedical lead about overdue PM schedules.",
                recurrence("Day", 1, hours=["7"], minutes=[0]), try_catch(actions, "SME-OverdueMaintenance"), ["dv", "outlook", "teams"],
                ["sme_BiomedLeadEmail", "sme_TeamsGroupId", "sme_TeamsChannelId"])


def f_reports() -> dict:
    by_status = ("<fetch aggregate='true'><entity name='sme_equipment'><attribute name='sme_servicestatus' alias='status' groupby='true'/>"
                 "<attribute name='sme_equipmentid' alias='n' aggregate='count'/></entity></fetch>")
    week_cost = ("<fetch aggregate='true'><entity name='sme_repaircost'><attribute name='sme_amount' alias='total' aggregate='sum'/>"
                 "<filter><condition attribute='sme_incurredon' operator='last-x-days' value='7'/>"
                 f"<condition attribute='sme_approvalstatus' operator='in'><value>{ch('costapproval', 'Approved')}</value><value>{ch('costapproval', 'Not Required')}</value></condition>"
                 "</filter></entity></fetch>")
    is_monday = "equals(dayOfWeek(convertFromUtc(utcNow(), 'India Standard Time')), 1)"
    # Midnight in the hospital's time zone (the report runs at 18:00 IST, when UTC midnight was 05:30 IST).
    day_start = "convertToUtc(startOfDay(convertFromUtc(utcNow(), 'India Standard Time')), 'India Standard Time')"
    actions = {
        **claim("DAILYREPORT|all|@{formatDateTime(utcNow(), 'yyyy-MM-dd')}", "Daily equipment report @{formatDateTime(utcNow(), 'dd MMM yyyy')}",
                "Report", "Email", "@{" + env("sme_ReportRecipients") + "}"),
        "Equipment_by_status": dv_list("sme_equipment", fetch=by_status, after=ok("Claim_notification")),
        "Opened_today": dv_list("sme_maintenancerequest", filt="createdon ge @{" + day_start + "}", select="sme_maintenancerequestid", after=ok("Claim_notification")),
        "Closed_today": dv_list("sme_maintenancerequest", filt="sme_completedon ge @{" + day_start + "}", select="sme_maintenancerequestid", after=ok("Claim_notification")),
        "Open_critical": dv_list("sme_maintenancerequest", filt=f"{OPEN_IN} and sme_priority eq {CRIT}",
                                 select="sme_requestnumber,sme_title,sme_escalationlevel", after=ok("Claim_notification")),
        "Overdue_pm": dv_list("sme_maintenanceschedule", filt="sme_isactive eq true and sme_nextdue lt @{formatDateTime(utcNow(), 'yyyy-MM-dd')}",
                              select="sme_maintenancescheduleid", after=ok("Claim_notification")),
        "Status_table": {"type": "Table", "runAfter": ok("Equipment_by_status"), "inputs": {
            "from": "@outputs('Equipment_by_status')?['body/value']", "format": "HTML",
            "columns": [{"header": "Status", "value": "@item()?['status@OData.Community.Display.V1.FormattedValue']"}, {"header": "Equipment", "value": "@item()?['n']"}]}},
        "Critical_table": {"type": "Table", "runAfter": ok("Open_critical"), "inputs": {
            "from": "@outputs('Open_critical')?['body/value']", "format": "HTML",
            "columns": [{"header": "Request", "value": "@item()?['sme_requestnumber']"}, {"header": "Title", "value": "@item()?['sme_title']"},
                        {"header": "Escalation", "value": "@item()?['sme_escalationlevel']"}]}},
        "Weekly_section": cond({"equals": [f"@{is_monday}", True]}, {
            "Week_breakdowns": dv_list("sme_maintenancerequest", filt=f"sme_requesttype eq {BREAKDOWN} and createdon ge @{{addDays(utcNow(), -7)}}",
                                       select="sme_maintenancerequestid"),
            "Week_completed": dv_list("sme_maintenancerequest", filt="sme_completedon ge @{addDays(utcNow(), -7)}", select="sme_maintenancerequestid"),
            "Week_cost": dv_list("sme_repaircost", fetch=week_cost),
            "Weekly_html": compose("<h3>Last 7 days</h3><p>Breakdowns reported: @{length(outputs('Week_breakdowns')?['body/value'])}<br>"
                                   "Requests completed: @{length(outputs('Week_completed')?['body/value'])}<br>"
                                   "Maintenance expenditure: @{formatNumber(float(coalesce(first(outputs('Week_cost')?['body/value'])?['total'], 0)), 'N2')}</p>",
                                   after=ok("Week_breakdowns", "Week_completed", "Week_cost")),
        }, after=ok("Claim_notification")),
        "Report_html": compose(
            "<h2>Equipment report @{formatDateTime(convertFromUtc(utcNow(), 'India Standard Time'), 'dd MMM yyyy')}</h2>"
            "<p>Requests opened today: @{length(outputs('Opened_today')?['body/value'])} · completed today: @{length(outputs('Closed_today')?['body/value'])} · "
            "overdue PM schedules: @{length(outputs('Overdue_pm')?['body/value'])}</p>"
            "<h3>Equipment by status</h3>@{body('Status_table')}<h3>Open critical requests</h3>@{body('Critical_table')}"
            "@{if(" + is_monday + ", outputs('Weekly_html'), '')}",
            after=ok("Status_table", "Critical_table", "Opened_today", "Closed_today", "Overdue_pm", "Weekly_section")),
        "Email_report": email("@{" + env("sme_ReportRecipients") + "}",
                              "@{if(" + is_monday + ", 'Weekly and daily', 'Daily')} equipment report @{formatDateTime(utcNow(), 'dd MMM yyyy')}",
                              "@{outputs('Report_html')}", after=ok("Report_html")),
        "Post_report_to_Teams": teams_channel("@{outputs('Report_html')}", after=ok("Report_html")),
        "Mark_sent": mark_sent({"Email_report": ["Succeeded"], "Post_report_to_Teams": ["Succeeded"]}),
        "Mark_teams_failed": mark_sent({"Post_report_to_Teams": ["Failed", "TimedOut"], "Email_report": ["Succeeded"]}, status="Failed",
                                       error="Teams post failed after retries; email copy was sent."),
    }
    return flow("SME-DailyWeeklyReports", "Daily at 18:00 (and with a weekly section on Mondays): equipment report by email and Teams.",
                recurrence("Day", 1, hours=["18"], minutes=[0]), try_catch(actions, "SME-DailyWeeklyReports"), ["dv", "outlook", "teams"],
                ["sme_ReportRecipients", "sme_TeamsGroupId", "sme_TeamsChannelId"])


FLOWS = [f_assign, f_notify_assignment, f_pm_reminders, f_escalate, f_cost_approval, f_process_approval,
         f_apply_decision, f_update_equipment, f_overdue, f_reports]


def build() -> list[dict]:
    return [f() for f in FLOWS]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for fl in build():
        path = OUT / f"{fl['name']}.json"
        path.write_text(json.dumps(fl, indent=2) + "\n", encoding="utf-8")
        n = sum(1 for _ in _walk(fl["properties"]["definition"]["actions"]))
        print(f"{fl['name']:32s} {n:3d} actions")


def _walk(actions: dict):
    for name, a in actions.items():
        yield name, a
        for key in ("actions",):
            if key in a:
                yield from _walk(a[key])
        if "else" in a:
            yield from _walk(a["else"].get("actions", {}))
        for case in a.get("cases", {}).values():
            yield from _walk(case["actions"])
        if "default" in a:
            yield from _walk(a["default"].get("actions", {}))


if __name__ == "__main__":
    main()
