import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import feedback_lifecycle as lifecycle
import maintenance_status
import research_report
import sync_feedback as sync


class FeedbackLabelsTest(unittest.TestCase):
    def test_declaration_matches_managed_label_names(self):
        labels = json.loads((ROOT / ".github/labels.json").read_text(encoding="utf-8"))
        expected = {sync.LABEL, maintenance_status.LABEL, research_report.LABEL,
                    *(lifecycle.PREFIX + state for state in lifecycle.STATES)}
        self.assertCountEqual([label["name"] for label in labels], expected)
