"""Load data/*.csv into Dataverse.

Each row is upserted by its GUID (PATCH <set>(<id>)), so the script can be
run again safely. Choice labels are turned into values from schema.yaml and
lookup GUIDs into @odata.bind references. Helper columns that exist only for
readability (department_code, equipment_name and so on) are skipped.

Load the data BEFORE turning the flows on, or every historical request will
trigger assignment and notifications.

Usage:
    python scripts/load_sample_data.py --url https://<org>.crm.dynamics.com [--dry-run] [--only equipment]
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dataverse_api import Dataverse  # noqa: E402

# Load order respects lookups (approval records before the costs that point at them).
ORDER = [
    ("equipmentcategories", "sme_equipmentcategory"), ("hospitaldepartments", "sme_hospitaldepartment"),
    ("equipmentlocations", "sme_equipmentlocation"), ("technicians", "sme_technician"), ("equipment", "sme_equipment"),
    ("maintenanceschedules", "sme_maintenanceschedule"), ("maintenancerequests", "sme_maintenancerequest"),
    ("approvalrecords", "sme_approvalrecord"), ("repaircosts", "sme_repaircost"), ("repairparts", "sme_repairpart"),
    ("maintenancehistory", "sme_maintenancehistory"), ("notifications", "sme_notification"), ("auditlogs", "sme_auditlog"),
]


def entity_set(logical: str) -> str:
    return logical[:-1] + "ies" if logical.endswith("y") else logical + "s"


def to_payload(row: dict, table: dict, schema: dict) -> dict:
    cols = {c["logicalName"]: c for c in table.get("columns", [])}
    cols[table["primaryName"]["logicalName"]] = {"type": "String"}
    lookups = {l["logicalName"]: l for l in table.get("lookups", [])}
    body: dict = {}
    for k, v in row.items():
        if k in lookups:
            if v and lookups[k]["target"] != "systemuser":
                body[f"{k}@odata.bind"] = f"/{entity_set(lookups[k]['target'])}({v})"
            continue
        c = cols.get(k)
        if not c or c["type"] in ("Calculated", "Rollup") or v == "":
            continue
        t = c["type"]
        if t == "Choice":
            body[k] = schema["choices"][c["choice"]]["options"][v]
        elif t == "MultiSelectChoice":
            opts = schema["choices"][c["choice"]]["options"]
            body[k] = ",".join(str(opts[x]) for x in v.split(";") if x)
        elif t == "Boolean":
            body[k] = v == "true"
        elif t == "Integer":
            body[k] = int(float(v))
        elif t in ("Decimal", "Currency"):
            body[k] = float(v)
        else:
            body[k] = v
    return body


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="load one CSV, e.g. equipment")
    args = ap.parse_args()
    schema = yaml.safe_load((ROOT / "dataverse" / "schema.yaml").read_text(encoding="utf-8"))
    tables = {t["logicalName"]: t for t in schema["tables"]}
    dv = Dataverse(args.url, dry_run=args.dry_run)
    for csv_name, logical in ORDER:
        if args.only and args.only != csv_name:
            continue
        with open(ROOT / "data" / f"{csv_name}.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            dv.request("PATCH", f"{entity_set(logical)}({row['id']})", to_payload(row, tables[logical], schema))
        print(f"{csv_name:22s} {len(rows):5d} rows {'planned' if args.dry_run else 'upserted'}")


if __name__ == "__main__":
    main()
