"""Static checks on the Power Automate definitions in flows/definitions/.

These cannot run a flow, but they catch what most often breaks an import or
a run: dangling runAfter references, duplicate action names, actions placed
where Logic Apps refuses them, missing retry policies, and references to
tables, columns or choice values that do not exist in the schema.
"""

import json
import re

import pytest

import build_flows

FLOWS = build_flows.build()
NAMES = [f["name"] for f in FLOWS]
REQUIRED = {"SME-AssignTechnician", "SME-NotifyAssignment", "SME-PMReminders", "SME-EscalateCriticalBreakdowns",
            "SME-RequestRepairCostApproval", "SME-ProcessApprovalRecord", "SME-ApplyApprovalDecision",
            "SME-UpdateEquipmentStatus", "SME-OverdueMaintenance", "SME-DailyWeeklyReports"}


def walk(actions, parent_loop=False):
    """Yield (name, action, sibling names, inside a loop) for every action."""
    names = set(actions)
    for name, a in actions.items():
        yield name, a, names, parent_loop
        loop = parent_loop or a.get("type") in ("Foreach", "Until")
        if "actions" in a:
            yield from walk(a["actions"], loop)
        if "else" in a:
            yield from walk(a["else"].get("actions", {}), loop)
        for case in a.get("cases", {}).values():
            yield from walk(case["actions"], loop)
        if "default" in a:
            yield from walk(a["default"].get("actions", {}), loop)


def test_all_required_flows_exist():
    assert set(NAMES) == REQUIRED


def test_committed_json_matches_builder(root):
    """flows/definitions must be regenerated after editing build_flows.py."""
    for f in FLOWS:
        on_disk = json.loads((root / "flows" / "definitions" / f"{f['name']}.json").read_text(encoding="utf-8"))
        assert on_disk == json.loads(json.dumps(f)), f["name"]


@pytest.mark.parametrize("flow", FLOWS, ids=NAMES)
class TestEachFlow:
    def test_action_names_unique_across_flow(self, flow):
        names = [n for n, *_ in walk(flow["properties"]["definition"]["actions"])]
        dupes = {n for n in names if names.count(n) > 1}
        assert not dupes

    def test_run_after_points_at_siblings(self, flow):
        for name, a, siblings, _ in walk(flow["properties"]["definition"]["actions"]):
            for dep, statuses in a.get("runAfter", {}).items():
                assert dep in siblings and dep != name, (name, dep)
                assert set(statuses) <= {"Succeeded", "Failed", "Skipped", "TimedOut"}

    def test_no_cycles_in_run_after(self, flow):
        def check(actions):
            graph = {n: set(a.get("runAfter", {})) for n, a in actions.items()}
            seen, stack = set(), set()

            def visit(n):
                assert n not in stack, f"cycle at {n}"
                if n in seen:
                    return
                stack.add(n)
                for m in graph[n]:
                    visit(m)
                stack.discard(n)
                seen.add(n)
            for n in graph:
                visit(n)
            for a in actions.values():
                for sub in [a.get("actions"), a.get("else", {}).get("actions")] + [c["actions"] for c in a.get("cases", {}).values()]:
                    if sub:
                        check(sub)
        check(flow["properties"]["definition"]["actions"])

    def test_terminate_never_inside_a_loop(self, flow):
        for name, a, _, in_loop in walk(flow["properties"]["definition"]["actions"]):
            if a.get("type") == "Terminate":
                assert not in_loop, name

    def test_has_try_catch_with_error_logging(self, flow):
        acts = flow["properties"]["definition"]["actions"]
        assert set(acts) == {"Try", "Catch"}
        assert acts["Catch"]["runAfter"] == {"Try": ["Failed", "TimedOut"]}
        log = acts["Catch"]["actions"]["Log_error"]["inputs"]["parameters"]
        assert log["entityName"] == "sme_auditlogs" and "run" in log["item/sme_flowrunid"]
        assert acts["Catch"]["actions"]["End_as_failed"]["inputs"]["runStatus"] == "Failed"

    def test_connector_actions_retry_except_claims(self, flow):
        for name, a, *_ in walk(flow["properties"]["definition"]["actions"]):
            if a.get("type") == "OpenApiConnection":
                rp = a["inputs"].get("retryPolicy")
                if name.startswith("Claim_notification"):
                    assert rp == {"type": "none"}, name
                else:
                    assert rp and rp["type"] == "exponential" and rp["count"] >= 3, name

    def test_connection_references_cover_used_connectors(self, flow):
        refs = set(flow["properties"]["connectionReferences"])
        used = {a["inputs"]["host"]["connectionName"] for _, a, *_ in walk(flow["properties"]["definition"]["actions"])
                if a.get("type", "").startswith("OpenApiConnection")}
        used |= {t["inputs"]["host"]["connectionName"] for t in flow["properties"]["definition"]["triggers"].values() if "inputs" in t}
        assert used <= refs

    def test_parameters_used_are_declared(self, flow):
        text = json.dumps(flow["properties"]["definition"]["actions"]) + json.dumps(flow["properties"]["definition"]["triggers"])
        declared = set(flow["properties"]["definition"]["parameters"])
        for p in set(re.findall(r"parameters\('([^']+)'\)", text)):
            assert p in declared, p

    def test_entities_and_columns_exist(self, flow, tables):
        sets = {build_flows.es(t): t for t in tables}
        for name, a, *_ in walk(flow["properties"]["definition"]["actions"]):
            if a.get("type") != "OpenApiConnection" or a["inputs"]["host"]["connectionName"] != "shared_commondataserviceforapps":
                continue
            p = a["inputs"]["parameters"]
            assert p["entityName"] in sets, (name, p["entityName"])
            t = tables[sets[p["entityName"]]]
            cols = {t["primaryName"]["logicalName"]} | {c["logicalName"] for c in t.get("columns", [])} | \
                   {l["logicalName"] for l in t.get("lookups", [])} | {"ownerid"}
            for k in p:
                if k.startswith("item/"):
                    col = k[5:].split("@")[0]
                    assert col in cols, (name, col)

    def test_dataverse_triggers_have_duplicate_protection(self, flow):
        trig = flow["properties"]["definition"]["triggers"]
        if "When_a_row_changes" not in trig:
            return
        acts = json.dumps(flow["properties"]["definition"]["actions"])
        guarded = ("Stop_if_already" in acts or "Stop_if_not_pending" in acts or "Claim_notification" in acts
                   or trig["When_a_row_changes"].get("runtimeConfiguration", {}).get("concurrency", {}).get("runs") == 1)
        assert guarded


def test_choice_values_in_flows_exist(schema):
    allowed = {v for c in schema["choices"].values() for v in c["options"].values()}
    for f in FLOWS:
        text = json.dumps(f)
        for v in set(re.findall(r"\b1000000\d\d\b", text)):
            assert int(v) in allowed, (f["name"], v)


def test_assignment_flow_orders_like_reference_rule():
    f = next(x for x in FLOWS if x["name"] == "SME-AssignTechnician")
    acts = f["properties"]["definition"]["actions"]["Try"]["actions"]
    order = acts["List_primary_skill"]["inputs"]["parameters"]["$orderby"]
    assert order == "sme_openassignments asc,sme_certificationlevel desc,sme_name asc"
    filt = acts["List_primary_skill"]["inputs"]["parameters"]["$filter"]
    assert "sme_openassignments lt sme_maxopenassignments" in filt and "sme_onshift eq true" in filt
    assert f["properties"]["definition"]["triggers"]["When_a_row_changes"]["runtimeConfiguration"]["concurrency"]["runs"] == 1


def test_approval_flow_has_timeout_and_escalation():
    f = next(x for x in FLOWS if x["name"] == "SME-ProcessApprovalRecord")
    until = f["properties"]["definition"]["actions"]["Try"]["actions"]["Until_decided"]
    wait = until["actions"]["Wait_for_approval"]
    assert wait["limit"]["timeout"] == "PT48H"
    assert until["actions"]["Reread_after_timeout"]["runAfter"] == {"Wait_for_approval": ["TimedOut", "Failed"]}
