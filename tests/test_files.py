"""Every committed JSON, YAML and CSV file parses, so a broken export never reaches a tenant."""

import csv
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "venv", "node_modules"}


def files(*patterns):
    found = sorted(p for pat in patterns for p in ROOT.rglob(pat) if not SKIP & set(p.relative_to(ROOT).parts))
    assert found, patterns
    return found


def test_json_files_parse():
    """Flow definitions and the Power BI project (.pbip, .pbir, .pbism, .platform are JSON too)."""
    for path in files("*.json", "*.pbip", "*.pbir", "*.pbism", ".platform"):
        try:
            json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise AssertionError(f"{path.relative_to(ROOT)}: {e}") from None


def test_yaml_files_parse():
    for path in files("*.yaml", "*.yml"):
        try:
            yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise AssertionError(f"{path.relative_to(ROOT)}: {e}") from None


def test_csv_rows_match_their_header():
    for path in files("*.csv"):
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        assert len(rows) > 1, path.name
        assert all(len(r) == len(rows[0]) for r in rows), path.name
