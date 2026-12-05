"""Compare one repair selected in three ways, using the same Moscow snapshot."""

import csv
import gzip
import json
from scipy.spatial import cKDTree
from moscow import DATA, OUT, xy


def main():
    with (OUT / "repairs.csv").open() as file:
        repairs = list(csv.DictReader(file))
    with (OUT / "destinations.csv").open(encoding="utf-8-sig") as file:
        health = [
            xy(float(p["lon"]), float(p["lat"]))
            for p in csv.DictReader(file)
            if p["category"] == "Поликлиники и медицина"
        ]
    cells = json.load(gzip.open(DATA / "ghsl.json.gz"))
    centres = cKDTree([xy(x, y) for x, y, _ in cells])
    clinics = cKDTree(health)
    for r in repairs:
        point = xy(float(r["lon"]), float(r["lat"]))
        r["population_250m"] = round(
            sum(cells[j][2] for j in centres.query_ball_point(point, 250)), 1
        )
        r["nearest_medical_m"] = round(float(clinics.query(point)[0]), 1)
    methods = {
        "near_population": max(repairs, key=lambda r: r["population_250m"]),
        "near_healthcare": min(repairs, key=lambda r: r["nearest_medical_m"]),
        "route_effect": repairs[0],
    }
    (OUT / "comparison.json").write_text(
        json.dumps(methods, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
