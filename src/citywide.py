"""Reproduce the MKAD extract and Moscow rail atlas from one Geofabrik snapshot."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import zipfile
from urllib.request import urlopen

import osmium
from shapely.geometry import LineString, Point, Polygon, mapping
from shapely.ops import polygonize
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/moscow-city"
SOURCE = "https://download.geofabrik.de/russia/central-fed-district/central-fed-district-261204.osm.pbf"
STAMP = "2026-12-04T21:21:30Z"
RING = 2094222
MX = 111320 * math.cos(math.radians(55.75))
MY = 111132


def run(cmd):
    subprocess.run([str(x) for x in cmd], check=True)


def save(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def feature(geom, props):
    return {"type": "Feature", "geometry": geom, "properties": props}


def fc(features):
    return {"type": "FeatureCollection", "features": features}


def pair(p):
    return [round(float(p[0]), 7), round(float(p[1]), 7)]


def line_family(ref):
    return {"4А": "4", "4A": "4", "D4А": "D4", "D4A": "D4"}.get(ref, ref)


def railway_routes(path):
    selected = {}
    for o in osmium.FileProcessor(path):
        t = o.tags
        kind = t.get("route")
        network = t.get("network")
        if kind == "subway" and network == "Московский метрополитен":
            mode = "metro"
        elif (
            kind == "train"
            and network == "Московский метрополитен"
            and t.get("ref") == "14"
        ):
            mode = "mcc"
        elif kind == "train" and network == "МЦД":
            mode = "mcd"
        else:
            continue
        ref = t["ref"]
        selected[o.id] = dict(
            mode=mode,
            line=line_family(ref),
            ref=ref,
            name=t.get("name", ""),
            colour=t.get("colour", "#476778"),
            members=[(m.type, m.ref, m.role) for m in o.members],
        )
    return selected


def make_ring(path):
    lines = []
    for o in osmium.FileProcessor(path).with_locations():
        if o.is_way() and o.tags.get("highway") in {"motorway", "trunk"}:
            lines.append(LineString([(n.lon, n.lat) for n in o.nodes]))
    rings = [Polygon(p.exterior) for p in polygonize(lines)]
    ring = max(rings, key=lambda p: p.area)
    km2 = ring.area * MX * MY / 1e6
    if (
        not ring.is_valid
        or not 840 < km2 < 920
        or not ring.contains(Point(37.6175, 55.752))
    ):
        raise ValueError(f"Unclosed or incorrect MKAD perimeter: {km2:g} km²")
    return ring


def rail_catalog(routes, railway_file, inventory, ring):
    nodes, tracks = {}, {}
    stop_ids = {
        i
        for route in routes.values()
        for typ, i, role in route["members"]
        if typ == "n" and role.startswith("stop")
    }
    track_ids = {
        i
        for route in routes.values()
        for typ, i, role in route["members"]
        if typ == "w" and not role.startswith(("stop", "platform"))
    }
    for obj in osmium.FileProcessor(railway_file).with_locations():
        if obj.is_node() and obj.id in stop_ids:
            nodes[obj.id] = (dict(obj.tags), [obj.lon, obj.lat])
        elif obj.is_way() and obj.id in track_ids:
            tracks[obj.id] = [[n.lon, n.lat] for n in obj.nodes]
    if stop_ids != nodes.keys() or track_ids != tracks.keys():
        raise ValueError("Missing route members in the regional extract")
    stations, doors, areas = {}, {}, {}
    area_for = defaultdict(list)
    for o in osmium.FileProcessor(inventory):
        if o.is_node():
            t = dict(o.tags)
            item = (t, [o.lon, o.lat])
            if t.get("railway") == "subway_entrance":
                doors[o.id] = item
            else:
                stations[o.id] = item
        elif o.is_relation():
            members = {m.ref for m in o.members if m.type == "n"}
            for stop in members & stop_ids:
                area_for[stop].append(o.id)
            areas[o.id] = (
                o.tags.get("name", ""),
                members & stations.keys(),
                members & doors.keys(),
            )
    groups = {}
    lines = {}
    stops_by_route = {}
    used_tracks = defaultdict(set)
    for rid, route in routes.items():
        key = route["line"]
        meta = lines.setdefault(
            key,
            dict(
                mode=route["mode"],
                line=key,
                name=route["name"].split(":")[0].split(" (")[0],
                colour=route["colour"],
                relations=[],
            ),
        )
        meta["relations"].append(rid)
        stops = []
        for typ, s, role in route["members"]:
            if (
                typ == "w"
                and s in track_ids
                and not role.startswith(("stop", "platform"))
            ):
                used_tracks[s].add(key)
            if typ != "n" or not role.startswith("stop"):
                continue
            tags, coords = nodes[s]
            relevant = area_for[s]
            candidates = set().union(*(areas[a][1] for a in relevant))
            candidates = {
                n
                for n in candidates
                if (stations[n][0].get("station") == "subway")
                == (route["mode"] == "metro")
            }
            # Opposite tracks can have different stop IDs. A named line stop is the counting unit.
            names = {areas[a][0] for a in relevant if areas[a][0]}
            name = tags.get("name:ru") or tags.get("name")
            if not name and len(names) == 1:
                name = next(iter(names))
            if not name:
                known = {
                    stations[n][0].get("name")
                    for n in candidates
                    if stations[n][0].get("name")
                }
                if len(known) == 1:
                    name = next(iter(known))
            if not name:
                raise ValueError(
                    f"Unnamed stop n{s} in route {rid}; inspect stop_area membership"
                )
            norm = " ".join(name.casefold().replace("ё", "е").split())
            g = groups.setdefault(
                (key, norm),
                dict(name=name, stops=set(), stations=set(), doors=set(), areas=set()),
            )
            g["stops"].add(s)
            g["areas"].update(relevant)
            g["stations"].update(candidates)
            g["doors"].update(set().union(*(areas[a][2] for a in relevant)))
            stops.append(name)
        stops_by_route[str(rid)] = dict(
            line=key, ref=route["ref"], name=route["name"], stops=stops
        )
    features = []
    associations = defaultdict(set)
    for (line, _), g in sorted(groups.items()):
        stopids = sorted(g["stops"])
        coords = [nodes[n][1] for n in stopids]
        # Use the centroid of the two train stopping positions, including junction platforms.
        c = pair([sum(v[k] for v in coords) / len(coords) for k in (0, 1)])
        for d in g["doors"]:
            associations[d].add((line, g["name"]))
        wc = sorted(
            {
                stations[n][0]["wheelchair"]
                for n in g["stations"]
                if "wheelchair" in stations[n][0]
            }
        )
        props = dict(
            line=line,
            mode=lines[line]["mode"],
            name=g["name"],
            outside_mkad=not ring.covers(Point(c)),
            osm_stop_nodes=stopids,
            osm_station_nodes=sorted(g["stations"]),
            osm_stop_areas=sorted(g["areas"]),
            entrance_ids=sorted(g["doors"]),
            wheelchair_station_tags=wc,
        )
        features.append(feature({"type": "Point", "coordinates": c}, props))
    metro_points = [
        f["geometry"]["coordinates"]
        for f in features
        if f["properties"]["mode"] == "metro"
    ]
    tree = cKDTree([(p[0] * MX, p[1] * MY) for p in metro_points])
    entry_features = []
    for n, (tags, c) in sorted(doors.items()):
        # Keep separately mapped unassigned doors near the network without guessing their station.
        if n not in associations and tree.query((c[0] * MX, c[1] * MY))[0] > 700:
            continue
        entry_features.append(
            feature(
                dict(type="Point", coordinates=c),
                dict(
                    osm_node=n,
                    ref=tags.get("ref", ""),
                    name=tags.get("name", ""),
                    stations=sorted(associations[n]),
                    wheelchair=tags.get("wheelchair", ""),
                    entrance=tags.get("entrance", ""),
                    access=tags.get("access", ""),
                    outside_mkad=not ring.covers(Point(c)),
                ),
            )
        )
    track_features = [
        feature(
            dict(type="LineString", coordinates=tracks[n]),
            dict(osm_way=n, lines=sorted(used_tracks[n])),
        )
        for n in sorted(used_tracks)
    ]
    return fc(features), fc(entry_features), fc(track_features), lines, stops_by_route


def extract(regional, cache, osm):
    cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    tags = cache / "routes.opl"
    run(
        [
            osm,
            "tags-filter",
            "-R",
            "-f",
            "opl",
            regional,
            "r/route=subway,train",
            "-o",
            tags,
            "--overwrite",
        ]
    )
    routes = railway_routes(tags)
    ids = cache / "rail.ids"
    ids.write_text("".join(f"r{i}\n" for i in sorted(routes)))
    ring_file = cache / "ring.osm.pbf"
    run([osm, "getid", "-r", regional, "r" + str(RING), "-o", ring_file, "--overwrite"])
    ring = make_ring(ring_file)
    boundary = OUT / "mkad.geojson"
    save(
        boundary,
        feature(
            mapping(ring),
            {"osm_relation": RING, "boundary": "outer carriageway centreline"},
        ),
    )
    run(
        [
            osm,
            "extract",
            "-s",
            "complete_ways",
            "-p",
            boundary,
            regional,
            "-o",
            OUT / "inside-mkad.osm.pbf",
            "--overwrite",
        ]
    )
    run(
        [
            osm,
            "getid",
            "-r",
            "-i",
            ids,
            regional,
            "-o",
            OUT / "moscow-rail.osm.pbf",
            "--overwrite",
        ]
    )
    inventory = cache / "inventory.osm.pbf"
    run(
        [
            osm,
            "tags-filter",
            "-R",
            regional,
            "n/railway=station,halt,subway_entrance",
            "r/public_transport=stop_area",
            "-o",
            inventory,
            "--overwrite",
        ]
    )
    return routes, ring, inventory


def map_xy(coord):
    lon, lat = coord
    return [
        round((lon - 37.500928) * 111320 * math.cos(math.radians(55.639864))),
        round((lat - 55.639864) * MY),
    ]


def backdrop(city):
    classes = {
        "motorway": "artery",
        "trunk": "artery",
        "primary": "artery",
        "secondary": "street",
        "tertiary": "street",
        "residential": "local",
    }
    layers = defaultdict(list)
    for o in (
        osmium.FileProcessor(city)
        .with_locations()
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
    ):
        tags = o.tags
        kind = classes.get(tags.get("highway", ""))
        if tags.get("waterway") in {"river", "canal"}:
            kind = "water"
        if not kind or (kind == "local" and not tags.get("name")) or len(o.nodes) < 2:
            continue
        coords = [map_xy((n.lon, n.lat)) for n in o.nodes]
        geom = LineString(coords)
        if geom.length >= (30 if kind == "local" else 10):
            layers[kind].append(geom.simplify(7).coords[:])
    return layers


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive_transport():
    files = [
        "mkad.geojson",
        "stations.geojson",
        "entrances.geojson",
        "tracks.geojson",
        "stations.csv",
        "lines.json",
        "routes.json",
        "moscow-rail.osm.pbf",
    ]
    with zipfile.ZipFile(OUT / "transport.zip", "w") as archive:
        for name, source in [(name, OUT / name) for name in files] + [
            ("ODbL-1.0.txt", ROOT / "data/licenses/ODbL-1.0.txt"),
            ("README.md", OUT / "README.md"),
        ]:
            item = zipfile.ZipInfo(name, date_time=(2026, 12, 5, 0, 0, 0))
            archive.writestr(
                item, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )


def finish(routes, ring, inventory, osm):
    import csv

    city = OUT / "inside-mkad.osm.pbf"
    rail = OUT / "moscow-rail.osm.pbf"
    stations, doors, tracks, lines, route_order = rail_catalog(
        routes, rail, inventory, ring
    )
    for name, obj in (("stations", stations), ("entrances", doors), ("tracks", tracks)):
        save(OUT / (name + ".geojson"), obj)
    save(OUT / "lines.json", lines)
    save(OUT / "routes.json", route_order)
    with (OUT / "stations.csv").open("w", encoding="utf-8-sig", newline="") as out:
        wr = csv.writer(out, lineterminator="\n")
        wr.writerow(
            [
                "Вид транспорта",
                "Линия",
                "Станция",
                "Широта",
                "Долгота",
                "Вне МКАД",
                "Число связанных входов/выходов OSM",
            ]
        )
        for f in stations["features"]:
            p = f["properties"]
            x, y = f["geometry"]["coordinates"]
            wr.writerow(
                [
                    {"metro": "Метро", "mcc": "МЦК", "mcd": "МЦД"}[p["mode"]],
                    p["line"],
                    p["name"],
                    y,
                    x,
                    "да" if p["outside_mkad"] else "нет",
                    len(p["entrance_ids"]),
                ]
            )
    pts = stations["features"]
    catalog = {
        m: dict(
            lines=sum(v["mode"] == m for v in lines.values()),
            stations=sum(f["properties"]["mode"] == m for f in pts),
            outside=sum(
                f["properties"]["mode"] == m and f["properties"]["outside_mkad"]
                for f in pts
            ),
        )
        for m in ("metro", "mcc", "mcd")
    }
    root_nodes = {
        s
        for f in pts
        if f["properties"]["mode"] == "metro"
        for s in f["properties"]["osm_station_nodes"]
    }
    region_nodes = {
        o.id
        for o in osmium.FileProcessor(inventory)
        if o.is_node() and o.tags.get("station") == "subway"
    }
    misses = sorted(region_nodes - root_nodes)
    if misses:
        raise ValueError(
            f"Unmatched metro station nodes in the regional snapshot: {misses}"
        )
    carto = dict(
        ring=[map_xy(c) for c in ring.exterior.coords],
        base=backdrop(city),
        lines=lines,
        stations=[
            dict(p=map_xy(f["geometry"]["coordinates"]), **f["properties"]) for f in pts
        ],
        entrances=[
            dict(p=map_xy(f["geometry"]["coordinates"]), **f["properties"])
            for f in doors["features"]
        ],
        tracks=[
            [
                f["properties"]["lines"],
                [map_xy(c) for c in f["geometry"]["coordinates"]],
            ]
            for f in tracks["features"]
        ],
    )
    packed = json.dumps(carto, ensure_ascii=False, separators=(",", ":")).encode()
    (OUT / "atlas.json.gz").write_bytes(gzip.compress(packed, mtime=0))
    stats = {}
    for p in (city, rail):
        info = json.loads(subprocess.check_output([osm, "fileinfo", "-e", "-j", p]))
        stats[p.name] = info["data"]["count"]
    archive_transport()
    names = [
        "transport.zip",
        "inside-mkad.osm.pbf",
        "moscow-rail.osm.pbf",
        "mkad.geojson",
        "stations.geojson",
        "entrances.geojson",
        "tracks.geojson",
        "stations.csv",
        "lines.json",
        "routes.json",
        "atlas.json.gz",
    ]
    manifest = dict(
        source=SOURCE,
        source_timestamp_utc=STAMP,
        license="ODbL-1.0",
        attribution="© OpenStreetMap contributors",
        mkad_relation=RING,
        bbox_wsen=list(ring.bounds),
        area_approx_km2=round(ring.area * MX * MY / 1e6, 1),
        osm_objects=stats,
        network=catalog,
        matched_subway_station_nodes=len(root_nodes),
        unmatched_subway_station_nodes=misses,
        route_relations=len(routes),
        track_ways=len(tracks["features"]),
        entrance_nodes=len(doors["features"]),
        unassigned_entrance_nodes=sum(
            not f["properties"]["stations"] for f in doors["features"]
        ),
        files={
            n: dict(bytes=(OUT / n).stat().st_size, sha256=digest(OUT / n))
            for n in names
        },
    )
    save(OUT / "manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument(
        "--regional", type=Path, help="Local copy of the dated Geofabrik download"
    )
    parser.add_argument("--osmium", default="osmium")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    regional = args.regional or args.cache / "central-261204.pbf"
    if not regional.exists():
        if args.regional:
            parser.error("The specified regional file does not exist")
        tmp = regional.with_suffix(".part")
        with urlopen(SOURCE, timeout=180) as src, tmp.open("wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(regional)
    seen = subprocess.check_output(
        [
            args.osmium,
            "fileinfo",
            "-g",
            "header.option.osmosis_replication_timestamp",
            regional,
        ],
        text=True,
    ).strip()
    if seen != STAMP:
        raise ValueError(f"Expected {STAMP}, got {seen}")
    routes, ring, inventory = extract(regional, args.cache, args.osmium)
    print(finish(routes, ring, inventory, args.osmium)["network"])


if __name__ == "__main__":
    main()
