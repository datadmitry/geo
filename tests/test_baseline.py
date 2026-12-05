"""Small verifiable cases for the ride profile, geometry and published snapshots."""

import csv
import hashlib
import json
import math
import sys
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from moscow import calculate, keep_walk, xy, lonlat


class BaselineTests(unittest.TestCase):
    def test_profile(self):
        for tags in [
            {"highway": "steps"},
            {"highway": "footway", "access": "private"},
            {"highway": "path", "incline": "-10%"},
            {"highway": "footway", "width": "75 cm"},
            {"highway": "path", "surface": "sand"},
            {"highway": "path", "wheelchair": "no"},
        ]:
            self.assertFalse(keep_walk(tags), tags)
        for tags in [
            {"highway": "footway"},
            {"highway": "steps", "ramp:wheelchair": "yes"},
            {"highway": "path", "width": "0.80", "incline": "8%"},
        ]:
            self.assertTrue(keep_walk(tags), tags)

    def test_a_known_detour_and_late_discovery(self):
        # A--B--C--D, with the C-D edge blocked and the B-D bypass open.
        pos = np.array(
            [[0, 0], [100, 0], [250, 0], [300, 0], [200, math.sqrt(12500)]], dtype=float
        )
        aa = np.array([0, 1, 2, 1, 4])
        bb = np.array([1, 2, 3, 4, 3])
        graph = (
            aa,
            bb,
            np.linalg.norm(pos[aa] - pos[bb], axis=1),
            np.array([0, 0, 2, 0, 0]),
            np.array([-1, -1, 0, -1, -1]),
            np.full(5, -1),
        )
        places = [
            dict(anchor=[3, 3, 0], cat="food", wc="", name="Г"),
            dict(anchor=[0, 1, 0.65], cat="med", wc="", name="Точка на первом ребре"),
        ]
        _, ranking, patch, example = calculate(
            pos, graph, (0, 1, 0.0, 0.0, pos[0]), places, [0]
        )
        self.assertAlmostEqual(places[0]["length"], 400)
        self.assertAlmostEqual(patch["places"]["0"][0], 300)
        self.assertAlmostEqual(example["late_m"], 700)
        self.assertEqual(example["late_extra_m"], 300)
        self.assertEqual(ranking[0]["shorter"], 1)
        self.assertEqual(places[1]["length"], 65)

    def test_projected_start_on_same_segment(self):
        pos = np.array([[0.0, 0.0], [100.0, 0.0]])
        graph = tuple(np.array([v]) for v in (0, 1, 100.0, 0, -1, -1))
        places = [dict(anchor=[0, 1, 0.7], cat="bank", wc="", name="Банк")]
        calculate(pos, graph, (0, 1, 0.4, 2.0, np.array([40.0, 0.0])), places, [])
        self.assertEqual(places[0]["length"], 32)

    def test_roundtrip(self):
        pt = [37.514175, 55.64893]
        self.assertTrue(np.allclose(lonlat(xy(*pt)), pt, rtol=0, atol=2e-7))

    def test_published_inputs(self):
        for area in ("moscow", "first-hill"):
            folder = ROOT / "data" / area
            for item in json.loads((folder / "manifest.json").read_text())[
                "layers"
            ].values():
                path = folder / item["file"]
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    item["sha256"],
                    path.name,
                )

    def test_published_results(self):
        m = ROOT / "results/moscow"
        s = json.loads((m / "summary.json").read_text())
        with (m / "destinations.csv").open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), s["destinations"])
        self.assertEqual(
            sum(bool(p["route_to_approach_m"]) for p in rows), s["connected"]
        )
        for radius, n in s["radii"].items():
            self.assertEqual(sum(float(p["radius_m"]) <= int(radius) for p in rows), n)
        e = s["example"]
        self.assertAlmostEqual(
            e["to_barrier_m"] + e["from_barrier_m"], e["late_m"], delta=0.15
        )
        self.assertGreaterEqual(e["late_m"], e["before_m"])
        self.assertGreater(e["before_m"], e["after_m"])
        ss = json.loads((ROOT / "results/seattle/summary.json").read_text())
        self.assertEqual(ss["od"], ss["origins"] * len(ss["doors"]))
        self.assertEqual(ss["pairs_tested"], math.comb(ss["gates"]["missing"], 2))


if __name__ == "__main__":
    unittest.main()
