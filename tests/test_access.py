"""Contract tests for the map legend, the last segment, and published ride profiles."""

from datetime import date
import unittest
from pathlib import Path
import sys
import json
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from access import classify, solve_profile, UNKNOWN, RED, YELLOW, GREEN, ASSISTED


class AccessTests(unittest.TestCase):
    def test_only_dated_evidence_can_be_green(self):
        day = date(2026, 12, 5)
        for t, expected in [
            ({"wheelchair": "yes"}, UNKNOWN),
            ({"wheelchair": "yes", "check_date": "2026-12-01"}, UNKNOWN),
            ({"wheelchair": "yes", "check_date:wheelchair": "2026-12-01"}, GREEN),
            ({"wheelchair": "yes", "check_date:wheelchair": "2023-12-01"}, UNKNOWN),
            ({"wheelchair": "yes", "check_date:wheelchair": "2027-01-01"}, UNKNOWN),
            ({"wheelchair": "assisted"}, ASSISTED),
            ({"wheelchair": "limited"}, YELLOW),
            (
                {
                    "wheelchair": "yes",
                    "check_date:wheelchair": "2026-12-01",
                    "highway": "steps",
                },
                RED,
            ),
        ]:
            self.assertEqual(classify(t, None, None, day)[0], expected, t)
        self.assertEqual(classify({}, None, 6, day)[0], YELLOW)

    def test_cannot_shortcut_across_disallowed_destination_segment(self):
        pos = np.array([[0, 0], [10, 0], [20, 0], [10, 10]], dtype=float)
        a, b = np.array([0, 1, 1, 3]), np.array([1, 2, 3, 2])
        net = (a, b, np.linalg.norm(pos[a] - pos[b], axis=1), None, None, None)
        start = (0, 1, 0.0, 0.0, pos[0])
        places = [
            {"anchor": [2, 2, 0], "gap": 0},
            {"anchor": [1, 2, 0.5], "gap": 0},
            {"anchor": [0, 1, 0.4], "gap": 0},
        ]
        defaults = np.full(5, -9999)
        normal = solve_profile(pos, net, np.ones(4, bool), start, places, defaults)
        careful = solve_profile(
            pos, net, np.array([1, 0, 1, 1], bool), start, places, defaults
        )
        self.assertEqual(normal["dest"][0][0], 20)
        self.assertGreater(careful["dest"][0][0], 30)
        self.assertNotIn(1, careful["dest"])
        self.assertEqual(careful["dest"][2][0], 4)
        denied = solve_profile(
            pos, net, np.array([0, 1, 1, 1], bool), start, places, defaults
        )
        self.assertFalse(denied["start"])
        strict = solve_profile(
            pos, net, np.ones(4, bool), (0, 1, 0.0, 2.0, pos[0]), places, defaults, True
        )
        self.assertFalse(strict["start"])

    def test_published_pilot(self):
        info = json.loads((ROOT / "results/moscow/access-summary.json").read_text())
        self.assertLess(info["routes"]["careful"], info["routes"]["normal"])
        self.assertEqual(info["routes"]["verified"], 0)
        self.assertGreater(info["services"]["transport"], 100)
        self.assertGreaterEqual(info["services"]["place"], 1)
