"""Checks on dataverse/schema.yaml and dataverse/security-roles.yaml."""

import re

REQUIRED_TABLES = {
    "sme_equipment", "sme_equipmentcategory", "sme_hospitaldepartment", "sme_equipmentlocation", "sme_technician",
    "sme_maintenancerequest", "sme_maintenanceschedule", "sme_maintenancehistory", "sme_repairpart", "sme_repaircost",
    "sme_approvalrecord", "sme_notification", "sme_auditlog",
}
TYPES = {"String", "Memo", "Integer", "Decimal", "Currency", "Boolean", "DateOnly", "DateTime", "Choice",
         "MultiSelectChoice", "AutoNumber", "Calculated", "Rollup"}


def all_columns(t):
    return [t["primaryName"]["logicalName"]] + [c["logicalName"] for c in t.get("columns", [])] + \
           [l["logicalName"] for l in t.get("lookups", [])]


def test_all_thirteen_tables(tables):
    assert set(tables) == REQUIRED_TABLES


def test_names_use_prefix_and_are_unique(schema, tables):
    for t in schema["tables"]:
        cols = all_columns(t)
        assert len(cols) == len(set(cols)), t["logicalName"]
        for c in cols + [t["logicalName"]]:
            assert re.fullmatch(r"sme_[a-z]+", c), c


def test_column_types_and_choices_exist(schema):
    for t in schema["tables"]:
        for c in t.get("columns", []):
            assert c["type"] in TYPES, c
            if "choice" in c:
                assert c["choice"] in schema["choices"], c
                if "default" in c:
                    assert c["default"] in schema["choices"][c["choice"]]["options"], c


def test_choice_values_use_publisher_prefix_and_are_unique(schema):
    for name, ch in schema["choices"].items():
        vals = list(ch["options"].values())
        assert len(vals) == len(set(vals)), name
        assert all(100000000 <= v < 100010000 for v in vals), name


def test_lookups_point_at_real_tables(tables):
    for t in tables.values():
        for lk in t.get("lookups", []):
            assert lk["target"] in tables or lk["target"] == "systemuser", lk
            assert lk["onDelete"] in ("Restrict", "Cascade", "RemoveLink")
            if lk["target"] == "systemuser":
                assert lk["onDelete"] == "RemoveLink"


def test_history_is_protected_from_parent_deletes(tables):
    """Deleting equipment or a request must not take its maintenance history with it."""
    for lk in tables["sme_maintenancehistory"]["lookups"]:
        assert lk["onDelete"] == "Restrict"
    req_eq = next(l for l in tables["sme_maintenancerequest"]["lookups"] if l["logicalName"] == "sme_equipment")
    assert req_eq["onDelete"] == "Restrict"


def test_alternate_keys_reference_own_non_computed_columns(tables):
    for t in tables.values():
        computed = {c["logicalName"] for c in t.get("columns", []) if c["type"] in ("Calculated", "Rollup", "Memo")}
        for k in t.get("alternateKeys", []):
            for col in k["columns"]:
                assert col in all_columns(t) and col not in computed, (t["logicalName"], k)


def test_duplicate_protection_keys(tables):
    keys = {(t, tuple(k["columns"])) for t, d in tables.items() for k in d.get("alternateKeys", [])}
    assert ("sme_equipment", ("sme_manufacturer", "sme_serialnumber")) in keys
    assert ("sme_equipment", ("sme_assettag",)) in keys
    assert ("sme_notification", ("sme_dedupekey",)) in keys
    assert ("sme_maintenanceschedule", ("sme_equipment",)) in keys


def test_required_fields_on_core_tables(tables):
    req = {c["logicalName"] for c in tables["sme_maintenancerequest"]["columns"] if c.get("required")}
    assert {"sme_requesttype", "sme_priority", "sme_status", "sme_description", "sme_reportedon", "sme_duedate"} <= req
    eq = {c["logicalName"] for c in tables["sme_equipment"]["columns"] if c.get("required")}
    assert {"sme_serialnumber", "sme_manufacturer", "sme_model", "sme_purchasedate", "sme_warrantyexpiry"} <= eq


def test_numeric_ranges_are_sane(schema):
    for t in schema["tables"]:
        for c in t.get("columns", []):
            if "min" in c and "max" in c:
                assert c["min"] < c["max"], c
            if c["type"] in ("String", "Memo"):
                assert c["maxLength"] > 0


def test_business_rules_target_known_columns(schema, tables):
    for r in schema["businessRules"]:
        t = tables[r["table"]]
        for col in re.findall(r"sme_[a-z]+", r["condition"] + " " + r["action"]):
            assert col in all_columns(t), (r["name"], col)


def test_environment_variables_used_by_flows_exist(schema, root):
    names = {e["schemaName"] for e in schema["environmentVariables"]}
    text = "".join(p.read_text(encoding="utf-8") for p in (root / "flows" / "definitions").glob("*.json"))
    for used in set(re.findall(r"parameters\('(sme_\w+) \(", text)):
        assert used in names, used


class TestSecurity:
    def test_four_roles(self, roles):
        assert [r["name"] for r in roles["roles"]] == ["SME Hospital Administrator", "SME Biomedical Engineer",
                                                       "SME Maintenance Technician", "SME Department Manager"]

    def test_every_role_covers_every_table(self, roles, tables):
        for r in roles["roles"]:
            assert set(r["privileges"]) == set(tables), r["name"]

    def test_depths_are_valid(self, roles):
        for r in roles["roles"]:
            for t, p in r["privileges"].items():
                for k, v in p.items():
                    assert k in ("create", "read", "write", "delete", "append", "appendTo", "assign", "share")
                    assert v in ("None", "User", "BusinessUnit", "ParentChild", "Organization"), (r["name"], t, k, v)

    def test_nobody_edits_history_or_audit(self, roles):
        for r in roles["roles"]:
            for t in ("sme_maintenancehistory", "sme_auditlog"):
                assert r["privileges"][t].get("write") == "None", (r["name"], t)
                assert r["privileges"][t].get("delete") == "None", (r["name"], t)

    def test_maintenance_requests_are_never_deleted(self, roles):
        for r in roles["roles"]:
            assert r["privileges"]["sme_maintenancerequest"]["delete"] == "None"

    def test_technician_limits(self, roles):
        tech = next(r for r in roles["roles"] if r["name"] == "SME Maintenance Technician")
        p = tech["privileges"]
        assert p["sme_maintenancerequest"]["write"] == "User"   # only requests they own
        assert p["sme_equipment"]["write"] == "None"
        assert p["sme_approvalrecord"]["write"] == "None"
        assert p["sme_auditlog"]["read"] == "None"
        assert "SME Financial Fields" not in tech["fieldSecurityProfiles"]

    def test_department_manager_is_scoped_to_their_business_unit(self, roles):
        mgr = next(r for r in roles["roles"] if r["name"] == "SME Department Manager")
        for t in ("sme_equipment", "sme_maintenancerequest", "sme_approvalrecord", "sme_maintenancehistory"):
            assert mgr["privileges"][t]["read"] == "BusinessUnit", t

    def test_secured_column_has_a_profile(self, roles, tables):
        secured = {(t, c["logicalName"]) for t, d in tables.items() for c in d.get("columns", []) if c.get("fieldSecurity")}
        profiled = {(c["table"], c["column"]) for p in roles["fieldSecurityProfiles"] for c in p["columns"]}
        assert secured == profiled
