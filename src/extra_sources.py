"""Reproduce the 100 m surface grid and the Moscow Metro coordinate cross-check."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
from urllib.request import urlopen
import zipfile

from moscow import DATA, LON, LAT, SX, SY, R, xy

TILE = "Copernicus_DSM_COG_10_N55_00_E037_00_DEM"
TERRAIN = "https://copernicus-dem-30m.s3.amazonaws.com/" + TILE + "/" + TILE + ".tif"
KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/samoilovmikhail/moscow-metro-stations?datasetVersionNumber=9"
NOTICE = "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved."


def save(name, data):
    p = DATA / (name + ".json.gz")
    p.write_bytes(
        gzip.compress(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
            mtime=0,
        )
    )
    return hashlib.sha256(p.read_bytes()).hexdigest()


def prepare(cache):
    cache.mkdir(parents=True, exist_ok=True)
    for name, url in [("terrain.tif", TERRAIN), ("kaggle.zip", KAGGLE)]:
        path = cache / name
        if not path.exists():
            with urlopen(url, timeout=90) as r:
                path.write_bytes(r.read())
    # North-up local 100 m cells. Average the original ~30 m DSM pixels.
    bbox = (LON - R / SX, LAT - R / SY, LON + R / SX, LAT + R / SY)
    raster = cache / "surface100.tif"
    subprocess.run(
        [
            "gdalwarp",
            "-q",
            "-overwrite",
            "-te",
            *map(str, bbox),
            "-ts",
            "200",
            "200",
            "-r",
            "average",
            "-t_srs",
            "EPSG:4326",
            str(cache / "terrain.tif"),
            str(raster),
        ],
        check=True,
    )
    xyz = subprocess.check_output(
        ["gdal_translate", "-q", "-of", "XYZ", str(raster), "/vsistdout/"], text=True
    )
    cells = []
    for row in xyz.splitlines():
        x, y, h = map(float, row.split())
        cells.append(
            round(h)
            if math.hypot(*xy(x, y)) <= R and math.isfinite(h) and h > -1000
            else None
        )
    if len(cells) != 40000:
        raise ValueError("Unexpected elevation grid")
    vals = [h for h in cells if h is not None]
    terrain = dict(
        values=cells, size=200, step=100, min=min(vals), max=max(vals), notice=NOTICE
    )
    sha = save("surface", terrain)
    stations = []
    with zipfile.ZipFile(cache / "kaggle.zip") as archive:
        rows = csv.DictReader(
            io.TextIOWrapper(archive.open("metro_stations.csv"), encoding="utf-8-sig")
        )
        for r in rows:
            x, y = map(float, (r["Lon"], r["Lat"]))
            if math.hypot(*xy(x, y)) <= R + 350:
                stations.append(
                    dict(
                        id=r["Station_index"],
                        name=r["Russian_name"].strip(),
                        line=r["Line"],
                        lon=x,
                        lat=y,
                    )
                )
    ksha = save("metro-crosscheck", stations)
    # Separate manifest because these are optional additional publishers with their own terms.
    manifest = dict(
        checked="2026-12-05",
        sources=[
            dict(
                file="surface.json.gz",
                url=TERRAIN,
                source_sha256=hashlib.sha256(
                    (cache / "terrain.tif").read_bytes()
                ).hexdigest(),
                sha256=sha,
                records=len(vals),
                units="metres",
                notice=NOTICE,
            ),
            dict(
                file="metro-crosscheck.json.gz",
                url=KAGGLE,
                source_sha256=hashlib.sha256(
                    (cache / "kaggle.zip").read_bytes()
                ).hexdigest(),
                sha256=ksha,
                records=len(stations),
                license="Apache-2.0 according to dataset metadata",
                release="2026-07-24",
            ),
        ],
    )
    (DATA / "additional-sources.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    prepare(parser.parse_args().cache)
