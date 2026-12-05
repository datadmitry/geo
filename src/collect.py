"""Refresh a compact First Hill snapshot. python src/collect.py [--cache DIRECTORY]."""

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/first-hill"
BOX = [-122.334, 47.602, -122.313, 47.617]
PS = "https://sidewalk-sea.cs.washington.edu/v3/api/"
CITY = "https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/"
GHSL = "https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-pop/r2023a/4326/3asec/2020/GHS_POP_E2020_GLOBE_R2023A_4326_3ss_V1_0.tif"
SERVICES = {
    "ramps": (
        CITY + "Curb_Ramps_CDL",
        "UNITID COMPKEY CURRENT_STATUS CONDITION INSTALL_DATE VERIFICATION_DATE UNITDESC ADA_COMPLIANT",
    ),
    "walks": (
        CITY + "Sidewalks_CDL",
        "UNITID CURRENT_STATUS CONDITION SW_WIDTH SURFTYPE",
    ),
    "crosswalks": (
        CITY + "Marked_Crosswalks_CDL",
        "UNITID CURRENT_STATUS UNITDESC MARKING_TYPE",
    ),
    "stairs": (CITY + "Stairways_CDL", "UNITID CURRENT_STATUS UNITDESC_SEG"),
    "stops": (
        "https://services.arcgis.com/Ej0PsM5Aw677QF1W/arcgis/rest/services/TRANSITSTOP_POINT_2648",
        "STOP_ID STOP_STATUS CURRENT_NEXT_CODE ON_STREET_NAME CF_CROSS_STREETNAME",
    ),
    "blocks": (
        "https://services.arcgis.com/bCYnGqM4FMTBSjd1/ArcGIS/rest/services/saep_block20",
        "GEOID20 INTPTLAT INTPTLON PL_Pop2020 POP2026",
    ),
}
LAYERS = {
    "regions": (
        "regions",
        "region_id name audited_distance_m outdated_distance_m last_label_date",
    ),
    "clusters": (
        "labelClusters?bbox=-122.334,47.602,-122.313,47.617",
        "label_cluster_id label_type region_id agree_count disagree_count unsure_count avg_image_capture_date avg_label_date cluster_size street_edge_id",
    ),
    "places": ("places?regionId=37", "place_id name category osm_type osm_id source"),
    "streets": (
        "streets?regionId=37",
        "street_edge_id osm_way_id mean_grade max_grade grade_quality dem_source outdated",
    ),
    "closures": (
        "sidewalkPresence?bbox=-122.334,47.602,-122.313,47.617",
        "street_edge_id region_id street_side presence presence_basis no_sidewalk_label_count",
    ),
}
OSM_KEYS = set(
    "highway footway crossing crossing:markings railway sidewalk kerb barrier access foot wheelchair entrance building amenity shop healthcare name public_transport incline ramp:wheelchair level indoor surface smoothness area conveying".split()
)


def fetch(url, file):
    if file.exists():
        return file.read_bytes()
    for attempt in range(3):
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": "geo-first-hill/1.0 (github.com/datadmitry/geo)"
                },
            )
            with urlopen(req, timeout=60) as response:
                data = response.read()
            file.write_bytes(data)
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def bbox_text(coords):
    return ",".join(str(round(x, 6)) for x in coords)


def pack(output, name, obj, sources, count):
    data = json.dumps(
        obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    file = output / (name + ".json.gz")
    file.write_bytes(gzip.compress(data, mtime=0))
    return {
        "file": file.name,
        "records": count,
        "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        "urls": sources,
    }


def read_geo(cache, name, url, fields):
    data = json.loads(fetch(url, cache / name))
    if (
        data.get("type") != "FeatureCollection"
        or data.get("exceededTransferLimit")
        or data.get("properties", {}).get("exceededTransferLimit")
    ):
        raise ValueError(f"Incomplete layer: {name}")
    features = []
    for f in data["features"]:
        p = f["properties"]
        if name == "regions" and p["region_id"] != 37:
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": f["geometry"],
                "properties": {k: p.get(k) for k in fields.split()},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def read_osm(cache):
    nodes, ways, urls = {}, {}, []
    for ix in range(3):
        for iy in range(3):
            west, south = BOX[0] + ix * 0.007, BOX[1] + iy * 0.005
            url = "https://api.openstreetmap.org/api/0.6/map?bbox=" + bbox_text(
                [west, south, west + 0.007, south + 0.005]
            )
            urls.append(url)
            for e in ET.fromstring(fetch(url, cache / f"osm{ix}{iy}.xml")):
                if e.tag not in ("node", "way"):
                    continue
                key = e.attrib["id"]
                tags = {
                    t.get("k"): t.get("v")
                    for t in e.findall("tag")
                    if t.get("k") in OSM_KEYS
                }
                if e.tag == "node":
                    nodes[key] = [float(e.get("lon")), float(e.get("lat")), tags]
                elif "highway" in tags or "building" in tags or "amenity" in tags:
                    ways[key] = [[n.get("ref") for n in e.findall("nd")], tags]
    return {"nodes": nodes, "ways": ways}, urls


def census_grid(cache):
    file = cache / "population.xyz"
    if not file.exists():
        subprocess.run(
            [
                "gdal_translate",
                "-q",
                "--config",
                "GDAL_DISABLE_READDIR_ON_OPEN",
                "EMPTY_DIR",
                "-projwin",
                str(BOX[0]),
                str(BOX[3]),
                str(BOX[2]),
                str(BOX[1]),
                "-of",
                "XYZ",
                "/vsicurl/" + GHSL,
                str(file),
            ],
            check=True,
        )
    return [
        [float(v) for v in row.split()]
        for row in file.read_text().splitlines()
        if row.strip()
    ]


def collect(cache, output):
    jobs = {}
    for name, (base, fields) in SERVICES.items():
        query = urlencode(
            {
                "f": "geojson",
                "where": "1=1",
                "geometry": bbox_text(BOX),
                "geometryType": "esriGeometryEnvelope",
                "inSR": 4326,
                "outSR": 4326,
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": fields.replace(" ", ","),
            }
        )
        jobs[name] = (base + "/FeatureServer/0/query?" + query, fields)
    jobs.update({k: (PS + path, fields) for k, (path, fields) in LAYERS.items()})
    result = {}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        futures = {k: pool.submit(read_geo, cache, k, *v) for k, v in jobs.items()}
        for name, f in futures.items():
            obj = f.result()
            result[name] = pack(
                output, name, obj, [jobs[name][0]], len(obj["features"])
            )
    osm, urls = read_osm(cache)
    result["osm"] = pack(output, "osm", osm, urls, len(osm["nodes"]) + len(osm["ways"]))
    grid = census_grid(cache)
    result["ghsl"] = pack(output, "ghsl", grid, [GHSL], len(grid))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, help="Optional directory for unchanged source responses"
    )
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory(
        dir=OUT
    ) as staging:
        cache = args.cache or Path(source)
        cache.mkdir(parents=True, exist_ok=True)
        stage = Path(staging)
        manifest = {
            "retrieved": dt.datetime.now(dt.timezone.utc).date().isoformat(),
            "region": "Project Sidewalk 37 · First Hill",
            "buffer_bbox_wsen": BOX,
            "layers": collect(cache, stage),
        }
        for path in stage.iterdir():
            path.replace(OUT / path.name)
        (OUT / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        )
