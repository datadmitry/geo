"""Offline First Hill experiment: individual repairs and exact pairs at equal cost."""

import csv
import hashlib
import itertools
from collections import Counter
import json
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from model import ROOT, DATA, make_model


def main():
    manifest = json.loads((DATA / "manifest.json").read_text())
    for item in manifest["layers"].values():
        assert (
            hashlib.sha256((DATA / item["file"]).read_bytes()).hexdigest()
            == item["sha256"]
        )
    m = make_model()
    a, b, dist, g, h, cross = np.array(m["edges"]).T
    a, b, g, h = (v.astype(int) for v in (a, b, g, h))
    origins = np.array([v["node"] for v in m["origins"]])
    targets = np.array([v["node"] for v in m["doors"]])
    gates = m["gates"]
    candidates = [
        i for i, v in enumerate(gates) if v["inner"] and v["state"] == "missing"
    ]

    def route(opened=(), strict=False):
        blocked = np.array(
            [
                v["state"] == "missing"
                or strict
                and v["state"] in {"unknown", "conflict"}
                for v in gates
            ]
            + [False]
        )
        blocked[list(opened)] = False
        use = ~(blocked[g] | blocked[h])
        mat = coo_matrix(
            (dist[use], (a[use], b[use])), shape=(len(m["points"]),) * 2
        ).tocsr()
        return dijkstra(mat + mat.T, indices=targets)[:, origins]

    base = route()

    def score(now, old):
        existing = np.isfinite(old) & np.isfinite(now)
        return int((~np.isfinite(old) & np.isfinite(now)).sum()), round(
            float((old[existing] - now[existing]).sum()), 1
        )

    def row(ids):
        new, save = score(route(ids), base)
        return dict(ids=[gates[i]["osm"] for i in ids], opened=new, saved_m=save)

    singles = [row([i]) for i in candidates]
    pairs = [row(c) for c in itertools.combinations(candidates, 2)]
    for items in (singles, pairs):
        items.sort(key=lambda i: (-i["opened"], -i["saved_m"], i["ids"]))
    pos = {v["osm"]: i for i, v in enumerate(gates)}
    coords = np.array(m["points"])

    def demand(i):
        d = np.linalg.norm(coords[origins] - coords[gates[i]["node"]], axis=1)
        return sum(d <= 200)

    def facility(i):
        return np.linalg.norm(coords[targets] - coords[gates[i]["node"]], axis=1).min()

    comparison = {}
    for name, pick in [
        ("density", sorted(candidates, key=lambda i: (-demand(i), i))[:2]),
        ("near_service", sorted(candidates, key=facility)[:2]),
        ("best_single", [pos[v["ids"][0]] for v in singles[:2]]),
        ("exact_pair", [pos[k] for k in pairs[0]["ids"]]),
    ]:
        comparison[name] = row(pick)
        comparison[name]["conservative"] = score(route(pick, True), route(strict=True))
    output = ROOT / "results" / "seattle"
    output.mkdir(parents=True, exist_ok=True)
    stats = dict(
        origins=len(origins),
        origin_types=dict(Counter(o["type"] for o in m["origins"])),
        doors=m["doors"],
        pairs_tested=len(pairs),
        od=int(base.size),
        reachable=int(np.isfinite(base).sum()),
        gates=dict(Counter(v["state"] for v in gates if v["inner"])),
        comparison=comparison,
        unmatched_missing=m["unmatched"],
    )
    (output / "summary.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n"
    )
    with (output / "repair-ranking.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["osm_ids", "new_pairs", "saved_metres"])
        writer.writerows(
            ["+".join(item["ids"]), item["opened"], item["saved_m"]]
            for item in singles + pairs
        )
    # Spatial evidence, including conflicting observations and their collection dates.
    feats = []
    from model import WEST, SOUTH, SX, SY

    for gate in gates:
        if gate["inner"]:
            x, y = m["points"][gate["node"]]
            feats.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [WEST + x / SX, SOUTH + y / SY],
                    },
                    "properties": gate,
                }
            )
    (output / "matched-gates.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": feats},
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    print(
        {k: v for k, v in stats.items() if k not in ("doors", "unmatched_missing")},
        "doors",
        len(targets),
    )


if __name__ == "__main__":
    main()
