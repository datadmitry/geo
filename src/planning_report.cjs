/* Recreate the published example using the same offline data and calculator as the map. */
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const RepairPlanner = require("./planner.js");
const dir = path.join(__dirname, "../results/moscow");
const html = fs.readFileSync(path.join(dir, "map.html"), "utf8");
const data = JSON.parse(
  zlib.gunzipSync(
    Buffer.from(html.match(/id="payload"[^>]*>\s*([^<]+)/)[1], "base64"),
  ),
);
const model = data.planning,
  planner = new RepairPlanner(model);
const settings = {
  budget_rub: 1000000,
  unit_rub: 250000,
  share: 0.01,
  speed_kmh: 3,
  trips_per_week: 5,
  threshold_min: 15,
};
const plan = planner.plan(
  settings.budget_rub,
  model.gates.map(() => settings.unit_rub),
);
function summarize(ids) {
  const d = planner.evaluate(ids, true);
  return {
    osm_nodes: ids.map((i) => model.gates[i]),
    cost_rub: ids.length * settings.unit_rub,
    people_saving_time: d.timePeople * settings.share,
    person_hours_week:
      ((d.saved / 1e6) * settings.share * settings.trips_per_week) /
      model.services.length /
      (1000 * settings.speed_kmh),
    home_shorter: d.home.shorter,
    home_new: d.home.opened,
    home_before: model.home_reachable,
    threshold_gains: Object.fromEntries(
      model.services.map((s, i) => [s, d.services[i].within * settings.share]),
    ),
  };
}
const example = {
  settings,
  origins: model.cells.length,
  ranked_points: model.gates.length,
  result: summarize(plan.ids),
  steps: plan.ids.map((_, i) => summarize(plan.ids.slice(0, i + 1))),
  metro: {
    stations: data.metro.stations.length,
    lines: Object.keys(data.metro.lines).length,
    marked_station_and_entrance: data.metro.stations.filter(
      (s) => s.status === "candidate",
    ).length,
    documented_without_assistance: data.metro.stations.filter(
      (s) => s.status === "documented",
    ).length,
    matched_reference: data.metro.stations.filter((s) => s.crosscheck).length,
  },
};
fs.writeFileSync(
  path.join(dir, "planning-example.json"),
  JSON.stringify(example, null, 2) + "\n",
);
