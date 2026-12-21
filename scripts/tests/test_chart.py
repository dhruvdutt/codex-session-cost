"""Waterfall regression tests using synthetic, anonymous usage only."""

import copy
import json
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
HERE = RUNTIME.parent if RUNTIME.name == "scripts" else RUNTIME
sys.path.insert(0, str(RUNTIME))
import chart  # noqa: E402


class WaterfallTests(unittest.TestCase):
    def test_example_matches_repository(self):
        svg = chart.render(chart.sample(), demo=True)
        self.assertEqual((HERE / ".github/docs/assets/waterfall.svg").read_text(encoding="utf-8"), svg)
        labels = " ".join(ET.fromstring(svg).itertext())
        for label in ("Turn 4", "$0.22", "$0.70", "$0.67", "$0.25", "$1.84", "$1.42", "$0.42"):
            self.assertIn(label, labels)

    def test_regional_ambiguity_and_redaction(self):
        row = dict(
            main_usd=0.1,
            workers_usd=0.02,
            usd=0.12,
            main_usd_if_regional=0.11,
            usd_if_regional=0.13,
        )
        report = dict(
            estimated_standard_usd=0.12,
            usd_if_regional=0.13,
            main_usd=0.1,
            main_usd_if_regional=0.11,
            linked_workers_usd=0.02,
            turns=[row],
            secret="<script>private",
        )
        result = subprocess.run(
            [sys.executable, "-IB", str(RUNTIME / "chart.py"), "--regional"],
            text=True,
            input=json.dumps(report),
            capture_output=True,
            check=True,
        )
        ET.fromstring(result.stdout)
        self.assertIn("regional", result.stdout)
        self.assertIn("$0.13", result.stdout)
        self.assertNotIn("private", result.stdout)

    def test_grouping_and_incomplete_links(self):
        r = chart.sample()
        r["turns"] = [copy.deepcopy(r["turns"][0]) for _ in range(12)]
        r.update(
            main_usd=2.64,
            linked_workers_usd=0.1,
            unattributed_usd=0.1,
            estimated_standard_usd=2.74,
            warnings=["missing"],
        )
        svg = chart.render(r)
        self.assertIn("Unassigned", svg)
        self.assertIn("Turns 11–12", svg)
        self.assertIn("Priced subtotal", svg)

    def test_invalid_or_unpriced(self):
        for value in (None, -1, float("nan"), 100):
            r = chart.sample()
            r["estimated_standard_usd"] = value
            with self.assertRaises(ValueError):
                chart.render(r)


if __name__ == "__main__":
    unittest.main()
