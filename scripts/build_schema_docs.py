"""Render docs/data-model.md from dataverse/schema.yaml (tables, columns, keys, ER diagram)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    s = yaml.safe_load((ROOT / "dataverse" / "schema.yaml").read_text(encoding="utf-8"))
    short = lambda n: n.replace("sme_", "")
    out = ["# Data model", "", "Generated from `dataverse/schema.yaml` by `scripts/build_schema_docs.py`. Do not edit by hand.", "",
           "## Relationships", "", "```mermaid", "erDiagram"]
    card = {"Restrict": "restrict delete", "Cascade": "cascade delete", "RemoveLink": "remove link"}
    for t in s["tables"]:
        for lk in t.get("lookups", []):
            if lk["target"] == "systemuser":
                continue
            rel = "||--o{" if lk.get("required") else "|o--o{"
            out.append(f'    {short(lk["target"])} {rel} {short(t["logicalName"])} : "{short(lk["logicalName"])} ({card[lk["onDelete"]]})"')
    out += ["```", "", "Links to `systemuser` (managers, reporters, verifiers, technician accounts) are left out of the diagram.", ""]
    for t in s["tables"]:
        out += [f"## {t['displayName']} (`{t['logicalName']}`)", "", t["description"], "",
                f"Ownership: {t['ownership']}. Primary column: `{t['primaryName']['logicalName']}` ({t['primaryName']['displayName']}).", "",
                "| Column | Display name | Type | Required | Rules |", "|---|---|---|---|---|"]
        for c in t.get("columns", []):
            typ = c["type"] + (f" ({s['choices'][c['choice']]['displayName']})" if "choice" in c else "")
            rules = []
            if "maxLength" in c:
                rules.append(f"max {c['maxLength']}")
            if "min" in c:
                rules.append(f"{c['min']} to {c['max']}")
            if "format" in c:
                rules.append(f"format `{c['format']}`")
            if "default" in c:
                rules.append(f"default {c['default']}")
            if "autoNumberFormat" in c:
                rules.append(f"`{c['autoNumberFormat']}`")
            if "formula" in c or "rollup" in c:
                rules.append(f"`{c.get('formula') or c.get('rollup')}`")
            if c.get("fieldSecurity"):
                rules.append("column security")
            out.append(f"| `{c['logicalName']}` | {c['displayName']} | {typ} | {'yes' if c.get('required') else ''} | {'; '.join(rules)} |")
        for lk in t.get("lookups", []):
            out.append(f"| `{lk['logicalName']}` | {lk['displayName']} | Lookup to `{lk['target']}` | {'yes' if lk.get('required') else ''} | on delete: {lk['onDelete']} |")
        keys = t.get("alternateKeys", [])
        if keys:
            out += ["", "Alternate keys: " + "; ".join(f"`{k['name']}` ({', '.join(k['columns'])})" for k in keys)]
        out.append("")
    out += ["## Business rules", "", "| Table | Rule | When | Then |", "|---|---|---|---|"]
    out += [f"| `{r['table']}` | {r['name']} | `{r['condition']}` | {r['action']} |" for r in s["businessRules"]]
    out += ["", "## Choices", ""]
    out += [f"- **{c['displayName']}** (`sme_{k}`): " + ", ".join(f"{n} = {v}" for n, v in c["options"].items()) for k, c in s["choices"].items()]
    out += ["", "## Environment variables", "", "| Name | Type | Default | Purpose |", "|---|---|---|---|"]
    out += [f"| `{e['schemaName']}` | {e['type']} | {e['default']} | {e['description']} |" for e in s["environmentVariables"]]
    (ROOT / "docs" / "data-model.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote docs/data-model.md")


if __name__ == "__main__":
    main()
