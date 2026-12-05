"""Recollect the published Moscow releases into a local cache; normalize the project area."""

import argparse
import shutil
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

from prepare_moscow import main as prepare, OUT

OSM = "https://download.geofabrik.de/russia/central-fed-district/central-fed-district-261204.osm.pbf"
PLACES = (
    "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/release/"
    "2026-11-18.0/theme=places/type=place/"
    "part-00014-7dfad6f5-bf36-5e3f-b949-220c653f97d4-c000.zstd.parquet"
)
GHSL = (
    "https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-pop/r2023a/4326/3asec/2020/"
    "GHS_POP_E2020_GLOBE_R2023A_4326_3ss_V1_0.tif"
)
ARCHIVE = "https://gis-lab.info/data/mos.ru/"
ARCHIVE_IDS = {"503": "shp", "752": "shp", "624": "norm", "599": "norm"}


def fetch(url, dest):
    if dest.exists():
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = Request(url, headers={"User-Agent": "geo-accessibility-research/1.0"})
    with urlopen(req, timeout=120) as source, tmp.open("wb") as out:
        shutil.copyfileobj(source, out)
    tmp.replace(dest)


def refresh(cache):
    import py7zr

    cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    regional = cache / "central-261204.pbf"
    fetch(OSM, regional)
    subprocess.run(
        [
            "osmium",
            "extract",
            "-b",
            "37.319,55.537,37.683,55.742",
            "-s",
            "complete_ways",
            str(regional),
            "-o",
            str(OUT / "network.osm.pbf"),
            "--overwrite",
        ],
        check=True,
    )
    fetch(PLACES, cache / PLACES.rsplit("/", 1)[1])
    for ident, kind in ARCHIVE_IDS.items():
        name = f"{ident}_{kind}.7z"
        archive = cache / name
        fetch(ARCHIVE + name, archive)
        folder = cache / (ident + "shp" if kind == "shp" else ident)
        with py7zr.SevenZipFile(archive) as source:
            source.extractall(path=folder)
        if kind == "shp":
            subprocess.run(
                [
                    "ogr2ogr",
                    "-overwrite",
                    "-t_srs",
                    "EPSG:4326",
                    "-f",
                    "GeoJSON",
                    str(cache / (ident + ".geojson")),
                    str(folder / (ident + ".shp")),
                ],
                check=True,
            )
    subprocess.run(
        [
            "gdal_translate",
            "-q",
            "--config",
            "GDAL_DISABLE_READDIR_ON_OPEN",
            "EMPTY_DIR",
            "-projwin",
            "37.340",
            "55.731",
            "37.662",
            "55.549",
            "-of",
            "XYZ",
            "/vsicurl/" + GHSL,
            str(cache / "pop10.xyz"),
        ],
        check=True,
    )
    prepare(cache)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    refresh(parser.parse_args().cache)
