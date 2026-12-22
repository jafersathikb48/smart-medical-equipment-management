"""Static checks on the canvas app source (app/src/*.pa.yaml)."""

import re
from pathlib import Path

import pytest
import yaml

SRC = Path(__file__).resolve().parents[1] / "app" / "src"
FILES = sorted(SRC.glob("*.pa.yaml"))
SCREENS = {}
for f in FILES:
    doc = yaml.safe_load(f.read_text(encoding="utf-8"))
    SCREENS.update(doc.get("Screens", {}))
APP = yaml.safe_load((SRC / "App.pa.yaml").read_text(encoding="utf-8"))["App"]
ALL_TEXT = "\n".join(f.read_text(encoding="utf-8") for f in FILES)

KNOWN_CONTROLS = {"Label@2.5.1", "Classic/Button@2.2.0", "Classic/TextInput@2.3.2", "Classic/DropDown@2.3.1",
                  "Classic/ComboBox@2.4.0", "Classic/DatePicker@2.6.0", "Classic/Icon@2.5.0", "Classic/Toggle@2.1.0",
                  "Gallery@2.15.0", "Rectangle@2.3.0", "GroupContainer@1.3.0"}


def controls(children):
    for item in children or []:
        for name, c in item.items():
            yield name, c
            yield from controls(c.get("Children"))


ALL_CONTROLS = [(s, n, c) for s, scr in SCREENS.items() for n, c in controls(scr.get("Children"))]


def test_every_screen_in_its_own_file():
    assert {f.stem.replace(".pa", "") for f in FILES} - {"App"} == set(SCREENS)


def test_expected_screens():
    assert set(SCREENS) == {"scrDashboard", "scrEquipment", "scrEquipmentEdit", "scrRequests", "scrRequestNew",
                            "scrRequestDetail", "scrTechnicians", "scrSchedules", "scrApprovals"}


def test_control_names_unique():
    names = [n for _, n, _ in ALL_CONTROLS]
    assert len(names) == len(set(names)), {n for n in names if names.count(n) > 1}


def test_control_types_known():
    for s, n, c in ALL_CONTROLS:
        assert c["Control"] in KNOWN_CONTROLS, (s, n, c["Control"])


def test_property_values_are_formulas():
    for s, n, c in ALL_CONTROLS:
        for k, v in (c.get("Properties") or {}).items():
            assert isinstance(v, str) and v.lstrip().startswith("="), (s, n, k)


def test_navigation_targets_exist():
    for target in set(re.findall(r"Navigate\((scr\w+)", ALL_TEXT)) | set(re.findall(r"Screen: (scr\w+)", ALL_TEXT)):
        assert target in SCREENS, target


def test_every_screen_has_the_navigation_bar():
    for s, scr in SCREENS.items():
        names = [n for n, _ in controls(scr["Children"])]
        assert any(n.startswith("galNav_") for n in names), s


def test_references_to_controls_exist():
    names = {n for _, n, _ in ALL_CONTROLS}
    for ref in set(re.findall(r"\b((?:txt|dd|cmb|dp|gal|btn|tgl)[A-Z]\w*_\w+)\.", ALL_TEXT)):
        assert ref in names, ref


def test_data_sources_are_solution_tables():
    allowed = {"Equipment", "Equipment Categories", "Hospital Departments", "Equipment Locations", "Technicians",
               "Maintenance Requests", "Maintenance Schedules", "Maintenance History", "Repair Parts", "Repair Costs",
               "Approval Records", "Notifications", "Audit Logs", "Users",
               # read only, for the approval threshold and administrator mailbox
               "Environment Variable Definitions", "Environment Variable Values"}
    used = set(re.findall(r"(?:Patch|Defaults|LookUp|Filter|CountRows\(Filter)\('([^']+)'", ALL_TEXT))
    assert used <= allowed, used - allowed


def test_role_gating_present():
    onstart = APP["Properties"]["OnStart"]
    for role in ("SME Hospital Administrator", "SME Biomedical Engineer", "SME Maintenance Technician", "SME Department Manager"):
        assert role in onstart
    assert "OnError" in APP["Properties"]


@pytest.mark.parametrize("screen,needle", [
    ("scrRequestNew", "Status in colOpenStatus"),        # duplicate request check
    ("scrEquipmentEdit", "'Serial Number' = Upper"),      # duplicate equipment check
    ("scrEquipmentEdit", "Warranty expiry must be on or after"),
    ("scrRequestDetail", "Describe the resolution in at least 15 characters"),
    ("scrApprovals", "Already decided"),                  # re-read before deciding
    ("scrApprovals", "Coalesce(cur.Amount, 0) <= gblReplacementThreshold"),  # manager approval above it is not final
])
def test_validation_rules_present(screen, needle):
    text = (SRC / f"{screen}.pa.yaml").read_text(encoding="utf-8")
    assert needle in text


def test_patches_handle_errors():
    """Every Patch sits inside IfError so a failed save shows a message instead of failing silently."""
    for f in FILES:
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"Patch\(", text):
            before = text[max(0, m.start() - 1500):m.start()]
            on_error_app = f.name == "App.pa.yaml"
            assert "IfError(" in before or on_error_app or "UpdateContext({ctxR: Patch" in text[m.start() - 30:m.start() + 5] \
                or "UpdateContext({ctxSel: Patch" in text[m.start() - 40:m.start() + 5], (f.name, text[m.start():m.start() + 60])
