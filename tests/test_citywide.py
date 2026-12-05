"""Coverage checks for the citywide snapshot, including the two different boundaries."""

import csv
import hashlib
import json
from pathlib import Path
import unittest
import zipfile

from shapely.geometry import Point, shape

DATA = Path(__file__).resolve().parents[1] / "data/moscow-city"


class CitywideTests(unittest.TestCase):
    def test_ring_and_network(self):
        ring = shape(json.loads((DATA / "mkad.geojson").read_text())["geometry"])
        self.assertTrue(ring.is_valid and ring.contains(Point(37.6175, 55.752)))
        features = json.loads((DATA / "stations.geojson").read_text())["features"]
        metro = [f for f in features if f["properties"]["mode"] == "metro"]
        self.assertEqual(len(metro), 278)
        self.assertEqual(
            len({n for f in metro for n in f["properties"]["osm_station_nodes"]}), 278
        )
        self.assertEqual(sum(f["properties"]["outside_mkad"] for f in metro), 37)
        for f in features:
            self.assertEqual(
                f["properties"]["outside_mkad"], not ring.covers(shape(f["geometry"]))
            )
        outside = {
            f["properties"]["name"] for f in metro if f["properties"]["outside_mkad"]
        }
        self.assertTrue(
            {"Аэропорт Внуково", "Котельники", "Пятницкое шоссе"} <= outside
        )
        self.assertEqual(len([s for s in metro if s["properties"]["line"] == "17"]), 5)
        with (DATA / "stations.csv").open(encoding="utf-8-sig", newline="") as src:
            self.assertEqual(len(list(csv.DictReader(src))), len(features))

    def test_archives_and_references(self):
        manifest = json.loads((DATA / "manifest.json").read_text())
        for name, expected in manifest["files"].items():
            with (DATA / name).open("rb") as src:
                self.assertEqual(
                    hashlib.file_digest(src, "sha256").hexdigest(),
                    expected["sha256"],
                    name,
                )
        with zipfile.ZipFile(DATA / "transport.zip") as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertEqual(
                bundle.read("stations.geojson"),
                (DATA / "stations.geojson").read_bytes(),
            )
        doors = {
            f["properties"]["osm_node"]
            for f in json.loads((DATA / "entrances.geojson").read_text())["features"]
        }
        stations = json.loads((DATA / "stations.geojson").read_text())["features"]
        for s in stations:
            self.assertTrue(set(s["properties"]["entrance_ids"]) <= doors)
