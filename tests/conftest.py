import csv
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "flows"))


@pytest.fixture(scope="session")
def root():
    return ROOT


@pytest.fixture(scope="session")
def schema():
    return yaml.safe_load(open(ROOT / "dataverse" / "schema.yaml", encoding="utf-8"))


@pytest.fixture(scope="session")
def roles():
    return yaml.safe_load(open(ROOT / "dataverse" / "security-roles.yaml", encoding="utf-8"))


@pytest.fixture(scope="session")
def data():
    return {p.stem: list(csv.DictReader(open(p, encoding="utf-8"))) for p in (ROOT / "data").glob("*.csv")}


@pytest.fixture(scope="session")
def tables(schema):
    return {t["logicalName"]: t for t in schema["tables"]}
