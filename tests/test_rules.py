from datetime import date, datetime, timedelta

import pytest

from smem import rules
from smem.rules import Technician


def tech(name, primary, secondary=(), cert="Level I", shift=True, open_=0, mx=6, active=True):
    return Technician(name, name, primary, tuple(secondary), cert, active, shift, open_, mx)


class TestAssignment:
    def test_primary_skill_beats_secondary_with_lower_load(self):
        team = [tech("A", "Imaging", open_=3), tech("B", "Infusion", ["Imaging"], open_=0)]
        assert rules.assign_technician("Imaging", "Medium", team).technician.name == "A"

    def test_lowest_workload_wins_within_tier(self):
        team = [tech("A", "Imaging", open_=4), tech("B", "Imaging", open_=1), tech("C", "Imaging", open_=2)]
        assert rules.assign_technician("Imaging", "High", team).technician.name == "B"

    def test_certification_breaks_workload_tie_then_name(self):
        team = [tech("Zed", "Imaging", cert="Level I", open_=1), tech("Amy", "Imaging", cert="Level III", open_=1),
                tech("Bob", "Imaging", cert="Level III", open_=1)]
        assert rules.assign_technician("Imaging", "Low", team).technician.name == "Amy"

    def test_falls_back_to_secondary_skill(self):
        team = [tech("A", "Infusion", ["Imaging"]), tech("B", "Surgical")]
        res = rules.assign_technician("Imaging", "Low", team)
        assert res.technician.name == "A" and "Secondary" in res.reason

    def test_full_and_inactive_technicians_are_skipped(self):
        team = [tech("Full", "Imaging", open_=6, mx=6), tech("Gone", "Imaging", active=False), tech("Ok", "Imaging", open_=5)]
        assert rules.assign_technician("Imaging", "Low", team).technician.name == "Ok"

    def test_critical_needs_on_shift(self):
        team = [tech("Off", "Life Support", shift=False), tech("On", "Infusion", ["Life Support"], open_=5)]
        assert rules.assign_technician("Life Support", "Critical", team).technician.name == "On"
        assert rules.assign_technician("Life Support", "Medium", team).technician.name == "Off"

    def test_no_candidate_gives_reason(self):
        res = rules.assign_technician("Laboratory", "Critical", [tech("A", "Imaging")])
        assert res.technician is None and "on-shift" in res.reason

    def test_result_does_not_depend_on_input_order(self):
        team = [tech(n, "Imaging", open_=1) for n in "DCBA"]
        assert rules.assign_technician("Imaging", "Low", team).technician.name == \
               rules.assign_technician("Imaging", "Low", list(reversed(team))).technician.name == "A"


class TestDuplicates:
    existing = [{"equipment_id": "e1", "request_type": "Breakdown", "status": "In Progress"},
                {"equipment_id": "e2", "request_type": "Breakdown", "status": "Verified"}]

    def test_open_same_type_is_duplicate(self):
        assert rules.is_duplicate_request("e1", "Breakdown", self.existing)

    def test_closed_or_other_type_is_not(self):
        assert rules.is_duplicate_request("e2", "Breakdown", self.existing) is None
        assert rules.is_duplicate_request("e1", "Preventive", self.existing) is None

    def test_equipment_serial_ignores_case_and_spaces(self):
        eq = [{"id": "1", "manufacturer": "Contoso Medical", "serial_number": "CON-PMON-123456"}]
        assert rules.is_duplicate_equipment(" contoso medical ", "con-pmon-123456", eq)
        assert not rules.is_duplicate_equipment("Contoso Medical", "CON-PMON-123456", eq, ignore_id="1")
        assert not rules.is_duplicate_equipment("Fabrikam Biomed", "CON-PMON-123456", eq)


class TestStatus:
    @pytest.mark.parametrize("pri,expected", [("Critical", "Out of Service"), ("High", "Out of Service"), ("Low", "Under Maintenance")])
    def test_new_breakdown(self, pri, expected):
        assert rules.equipment_status_after("Breakdown", pri, "New", "Available", 0) == expected

    def test_preventive_new_keeps_status_until_work_starts(self):
        assert rules.equipment_status_after("Preventive", "Medium", "Assigned", "In Use", 0) == "In Use"
        assert rules.equipment_status_after("Preventive", "Medium", "In Progress", "In Use", 0) == "Under Maintenance"

    def test_verified_returns_to_service_only_when_nothing_else_open(self):
        assert rules.equipment_status_after("Breakdown", "High", "Verified", "Under Maintenance", 0) == "Available"
        assert rules.equipment_status_after("Breakdown", "High", "Verified", "Under Maintenance", 1) == "Under Maintenance"

    def test_retired_is_never_revived(self):
        assert rules.equipment_status_after("Breakdown", "Critical", "Verified", "Retired", 0) == "Retired"

    def test_transitions(self):
        assert rules.can_transition("Assigned", "In Progress")
        assert rules.can_transition("Completed", "Verified")
        assert not rules.can_transition("New", "Completed")
        assert not rules.can_transition("Verified", "In Progress")


class TestEscalation:
    t0 = datetime(2026, 12, 18, 0, 0)

    @pytest.mark.parametrize("hours,status,level", [
        (1, "New", 0), (2.5, "New", 1), (2.5, "In Progress", 0), (9, "In Progress", 2), (17, "Awaiting Parts", 3)])
    def test_critical_levels(self, hours, status, level):
        assert rules.escalation_level("Critical", status, self.t0, self.t0 + timedelta(hours=hours)) == level

    def test_high_uses_double_time(self):
        assert rules.escalation_level("High", "Assigned", self.t0, self.t0 + timedelta(hours=3)) == 0
        assert rules.escalation_level("High", "Assigned", self.t0, self.t0 + timedelta(hours=5)) == 1

    def test_medium_and_closed_never_escalate(self):
        late = self.t0 + timedelta(days=10)
        assert rules.escalation_level("Medium", "New", self.t0, late) == 0
        assert rules.escalation_level("Critical", "Verified", self.t0, late) == 0

    def test_only_upwards(self):
        assert rules.should_escalate(1, 2) and not rules.should_escalate(2, 2) and not rules.should_escalate(3, 1)


class TestApprovals:
    def test_routes(self):
        assert rules.approval_route("Repair Cost", 4999) == []
        assert rules.approval_route("Repair Cost", 8000) == ["department_manager"]
        assert rules.approval_route("Repair Cost", 30000) == ["department_manager", "hospital_admin"]
        assert rules.approval_route("Replacement", 1000) == ["department_manager"]
        assert rules.approval_route("Maintenance", 0) == ["biomed_lead"]
        with pytest.raises(ValueError):
            rules.approval_route("Other", 1)

    def test_first_of_two_approvals_is_not_final(self):
        route = ["department_manager", "hospital_admin"]
        assert rules.approval_after_answer(route, 0, True) == ("Pending", 1)
        assert rules.approval_after_answer(route, 1, True) == ("Approved", 1)
        assert rules.approval_after_answer(route, 0, False) == ("Rejected", 0)
        assert rules.approval_after_answer(["department_manager"], 0, True) == ("Approved", 0)

    def test_timeout_moves_on_then_to_admin_once(self):
        assert rules.approval_after_timeout(["department_manager", "hospital_admin"], 0) == ("hospital_admin", 1)
        assert rules.approval_after_timeout(["department_manager"], 0) == ("hospital_admin", 1)
        assert rules.approval_after_timeout(["department_manager", "hospital_admin"], 1) == (None, 2)


class TestPreventive:
    def test_next_due(self):
        assert rules.next_pm_due(date(2026, 1, 31), 90) == date(2026, 5, 1)

    def test_reminder_window_and_once_per_due_date(self):
        due = date(2026, 12, 25)
        assert not rules.pm_reminder_due(due, 7, None, date(2026, 12, 17))
        assert rules.pm_reminder_due(due, 7, None, date(2026, 12, 18))
        assert not rules.pm_reminder_due(due, 7, date(2026, 12, 18), date(2026, 12, 20))
        assert rules.pm_reminder_due(due, 7, date(2026, 9, 20), date(2026, 12, 20))  # reminder from the previous cycle
        assert rules.pm_reminder_due(due, 7, None, date(2027, 1, 5))  # overdue and never reminded

    def test_notification_key(self):
        assert rules.notification_key("pmreminder", "abc", date(2026, 12, 25)) == "PMREMINDER|abc|2026-12-25"
