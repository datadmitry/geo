"""Metro tracks and line-specific stations from the local OSM snapshot."""

from collections import defaultdict
import math

import osmium
from shapely import LineString, Point


def accessible_entrance(tags):
    return (
        tags.get("wheelchair") == "yes"
        and tags.get("entrance") not in {"exit", "emergency", "service", "no"}
        and tags.get("access") not in {"no", "private", "permit"}
        and tags.get("foot") != "no"
    )


def extract(path, project, radius, evidence, places):
    station, entries, ways = {}, {}, {}
    areas = []
    routes = []
    boundary = Point(0, 0).buffer(radius, quad_segs=96)
    catalog = {
        s: i for i, p in enumerate(places) for s in p["source"] if s.startswith("n")
    }
    for obj in osmium.FileProcessor(path).with_locations("flex_mem"):
        t = obj.tags
        if obj.is_node():
            rail = t.get("railway")
            if rail not in {"station", "subway_entrance"}:
                continue
            p = project(obj.lon, obj.lat)
            if (
                rail == "station"
                and t.get("station") == "subway"
                and math.hypot(*p) <= radius
            ):
                station[obj.id] = dict(
                    id=str(obj.id),
                    name=t.get("name", ""),
                    p=p,
                    wc=t.get("wheelchair", ""),
                    lines=[],
                    entries=[],
                    areas=[],
                )
            elif rail == "subway_entrance":
                entries[obj.id] = dict(
                    id=str(obj.id),
                    p=p,
                    ref=t.get("ref", ""),
                    wc=t.get("wheelchair", ""),
                    usable=accessible_entrance(t),
                    poi=catalog.get("n" + str(obj.id)),
                )
        elif obj.is_way() and t.get("railway") in {"subway", "light_rail"}:
            pts = [project(n.lon, n.lat) for n in obj.nodes if n.location.valid()]
            if len(pts) < 2:
                continue
            geom = LineString(pts).intersection(boundary)
            if geom.is_empty:
                continue
            chunks = geom.geoms if hasattr(geom, "geoms") else [geom]
            ways[obj.id] = [
                [[round(x, 1), round(y, 1)] for x, y in c.simplify(2).coords]
                for c in chunks
                if c.geom_type == "LineString"
            ]
        elif obj.is_relation():
            if t.get("route") == "subway" and t.get("ref"):
                routes.append(
                    (
                        t["ref"],
                        t.get("colour", "#61716d"),
                        t.get("name", "").split(":")[0].split(" (")[0],
                        [(m.type, m.ref, m.role) for m in obj.members],
                    )
                )
            elif t.get("public_transport") == "stop_area":
                areas.append((obj.id, [(m.type, m.ref, m.role) for m in obj.members]))
    membership = defaultdict(set)
    pieces = defaultdict(set)
    lines = {}
    for ref, colour, name, members in routes:
        lines[ref] = dict(ref=ref, colour=colour, name=name)
        for typ, k, role in members:
            if typ == "w" and k in ways and not role.startswith(("stop", "platform")):
                pieces[ref].add(k)
            if role.startswith(("stop", "platform")):
                membership[typ, k].add(ref)
    for rid, members in areas:
        ids = [k for typ, k, _ in members if typ == "n" and k in station]
        if len(ids) != 1:
            continue  # ambiguous interchange groups stay unlinked
        item = station[ids[0]]
        item["areas"].append(str(rid))
        item["lines"] = sorted(
            set(item["lines"]).union(*(membership[t, k] for t, k, _ in members))
        )
        found = {e["id"]: e for e in item["entries"]}
        for typ, k, role in members:
            if (
                typ == "n"
                and k in entries
                and role not in {"exit_only", "stop_exit_only"}
            ):
                found[str(k)] = entries[k]
        item["entries"] = sorted(
            found.values(), key=lambda e: (not e["usable"], e["ref"], e["id"])
        )
    observations = evidence["notes"]
    for item in station.values():
        item["note"] = observations.get(item["id"])
        item["journeys"] = [
            r
            for r in evidence["independent_journeys"]
            if r["station"] == item["id"]
            and r.get("entry") in {e["id"] for e in item["entries"]}
            and all(
                r.get(k) is True
                for k in ("street_to_platform", "boarding", "no_assistance")
            )
            and all(r.get(k) for k in ("direction", "source", "date"))
        ]
        candidate = item["wc"] == "yes" and any(e["usable"] for e in item["entries"])
        item["status"] = (
            "documented"
            if item["journeys"]
            else (
                "candidate"
                if candidate
                else "limited" if item["wc"] in {"no", "limited"} else "unknown"
            )
        )
    tracks = [
        [ref, p]
        for ref, ids in sorted(pieces.items())
        for k in sorted(ids)
        for p in ways[k]
    ]
    used = {ref for ref, _ in tracks} | {
        s for v in station.values() for s in v["lines"]
    }
    return dict(
        lines={k: lines[k] for k in sorted(used)},
        tracks=tracks,
        stations=sorted(station.values(), key=lambda s: math.hypot(*s["p"])),
        operator=evidence["operator"],
        checked=evidence["checked"],
    )


def crosscheck(metro, reference, project):
    """Match unique pairs by normalized name, line and distance; never transfer access tags."""

    def norm(s):
        return " ".join(s.casefold().replace("ё", "е").split())

    pending = []
    for st in metro["stations"]:
        lines = {("8" if s == "8А" else s) for s in st["lines"]}
        for r in reference:
            distance = math.dist(st["p"], project(r["lon"], r["lat"]))
            if (
                r["line"] in lines
                and norm(r["name"]) == norm(st["name"])
                and distance <= 350
            ):
                pending.append((st, r, distance))
    from collections import Counter

    usage = Counter(r["id"] for _, r, _ in pending)
    st_count = Counter(st["id"] for st, _, _ in pending)
    for st, r, d in pending:
        if usage[r["id"]] == 1 and st_count[st["id"]] == 1:
            st["crosscheck"] = dict(id=r["id"], metres=round(d))
    return sum("crosscheck" in st for st in metro["stations"])
