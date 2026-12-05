"""Compress a pedestrian graph for exact joint repair scenarios in the offline map."""

import math
from collections import defaultdict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

SERVICES = ("med", "pharm", "food", "bank", "gov", "social")


def grid_origins(cells, project, snap):
    groups = defaultdict(lambda: np.zeros(3))
    for lon, lat, weight in cells:
        if weight <= 0:
            continue
        x, y = project(lon, lat)
        groups[math.floor(x / 200), math.floor(y / 200)] += (
            x * weight,
            y * weight,
            weight,
        )
    origins, excluded = [], 0
    for xw, yw, weight in groups.values():
        point = [xw / weight, yw / weight]
        a, b, t, gap, _ = snap.near(point)
        if gap <= 100:
            origins.append((point, weight, (a, b, t), gap))
        else:
            excluded += weight
    return origins, excluded


def matrix(pos, a, b, weight, use):
    u, v, w = a[use], b[use], weight[use]
    return coo_matrix(
        (np.r_[w, w], (np.r_[u, v], np.r_[v, u])), shape=(len(pos),) * 2
    ).tocsr()


class Contacts:
    """Locations projected on walking segments, with offsets to both ends."""

    def __init__(self, pos, anchors, gaps):
        nodes = np.asarray(anchors).reshape((-1, 3))
        self.a, self.b = nodes[:, :2].T.astype(int)
        self.t = nodes[:, 2]
        self.length = np.linalg.norm(pos[self.a] - pos[self.b], axis=1)
        self.da = self.t * self.length
        self.db = (1 - self.t) * self.length
        self.gap = np.asarray(gaps)

    def distances(self, d):
        return np.minimum(d[self.a] + self.da, d[self.b] + self.db) + self.gap

    def direct(self, other):
        """Shortcuts on a shared segment (its ends may both be farther away)."""
        by_segment = defaultdict(list)
        for a, b, t in zip(other.a, other.b, other.t):
            by_segment[a, b].append(t)
        result = np.full(len(self.a), np.inf)
        for i, (a, b, t) in enumerate(zip(self.a, self.b, self.t)):
            candidates = by_segment.get((a, b), ())
            if candidates:
                result[i] = (
                    min(abs(s - t) for s in candidates) * self.length[i] + self.gap[i]
                )
        return result

    def to_service(self, graph):
        # A virtual source connects to the closest service endpoint at every vertex.
        offsets = np.full(graph.shape[0], np.inf)
        np.minimum.at(offsets, self.a, self.da)
        np.minimum.at(offsets, self.b, self.db)
        nodes = np.flatnonzero(np.isfinite(offsets))
        graph = graph.tocoo()
        n = graph.shape[0]
        augmented = coo_matrix(
            (
                np.r_[graph.data, offsets[nodes]],
                (np.r_[graph.row, np.full(len(nodes), n)], np.r_[graph.col, nodes]),
            ),
            shape=(n + 1, n + 1),
        ).tocsr()
        return dijkstra(augmented, indices=n)[:n]


def encode(values):
    """Metres to millimetres. -1 denotes disconnected."""
    values = np.asarray(values)
    return (
        np.where(np.isfinite(values), np.round(values * 1000), -1)
        .astype("int64")
        .tolist()
    )


def build(pos, net, snap, start, places, ranking, cells, project):
    a, b, w, mode, g, h = net
    inside = [item["gate"] for item in ranking]
    closed = (g < 0) & (h < 0)
    eligible = ((g < 0) | np.isin(g, inside)) & ((h < 0) | np.isin(h, inside))
    baseline = matrix(pos, a, b, w, closed)
    all_open = matrix(pos, a, b, w, eligible)
    toggle = eligible & ~closed
    terminals = np.unique(np.r_[a[toggle], b[toggle]])
    ix = {int(n): j for j, n in enumerate(terminals)}
    gate_index = {v: j for j, v in enumerate(inside)}
    switches = [
        [
            ix[int(u)],
            ix[int(v)],
            round(float(length) * 1000),
            [gate_index[int(i)] for i in [left, right] if i >= 0],
        ]
        for u, v, length, left, right in zip(
            a[toggle], b[toggle], w[toggle], g[toggle], h[toggle]
        )
    ]
    origins, excluded = grid_origins(cells, project, snap)
    contacts = Contacts(pos, [v[2] for v in origins], [v[3] for v in origins])
    base_rows = []
    best_rows = []
    terminal_service = []
    open_service = []
    for cat in SERVICES:
        anchors = [
            p["anchor"]
            for p in places
            if p["cat"] == cat
            and p["wc"] != "no"
            and not p.get("address_evidence", {}).get("disputed")
            and p["anchor"] is not None
        ]
        service = Contacts(pos, anchors, np.zeros(len(anchors)))
        direct = contacts.direct(service)
        dist = service.to_service(baseline)
        base_rows.append(np.minimum(contacts.distances(dist), direct))
        terminal_service.append(encode(dist[terminals]))
        dist = service.to_service(all_open)
        open_service.append(dist[terminals])
        best_rows.append(np.minimum(contacts.distances(dist), direct))
    before = np.array(base_rows).T
    best = np.array(best_rows).T
    # Paths through new edges can only get shorter. A cell unaffected with every edge
    # open is also unaffected by every subset. Keep tiny changes for threshold queries.
    active = np.flatnonzero(np.any(best < before - 0.01, axis=1))
    candidates = [
        i
        for i, p in enumerate(places)
        if p["cat"] != "other"
        and p["wc"] != "no"
        and not p.get("address_evidence", {}).get("disputed")
        and p["anchor"] is not None
    ]
    targets = Contacts(
        pos, [places[i]["anchor"] for i in candidates], np.zeros(len(candidates))
    )
    home = Contacts(pos, [start[:3]], [start[3]])
    closed_dist = home.to_service(baseline)
    old = np.minimum(targets.distances(closed_dist), targets.direct(home)) + start[3]
    new = (
        np.minimum(targets.distances(home.to_service(all_open)), targets.direct(home))
        + start[3]
    )
    active_targets = np.flatnonzero(new < old - 0.01)
    dest = Contacts(
        pos,
        [places[candidates[i]]["anchor"] for i in active_targets],
        np.zeros(len(active_targets)),
    )
    origins_small = Contacts(
        pos, [origins[i][2] for i in active], [origins[i][3] for i in active]
    )
    terminal_grid = []
    terminal_targets = []
    terminal_matrix = []
    open_grid = []
    for n in terminals:
        open_grid.append(origins_small.distances(dijkstra(all_open, indices=int(n))))
        dist = dijkstra(baseline, indices=int(n))
        terminal_grid.append(encode(origins_small.distances(dist)))
        terminal_targets.append(encode(dest.distances(dist)))
        terminal_matrix.append(encode(dist[terminals]))
    # For a resident/service pair, any improving path that uses edge u-v must
    # satisfy the lower bound even when every repair is unlocked. Fuse all repairs
    # that could influence the same pair; different components have additive scores.
    bounds = np.array(open_grid).T
    components = []
    for j, cidx in enumerate(active):
        for c, service in enumerate(open_service):
            if not best[cidx, c] < before[cidx, c] - 0.01:
                continue
            gates = set()
            for u, v, mm, ids in switches:
                lower = (
                    min(bounds[j, u] + service[v], bounds[j, v] + service[u])
                    + mm / 1000
                )
                if np.isfinite(lower) and lower < before[cidx, c] + 0.10:
                    gates.update(ids)
            if gates:
                overlap = [old for old in components if old & gates]
                components = [old for old in components if not old & gates] + [
                    set.union(gates, *overlap)
                ]
    return dict(
        components=sorted([sorted(g) for g in components]),
        services=SERVICES,
        cells=[[round(p[0]), round(p[1]), round(n, 3)] for p, n, _, _ in origins],
        excluded_population=round(excluded),
        population_grid_m=200,
        snap_limit_m=100,
        baseline=encode(before),
        active=active.tolist(),
        terminal_service=terminal_service,
        terminal_graph=terminal_matrix,
        switches=switches,
        gates=[item["osm"] for item in ranking],
        terminal_grid=np.array(terminal_grid).T.tolist(),
        home_to_terminal=encode(closed_dist[terminals] + start[3]),
        targets=[candidates[i] for i in active_targets],
        home_before=encode(old[active_targets]),
        home_reachable=int(np.isfinite(old).sum()),
        home_total=len(candidates),
        terminal_targets=np.array(terminal_targets).T.tolist(),
    )
