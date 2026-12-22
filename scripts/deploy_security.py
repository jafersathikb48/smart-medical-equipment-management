"""Create the four security roles and the field security profile.

Reads dataverse/security-roles.yaml, creates each role in the root business
unit (if missing) and grants its table privileges with AddPrivilegesRole.
Run after deploy_schema.py, because the privileges only exist once the tables do.

Usage:
    python scripts/deploy_security.py --url https://<org>.crm.dynamics.com [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dataverse_api import Dataverse  # noqa: E402

DEPTH = {"User": "Basic", "BusinessUnit": "Local", "ParentChild": "Deep", "Organization": "Global"}
PRIV = {"create": "Create", "read": "Read", "write": "Write", "delete": "Delete", "append": "Append",
        "appendTo": "AppendTo", "assign": "Assign", "share": "Share"}


def grants(role: dict) -> list[tuple[str, str]]:
    """(privilege name, depth) pairs for a role, e.g. ('prvReadsme_equipment', 'Global')."""
    out = []
    for table, privs in role["privileges"].items():
        for key, depth in privs.items():
            if depth != "None":
                out.append((f"prv{PRIV[key]}{table}", DEPTH[depth]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "dataverse" / "security-roles.yaml").read_text(encoding="utf-8"))
    dv = Dataverse(args.url, dry_run=args.dry_run)

    root_bu = "00000000-0000-0000-0000-000000000000"
    if not args.dry_run:
        root_bu = dv.request("GET", "businessunits?$filter=_parentbusinessunitid_value eq null&$select=businessunitid")["value"][0]["businessunitid"]

    for role in cfg["roles"]:
        pairs = grants(role)
        print(f"{role['name']}: {len(pairs)} privileges")
        if args.dry_run:
            for p, d in pairs:
                print(f"   {p} {d}")
            continue
        found = dv.request("GET", f"roles?$filter=name eq '{role['name']}' and _businessunitid_value eq {root_bu}&$select=roleid")["value"]
        if found:
            role_id = found[0]["roleid"]
        else:
            dv.request("POST", "roles", {"name": role["name"], "description": role["description"],
                                         "businessunitid@odata.bind": f"/businessunits({root_bu})"},
                       headers={"MSCRM.SolutionUniqueName": "SmartMedicalEquipment"})
            role_id = dv.request("GET", f"roles?$filter=name eq '{role['name']}' and _businessunitid_value eq {root_bu}&$select=roleid")["value"][0]["roleid"]
        names = " or ".join(f"name eq '{p}'" for p, _ in pairs)
        ids = {r["name"]: r["privilegeid"] for r in dv.request("GET", f"privileges?$select=name,privilegeid&$filter={names}")["value"]}
        missing = [p for p, _ in pairs if p not in ids]
        if missing:
            raise SystemExit(f"Privileges not found (run deploy_schema.py first): {missing[:5]}")
        dv.request("POST", f"roles({role_id})/Microsoft.Dynamics.CRM.AddPrivilegesRole", {
            "Privileges": [{"PrivilegeId": ids[p], "Depth": d, "BusinessUnitId": root_bu,
                            "@odata.type": "Microsoft.Dynamics.CRM.RolePrivilege"} for p, d in pairs]})
    print("Field security profile 'SME Financial Fields': create it in Power Platform admin center > "
          "Settings > Users + permissions > Column security profiles, add sme_equipment.sme_purchasecost "
          "(read/update/create), and add the Administrator, Engineer and Manager role holders.")


if __name__ == "__main__":
    main()
