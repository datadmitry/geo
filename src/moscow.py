"""Moscow baseline. Distances are measured along mapped paths, in local metres."""

from collections import Counter, defaultdict
from pathlib import Path
import base64
import csv
import gzip
import json
import math
import re
import unicodedata
import zipfile
from datetime import date
import access
import planning
import metro
import numpy as np
import osmium
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely import Point, Polygon, STRtree, linestrings
from model import ROOT

DATA = ROOT / "data/moscow"
OUT = ROOT / "results/moscow"
LON, LAT = 37.500928, 55.639864
SX = 111320 * math.cos(math.radians(LAT))
SY = 111132
R = 10000
BAD = {"no", "private", "military", "permit"}
WALK = {
    "footway",
    "pedestrian",
    "path",
    "living_street",
    "residential",
    "service",
    "track",
    "unclassified",
    "steps",
    "cycleway",
}
DRIVE = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
}
MAIN = {
    "primary",
    "secondary",
    "tertiary",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}
CATS = {
    "med": "Поликлиники и медицина",
    "pharm": "Аптеки",
    "bank": "Банки",
    "atm": "Банкоматы",
    "food": "Продукты",
    "gov": "МФЦ и госуслуги",
    "social": "Социальная помощь",
    "metro": "Метро и железная дорога",
    "bus": "Остановки",
    "wc": "Туалеты",
    "park": "Парки и отдых",
    "post": "Почта",
    "edu": "Образование",
    "culture": "Культура и спорт",
    "dine": "Кафе и рестораны",
    "parking": "Доступная парковка",
    "other": "Другие места",
}
OSMCATS = {
    "clinic": "med",
    "hospital": "med",
    "doctors": "med",
    "dentist": "med",
    "pharmacy": "pharm",
    "bank": "bank",
    "atm": "atm",
    "social_facility": "social",
    "community_centre": "social",
    "townhall": "gov",
    "post_office": "post",
    "toilets": "wc",
    "library": "culture",
    "theatre": "culture",
    "cinema": "culture",
    "school": "edu",
    "university": "edu",
    "college": "edu",
    "kindergarten": "edu",
    "bus_station": "bus",
    "restaurant": "dine",
    "cafe": "dine",
    "fast_food": "dine",
    "marketplace": "food",
    "arts_centre": "culture",
}
FOOD = {
    "convenience",
    "supermarket",
    "bakery",
    "greengrocer",
    "dairy",
    "butcher",
    "food",
    "grocery",
    "farm",
    "seafood",
    "health_food",
    "frozen_food",
}


def xy(lon, lat):
    return [round((lon - LON) * SX, 2), round((lat - LAT) * SY, 2)]


def lonlat(p):
    return [round(LON + p[0] / SX, 7), round(LAT + p[1] / SY, 7)]


def category(t):
    amen = t.get("amenity", "")
    shop = t.get("shop")
    if amen in OSMCATS:
        return OSMCATS[amen]
    if t.get("healthcare") and t["healthcare"] != "no":
        return "pharm" if t["healthcare"] == "pharmacy" else "med"
    if t.get("office") == "government" or t.get("government"):
        return "gov"
    if t.get("railway") in {"station", "halt", "subway_entrance", "tram_stop"}:
        return "bus" if t["railway"] == "tram_stop" else "metro"
    if t.get("highway") == "bus_stop" or t.get("public_transport") == "platform":
        return "bus"
    if (
        t.get("parking_space") == "disabled"
        or amen == "parking"
        and t.get("capacity:disabled", "0") not in {"0", "no", "unknown"}
    ):
        return "parking"
    if shop in FOOD:
        return "food"
    if shop in {"medical_supply", "hearing_aids", "orthopedic"}:
        return "med"
    if t.get("leisure") in {"park", "garden", "playground"}:
        return "park"
    if t.get("leisure") in {"sports_centre", "stadium", "fitness_centre"} or t.get(
        "tourism"
    ) in {"museum", "gallery"}:
        return "culture"
    if t.get("name") and (
        shop
        or amen
        and amen
        not in {
            "parking",
            "waste_disposal",
            "bench",
            "vending_machine",
            "waste_basket",
            "recycling",
            "parking_entrance",
        }
        or t.get("office")
    ):
        return "other"


def ov_category(c, primary, name):
    s = (c or "") + " " + (primary or "")
    if "pharmacy" in s or "drug_store" in s:
        return "pharm"
    if c == "atm" or primary == "atm":
        return "atm"
    if "bank_or_credit_union" in s:
        return "bank"
    if any(
        v in s
        for v in (
            "hospital",
            "clinic",
            "health_care",
            "medical",
            "rehabilitation",
            "hearing_aid",
        )
    ):
        return "med"
    if any(
        v in s
        for v in (
            "grocery",
            "supermarket",
            "food_and_beverage_store",
            "bakery",
            "convenience_store",
        )
    ):
        return "food"
    if "government" in s or "мои документы" in name.lower():
        return "gov"
    if "social_or_community" in s or "community_center" in s:
        return "social"
    if "post_office" in s or "postal_service" in s:
        return "post"
    if "subway_station" in s or "train_station" in s:
        return "metro"
    if "bus_stop" in s or "bus_station" in s:
        return "bus"
    if "public_toilet" in s or "public_restroom" in s:
        return "wc"
    if c in {"park", "national_park", "playground", "garden"}:
        return "park"
    if any(
        v in s
        for v in ("school", "college", "university", "education", "place_of_learning")
    ):
        return "edu"
    if any(
        v in s
        for v in (
            "museum",
            "librar",
            "theater",
            "theatre",
            "sport_or_fitness",
            "gym",
            "cinema",
        )
    ):
        return "culture"
    if any(v in s for v in ("restaurant", "cafe", "coffee_shop", "eatery")):
        return "dine"
    return "other"


def point_record(t, id, point, cat):
    return dict(
        name=t.get("name:ru")
        or t.get("name")
        or t.get("brand")
        or t.get("operator")
        or CATS[cat],
        cat=cat,
        p=point,
        source=[id],
        wc=t.get("wheelchair", ""),
        door=t.get("entrance", ""),
        address=" ".join(t[k] for k in ("addr:street", "addr:housenumber") if t.get(k)),
    )


def numeric_width(value):
    match = re.fullmatch(
        r"([0-9]+(?:[.,][0-9]+)?)\s*(m|cm)?", (value or "").strip(), re.I
    )
    if not match:
        return None
    return float(match[1].replace(",", ".")) / (
        100 if (match[2] or "").lower() == "cm" else 1
    )


def grade(value):
    match = re.fullmatch(r"([+-]?[0-9]+(?:[.,][0-9]+)?)\s*(%|°)", (value or "").strip())
    if not match:
        return None
    n = float(match[1].replace(",", "."))
    return abs(math.tan(math.radians(n)) * 100 if match[2] == "°" else n)


def keep_walk(t):
    h = t.get("highway")
    if h not in WALK and not (h in MAIN and t.get("foot") in {"yes", "designated"}):
        return False
    if (
        t.get("foot", t.get("access")) in BAD
        or t.get("wheelchair") == "no"
        or t.get("area") == "yes"
        or t.get("indoor") == "yes"
    ):
        return False
    width = numeric_width(t.get("width:effective") or t.get("width"))
    slope = grade(t.get("incline"))
    if width is not None and width < 0.80 or slope is not None and slope > 8:
        return False
    if t.get("surface") in {"mud", "sand", "deep_gravel"} or t.get("smoothness") in {
        "very_bad",
        "horrible",
        "very_horrible",
        "impassable",
    }:
        return False
    if h == "steps":
        return t.get("ramp:wheelchair") == "yes"
    if h == "cycleway":
        return t.get("foot") in {"yes", "designated", "permissive"}
    if h == "service" and t.get("service") in {"drive-through", "emergency_access"}:
        return False
    return True


def ingest(survey=None):
    raw = {}
    adjkind = defaultdict(set)
    edges = {}
    marks = {}
    pois = []
    entrances = {}
    houses = []
    carto = []
    roadnames = []
    districts = []
    facilityways = {}
    interest = {
        "amenity",
        "shop",
        "healthcare",
        "public_transport",
        "railway",
        "office",
        "leisure",
        "tourism",
        "parking_space",
        "government",
    }
    for o in osmium.FileProcessor(DATA / "network.osm.pbf").with_locations("flex_mem"):
        if o.is_node():
            if not len(o.tags):
                continue
            t = dict(o.tags)
            v = xy(o.location.lon, o.location.lat)
            if math.hypot(*v) > 11450:
                continue
            if survey is not None:
                if t.get("wheelchair") == "assisted":
                    survey.assisted_nodes.add(o.id)
                    survey.assisted_places.add("n" + str(o.id))
                if (
                    t.get("railway") == "tram_stop"
                    or t.get("tram") == "yes"
                    and t.get("public_transport") == "platform"
                ) and math.hypot(*v) <= R:
                    survey.tram.add("n" + str(o.id))
            if t.get("place") in {"suburb", "quarter", "neighbourhood"} and t.get(
                "name"
            ):
                districts.append([v, t["name"], t["place"]])
            if (
                "kerb" in t
                or "barrier" in t
                or t.get("wheelchair") == "no"
                or t.get("highway") == "crossing"
                or "foot" in t
                or t.get("access") in BAD
            ):
                marks[o.id] = t
            if math.hypot(*v) <= R + 120 and t.get("entrance") not in {
                None,
                "no",
                "service",
                "emergency",
                "exit",
                "garage",
            }:
                entrances[o.id] = (v, t)
            cat = category(t)
            if cat and math.hypot(*v) <= R:
                pois.append(point_record(t, "n" + str(o.id), v, cat))
        elif o.is_way():
            t = dict(o.tags)
            h = t.get("highway")
            cat = category(t)
            if not (
                h or cat or t.get("building") or t.get("leisure") or t.get("natural")
            ):
                continue
            coords = []
            ids = []
            for ref in o.nodes:
                if not ref.location.valid():
                    continue
                ids.append(ref.ref)
                coords.append(xy(ref.lon, ref.lat))
            if len(coords) < 2:
                continue
            close = min(math.hypot(*v) for v in coords)
            if close > 11450:
                continue
            poly = None
            if ids[0] == ids[-1] and len(ids) > 3:
                poly = Polygon(coords)
                if not poly.is_valid:
                    poly = poly.buffer(0)
            if (
                (t.get("building") or cat)
                and poly is not None
                and not poly.is_empty
                and close <= R + 120
            ):
                if poly.geom_type == "Polygon":
                    doors = [i for i in ids if i in entrances]
                    if doors:
                        houses.append((poly, doors))
            if cat and not (
                t.get("public_transport") == "platform"
                and t.get("highway") == "bus_stop"
            ):
                v = (
                    list(poly.representative_point().coords[0])
                    if poly is not None and not poly.is_empty
                    else coords[len(coords) // 2]
                )
                if math.hypot(*v) <= R:
                    row = point_record(t, "w" + str(o.id), v, cat)
                    row["_doors"] = [i for i in ids if i in entrances]
                    pois.append(row)
            if interest.intersection(t) or poly is not None:
                # Geometries also locate relations that carry a POI on their outer ring.
                if poly is not None and not poly.is_empty and close <= R + 500:
                    facilityways[o.id] = list(poly.representative_point().coords[0])
            if h in DRIVE and (h != "residential" or t.get("name")):
                carto.append([h, coords])
                if t.get("name"):
                    roadnames.append([coords[len(coords) // 2], t["name"]])
            elif t.get("leisure") == "park" or t.get("natural") == "water":
                carto.append(["park" if t.get("leisure") else "water", coords])
            elif t.get("building") and poly is not None and close <= R + 150:
                carto.append(["building", [[round(x), round(y)] for x, y in coords]])
            elif h in {
                "footway",
                "path",
                "pedestrian",
                "service",
                "living_street",
                "steps",
                "residential",
            }:
                carto.append(["walk", [[round(x), round(y)] for x, y in coords]])
            if survey is not None:
                if t.get("wheelchair") == "assisted":
                    survey.assisted_places.add("w" + str(o.id))
                if (
                    (h in WALK or h in MAIN and t.get("foot") in {"yes", "designated"})
                    and (
                        h != "cycleway"
                        or t.get("foot") in {"yes", "designated", "permissive"}
                    )
                    and (
                        h != "service"
                        or t.get("service") not in {"drive-through", "emergency_access"}
                    )
                    and t.get("foot", t.get("access")) not in BAD
                    and t.get("area") != "yes"
                    and t.get("indoor") != "yes"
                ):
                    survey.way(
                        t,
                        ids,
                        coords,
                        o.id,
                        numeric_width(t.get("width:effective") or t.get("width")),
                        grade(t.get("incline")),
                    )
            if not keep_walk(t):
                continue
            crossing = t.get("footway") == "crossing"
            street = h not in {"footway", "path", "pedestrian", "steps", "cycleway"}
            for i, (a, b) in enumerate(zip(ids, ids[1:])):
                va, vb = coords[i], coords[i + 1]
                if a == b or max(math.hypot(*va), math.hypot(*vb)) > 11400:
                    continue
                blocked = next(
                    (
                        k
                        for k in (a, b)
                        if marks.get(k, {}).get("barrier")
                        in {"wall", "fence", "turnstile", "stile", "kissing_gate"}
                        or marks.get(k, {}).get("foot", marks.get(k, {}).get("access"))
                        in BAD
                    ),
                    None,
                )
                if blocked is not None:
                    if survey is not None:
                        survey.closed_at_node(blocked, va, vb)
                    continue
                if survey is not None:
                    barrier = next(
                        (
                            k
                            for k in (a, b)
                            if marks.get(k, {}).get("wheelchair") == "no"
                            and marks[k].get("kerb") != "raised"
                        ),
                        None,
                    )
                    if barrier is not None:
                        survey.closed_at_node(barrier, va, vb)
                raw[a] = va
                raw[b] = vb
                mode = 2 if crossing else 1 if street else 0
                key = (min(a, b), max(a, b))
                edges[key] = min(mode, edges.get(key, mode))
                adjkind[a].add(mode)
                adjkind[b].add(mode)
        elif o.is_relation():
            t = dict(o.tags)
            if (
                survey is not None
                and t.get("type") == "route"
                and t.get("route") in {"bus", "trolleybus"}
                and (
                    t.get("network") == "Московский транспорт"
                    or "мосгортранс" in t.get("operator", "").lower()
                )
            ):
                survey.bus.update(
                    member.type + str(member.ref)
                    for member in o.members
                    if member.role.startswith(("stop", "platform"))
                    and member.type in {"n", "w"}
                )
            cat = category(t)
            if t.get("type") != "multipolygon" or not cat:
                continue
            v = next(
                (
                    facilityways[m.ref]
                    for m in o.members
                    if m.type == "w" and m.role == "outer" and m.ref in facilityways
                ),
                None,
            )
            if v and math.hypot(*v) <= R:
                pois.append(point_record(t, "r" + str(o.id), v, cat))
    return (
        raw,
        edges,
        marks,
        adjkind,
        pois,
        entrances,
        houses,
        carto,
        roadnames,
        districts,
    )


def load_other(pois):
    overture = json.load(gzip.open(DATA / "overture.json.gz"))
    for t in overture:
        if t["status"] in {"permanently_closed", "temporarily_closed"} or not t["name"]:
            continue
        cat = ov_category(t["category"], t["primary"], t["name"])
        pois.append(
            dict(
                name=t["name"],
                cat=cat,
                p=xy(t["lon"], t["lat"]),
                source=["ov:" + t["id"]],
                wc="",
                door="",
                address="",
            )
        )
    archive = json.load(gzip.open(DATA / "mos-archive.json.gz"))
    return archive


def deduplicate(rows, archive):
    groups = defaultdict(list)
    result = []
    for r in rows:
        key = (
            r["cat"],
            re.sub(
                r"[^а-яa-z0-9]",
                "",
                unicodedata.normalize("NFKC", r["name"]).lower().replace("ё", "е"),
            ),
        )
        match = None
        if key[1] and r["name"] != CATS[r["cat"]]:
            for n in groups[key]:
                old = result[n]
                if math.dist(old["p"], r["p"]) <= 20 and not (
                    old["source"][0].startswith("n") and r["source"][0].startswith("n")
                ):
                    match = old
                    break
        if match is None:
            groups[key].append(len(result))
            result.append(r)
        else:
            match["source"].extend(r["source"])
            match.setdefault("_doors", []).extend(r.get("_doors", []))
            if not match["address"]:
                match["address"] = r["address"]
    # Historical municipal entries stay in their own layer. Associate possible matches
    # only for the same type; proximity alone cannot prove identity or current access.
    for category, code in [
        ("Медицина", "med"),
        ("Остановки", "bus"),
        ("Метро и МЦД", "metro"),
        ("Социальная помощь", "social"),
    ]:
        ids = [i for i, r in enumerate(result) if r["cat"] == code]
        if not ids:
            continue
        tree = cKDTree([result[i]["p"] for i in ids])
        for a in archive:
            if a["category"] != category:
                continue
            d, j = tree.query(xy(a["lon"], a["lat"]))
            if d <= 20:
                a["nearby_place"] = result[ids[j]]["source"][0]
                a["gap_m"] = round(d, 1)
    return result


def make_graph(raw, edges, marks, adjkind):
    keys = list(raw)
    idx = {k: i for i, k in enumerate(keys)}
    # A raised kerb at a bus platform is not an intervention on a pedestrian crossing.
    gate = {}
    for k, t in marks.items():
        if k not in idx:
            continue
        raised = t.get("kerb") == "raised"
        if (
            raised
            and not (t.get("public_transport") or t.get("highway") == "bus_stop")
            and (
                2 in adjkind[k]
                or t.get("highway") == "crossing"
                or t.get("barrier") == "kerb"
                and adjkind[k] == {0}
            )
        ):
            gate[k] = len(gate)
    records = []
    for (a, b), mode in edges.items():
        gs = []
        stop = False
        for k in (a, b):
            t = marks.get(k, {})
            if k in gate and (mode == 2 or 2 not in adjkind[k]):
                gs.append(gate[k])
            elif t.get("wheelchair") == "no" and not (k in gate and mode != 2):
                stop = True
        d = round(math.dist(raw[a], raw[b]), 2)
        if not stop and d > 0.01:
            records.append(
                (
                    idx[a],
                    idx[b],
                    d,
                    mode,
                    gs[0] if gs else -1,
                    gs[1] if len(gs) > 1 else -1,
                )
            )
    vec = np.asarray(records)
    a, b, wt, mode, g, h = vec.T
    return (
        keys,
        idx,
        np.asarray(list(raw.values())),
        (
            a.astype(int),
            b.astype(int),
            wt,
            mode.astype(int),
            g.astype(int),
            h.astype(int),
        ),
        list(gate),
    )


class Snap:
    def __init__(self, pos, graph):
        a, b, _, mode, g, h = graph
        self.edge = np.where((mode != 2) & (g < 0) & (h < 0))[0]
        self.a = a[self.edge]
        self.b = b[self.edge]
        self.start = pos[self.a]
        self.delta = pos[self.b] - self.start
        self.tree = STRtree(linestrings(np.stack((self.start, pos[self.b]), axis=1)))

    def near(self, v):
        j = int(self.tree.nearest(Point(v)))
        segment = self.delta[j]
        start = self.start[j]
        t = float(
            np.clip(
                np.dot(np.array(v) - start, segment) / np.dot(segment, segment), 0, 1
            )
        )
        q = start + t * segment
        return int(self.a[j]), int(self.b[j]), t, math.dist(v, q), q


def attach(pois, entrances, houses, snap, pos, idx):
    tree = STRtree([p for p, d in houses])
    for r in pois:
        v = r["p"]
        chosen = None
        doorids = list(r.pop("_doors", []))
        if not doorids:
            for j in tree.query(Point(v), predicate="within"):
                doorids.extend(houses[int(j)][1])
        for k in set(doorids):
            pt, t = entrances[k]
            if (
                t.get("access") in BAD
                or t.get("entrance") in {"home", "staircase"}
                or t.get("wheelchair") == "no"
                or math.dist(v, pt) > 100
            ):
                continue
            anchor = snap.near(pt)
            if k in idx:
                anchor = (idx[k], idx[k], 0, 0, np.array(pt))
            if anchor[3] > 15:
                continue
            score = (anchor[3] > 1, t.get("entrance") != "main", math.dist(pt, v), k)
            if chosen is None or score < chosen[0]:
                chosen = (score, k, pt, anchor)
        if chosen:
            _, k, pt, anchor = chosen
            r["entry"] = "Вход здания"
            r["door_id"] = str(k)
            r["entry_wc"] = entrances[k][1].get("wheelchair", "")
        else:
            pt = v
            anchor = snap.near(pt)
            r["entry"] = "Подход к объекту"
        a, b, t, gap, q = anchor
        r["gap"] = round(gap, 1)
        r["air"] = round(math.hypot(*v))
        r["anchor"] = [a, b, round(t, 7)] if gap <= 40 else None
        r["q"] = [round(p, 1) for p in q]
        r["entry_point"] = pt


def calculate(pos, graph, start, places, eligible_gates):
    a, b, w, mode, g, h = graph
    src = len(pos)
    sa, sb, st, sg, sq = start
    src_edges = {sa: math.dist(pos[sa], sq), sb: math.dist(pos[sb], sq)}
    # Super-source connects to the two ends of the segment under the start point.
    extra = np.array(list(src_edges))
    weights = np.array(list(src_edges.values()))

    def matrix(opened):
        use = ((g < 0) | (g == opened)) & ((h < 0) | (h == opened))
        u = np.r_[a[use], b[use], np.full(len(extra), src)]
        v = np.r_[b[use], a[use], extra]
        mat = coo_matrix(
            (np.r_[w[use], w[use], weights], (u, v)), shape=(src + 1, src + 1)
        ).tocsr()
        return mat

    def solve(opened):
        return dijkstra(matrix(opened), indices=src, return_predecessors=True)

    valid = np.array(
        [i for i, p in enumerate(places) if p["anchor"] is not None], dtype=int
    )
    ac = np.array([places[i]["anchor"] for i in valid])
    aa, bb = ac[:, :2].T.astype(int)
    tt = ac[:, 2]
    length = np.linalg.norm(pos[aa] - pos[bb], axis=1)
    # Exact same-segment special case: start and destination may lie between two vertices.
    direct = np.full(len(valid), np.inf)
    same = ((aa == sa) & (bb == sb)) | ((aa == sb) & (bb == sa))
    direct[same] = abs(tt[same] - np.where(aa[same] == sa, st, 1 - st)) * length[same]

    def ends(dist):
        da = dist[aa] + tt * length
        db = dist[bb] + (1 - tt) * length
        best = np.minimum(da, db)
        return np.minimum(best, direct) + sg, np.where(
            direct < best, src, np.where(da <= db, aa, bb)
        )

    base, parents = solve(-2)
    before, ends0 = ends(base)
    for i, d, n in zip(valid, before, ends0):
        places[i]["length"] = round(d, 1) if np.isfinite(d) else None
        places[i]["end"] = int(n)
    priority = np.array(
        [places[i]["cat"] != "other" and places[i]["wc"] != "no" for i in valid]
    )
    candidates = []
    best_score = None
    bestpatch = None
    for gate_id in eligible_gates:
        dist, pr = solve(gate_id)
        now, end = ends(dist)
        reachable = np.isfinite(now) & ~np.isfinite(before) & priority
        both = np.isfinite(now) & np.isfinite(before) & priority
        delta = np.zeros(len(valid))
        delta[both] = np.maximum(0, before[both] - now[both])
        candidates.append(
            dict(
                gate=gate_id,
                opened=int(reachable.sum()),
                metres=int(round(delta.sum())),
                shorter=int((delta >= 1).sum()),
            )
        )
        score = (int(reachable.sum()), int(round(delta.sum())))
        if best_score is None or score > best_score:
            best_score = score
            # Every changed label gets an updated route, including the 'other' category.
            updates = np.flatnonzero(
                (np.isfinite(now) & ~np.isfinite(before))
                | (np.isfinite(now) & np.isfinite(before) & (now < before - 0.01))
            )
            different = np.flatnonzero(pr != parents)
            bestpatch = dict(
                gate=gate_id,
                parents=[[int(j), int(pr[j])] for j in different],
                places={
                    str(valid[j]): [float(round(now[j], 1)), int(end[j])]
                    for j in updates
                },
            )
    example = None
    if bestpatch:
        winner = bestpatch["gate"]
        repaired, tree = solve(winner)
        after, terminal = ends(repaired)
        # Select a health or everyday-service trip with a finite alternative in both networks.
        eligible = [
            j
            for j, i in enumerate(valid)
            if places[i]["cat"] in {"med", "pharm", "food", "bank", "atm"}
            and priority[j]
            and np.isfinite(before[j])
            and before[j] - after[j] > 1
        ]
        if eligible:
            j = max(eligible, key=lambda j: (before[j] - after[j], -before[j]))
            blocked = {
                (int(u), int(v))
                for u, v in zip(
                    a[(g == winner) | (h == winner)], b[(g == winner) | (h == winner)]
                )
            }
            planned = []
            n = int(terminal[j])
            while n != src and n >= 0:
                planned.append(n)
                n = int(tree[n])
            planned.reverse()
            for step, (tail, next_node) in enumerate(zip(planned, planned[1:])):
                if (tail, next_node) not in blocked and (
                    next_node,
                    tail,
                ) not in blocked:
                    continue
                back, alt = dijkstra(matrix(-2), indices=tail, return_predecessors=True)
                choices = [
                    (back[aa[j]] + tt[j] * length[j], aa[j]),
                    (back[bb[j]] + (1 - tt[j]) * length[j], bb[j]),
                ]
                remaining, last = min(choices)
                if not np.isfinite(remaining):
                    break
                returning = []
                n = int(last)
                while n != tail and n >= 0:
                    returning.append(n)
                    n = int(alt[n])
                if n != tail:
                    break
                prefix = float(sg + repaired[tail])
                total = prefix + float(remaining)
                example = dict(
                    index=int(valid[j]),
                    name=places[valid[j]]["name"],
                    category=places[valid[j]]["cat"],
                    before_m=round(before[j], 1),
                    after_m=round(after[j], 1),
                    to_barrier_m=round(prefix, 1),
                    from_barrier_m=round(remaining, 1),
                    late_m=round(total, 1),
                    late_extra_m=round(total - before[j], 1),
                    path=planned[: step + 1] + returning[::-1],
                    decision=tail,
                )
                break
    return parents.tolist(), candidates, bestpatch, example


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    survey = access.Survey(date(2026, 12, 5))
    raw, edges, marks, kind, pois, entrances, houses, carto, names, districts = ingest(
        survey
    )
    archive = load_other(pois)
    pois = deduplicate(pois, archive)
    keys, index, pos, net, gkeys = make_graph(raw, edges, marks, kind)
    snap = Snap(pos, net)
    start = snap.near([0.0, 0.0])
    attach(pois, entrances, houses, snap, pos, index)
    # Radial scoring only concerns works inside the project boundary.
    gates = [
        dict(osm=str(k), point=raw[k], inside=math.hypot(*raw[k]) <= R) for k in gkeys
    ]
    parents, ranking, best, example = calculate(
        pos, net, start, pois, [i for i, g in enumerate(gates) if g["inside"]]
    )
    if best and not gates[best["gate"]]["inside"]:
        raise ValueError("Winning repair outside pilot")
    ranking = [
        dict(**r, **gates[r["gate"]]) for r in ranking if gates[r["gate"]]["inside"]
    ]
    road_index = cKDTree([v for v, name in names])
    for item in ranking:
        dist, j = road_index.query(item["point"])
        item["landmark"] = names[j][1]
    ranking.sort(key=lambda r: (-r["opened"], -r["metres"], r["gate"]))
    coords = np.round(pos, 1).tolist()
    groups = Counter(p["cat"] for p in pois)
    crossings = {
        str(index[k]): marks.get(k, {}).get("kerb", "")
        for k, kinds in kind.items()
        if 2 in kinds and len(kinds) > 1
    }
    summary = dict(
        radius_m=R,
        origin=[LON, LAT],
        buffer_m=11400,
        origin_snap_m=round(start[3], 2),
        destinations=len(pois),
        connected=sum(p.get("length") is not None for p in pois),
        entrances=sum(p["entry"] == "Вход здания" for p in pois),
        classified=dict(groups),
        gates=len(ranking),
        network_nodes=len(pos),
        network_edges=len(net[0]),
        radii={str(r): sum(p["air"] <= r for p in pois) for r in (5000, 7500, 10000)},
        example={k: v for k, v in example.items() if k != "path"} if example else None,
        historic_records=len(archive),
        historic_nearby=sum("nearby_place" in a for a in archive),
        top=ranking[:3],
    )
    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    export(OUT, ranking, pois, archive)
    cells = json.load(gzip.open(DATA / "ghsl.json.gz"))
    # Aggregate grid to ~400 m cells for the overview. Source grid stays at native resolution.
    density = defaultdict(float)
    for x, y, n in cells:
        px, py = xy(x, y)
        density[(math.floor(px / 400), math.floor(py / 400))] += n
    data = dict(
        summary=summary,
        originSnap=start[4].tolist(),
        places=pois,
        points=coords,
        parents=parents,
        repairs=ranking,
        patch=best,
        example=example,
        categories=CATS,
        roads=carto,
        roadnames=names,
        districts=districts,
        crossings=crossings,
        archive=[[xy(a["lon"], a["lat"]), a["name"], a["dataset"]] for a in archive],
        population=[[x * 400, y * 400, round(n)] for (x, y), n in density.items()],
        barriers=[
            [raw[k], t.get("kerb", "")]
            for k, t in marks.items()
            if k in raw and "kerb" in t
        ],
    )
    annotate_services(pois)
    data["planning"] = planning.build(pos, net, snap, start, pois, ranking, cells, xy)
    evidence = json.loads((DATA / "metro-evidence.json").read_text())
    data["metro"] = metro.extract(DATA / "network.osm.pbf", xy, R, evidence, pois)
    attach_extra_sources(data)
    data["access"] = access.build(survey, keys, pos, net, start, pois, parents, R)
    data["access"]["services"] = access.services(survey, pois, DATA)
    data["access"]["stats"]["services"] = Counter(
        item["kind"] for item in data["access"]["services"]
    )
    (OUT / "access-summary.json").write_text(
        json.dumps(data["access"]["stats"], ensure_ascii=False, indent=2) + "\n"
    )
    make_page(data)
    print(summary, flush=True)


def export(out, ranking, pois, archive):
    with (out / "archive-matches.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as file:
        fields = [
            "dataset",
            "id",
            "name",
            "lon",
            "lat",
            "category",
            "nearby_place",
            "gap_m",
        ]
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(archive)

    with (out / "destinations.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "name",
                "category",
                "lon",
                "lat",
                "radius_m",
                "route_to_approach_m",
                "endpoint",
                "snap_m",
                "wheelchair",
                "entrance_wheelchair",
                "entrance_osm_id",
                "sources",
            ]
        )
        for p in pois:
            writer.writerow(
                [
                    p["name"],
                    CATS[p["cat"]],
                    *lonlat(p["p"]),
                    p["air"],
                    p.get("length"),
                    p["entry"],
                    p["gap"],
                    p["wc"],
                    p.get("entry_wc", ""),
                    p.get("door_id", ""),
                    "|".join(p["source"]),
                ]
            )
    with (out / "repairs.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "osm_node",
                "lon",
                "lat",
                "new_destinations",
                "shorter_routes",
                "sum_saved_m",
            ]
        )
        for r in ranking:
            w.writerow(
                [r["osm"], *lonlat(r["point"]), r["opened"], r["shorter"], r["metres"]]
            )


def annotate_services(places):
    evidence = json.loads((DATA / "service-evidence.json").read_text())
    for place in places:
        match = next(
            (evidence["places"][s] for s in place["source"] if s in evidence["places"]),
            None,
        )
        if match:
            place["address_evidence"] = {
                **match,
                "url": evidence["operator"],
                "address": evidence["address"],
            }


def attach_extra_sources(data):
    data["terrain"] = json.load(gzip.open(DATA / "surface.json.gz"))
    catalogue = json.load(gzip.open(DATA / "metro-crosscheck.json.gz"))
    metro.crosscheck(data["metro"], catalogue, xy)


def make_page(data):
    with gzip.open(ROOT / "data/moscow-city/atlas.json.gz") as f:
        data["city"] = json.load(f)
    calc = ROOT / "data/moscow-calculation"
    with gzip.open(calc / "model.json.gz") as f:
        data["cityCalc"] = json.load(f)
    template = (ROOT / "src/map.html").read_text()
    for key, name in [
        ("__CITY_NETWORK__", "network.bin.gz"),
        ("__CITY_HOME__", "home.bin.gz"),
    ]:
        template = template.replace(
            key, base64.b64encode((calc / name).read_bytes()).decode()
        )
    packed = base64.b64encode(
        gzip.compress(
            json.dumps(
                data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode(),
            mtime=0,
        )
    ).decode()
    for token, name in (
        ("__PLANNER_JS__", "planner.js"),
        ("__PLANNING_UI__", "planning-ui.js"),
        ("__ACCESS_UI__", "access-ui.js"),
        ("__CITY_UI__", "city-ui.js"),
        ("__CITY_SOLVER__", "city-solver.js"),
        ("__CALC_UI__", "city-calculation-ui.js"),
    ):
        template = template.replace(token, (ROOT / "src" / name).read_text())
    page = OUT / "map.html"
    page.write_text(template.replace("__PACKED_DATA__", packed))
    with zipfile.ZipFile(
        OUT / "moscow-map.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=5
    ) as z:
        z.write(page, "map.html")
        for path in sorted((ROOT / "data/licenses").iterdir()):
            z.write(path, "licenses/" + path.name)
        z.writestr(
            "Прочти.txt",
            "Распакуйте архив и откройте map.html в браузере. Источники и метод: https://github.com/datadmitry/geo",
        )


if __name__ == "__main__":
    main()
