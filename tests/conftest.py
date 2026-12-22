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
    return yaml.safe_load((ROOT / "dataverse" / "schema.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def roles():
    return yaml.safe_load((ROOT / "dataverse" / "security-roles.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def data():
    from smem.kpis import load
    return load(ROOT / "data")


@pytest.fixture(scope="session")
def tables(schema):
    return {t["logicalName"]: t for t in schema["tables"]}
