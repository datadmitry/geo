"""Audit the published million-ruble scenario with full, uncompressed shortest paths."""

import argparse
import json
import pickle
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from planning import SERVICES

ROOT = Path(__file__).resolve().parents[1]


def verify(cache):
    result = json.loads((ROOT / "results/moscow/city-calculation.json").read_text())
    case = next(row for row in result["scenarios"] if row["budget_rub"] == 1000000)
    with (cache / "network.pkl").open("rb") as file:
        pos, net, state, _, gates, places, cells, edge, fraction, gap = pickle.load(
            file
        )
    selected = {row["osm"] for row in case["works"]}
    ids = [i for i, gate in enumerate(gates) if gate["osm"] in selected]
    a, b, weight_m, _, g, h = net
    length = np.rint(weight_m * 1000)
    left = np.rint(length[edge] * fraction)
    right = length[edge] - left
    offset = np.rint(gap * 1000)
    origins = np.flatnonzero(gap[len(places) : -1] <= 100) + len(places)
    targets = np.array(
        [
            i
            for i, p in enumerate(places)
            if p["wc"] not in {"no", "assisted"} and gap[i] <= 40
        ]
    )
    population = np.array([c[2] for c in cells])[origins - len(places)]

    def solve(sources, ends, repaired):
        use = (
            np.isin(state, [0, 2, 3])
            & ((g < 0) | np.isin(g, repaired))
            & ((h < 0) | np.isin(h, repaired))
        )
        n = len(pos)
        seed = np.full(n, np.inf)
        np.minimum.at(seed, a[edge[sources]], offset[sources] + left[sources])
        np.minimum.at(seed, b[edge[sources]], offset[sources] + right[sources])
        reachable = np.flatnonzero(np.isfinite(seed))
        graph = coo_matrix(
            (
                np.r_[length[use], length[use], seed[reachable]],
                (
                    np.r_[a[use], b[use], np.full(len(reachable), n)],
                    np.r_[b[use], a[use], reachable],
                ),
            ),
            shape=(n + 1, n + 1),
        ).tocsr()
        distance = dijkstra(graph, indices=n)
        answer = np.minimum(
            distance[a[edge[ends]]] + left[ends], distance[b[edge[ends]]] + right[ends]
        )
        # Sources and destinations projected onto the same segment can meet partway along it.
        same_edge = {}
        for i in sources:
            same_edge.setdefault(edge[i], []).append((left[i], offset[i]))
        for j, i in enumerate(ends):
            for x, delta in same_edge.get(edge[i], []):
                answer[j] = min(answer[j], abs(x - left[i]) + delta)
        return answer + offset[ends]

    assumptions = result["assumptions"]
    share = assumptions["share"]
    threshold = assumptions["speed_kmh"] * 1e6 * assumptions["within_minutes"] / 60
    saved = 0
    shorter = np.zeros(len(population), bool)
    first_access = np.zeros(len(population), bool)
    for category in SERVICES:
        sources = targets[[places[i]["cat"] == category for i in targets]]
        old = solve(sources, origins, [])
        new = solve(sources, origins, ids)
        faster = np.isfinite(new) & np.isfinite(old) & (old >= new + 1000)
        first_access |= np.isfinite(new) & ~np.isfinite(old)
        shorter |= faster
        saved += (population[faster] * (old[faster] - new[faster])).sum()
        gain = population[(new <= threshold) & (old > threshold)].sum() * share
        assert abs(gain - case["gained_15min_access"][category]) <= 0.0051, category
    hours = (
        saved
        / 1e6
        * share
        * assumptions["trips_one_way_per_week"]
        / len(SERVICES)
        / assumptions["speed_kmh"]
    )
    assert (
        abs(
            population[first_access].sum() * share
            - case["estimated_people_with_new_service"]
        )
        <= 0.0051
    )
    assert abs(hours - case["estimated_person_hours_per_week"]) <= 0.00051
    assert (
        abs(
            population[shorter].sum() * share
            - case["estimated_people_with_shorter_paths"]
        )
        <= 0.0051
    )
    old = solve([-1], targets, [])
    new = solve([-1], targets, ids)
    assert (np.isfinite(old) & np.isfinite(new) & (old >= new + 1000)).sum() == case[
        "reference_shorter"
    ]
    assert (np.isfinite(new) & ~np.isfinite(old)).sum() == case[
        "reference_newly_reachable"
    ]
    print(
        f"Full graph validated: {hours:.3f} person-hours/week; {case['reference_shorter']} shorter paths."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "cache", type=Path, help="directory populated by city_network.py"
    )
    verify(parser.parse_args().cache)
