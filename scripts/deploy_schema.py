"""Create the solution's Dataverse schema from dataverse/schema.yaml.

Creates, in order and skipping anything that already exists: publisher,
solution, global choices, tables with their primary column, columns, lookup
relationships, alternate keys and environment variables, then publishes.

Calculated and rollup columns (sme_underwarranty, sme_linetotal,
sme_totalcost) need a formula definition the Web API does not take in
readable form; the script lists them at the end so you add them in the maker
portal (two minutes each, formulas are in schema.yaml).

Usage:
    python scripts/deploy_schema.py --url https://<org>.crm.dynamics.com
    python scripts/deploy_schema.py --url https://example.crm.dynamics.com --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dataverse_api import Dataverse  # noqa: E402

LANG = 1033


def label(text: str) -> dict:
    return {"LocalizedLabels": [{"Label": text, "LanguageCode": LANG}]}


def entity_set(logical: str) -> str:
    return logical[:-1] + "ies" if logical.endswith("y") else logical + "s"


def required(col: dict) -> dict:
    return {"Value": "ApplicationRequired" if col.get("required") else "None"}


def column_metadata(col: dict, schema: dict) -> dict | None:
    """Web API attribute metadata for one column, or None for calculated/rollup."""
    t = col["type"]
    base = {"SchemaName": col["logicalName"], "DisplayName": label(col["displayName"]),
            "Description": label(col.get("note", "")), "RequiredLevel": required(col)}
    if col.get("fieldSecurity"):
        base["IsSecured"] = True
    if t == "String":
        fmt = "Email" if col.get("format") == "email" else "Text"
        return {"@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", **base,
                "MaxLength": col["maxLength"], "FormatName": {"Value": fmt}}
    if t == "AutoNumber":
        return {"@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", **base,
                "MaxLength": 100, "FormatName": {"Value": "Text"}, "AutoNumberFormat": col["autoNumberFormat"]}
    if t == "Memo":
        return {"@odata.type": "Microsoft.Dynamics.CRM.MemoAttributeMetadata", **base,
                "MaxLength": col["maxLength"], "Format": "TextArea"}
    if t == "Integer":
        return {"@odata.type": "Microsoft.Dynamics.CRM.IntegerAttributeMetadata", **base,
                "MinValue": col.get("min", -2147483648), "MaxValue": col.get("max", 2147483647), "Format": "None"}
    if t == "Decimal":
        return {"@odata.type": "Microsoft.Dynamics.CRM.DecimalAttributeMetadata", **base,
                "MinValue": col.get("min", 0), "MaxValue": col.get("max", 1000000), "Precision": col.get("precision", 2)}
    if t == "Currency":
        return {"@odata.type": "Microsoft.Dynamics.CRM.MoneyAttributeMetadata", **base,
                "MinValue": col.get("min", 0), "MaxValue": col.get("max", 1000000000), "Precision": 2, "PrecisionSource": 2}
    if t == "Boolean":
        return {"@odata.type": "Microsoft.Dynamics.CRM.BooleanAttributeMetadata", **base,
                "DefaultValue": bool(col.get("default", False)),
                "OptionSet": {"TrueOption": {"Value": 1, "Label": label("Yes")}, "FalseOption": {"Value": 0, "Label": label("No")}}}
    if t in ("DateOnly", "DateTime"):
        return {"@odata.type": "Microsoft.Dynamics.CRM.DateTimeAttributeMetadata", **base,
                "Format": "DateOnly" if t == "DateOnly" else "DateAndTime",
                "DateTimeBehavior": {"Value": "DateOnly" if t == "DateOnly" else "UserLocal"}}
    if t in ("Choice", "MultiSelectChoice"):
        name = f"{schema['publisher']['prefix']}_{col['choice']}"
        md = {"@odata.type": "Microsoft.Dynamics.CRM." + ("PicklistAttributeMetadata" if t == "Choice" else "MultiSelectPicklistAttributeMetadata"),
              **base, "GlobalOptionSet@odata.bind": f"/GlobalOptionSetDefinitions(Name='{name}')"}
        if "default" in col:
            md["DefaultFormValue"] = schema["choices"][col["choice"]]["options"][col["default"]]
        return md
    if t in ("Calculated", "Rollup"):
        return None
    raise ValueError(f"Unsupported column type {t} on {col['logicalName']}")


def plan(schema: dict) -> list[tuple[str, str, str, dict]]:
    """Every call the deployment makes: (step, method, path, body)."""
    pfx = schema["publisher"]["prefix"]
    calls: list[tuple[str, str, str, dict]] = []
    for key, c in schema["choices"].items():
        calls.append(("choice", "POST", "GlobalOptionSetDefinitions", {
            "@odata.type": "Microsoft.Dynamics.CRM.OptionSetMetadata", "Name": f"{pfx}_{key}",
            "DisplayName": label(c["displayName"]), "OptionSetType": "Picklist", "IsGlobal": True,
            "Options": [{"Value": v, "Label": label(k)} for k, v in c["options"].items()]}))
    for t in schema["tables"]:
        pn = t["primaryName"]
        calls.append(("table", "POST", "EntityDefinitions", {
            "@odata.type": "Microsoft.Dynamics.CRM.EntityMetadata", "SchemaName": t["logicalName"],
            "DisplayName": label(t["displayName"]), "DisplayCollectionName": label(t["pluralName"]),
            "Description": label(t["description"]), "OwnershipType": t["ownership"], "EntitySetName": entity_set(t["logicalName"]),
            "IsActivity": False, "HasNotes": False, "HasActivities": False, "IsAuditEnabled": {"Value": True},
            "Attributes": [{"@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", "SchemaName": pn["logicalName"],
                            "IsPrimaryName": True, "DisplayName": label(pn["displayName"]), "RequiredLevel": {"Value": "ApplicationRequired"},
                            "MaxLength": pn["maxLength"], "FormatName": {"Value": "Text"}}]}))
    for t in schema["tables"]:
        for col in t.get("columns", []):
            md = column_metadata(col, schema)
            if md:
                calls.append(("column", "POST", f"EntityDefinitions(LogicalName='{t['logicalName']}')/Attributes", md))
    for t in schema["tables"]:
        for lk in t.get("lookups", []):
            calls.append(("lookup", "POST", "RelationshipDefinitions", {
                "@odata.type": "Microsoft.Dynamics.CRM.OneToManyRelationshipMetadata",
                "SchemaName": f"{lk['target']}_{t['logicalName']}_{lk['logicalName']}"[:100],
                "ReferencedEntity": lk["target"], "ReferencingEntity": t["logicalName"],
                "CascadeConfiguration": {"Delete": lk["onDelete"], "Assign": "NoCascade", "Share": "NoCascade",
                                         "Unshare": "NoCascade", "Reparent": "NoCascade", "Merge": "NoCascade"},
                "Lookup": {"@odata.type": "Microsoft.Dynamics.CRM.LookupAttributeMetadata", "AttributeType": "Lookup",
                           "AttributeTypeName": {"Value": "LookupType"}, "SchemaName": lk["logicalName"],
                           "DisplayName": label(lk["displayName"]), "RequiredLevel": required(lk)}}))
    for t in schema["tables"]:
        for k in t.get("alternateKeys", []):
            calls.append(("key", "POST", f"EntityDefinitions(LogicalName='{t['logicalName']}')/Keys", {
                "SchemaName": k["name"], "DisplayName": label(k["name"].replace("_", " ")), "KeyAttributes": k["columns"]}))
    for e in schema["environmentVariables"]:
        calls.append(("envvar", "POST", "environmentvariabledefinitions", {
            "schemaname": e["schemaName"], "displayname": e["schemaName"].replace("sme_", ""), "description": e["description"],
            "type": 100000001 if e["type"] == "Decimal" else 100000000, "defaultvalue": str(e["default"])}))
    calls.append(("publish", "POST", "PublishAllXml", {}))
    return calls


def exists_path(step: str, body: dict, path: str) -> str | None:
    if step == "choice":
        return f"GlobalOptionSetDefinitions(Name='{body['Name']}')"
    if step == "table":
        return f"EntityDefinitions(LogicalName='{body['SchemaName']}')"
    if step == "column":
        return f"{path}(LogicalName='{body['SchemaName']}')"
    if step == "lookup":
        return f"RelationshipDefinitions(SchemaName='{body['SchemaName']}')"
    if step == "key":
        return f"{path}(LogicalName='{body['SchemaName']}')"
    if step == "envvar":
        return f"environmentvariabledefinitions?$filter=schemaname eq '{body['schemaname']}'"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Create the Dataverse schema")
    ap.add_argument("--url", required=True)
    ap.add_argument("--dry-run", action="store_true", help="print the calls without making them")
    args = ap.parse_args()
    schema = yaml.safe_load((ROOT / "dataverse" / "schema.yaml").read_text(encoding="utf-8"))
    dv = Dataverse(args.url, dry_run=args.dry_run)
    sol = schema["solution"]["uniqueName"]
    pub = schema["publisher"]

    if not args.dry_run:
        found = dv.request("GET", f"publishers?$filter=uniquename eq '{pub['uniqueName']}'&$select=publisherid")["value"]
        pub_id = found[0]["publisherid"] if found else None
        if not pub_id:
            dv.request("POST", "publishers", {"uniquename": pub["uniqueName"], "friendlyname": pub["displayName"],
                                              "customizationprefix": pub["prefix"], "customizationoptionvalueprefix": pub["optionValuePrefix"]})
            pub_id = dv.request("GET", f"publishers?$filter=uniquename eq '{pub['uniqueName']}'&$select=publisherid")["value"][0]["publisherid"]
        if not dv.request("GET", f"solutions?$filter=uniquename eq '{sol}'&$select=solutionid")["value"]:
            dv.request("POST", "solutions", {"uniquename": sol, "friendlyname": schema["solution"]["displayName"],
                                             "version": schema["solution"]["version"], "publisherid@odata.bind": f"/publishers({pub_id})"})

    created = skipped = 0
    for step, method, path, body in plan(schema):
        check = exists_path(step, body, path)
        if check and not args.dry_run:
            if step == "envvar":
                if dv.request("GET", check)["value"]:
                    skipped += 1
                    continue
            elif dv.exists(check):
                skipped += 1
                continue
        name = body.get("SchemaName") or body.get("Name") or body.get("schemaname") or ""
        print(f"{step:8s} {method} {path} {name}")
        dv.request(method, path, body, headers={"MSCRM.SolutionUniqueName": sol})
        created += 1
    manual = [(t["logicalName"], c["logicalName"], c.get("formula") or c.get("rollup"))
              for t in schema["tables"] for c in t.get("columns", []) if c["type"] in ("Calculated", "Rollup")]
    print(f"\n{created} created, {skipped} already there.")
    print("Add these in the maker portal (Tables > column > Calculated/Rollup):")
    for tbl, col, f in manual:
        print(f"  {tbl}.{col}: {f}")


if __name__ == "__main__":
    main()
