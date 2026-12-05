"""Prepare clipped non-OSM sources from the original downloaded files."""

import argparse
import csv
import gzip
import json
import math
from pathlib import Path
import pyarrow.dataset as ds
import pyarrow.compute as pc
from shapely import from_wkb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/moscow"
ORIGIN = (37.500928, 55.639864)
SX = 111320 * math.cos(math.radians(ORIGIN[1]))
SY = 111132


def distance(x, y):
    return math.hypot((x - ORIGIN[0]) * SX, (y - ORIGIN[1]) * SY)


def store(name, obj):
    buf = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    (OUT / (name + ".json.gz")).write_bytes(gzip.compress(buf, mtime=0))


def main(w):
    # The release STAC index returns this single partition for the 10 km circle.
    partition = w / "part-00014-7dfad6f5-bf36-5e3f-b949-220c653f97d4-c000.zstd.parquet"
    table = ds.dataset(str(partition), format="parquet")
    x = pc.field("bbox", "xmin")
    y = pc.field("bbox", "ymin")
    tab = table.to_table(
        filter=(x >= 37.340) & (x <= 37.662) & (y >= 55.549) & (y <= 55.731),
        columns=[
            "id",
            "geometry",
            "names",
            "taxonomy",
            "basic_category",
            "operating_status",
            "sources",
        ],
    )
    places = []
    for p in tab.to_pylist():
        pt = from_wkb(p["geometry"])
        if distance(pt.x, pt.y) > 10000:
            continue
        places.append(
            dict(
                id=p["id"],
                lon=round(pt.x, 7),
                lat=round(pt.y, 7),
                name=(p["names"] or {}).get("primary"),
                category=p["basic_category"],
                primary=(p["taxonomy"] or {}).get("primary"),
                status=p["operating_status"],
                sources=[
                    {
                        k: s.get(k)
                        for k in (
                            "dataset",
                            "license",
                            "record_id",
                            "update_time",
                            "confidence",
                        )
                    }
                    for s in p["sources"]
                ],
            )
        )
    store("overture", places)
    archive = []
    for n, cat in [
        ("503", "Медицина"),
        ("752", "Остановки"),
        ("624", "Метро и МЦД"),
        ("599", "Социальная помощь"),
    ]:
        if n in ("503", "752"):
            records = [
                (*f["geometry"]["coordinates"][:2], f["properties"])
                for f in json.loads((w / (n + ".geojson")).read_bytes())["features"]
                if f.get("geometry")
            ]
        else:
            records = []
            for p in csv.DictReader(
                (w / n / (n + ".csv")).open(encoding="utf-8-sig"), delimiter=";"
            ):
                try:
                    records.append(
                        (
                            float(p["LON"].replace(",", ".")),
                            float(p["LAT"].replace(",", ".")),
                            p,
                        )
                    )
                except (ValueError, TypeError):
                    continue
        for x, y, p in records:
            if distance(x, y) <= 10000:
                archive.append(
                    dict(
                        dataset=n,
                        id=str(
                            p.get("UIDNFTN")
                            or p.get("GLOBALID")
                            or p.get("CODE")
                            or p.get("OID")
                            or ""
                        ),
                        name=p.get("NAME") or p.get("STATION") or p.get("LABEL"),
                        lon=x,
                        lat=y,
                        category=cat,
                        address=p.get("ADDRESS"),
                        attribute=p.get("OPORNO_DVIG"),
                    )
                )
    store("mos-archive", archive)
    cells = []
    for line in (w / "pop10.xyz").read_text().splitlines():
        lon, lat, n = map(float, line.split())
        if n > 0 and distance(lon, lat) <= 10000:
            cells.append([round(lon, 7), round(lat, 7), round(n, 3)])
    store("ghsl", cells)
    print(len(places), len(archive), len(cells))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    main(parser.parse_args().source_directory)
