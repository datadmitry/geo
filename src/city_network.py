"""Street-level wheelchair graph, service approaches, and population inside MKAD."""

import argparse
from array import array
from collections import defaultdict
from datetime import date
import gzip
import json
from pathlib import Path
import pickle
import subprocess

import numpy as np
import osmium
import shapely
from scipy.spatial import cKDTree

import access
import moscow as m
import planning

CITY = m.ROOT / "data/moscow-city"
OUT = m.ROOT / "data/moscow-calculation"
DAY = date(2026, 12, 5)
GHSL = "https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-pop/r2023a/4326/3asec/2020/GHS_POP_E2020_GLOBE_R2023A_4326_3ss_V1_0.tif"
BLOCK = {"wall", "fence", "turnstile", "stile", "kissing_gate"}


def polygon():
    ring = json.loads((CITY / "mkad.geojson").read_text())["geometry"]["coordinates"][0]
    return shapely.Polygon([m.xy(*p) for p in ring])


def save(name, obj):
    data = json.dumps(
        obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    (OUT / name).write_bytes(gzip.compress(data, compresslevel=6, mtime=0))


def population(cache):
    cache.mkdir(parents=True, exist_ok=True)
    file = cache / "pop.xyz"
    if not file.exists():
        tmp = cache / "pop.part"
        subprocess.run(
            [
                "gdal_translate",
                "-q",
                "--config",
                "GDAL_DISABLE_READDIR_ON_OPEN",
                "EMPTY_DIR",
                "-projwin",
                "37.3688",
                "55.9112",
                "37.8435",
                "55.5718",
                "-of",
                "XYZ",
                "/vsicurl/" + GHSL,
                str(tmp),
            ],
            check=True,
        )
        tmp.replace(file)
    lon, lat, people = np.loadtxt(file).T
    x = (lon - m.LON) * m.SX
    y = (lat - m.LAT) * m.SY
    valid = (people > 0) & shapely.contains_xy(polygon(), x, y)
    groups = defaultdict(lambda: np.zeros(3))
    for px, py, w in zip(x[valid], y[valid], people[valid]):
        groups[(int(px // 200), int(py // 200))] += (px * w, py * w, w)
    if len(groups) < 15000:
        raise ValueError("GHSL does not cover the MKAD polygon")
    rows = [
        [round(x / w, 2), round(y / w, 2), round(w, 3)] for x, y, w in groups.values()
    ]
    save("population.json.gz", rows)
    return rows


def eligible(t):
    h = t.get("highway")
    return (
        (h in m.WALK or h in m.MAIN and t.get("foot") in {"yes", "designated"})
        and t.get("foot", t.get("access")) not in m.BAD
        and t.get("area") != "yes"
        and t.get("indoor") != "yes"
        and (h != "cycleway" or t.get("foot") in {"yes", "designated", "permissive"})
        and not (
            h == "service" and t.get("service") in {"drive-through", "emergency_access"}
        )
    )


def read_graph():
    poly = polygon()
    shapely.prepare(poly)
    indices = {}
    coords = array("d")
    segments = array("I")
    modes = array("B")
    states = array("B")
    wayids = array("Q")
    marks = {}
    raised = {}
    doors = {}
    pois = []
    names = []
    facility = {}
    boundary_doors = []
    housing = []

    def place(tags, ref, p, door_ids=()):
        cat = m.category(tags)
        if cat and cat != "other" and shapely.contains_xy(poly, *p):
            pois.append(
                [
                    tags.get("name:ru")
                    or tags.get("name")
                    or tags.get("brand")
                    or m.CATS[cat],
                    cat,
                    p,
                    ref,
                    tags.get("wheelchair", ""),
                    door_ids,
                ]
            )

    proc = (
        osmium.FileProcessor(CITY / "inside-mkad.osm.pbf")
        .with_locations()
        .with_filter(osmium.filter.EmptyTagFilter())
    )
    for o in proc:
        t = dict(o.tags)
        if o.is_node():
            p = m.xy(o.lon, o.lat)
            if t.get("kerb") == "raised" and not (
                t.get("public_transport") or t.get("highway") == "bus_stop"
            ):
                raised[o.id] = (
                    p,
                    t.get("highway") == "crossing",
                    t.get("barrier") == "kerb",
                )
            if t.get("barrier") in BLOCK or t.get("foot", t.get("access")) in m.BAD:
                marks[o.id] = 1
            elif t.get("wheelchair") == "no":
                marks[o.id] = 2
            elif t.get("wheelchair") == "assisted":
                marks[o.id] = 3
            if (
                t.get("entrance")
                and t["entrance"]
                not in {
                    "no",
                    "emergency",
                    "exit",
                    "service",
                    "garage",
                    "home",
                    "staircase",
                }
                and o.id not in marks
            ):
                doors[o.id] = [p, t["entrance"]]
            place(t, "n" + str(o.id), p)
        elif o.is_way():
            h = t.get("highway")
            cat = m.category(t)
            has_walk = eligible(t)
            if not (
                has_walk
                or cat
                and cat != "other"
                or t.get("building")
                or h in m.DRIVE
                and t.get("name")
            ):
                continue
            ns = [(n.ref, n.lon, n.lat) for n in o.nodes if n.location.valid()]
            if len(ns) < 2:
                continue
            door_ids = [r for r, _, _ in ns if r in doors]
            if not has_walk and not (
                cat
                and cat != "other"
                or door_ids
                or h in m.DRIVE
                and t.get("name")
                or t.get("building")
            ):
                continue
            pts = [m.xy(lon, lat) for _, lon, lat in ns]
            shape = None
            if len(pts) > 3 and ns[0][0] == ns[-1][0]:
                shape = shapely.Polygon(pts)
                if shape.is_empty:
                    shape = None
            p = (
                list(shape.representative_point().coords[0])
                if shape is not None
                else pts[len(pts) // 2]
            )
            if shape is not None:
                facility[o.id] = p
            if door_ids and t.get("building") and shape is not None:
                housing.append(shape)
                boundary_doors.append(door_ids)
            if cat and cat != "other":
                place(t, "w" + str(o.id), p, door_ids)
            if h in m.DRIVE and t.get("name"):
                names.append((p, t["name"]))
            if not has_walk:
                continue
            state = access.classify(
                t,
                m.numeric_width(t.get("width:effective") or t.get("width")),
                m.grade(t.get("incline")),
                DAY,
            )[0]
            mode = (
                2
                if t.get("footway") == "crossing"
                else int(
                    h not in {"footway", "path", "pedestrian", "steps", "cycleway"}
                )
            )
            vs = []
            for (r, _, _), coord in zip(ns, pts):
                i = indices.get(r)
                if i is None:
                    i = len(indices)
                    indices[r] = i
                    coords.extend(coord)
                vs.append(i)
            for u, v in zip(vs, vs[1:]):
                if u == v:
                    continue
                segments.extend((min(u, v), max(u, v)))
                states.append(state)
                modes.append(mode)
                wayids.append(o.id)
        elif o.is_relation() and t.get("type") == "multipolygon" and m.category(t):
            p = next(
                (
                    facility[mem.ref]
                    for mem in o.members
                    if mem.type == "w" and mem.role == "outer" and mem.ref in facility
                ),
                None,
            )
            if p is not None:
                place(t, "r" + str(o.id), p)
    pos = np.round(np.frombuffer(coords, dtype="float64").reshape(-1, 2), 1)
    pairs = np.frombuffer(segments, dtype="uint32").reshape(-1, 2)
    a, b = pairs.T
    valid = shapely.intersects_xy(poly, pos[:, 0], pos[:, 1])
    take = np.flatnonzero(valid[a] & valid[b])
    a = a[take]
    b = b[take]
    # Prove containment for segments near the ring, including concave portions.
    inner = poly.buffer(-150)
    deep = shapely.contains_xy(inner, pos[:, 0], pos[:, 1])
    near = ~(deep[a] & deep[b]) | (np.linalg.norm(pos[a] - pos[b], axis=1) > 150)
    inside = np.ones(len(a), bool)
    inside[near] = shapely.covers(
        poly, shapely.linestrings(np.stack((pos[a[near]], pos[b[near]]), axis=1))
    )
    take = take[inside]
    a = a[inside]
    b = b[inside]
    state = np.frombuffer(states, dtype="uint8")[take].copy()
    mode = np.frombuffer(modes, dtype="uint8")[take]
    ways = np.frombuffer(wayids, dtype="uint64")[take]
    # Exactly coincident OSM edges share their most restrictive recorded condition.
    priority = np.array([0, 4, 2, 1, 3], dtype="int8")
    order = np.lexsort((mode, -priority[state], b, a))
    keep = np.r_[
        True, (a[order[1:]] != a[order[:-1]]) | (b[order[1:]] != b[order[:-1]])
    ]
    order = order[keep]
    a = a[order]
    b = b[order]
    mode = mode[order]
    state = state[order]
    ways = ways[order]
    flags = np.zeros(len(pos), dtype="uint8")
    for r, mark in marks.items():
        if r in indices:
            flags[indices[r]] = mark
    adj = np.zeros(len(pos), dtype="uint8")
    ok = (
        (state != access.RED)
        & (state != access.ASSISTED)
        & (flags[a] != 1)
        & (flags[b] != 1)
    )
    for vertex in (a, b):
        np.bitwise_or.at(adj, vertex[ok], (1 << mode[ok]).astype("uint8"))
    gates = []
    gate = np.full(len(pos), -1, dtype="int32")
    for r, (p, cross, kerb) in raised.items():
        n = indices.get(r)
        if n is not None and adj[n] and (adj[n] & 4 or cross or kerb and adj[n] == 1):
            gate[n] = len(gates)
            gates.append(dict(osm=str(r), point=p))
    needs = []
    for n in (a, b):
        at = gate[n]
        controlled = (at >= 0) & ((mode == 2) | ((adj[n] & 4) == 0))
        state[(flags[n] == 1) | ((flags[n] == 2) & (at < 0))] = access.RED
        state[(flags[n] == 3) & (state != access.RED)] = access.ASSISTED
        needs.append(np.where(controlled, at, -1))
    w = np.linalg.norm(pos[a] - pos[b], axis=1)
    take = w > 0.01
    a, b, w, mode, state, ways, g, h = [
        v[take] for v in (a, b, w, mode, state, ways, *needs)
    ]
    used = np.unique(np.r_[a, b])
    remap = np.full(len(pos), -1, dtype="int32")
    remap[used] = np.arange(len(used))
    a, b = remap[a], remap[b]
    pos = pos[used]
    # Preserve distinctions between a building door and a projected destination.
    tree = shapely.STRtree(housing)
    poirows = []
    seen = set()
    for name, cat, p, ref, wc, door_ids in pois:
        if ref == "n3077821383":
            continue  # disputed Konkovo address in service-evidence.json
        if not door_ids:
            door_ids = [
                r
                for j in tree.query(shapely.Point(p), predicate="within")
                for r in boundary_doors[j]
            ]
        candidates = [
            (doors[r][1] != "main", np.hypot(*(np.subtract(doors[r][0], p))), r)
            for r in set(door_ids)
            if np.hypot(*(np.subtract(doors[r][0], p))) <= 100
        ]
        key = (name, cat, *[round(x, 1) for x in p])
        if key in seen:
            continue
        seen.add(key)
        door = min(candidates)[2] if candidates else None
        poirows.append(
            dict(
                name=name,
                cat=cat,
                p=doors[door][0] if door else p,
                osm=ref,
                wc=wc,
                door=str(door) if door else "",
            )
        )
    labels = cKDTree([p for p, name in names])
    for gate in gates:
        _, j = labels.query(gate["point"])
        gate["landmark"] = names[j][1]
    return pos, (a, b, w, mode, g, h), state, ways, gates, poirows


def anchors(pos, net, state, points):
    a, b, _, mode, g, h = net
    use = np.flatnonzero(
        (mode != 2)
        & (g < 0)
        & (h < 0)
        & np.isin(state, [access.UNKNOWN, access.YELLOW, access.GREEN])
    )
    start = pos[a[use]]
    delta = pos[b[use]] - start
    tree = shapely.STRtree(shapely.linestrings(np.stack([start, pos[b[use]]], axis=1)))
    idx = tree.nearest(shapely.points(points))
    t = np.clip(
        np.sum((points - start[idx]) * delta[idx], axis=1)
        / np.sum(delta[idx] ** 2, axis=1),
        0,
        1,
    )
    gap = np.linalg.norm(points - start[idx] - t[:, None] * delta[idx], axis=1)
    return use[idx], t, gap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cells = population(args.cache)
    city = read_graph()
    pos, net, state, ways, gates, pois = city
    points = np.array([p["p"] for p in pois] + [c[:2] for c in cells] + [[0, 0]])
    edge, t, gap = anchors(pos, net, state, points)
    with (args.cache / "network.pkl").open("wb") as file:
        pickle.dump((*city, cells, edge, t, gap), file, protocol=5)
    print(
        "nodes/edges/gates/places/cells",
        len(pos),
        len(state),
        len(gates),
        len(pois),
        len(cells),
        flush=True,
    )


if __name__ == "__main__":
    main()
