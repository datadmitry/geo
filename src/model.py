"""Build the walk network and match the observations to individual crossing ends."""

from collections import defaultdict, Counter
import gzip
import json
import math
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/first-hill"
WEST, SOUTH, EAST, NORTH = -122.334, 47.602, -122.313, 47.617
SX, SY = 111320 * math.cos(math.radians(47.61)), 111132
ALLOW = {"footway", "pedestrian", "path", "living_street"}
DENY = {"private", "no", "customers", "permit"}
POSITIVE = {"lowered", "flush", "no", "lowered;flush"}


def layer(name):
    with gzip.open(DATA / (name + ".json.gz"), "rt") as file:
        return json.load(file)


def features(name):
    return layer(name)["features"]


def xy(point):
    return [round((point[0] - WEST) * SX, 2), round((point[1] - SOUTH) * SY, 2)]


def inside(p, ring):
    """Odd-even rule for one closed ring, same coordinate system as p."""
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            hit = not hit
    return hit


def lines(geom):
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return geom["coordinates"]
    return []


def graph(osm):
    nodes = osm["nodes"]
    edges = {}
    types = defaultdict(set)
    blocks = []
    roads = []
    for refs, t in osm["ways"].values():
        coords = [xy(nodes[k]) for k in refs if k in nodes]
        if len(coords) < 2:
            continue
        if t.get("building") and len(coords) >= 4:
            blocks.append(coords)
        hw = t.get("highway")
        if hw in {
            "primary",
            "secondary",
            "tertiary",
            "residential",
            "motorway",
            "unclassified",
        }:
            roads.append([coords, t.get("name", ""), hw])
        if (
            hw not in ALLOW
            or t.get("foot", t.get("access")) in DENY
            or t.get("wheelchair") == "no"
            or t.get("indoor") == "yes"
            or t.get("area") == "yes"
            or t.get("footway") == "traffic_island"
        ):
            continue
        kind = "cross" if t.get("footway") == "crossing" else "walk"
        for a, b in zip(refs, refs[1:]):
            if a == b or a not in nodes or b not in nodes:
                continue
            if any(
                not (WEST <= nodes[k][0] <= EAST and SOUTH <= nodes[k][1] <= NORTH)
                for k in (a, b)
            ):
                continue
            if any(
                nodes[k][2].get("access") in DENY
                or nodes[k][2].get("barrier") in {"turnstile", "stile", "wall", "fence"}
                for k in (a, b)
            ):
                continue
            key = tuple(sorted((a, b)))
            edges[key] = kind
            types[a].add(kind)
            types[b].add(kind)
    keys = sorted(types, key=int)
    indices = {k: i for i, k in enumerate(keys)}
    pts = [xy(nodes[k]) for k in keys]
    gates = [
        k
        for k in keys
        if "cross" in types[k]
        and (
            "walk" in types[k]
            or nodes[k][2].get("barrier") == "kerb"
            or "kerb" in nodes[k][2]
        )
    ]
    ei = {k: i for i, k in enumerate(gates)}
    network = []
    for (a, b), kind in edges.items():
        i, j = indices[a], indices[b]
        length = round(math.dist(pts[i], pts[j]), 2)
        if length > 0:
            network.append(
                [
                    i,
                    j,
                    length,
                    ei.get(a, -1) if kind == "cross" else -1,
                    ei.get(b, -1) if kind == "cross" else -1,
                    kind == "cross",
                ]
            )
    return keys, indices, pts, gates, network, blocks, roads


def fuse(gates, indices, pts, nodes, ring):
    pos = [pts[indices[k]] for k in gates]
    tree = cKDTree(pos)
    ev = [[] for _ in gates]
    unmatched = []
    overlays = defaultdict(list)

    def attach(coord, kind, source, ref, date, limit):
        dist, idx = tree.query(coord, k=2)
        if dist[0] <= limit and dist[1] - dist[0] >= 2:
            ev[idx[0]].append(
                dict(kind=kind, source=source, id=ref, date=date, m=round(dist[0], 1))
            )
            return True
        return False

    for f in features("ramps"):
        p = f["properties"]
        if p["CURRENT_STATUS"] != "INSVC":
            continue
        v = xy(f["geometry"]["coordinates"])
        date = p.get("VERIFICATION_DATE") or p.get("INSTALL_DATE")
        if date:
            from datetime import datetime, timezone

            date = datetime.fromtimestamp(date / 1000, timezone.utc).date().isoformat()
        attach(v, "yes", "SDOT", p["UNITID"], date, 5)
        overlays["ramps"].append(v)
    for f in features("clusters"):
        p = f["properties"]
        v = xy(f["geometry"]["coordinates"])
        kind = p["label_type"]
        if kind in {"NoCurbRamp", "CurbRamp"}:
            ok = False
            if p["disagree_count"] == 0 or p["agree_count"] > p["disagree_count"]:
                ok = attach(
                    v,
                    "no" if kind == "NoCurbRamp" else "yes",
                    "Project Sidewalk",
                    p["label_cluster_id"],
                    (p["avg_image_capture_date"] or "")[:10],
                    8,
                )
            if kind == "NoCurbRamp" and inside(v, ring):
                overlays["missing"].append(v)
                if not ok:
                    unmatched.append(p["label_cluster_id"])
    result = []
    for i, k in enumerate(gates):
        t = nodes[k][2]
        kerb = t.get("kerb", "")
        kind = (
            "no"
            if kerb == "raised" or t.get("wheelchair") == "no"
            else "yes" if kerb in POSITIVE else None
        )
        if kind:
            ev[i].insert(0, dict(kind=kind, source="OSM", id=k, date=None, m=0))
        votes = {item["kind"] for item in ev[i]}
        state = {
            frozenset({"yes"}): "present",
            frozenset({"no"}): "missing",
            frozenset({"yes", "no"}): "conflict",
        }.get(frozenset(votes), "unknown")
        result.append(
            dict(
                node=indices[k],
                osm=k,
                state=state,
                inner=inside(pos[i], ring),
                kerb=kerb,
                evidence=ev[i],
            )
        )
    return result, overlays, unmatched


def origin_targets(osm, pts, index, edges, ring):
    nodes = osm["nodes"]
    walk = set(n for a, b, _, _, _, cross in edges if not cross for n in (a, b))
    # Boarding locations are attached to a projected point along a sidewalk segment.
    # Split the segment so walking in either direction uses the corresponding length.
    seg = [(a, b) for a, b, _, _, _, cross in edges if not cross]
    arr = np.array(pts)
    starts = arr[[a for a, b in seg]]
    delta = arr[[b for a, b in seg]] - starts
    denom = np.sum(delta * delta, axis=1)
    cuts = defaultdict(list)
    entrances = []

    def anchor(v, limit):
        loc = np.array(v)
        frac = np.clip(np.sum((loc - starts) * delta, axis=1) / denom, 0, 1)
        projected = starts + frac[:, None] * delta
        dist = np.linalg.norm(projected - loc, axis=1)
        j = int(np.argmin(dist))
        if dist[j] > limit:
            return None
        a, b = seg[j]
        if frac[j] < 0.001:
            return a
        if frac[j] > 0.999:
            return b
        for f, i in cuts[(a, b)]:
            if abs(f - frac[j]) * math.sqrt(denom[j]) < 0.15:
                return i
        i = len(pts)
        pts.append([round(x, 2) for x in projected[j].tolist()])
        cuts[(a, b)].append((float(frac[j]), i))
        return i

    services = {
        str(f["properties"]["osm_id"]): f["properties"]
        for f in features("places")
        if f["properties"]["osm_type"] == "way"
        and f["properties"]["name"]
        and f["properties"]["category"]
        in {"health", "grocery", "library", "community", "education"}
    }
    for wid, (_, t) in osm["ways"].items():
        category = {
            "hospital": "health",
            "university": "education",
            "retail": "grocery",
        }.get(t.get("building"))
        if category and t.get("name"):
            services.setdefault(
                wid, dict(osm_id=wid, name=t["name"], category=category)
            )
    for p in services.values():
        item = osm["ways"].get(str(p["osm_id"]))
        if not item:
            continue
        valid = []
        for k in dict.fromkeys(item[0]):
            if k not in nodes:
                continue
            t = nodes[k][2]
            if (
                t.get("entrance") not in {"yes", "main", "shop"}
                or t.get("wheelchair") == "no"
                or t.get("access") in DENY
            ):
                continue
            v = xy(nodes[k])
            if not inside(v, ring):
                continue
            n = index.get(k)
            if n not in walk:
                n = anchor(v, 6)
            if n is not None:
                valid.append(
                    (t.get("entrance") != "main", math.dist(v, pts[n]), int(k), n, v)
                )
        if valid:
            _, gap, k, n, v = min(valid)
            entrances.append(
                dict(
                    name=p["name"],
                    node=n,
                    osm=str(k),
                    point=v,
                    gap=round(gap, 1),
                    category=p["category"],
                )
            )

    origins = []
    for f in features("stops"):
        p = f["properties"]
        v = xy(f["geometry"]["coordinates"])
        if (
            p["STOP_STATUS"] != "ACT"
            or p["CURRENT_NEXT_CODE"] != "IN SERVICE"
            or not inside(v, ring)
        ):
            continue
        n = anchor(v, 9)
        if n is not None:
            origins.append(
                dict(
                    name=f"{p['ON_STREET_NAME']} · {p['CF_CROSS_STREETNAME']}",
                    node=n,
                    type="stop",
                    id=str(p["STOP_ID"]),
                    pop=0,
                    point=v,
                    gap=round(math.dist(v, pts[n]), 1),
                )
            )
    # Pick a representative existing walk node *inside* the populated census block.
    wi = sorted(walk)
    wt = cKDTree(arr[wi])
    polygons = []
    for f in features("blocks"):
        p = f["properties"]
        v = xy([float(p["INTPTLON"]), float(p["INTPTLAT"])])
        if not inside(v, ring) or not p["PL_Pop2020"]:
            continue
        geom = f["geometry"]
        if geom["type"] != "Polygon":
            continue
        outline = [xy(c) for c in geom["coordinates"][0]]
        options = sorted(
            wt.query_ball_point(v, 120), key=lambda j: math.dist(pts[wi[j]], v)
        )
        n = next((wi[j] for j in options if inside(pts[wi[j]], outline)), None)
        polygons.append([outline, p["PL_Pop2020"]])
        if n is not None:
            origins.append(
                dict(
                    name="Квартал " + p["GEOID20"][-7:],
                    id=p["GEOID20"],
                    type="block",
                    node=n,
                    pop=p["PL_Pop2020"],
                    point=pts[n],
                    gap=0,
                )
            )
    split = []
    for a, b, length, g, h, cross in edges:
        if (a, b) not in cuts:
            split.append([a, b, length, g, h, cross])
            continue
        seq = [a] + [n for f, n in sorted(cuts[(a, b)])] + [b]
        split.extend(
            [i, j, round(math.dist(pts[i], pts[j]), 3), -1, -1, False]
            for i, j in zip(seq, seq[1:])
        )
    return origins, entrances, split, polygons


def make_model():
    osm = layer("osm")
    ring = [xy(p) for p in features("regions")[0]["geometry"]["coordinates"][0][0]]
    keys, idx, pts, gkeys, edges, buildings, roads = graph(osm)
    gates, layers, unmatched = fuse(gkeys, idx, pts, osm["nodes"], ring)
    origins, doors, edges, blocks = origin_targets(osm, pts, idx, edges, ring)
    for name in ("walks", "stairs", "streets", "closures"):
        for f in features(name):
            p = f["properties"]
            if p.get("CURRENT_STATUS", "INSVC") != "INSVC":
                continue
            if name == "closures" and p["presence"] != "absent":
                continue
            if name == "streets" and (p["max_grade"] or 0) < 0.08:
                continue
            for line in lines(f["geometry"]):
                layers[name].append([xy(v) for v in line])
    for f in features("crosswalks"):
        if f["properties"]["CURRENT_STATUS"] == "INSVC":
            layers["crosswalks"].append(xy(f["geometry"]["coordinates"]))
    layers["ghsl"] = [
        [*xy([x, y]), round(pop, 1)] for x, y, pop in layer("ghsl") if pop > 0
    ]
    return dict(
        boundary=ring,
        points=pts,
        edges=edges,
        gates=gates,
        origins=origins,
        doors=doors,
        buildings=buildings,
        roads=roads,
        blocks=blocks,
        layers=dict(layers),
        unmatched=unmatched,
    )
