"""Compile exact conditional improvements to city residents' nearest services."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import heapq
import json
from pathlib import Path
import pickle
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, connected_components
import city_network as cn
import planning


def packed(x):
    return np.where(np.isfinite(x), np.rint(x), -1).astype("int64").tolist()


def multisource(graph, a, b, da, db):
    n = graph.shape[0]
    costs = np.full(n, np.inf)
    np.minimum.at(costs, a, da)
    np.minimum.at(costs, b, db)
    nodes = np.flatnonzero(np.isfinite(costs))
    coo = graph.tocoo()
    mat = coo_matrix(
        (
            np.r_[coo.data, costs[nodes]],
            (np.r_[coo.row, np.full(len(nodes), n)], np.r_[coo.col, nodes]),
        ),
        shape=(n + 1, n + 1),
    ).tocsr()
    return dijkstra(mat, indices=n)[:n]


def alternatives(labels, mask, d):
    if any((m & mask) == m and v <= d for m, v in labels.items()):
        return False
    for m in [m for m, v in labels.items() if (mask & m) == mask and d <= v]:
        del labels[m]
    labels[mask] = d
    return True


def field(model, service, targets, home=False):
    a, b, w, g, h, open_, closed, edges, left, right, gap = model
    s = edges[service]
    before = multisource(
        closed, a[s], b[s], left[service] + gap[service], right[service] + gap[service]
    )
    best = multisource(
        open_, a[s], b[s], left[service] + gap[service], right[service] + gap[service]
    )
    active = np.flatnonzero(best < before)
    nd = len(active)
    ix = np.full(len(before), -1, dtype=np.int32)
    ix[active] = np.arange(nd)
    # A shortest improved prefix must be strictly better than its free baseline.
    links = []
    seeds = []
    for src, dst in ((a, b), (b, a)):
        use = np.flatnonzero(
            (ix[dst] >= 0) & (best[src] + w < before[dst]) & (np.isfinite(best[src]))
        )
        for j in use:
            u, v = int(ix[src[j]]), int(ix[dst[j]])
            g1, g2 = int(g[j]), int(h[j])
            dist = int(w[j])
            if u >= 0:
                links.append((u, v, dist, g1, g2))
            if (g1 >= 0 or g2 >= 0) and before[src[j]] + dist < before[dst[j]]:
                seeds.append((v, int(before[src[j]]) + dist, g1, g2))
    match = defaultdict(list)
    for i in service:
        match[edges[i]].append((left[i], gap[i]))
    tgt = edges[targets]
    direct = np.array(
        [
            min(
                (
                    abs(left[i] - offset) + cost
                    for offset, cost in match.get(edges[i], ())
                ),
                default=np.inf,
            )
            for i in targets
        ]
    )

    def terminal(dist):
        return (
            np.minimum.reduce(
                (dist[a[tgt]] + left[targets], dist[b[tgt]] + right[targets], direct)
            )
            + gap[targets]
        )

    old = terminal(before)
    opened = terminal(best)
    eligible = np.flatnonzero(opened < old)
    rows = [
        [
            int(i),
            int(old[i]) if np.isfinite(old[i]) else -1,
            int(ix[a[tgt[i]]]),
            int(left[targets[i]] + gap[targets[i]]),
            int(ix[b[tgt[i]]]),
            int(right[targets[i]] + gap[targets[i]]),
        ]
        for i in eligible
    ]
    print(
        "field",
        len(service),
        len(targets),
        "active",
        nd,
        len(links),
        len(seeds),
        len(rows),
        flush=True,
    )
    if home:
        return (
            dict(base=packed(before[active]), links=links, seeds=seeds, rows=rows),
            old,
        )
    # Pareto labels: a cheaper path requiring a subset of the same works dominates.
    adj = defaultdict(list)

    def mask(x, y):
        return (1 << x if x >= 0 else 0) | (1 << y if y >= 0 else 0)

    for u, v, d, x, y in links:
        adj[u].append((v, d, mask(x, y)))
    labels = defaultdict(dict)
    queue = [(d, v, mask(g1, g2)) for v, d, g1, g2 in seeds]
    heapq.heapify(queue)
    while queue:
        d, u, need = heapq.heappop(queue)
        if not alternatives(labels[u], need, d):
            continue
        for v, wj, more in adj[u]:
            cost = d + wj
            if cost < before[active[v]]:
                heapq.heappush(queue, (cost, v, need | more))
    output = []
    for i, base, u, du, v, dv in rows:
        solutions = {}
        for node, delta in ((u, du), (v, dv)):
            for need, cost in labels.get(node, {}).items():
                if base < 0 or cost + delta < base:
                    alternatives(solutions, need, cost + delta)
        if not solutions or min(solutions.values()) != opened[i]:
            raise ValueError("Incomplete all-open frontier")
        output.append(
            [
                i,
                base,
                [
                    [[k for k in range(s.bit_length()) if s & (1 << k)], int(d)]
                    for s, d in solutions.items()
                ],
            ]
        )
    return output, old


def write_graph(pos, net, state, ways, components):
    a, b, _, mode, g, h = net
    # Columnar little endian values keep the city graph compact and file:// compatible.
    columns = [
        ("x", "<i4", np.rint(pos[:, 0] * 10)),
        ("y", "<i4", np.rint(pos[:, 1] * 10)),
        ("component", "<i4", components),
        ("a", "<i4", a),
        ("b", "<i4", b),
        ("way", "<u4", ways),
        ("g", "<i2", g),
        ("h", "<i2", h),
        ("state", "u1", state),
        ("mode", "u1", mode),
    ]
    return write_columns("network.bin.gz", columns)


def pack_home(home):
    links = np.asarray(sorted(home.pop("links")), dtype=np.int32).reshape(-1, 5)
    base = home.pop("base")
    offsets = np.r_[0, np.cumsum(np.bincount(links[:, 0], minlength=len(base)))]
    columns = [
        ("base", "<i4", base),
        ("offsets", "<i4", offsets),
        ("v", "<i4", links[:, 1]),
        ("weight", "<i4", links[:, 2]),
        ("g", "<i2", links[:, 3]),
        ("h", "<i2", links[:, 4]),
    ]
    home["layout"] = write_columns("home.bin.gz", columns)


def write_columns(filename, columns):
    layout = []
    off = 0
    with (cn.OUT / filename).open("wb") as file, gzip.GzipFile(
        fileobj=file, mode="wb", mtime=0, compresslevel=7
    ) as f:
        for name, dtype, values in columns:
            align = (-off) % 4
            f.write(bytes(align))
            off += align
            col = np.asarray(values, dtype=dtype)
            f.write(col.tobytes())
            layout.append([name, dtype, off, len(col)])
            off += col.nbytes
    return layout


def write_manifest():
    sources = json.loads((cn.CITY / "manifest.json").read_text())
    names = (
        "network.bin.gz",
        "model.json.gz",
        "home.bin.gz",
        "population.json.gz",
        "summary.json",
    )
    files = {}
    for name in names:
        path = cn.OUT / name
        with path.open("rb") as stream:
            files[name] = {
                "bytes": path.stat().st_size,
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            }
    manifest = {
        "osm": {
            "attribution": sources["attribution"],
            "license": sources["license"],
            "timestamp": sources["source_timestamp_utc"],
            "file": "../moscow-city/inside-mkad.osm.pbf",
            "sha256": sources["files"]["inside-mkad.osm.pbf"]["sha256"],
        },
        "population": {
            "attribution": "European Commission, Joint Research Centre, GHS-POP R2023A, epoch 2020",
            "source": cn.GHSL,
            "terms": "https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php",
        },
        "boundary": "../moscow-city/mkad.geojson",
        "files": files,
    }
    (cn.OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )


def compile_city(cache):
    with (cache / "network.pkl").open("rb") as f:
        pos, net, state, ways, gates, pois, cells, edges, t, gap = pickle.load(f)
    a, b, w, mode, g, h = net
    allowed = np.isin(state, [0, 2, 3])
    weight = np.rint(w * 1000).astype("int32")
    free = allowed & (g < 0) & (h < 0)
    baseline = planning.matrix(pos, a, b, weight, free)
    all_open = planning.matrix(pos, a, b, weight, allowed)
    _, comp = connected_components(baseline, directed=False)
    layout = write_graph(pos, net, state, ways, comp)
    # Arcs for permanently blocked ways must never enter sparse propagation.
    # An infinite arc weights out those rows without changing the snap indices.
    ww = np.where(allowed, weight.astype(float), np.inf)
    left = np.rint(weight[edges] * t).astype("int32")
    right = weight[edges] - left
    gap_mm = np.rint(gap * 1000).astype("int32")
    model = (a, b, ww, g, h, all_open, baseline, edges, left, right, gap_mm)
    valid_cells = np.flatnonzero(gap[len(pois) : -1] <= 100)
    cell_rows = [cells[i] for i in valid_cells]
    origins = valid_cells + len(pois)
    eligible = np.array(
        [
            i
            for i, p in enumerate(pois)
            if p["wc"] not in {"no", "assisted"} and gap[i] <= 40
        ],
        dtype=int,
    )
    services = []
    base = []
    groups = []
    for category in planning.SERVICES:
        points = np.array([i for i in eligible if pois[i]["cat"] == category])
        changes, old = field(model, points, origins)
        for i, _, sol in changes:
            gates_used = set(j for mask, _ in sol for j in mask)
            linked = [group for group in groups if group & gates_used]
            groups = [group for group in groups if not (group & gates_used)] + [
                set.union(gates_used, *linked)
            ]
        services.append(changes)
        base.append(old)
    home, home_old = field(model, [len(edges) - 1], eligible, True)
    pack_home(home)
    for row in home["rows"]:
        row[0] = int(eligible[row[0]])
    for p, e, frac, distance in zip(pois, edges, t, gap):
        p["anchor"] = [int(e), round(float(frac), 7)] if distance <= 40 else None
        p["gap"] = round(float(distance), 1)
    meta = dict(
        layout=layout,
        places=pois,
        repairs=gates,
        components=sorted([sorted(s) for s in groups]),
        cells=cell_rows,
        services=planning.SERVICES,
        baseline=packed(np.array(base).T),
        changes=services,
        home=home,
        gates=[r["osm"] for r in gates],
        home_total=len(eligible),
        home_reachable=int(np.isfinite(home_old).sum()),
        excluded_population=round(
            sum(c[2] for c in cells) - sum(c[2] for c in cell_rows)
        ),
    )
    cn.save("model.json.gz", meta)
    info = dict(
        nodes=len(pos),
        edges=len(a),
        gates=len(gates),
        places=len(pois),
        origins=len(origins),
        services=len(services),
        grid_population=round(sum(c[2] for c in cell_rows)),
        excluded_population=meta["excluded_population"],
        group_sizes=sorted(map(len, groups), reverse=True),
        changes=list(map(len, services)),
        sample_home=len(home["rows"]),
        status_segments={str(i): int(np.count_nonzero(state == i)) for i in range(5)},
    )
    (cn.OUT / "summary.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n"
    )
    write_manifest()
    print(info, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    compile_city(parser.parse_args().cache)
