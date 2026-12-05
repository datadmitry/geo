import gzip
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from metro import accessible_entrance, crosscheck


class SourceChecks(unittest.TestCase):
    def test_only_entrances_suitable_for_entry(self):
        self.assertTrue(accessible_entrance({"wheelchair": "yes"}))
        for tags in [
            {"entrance": "exit"},
            {"access": "private"},
            {"entrance": "emergency"},
            {"wheelchair": "limited"},
        ]:
            self.assertFalse(accessible_entrance({"wheelchair": "yes", **tags}))

    def test_ambiguous_interchange_crosscheck(self):
        data = {
            "stations": [
                dict(id="n1", name="Общая", p=[0, 0], lines=["1"]),
                dict(id="n2", name="Общая", p=[1, 0], lines=["1"]),
                dict(id="n3", name="Река", p=[2, 2], lines=["8А"]),
            ]
        }
        ref = [
            dict(id="a", name="Общая", lat=0, lon=0, line="1"),
            dict(id="b", name="Река ", lat=1, lon=2, line="8"),
        ]
        self.assertEqual(crosscheck(data, ref, lambda x, y: [x, y]), 1)
        self.assertNotIn("crosscheck", data["stations"][0])
        self.assertEqual(data["stations"][2]["crosscheck"]["metres"], 1)

    def test_additional_source_snapshot(self):
        folder = ROOT / "data/moscow"
        for s in json.loads((folder / "additional-sources.json").read_text())[
            "sources"
        ]:
            p = folder / s["file"]
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), s["sha256"])
        model = json.load(gzip.open(folder / "surface.json.gz"))
        self.assertEqual(len(model["values"]), model["size"] ** 2)
        self.assertLess(model["min"], model["max"])
