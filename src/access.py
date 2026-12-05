"""Evidence for independent wheelchair travel, before repairs, from the pilot origin."""

from collections import Counter
from datetime import date
import math
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

UNKNOWN, RED, YELLOW, GREEN, ASSISTED = range(5)
CELL = 100


def classify(t, width, slope, day):
    if t.get("wheelchair") == "no" or (
        t.get("highway") == "steps" and t.get("ramp:wheelchair") != "yes"
    ):
        return RED, "Запрет для коляски или лестница без отмеченного пандуса"
    if (width is not None and width < 0.8) or (slope is not None and slope > 8):
        return RED, "Ширина менее 80 см или уклон более 8% по данным OSM"
    if t.get("surface") in {"mud", "sand", "deep_gravel"} or t.get("smoothness") in {
        "very_bad",
        "horrible",
        "very_horrible",
        "impassable",
    }:
        return RED, "Покрытие исключено из профиля коляски"
    if t.get("wheelchair") == "assisted":
        return ASSISTED, "OSM указывает обязательную помощь"
    if slope is not None and slope >= 5:
        return YELLOW, f"Указанный уклон {slope:g}%"
    if width is not None and width < 1:
        return YELLOW, f"Указанная ширина {width:g} м"
    if t.get("wheelchair") == "limited" or t.get("highway") == "steps":
        return YELLOW, "Ограниченная доступность или лестница с отмеченным пандусом"
    if t.get("surface") in {
        "cobblestone",
        "sett",
        "gravel",
        "fine_gravel",
        "ground",
        "unpaved",
        "dirt",
        "grass",
        "pebblestone",
    } or t.get("smoothness") in {"bad", "intermediate"}:
        return YELLOW, "Неровное или негладкое покрытие по данным OSM"
    if t.get("wheelchair") == "yes" and t.get("check_date:wheelchair"):
        try:
            checked = date.fromisoformat(t["check_date:wheelchair"])
            if 0 <= (day - checked).days <= 365:
                return (
                    GREEN,
                    f"Доступность коляски проверена {checked.isoformat()} по OSM",
                )
        except ValueError:
            pass
    return UNKNOWN, ""


class Survey:
    def __init__(self, day):
        self.day = day
        self.segments = {}
        self.closed = []
        self.node_references = {}
        self.evidence = []
        self.tram = set()
        self.bus = set()
        self.assisted_nodes = set()
        self.assisted_places = set()

    def closed_at_node(self, osm_id, left, right):
        if osm_id not in self.node_references:
            self.node_references[osm_id] = len(self.evidence)
            self.evidence.append(
                [
                    "node/" + str(osm_id),
                    "На узле пути отмечено препятствие или запрет доступа.",
                ]
            )
        self.closed.append((left, right, self.node_references[osm_id]))

    def way(self, tags, ids, coords, osm_id, width, slope):
        state, reason = classify(tags, width, slope, self.day)
        if state == UNKNOWN:
            return
        evidence = len(self.evidence)
        self.evidence.append(["way/" + str(osm_id), reason])
        for a, b, p, q in zip(ids, ids[1:], coords, coords[1:]):
            if a == b:
                continue
            if state == RED:
                self.closed.append((p, q, evidence))
            else:
                key = (min(a, b), max(a, b))
                old = self.segments.get(key)
                priority = {ASSISTED: 3, YELLOW: 2, GREEN: 1}
                if old is None or priority[state] > priority[old[0]]:
                    self.segments[key] = (state, evidence)


def solve_profile(pos, net, allowed, start, places, base_parents, strict=False):
    a, b, w, _, _, _ = net
    sa, sb, st, sg, sq = start
    size = len(pos)
    pairs = {
        (min(int(u), int(v)), max(int(u), int(v)))
        for u, v in zip(a[allowed], b[allowed])
    }
    # The unmeasured connector at the origin also precludes an entirely verified ride.
    if (min(sa, sb), max(sa, sb)) not in pairs or (strict and sg > 0.05):
        return dict(parents=[], dest={}, start=False)
    weights = [math.dist(pos[n], sq) for n in (sa, sb)]
    matrix = coo_matrix(
        (
            np.r_[w[allowed], w[allowed], weights],
            (
                np.r_[a[allowed], b[allowed], size, size],
                np.r_[b[allowed], a[allowed], sa, sb],
            ),
        ),
        shape=(size + 1, size + 1),
    ).tocsr()
    dist, parents = dijkstra(matrix, indices=size, return_predecessors=True)
    diff = np.flatnonzero(parents != base_parents)
    dest = {}
    for i, p in enumerate(places):
        if not p.get("anchor") or (strict and p["gap"] > 0.05):
            continue
        u, v, t = p["anchor"]
        if u != v and (min(u, v), max(u, v)) not in pairs:
            continue
        length = math.dist(pos[u], pos[v])
        options = [(dist[u] + length * t, u), (dist[v] + length * (1 - t), v)]
        if (u, v) == (sa, sb) or (u, v) == (sb, sa):
            options.append((abs(t - (st if u == sa else 1 - st)) * length, size))
        cost, end = min(options)
        if np.isfinite(cost):
            dest[i] = [round(cost + sg, 1), int(end)]
    return dict(
        parents=[[int(i), int(parents[i])] for i in diff], dest=dest, start=True
    )


def build(survey, keys, pos, net, start, places, parents, radius):
    a, b, w, _, g, h = net
    flags = np.zeros(len(a), dtype=np.int8)
    evidence = np.full(len(a), -1)
    for i, (u, v) in enumerate(zip(a, b)):
        x, y = keys[u], keys[v]
        record = survey.segments.get((min(x, y), max(x, y)))
        if record:
            flags[i], evidence[i] = record
        if x in survey.assisted_nodes or y in survey.assisted_nodes:
            flags[i], evidence[i] = ASSISTED, -4
    flags[(g >= 0) | (h >= 0)] = RED
    evidence[(g >= 0) | (h >= 0)] = -2
    parent = np.asarray(parents)
    profiles = {}
    for name, allowed in (
        ("normal", flags != RED),
        ("careful", np.isin(flags, [UNKNOWN, GREEN])),
        ("verified", flags == GREEN),
    ):
        profiles[name] = solve_profile(
            pos,
            net,
            allowed & (flags != ASSISTED),
            start,
            places,
            parent,
            name == "verified",
        )
    # Reachability uses the permissive independent profile, including unknown segments.
    reach = parent.copy()
    for i, n in profiles["normal"]["parents"]:
        reach[i] = n
    inaccessible = (
        (reach[a] < 0) & (reach[b] < 0)
        if profiles["normal"]["start"]
        else np.ones(len(a), bool)
    )
    isolated = inaccessible & (flags != ASSISTED) & (flags != RED)
    flags[isolated], evidence[isolated] = RED, -1
    extras = np.asarray([[*p, *q] for p, q, _ in survey.closed], dtype=float).reshape(
        -1, 4
    )
    geom = np.concatenate((np.column_stack((pos[a], pos[b])), extras))
    states = np.r_[flags, np.full(len(extras), RED)]
    refs = np.r_[evidence, [v for _, _, v in survey.closed]].astype(int)
    # Samples at most 35 m apart. Only samples inside the pilot disk contribute to area shading.
    p, q = geom[:, :2], geom[:, 2:]
    n = np.maximum(1, np.ceil(np.linalg.norm(q - p, axis=1) / 35).astype(int))
    span = math.ceil(radius / CELL)
    counts = np.zeros((2 * span, 2 * span, 5), dtype=np.int32)
    for j in range(int(n.max())):
        use = np.flatnonzero(n > j)
        pts = p[use] + (q[use] - p[use]) * ((j + 0.5) / n[use])[:, None]
        inside = np.sum(pts**2, axis=1) < radius**2
        grid = np.floor(pts[inside] / CELL).astype(int) + span
        np.add.at(counts, (grid[:, 0], grid[:, 1], states[use[inside]]), 1)
    cells = [
        [int(x - span), int(y - span), *counts[x, y].tolist()]
        for x, y in np.argwhere(counts.sum(axis=2) > 0)
    ]
    lines = []
    cl = Counter()
    for i in np.flatnonzero(
        (states != UNKNOWN)
        & (np.minimum(np.linalg.norm(p, axis=1), np.linalg.norm(q, axis=1)) <= radius)
    ):
        lines.append(
            [int(states[i]), *np.rint(geom[i]).astype(int).tolist(), int(refs[i])]
        )
        cl[int(states[i])] += 1
    return dict(
        size=CELL,
        cells=cells,
        lines=lines,
        evidence=survey.evidence,
        profiles=profiles,
        stats=dict(
            segments={
                label: cl[code]
                for code, label in [
                    (RED, "red"),
                    (YELLOW, "yellow"),
                    (GREEN, "green"),
                    (ASSISTED, "assisted"),
                ]
            },
            sampled_cells=len(cells),
            routes={k: len(v["dest"]) for k, v in profiles.items()},
        ),
    )


def services(survey, places, folder):
    import json
    from urllib.parse import urljoin

    rules = json.loads((folder / "assistance.json").read_text())
    entries = []
    for i, p in enumerate(places):
        sources = set(p["source"])
        matched = sources.intersection(rules["facilities"])
        if matched:
            entries.append(
                dict(place=i, kind="place", **rules["facilities"][min(matched)])
            )
        elif sources & survey.tram:
            entries.append(dict(place=i, kind="transport", **rules["tram"]))
        elif sources & survey.bus:
            entries.append(dict(place=i, kind="transport", **rules["bus"]))
        elif sources & survey.assisted_places:
            ref = min(sources & survey.assisted_places)
            entries.append(
                dict(
                    place=i,
                    kind="place",
                    label="Требуется сопровождение",
                    condition="OSM указывает wheelchair=assisted для этого объекта.",
                    url=urljoin(
                        "https://www.openstreetmap.org/",
                        ("node/" if ref[0] == "n" else "way/") + ref[1:],
                    ),
                )
            )
    return entries
