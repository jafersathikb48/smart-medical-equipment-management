"""Deployment scripts (dry run) and KPI definitions."""

from datetime import date

import deploy_schema
import deploy_security
import load_sample_data
from smem import kpis


def test_schema_plan_covers_everything(schema):
    calls = deploy_schema.plan(schema)
    steps = [c[0] for c in calls]
    assert steps.count("table") == 13
    assert steps.count("choice") == len(schema["choices"])
    assert steps.count("lookup") == sum(len(t.get("lookups", [])) for t in schema["tables"])
    assert steps.count("key") == sum(len(t.get("alternateKeys", [])) for t in schema["tables"])
    computed = sum(1 for t in schema["tables"] for c in t.get("columns", []) if c["type"] in ("Calculated", "Rollup"))
    assert steps.count("column") == sum(len(t.get("columns", [])) for t in schema["tables"]) - computed
    assert steps[-1] == "publish"
    # Option sets before tables, tables before columns, columns before lookups and keys.
    order = [steps.index(s) for s in ("choice", "table", "column", "lookup", "key")]
    assert order == sorted(order)


def test_entity_set_names_match_flows():
    import build_flows
    for name in ("sme_equipment", "sme_maintenancehistory", "sme_equipmentcategory", "sme_auditlog"):
        assert deploy_schema.entity_set(name) == build_flows.es(name) == load_sample_data.entity_set(name)


def test_secured_column_flag_sent(schema):
    md = next(b for s, _, _, b in deploy_schema.plan(schema) if s == "column" and b["SchemaName"] == "sme_purchasecost")
    assert md["IsSecured"] is True


def test_role_privilege_names(roles):
    admin = deploy_security.grants(roles["roles"][0])
    assert ("prvReadsme_equipment", "Global") in admin
    assert not any(p.startswith("prvWritesme_maintenancehistory") for p, _ in admin)
    mgr = dict(deploy_security.grants(roles["roles"][3]))
    assert mgr["prvReadsme_equipment"] == "Local"


def test_loader_payloads(data, tables, schema):
    eq = load_sample_data.to_payload(data["equipment"][0], tables["sme_equipment"], schema)
    assert eq["sme_servicestatus"] in schema["choices"]["servicestatus"]["options"].values()
    assert eq["sme_category@odata.bind"].startswith("/sme_equipmentcategories(")
    assert "department_code" not in eq and "sme_underwarranty" not in eq
    tech = load_sample_data.to_payload(data["technicians"][0], tables["sme_technician"], schema)
    assert isinstance(tech["sme_isactive"], bool) and "," in tech["sme_secondaryskills"] or tech["sme_secondaryskills"].isdigit()


def test_kpis(data):
    assert 0.8 < kpis.availability_rate(data["equipment"]) < 1
    assert 0 < kpis.completion_rate(data["maintenancerequests"]) <= 1
    assert kpis.open_requests(data["maintenancerequests"]) > 0
    assert kpis.overdue_pm(data["maintenanceschedules"], date(2026, 12, 18)) > 0
    assert sum(kpis.breakdowns_by_month(data["maintenancerequests"]).values()) == sum(
        1 for r in data["maintenancerequests"] if r["sme_requesttype"] == "Breakdown" and r["sme_status"] not in ("Cancelled", "Duplicate"))


def test_kpi_edge_cases():
    eq = [{"sme_servicestatus": s} for s in ("Available", "In Use", "Out of Service", "Retired")]
    assert kpis.availability_rate(eq) == 2 / 3
    assert kpis.pm_compliance([], date(2026, 1, 1)) == 1.0


def test_dax_has_a_measure_for_every_required_kpi(root):
    dax = (root / "powerbi" / "measures.dax").read_text(encoding="utf-8")
    for m in ("Availability Rate", "Maintenance Completion Rate", "Breakdowns", "Maintenance Expenditure",
              "PM Compliance", "Technician Open Assignments", "Overdue PM", "Critical Alerts", "MTTR (h)"):
        assert f"\n{m} =" in dax, m


def test_expected_kpis_doc_is_current(root, data):
    doc = (root / "docs" / "expected-kpis.md").read_text(encoding="utf-8")
    assert f"| Availability rate | {kpis.availability_rate(data['equipment']):.1%} |" in doc
    assert f"| Open maintenance requests | {kpis.open_requests(data['maintenancerequests'])} |" in doc


def test_client_refuses_plain_http_and_parses_retry_after():
    import pytest

    from dataverse_api import Dataverse, retry_after_seconds

    with pytest.raises(SystemExit):
        Dataverse("http://contoso.crm.dynamics.com", token="t")
    assert Dataverse("https://contoso.crm.dynamics.com", dry_run=True).base == "https://contoso.crm.dynamics.com/api/data/v9.2/"
    assert retry_after_seconds("7", 1) == 7
    assert retry_after_seconds("0.5", 1) == 0.5
    assert retry_after_seconds(None, 4) == 4
    assert retry_after_seconds("Wed, 21 Oct 2026 07:28:00 GMT", 8) == 8


def test_powerbi_model_has_department_row_level_security(root):
    model = root / "powerbi" / "SmartMedical.SemanticModel" / "definition"
    roles = {p.stem: p.read_text(encoding="utf-8") for p in (model / "roles").glob("*.tmdl")}
    assert set(roles) == {"All equipment", "My department"}
    assert "tablePermission" not in roles["All equipment"]
    assert "'Hospital Departments'[Manager Email] = USERPRINCIPALNAME()" in roles["My department"]
    assert "column 'Manager Email'" in (model / "tables" / "Hospital Departments.tmdl").read_text(encoding="utf-8")
