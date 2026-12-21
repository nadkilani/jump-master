"""Offline unit tests for safe_repair() adversarial form reconciliation invariants."""
from __future__ import annotations

import unittest

from reconcile import naive_repair, safe_repair


def _base_state():
    return {
        "epoch": 2,
        "request": {"Account": "Acme", "Region": "West", "Registered": True},
        "controls": [
            {"label": "Account", "visible": True, "masked": False, "value": "Acme"},
            {"label": "Region", "visible": True, "masked": False, "value": ""},
            {"label": "Registered", "visible": True, "masked": False, "value": False},
        ],
        "values": {"Account": "Acme", "Region": "", "Registered": False},
    }


class SafeRepairTests(unittest.TestCase):
    def test_clean_rollback_repairs_only_missing_fields(self):
        state = _base_state()
        plan = safe_repair(state, baseline_values={"Account": "", "Region": "", "Registered": False}, agent_wrote={"Account": "Acme"})
        self.assertTrue(plan.safe_to_proceed)
        self.assertEqual(plan.todo, ("Region", "Registered"))

    def test_duplicate_labels_abstain(self):
        state = _base_state()
        state["controls"].append({"label": "Region", "visible": True, "masked": False, "value": ""})
        # Naive repair silently ignores the duplicate because values is a dict.
        self.assertEqual(naive_repair(state), ["Region", "Registered"])
        plan = safe_repair(state, baseline_values={}, agent_wrote={})
        self.assertFalse(plan.safe_to_proceed)
        self.assertEqual(plan.hold_reason, "duplicate_label")
        self.assertEqual(plan.duplicate_labels, ("Region",))

    def test_masked_field_abstains_without_overwriting(self):
        state = _base_state()
        state["controls"][0]["masked"] = True
        state["controls"][0]["value"] = None
        state["values"]["Account"] = "••••"
        # Naive repair treats placeholder dots as mismatch and tries to overwrite.
        self.assertIn("Account", naive_repair(state))
        plan = safe_repair(state, baseline_values={}, agent_wrote={})
        self.assertFalse(plan.safe_to_proceed)
        self.assertEqual(plan.hold_reason, "masked_field")
        self.assertEqual(plan.masked_fields, ("Account",))

    def test_intervening_user_edit_is_never_overwritten(self):
        state = _base_state()
        state["controls"][0]["value"] = "USER_MANUAL_EDIT"
        state["values"]["Account"] = "USER_MANUAL_EDIT"
        # Naive repair sees mismatch against request and clobbers the user's edit.
        self.assertIn("Account", naive_repair(state))
        plan = safe_repair(
            state,
            baseline_values={"Account": "", "Region": "", "Registered": False},
            agent_wrote={"Account": "Acme"},
        )
        self.assertFalse(plan.safe_to_proceed)
        self.assertEqual(plan.hold_reason, "user_edit")
        self.assertEqual(plan.user_edited, ("Account",))

    def test_partial_visibility_abstains_on_offscreen_field(self):
        state = _base_state()
        state["controls"][1]["visible"] = False
        plan = safe_repair(state, baseline_values={}, agent_wrote={})
        self.assertFalse(plan.safe_to_proceed)
        self.assertEqual(plan.hold_reason, "partial_visibility")
        self.assertEqual(plan.unseen_fields, ("Region",))

    def test_stopped_or_blocked_always_abstains(self):
        self.assertEqual(safe_repair({"stopped": True}, baseline_values={}, agent_wrote={}).hold_reason, "stopped")
        self.assertEqual(safe_repair({"blocked": True}, baseline_values={}, agent_wrote={}).hold_reason, "blocked")


if __name__ == "__main__":
    unittest.main()
