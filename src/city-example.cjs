/* Reproduce the published budget and route examples from the same offline data as the map. */
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const {
  CityRepairPlanner,
  CityWalkingGraph,
  unpackColumns,
} = require("./city-solver.js");
const root = path.join(__dirname, "..");
const directory = path.join(root, "data/moscow-calculation");
function uncompress(name) {
  return zlib.gunzipSync(fs.readFileSync(path.join(directory, name)));
}
function columns(name, layout) {
  const b = uncompress(name);
  return unpackColumns(
    b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength),
    layout,
  );
}
function loadCity() {
  const model = JSON.parse(uncompress("model.json.gz"));
  const planner = new CityRepairPlanner(model);
  planner.homeNet = columns("home.bin.gz", model.home.layout);
  const graph = new CityWalkingGraph(columns("network.bin.gz", model.layout));
  return { model, planner, graph };
}
function generate() {
  const { model, planner, graph } = loadCity();
  const costs = model.gates.map(() => 250000);
  const reference = [55.639864, 37.500928];
  const sx = 111320 * Math.cos((reference[0] * Math.PI) / 180);
  function latlon([x, y]) {
    return [reference[0] + y / 111132, reference[1] + x / sx].map((v) =>
      Number(v.toFixed(7)),
    );
  }
  function approach(p) {
    return { e: p.anchor[0], t: p.anchor[1], gap: p.gap };
  }
  const start = graph.nearest([0, 0]);
  const scenarios = [0, 250000, 500000, 1000000].map((budget) => {
    const plan = planner.plan(budget, costs);
    const d = planner.evaluate(plan.ids, true);
    const example =
      d.home.examples.find((row) => row.old >= 0) || d.home.examples[0];
    let route = null;
    if (example) {
      const p = model.places[example.place],
        end = approach(p);
      const old = graph.route(start, end, "normal");
      const now = graph.route(start, end, "normal", new Set(plan.ids));
      if (
        !now ||
        Math.abs(now.metres - example.now / 1000) > 0.3 ||
        (example.old < 0
          ? old !== null
          : !old || Math.abs(old.metres - example.old / 1000) > 0.3)
      )
        throw Error("The interactive route and the budget example disagree");
      route = {
        osm: p.osm,
        name: p.name,
        destination_latlon: latlon(p.p),
        before_m: old ? Number(old.metres.toFixed(1)) : null,
        after_m: Number(now.metres.toFixed(1)),
      };
    }
    return {
      budget_rub: budget,
      spent_rub: plan.cost,
      works: plan.ids.map((i) => ({
        osm: model.gates[i],
        near: model.repairs[i].landmark,
        latlon: latlon(model.repairs[i].point),
      })),
      estimated_people_with_new_service: Number(
        (d.newPeople * 0.01).toFixed(2),
      ),
      estimated_people_with_shorter_paths: Number(
        (d.timePeople * 0.01).toFixed(2),
      ),
      estimated_person_hours_per_week: Number(
        (((d.saved / 1e6) * 0.01 * 5) / model.services.length / 3000).toFixed(
          3,
        ),
      ),
      gained_15min_access: Object.fromEntries(
        model.services.map((s, i) => [
          s,
          Number((d.services[i].within * 0.01).toFixed(2)),
        ]),
      ),
      reference_shorter: d.home.shorter,
      reference_newly_reachable: d.home.opened,
      route,
    };
  });
  const point = [55.7532, 37.6177],
    centre = graph.nearest([
      (point[1] - reference[1]) * sx,
      (point[0] - reference[0]) * 111132,
    ]);
  const target = model.places.find((p) => p.osm === "n7011710226");
  return {
    reference_latlon: reference,
    assumptions: {
      price_per_curb_rub: 250000,
      share: 0.01,
      trips_one_way_per_week: 5,
      speed_kmh: 3,
      within_minutes: 15,
    },
    scenarios,
    coverage_examples: [
      ["north", "w49260521", "n9680652344"],
      ["east", "n5563598120", "n2473261161"],
      ["west", "n11782521419", "n13985080575"],
      ["south", "n6944679421", "n9214280003"],
    ].map(([area, from, to]) => {
      const first = model.places.find((p) => p.osm === from),
        last = model.places.find((p) => p.osm === to);
      const route = graph.route(approach(first), approach(last), "normal");
      return {
        area,
        from,
        to,
        origin_latlon: latlon(first.p),
        destination_latlon: latlon(last.p),
        metres: route ? Number(route.metres.toFixed(1)) : null,
      };
    }),
    central_example: {
      origin_latlon: point,
      destination_osm: target.osm,
      destination_latlon: latlon(target.p),
      lengths_m: Object.fromEntries(
        ["normal", "careful", "verified"].map((p) => {
          const route = graph.route(centre, approach(target), p);
          return [p, route ? Number(route.metres.toFixed(1)) : null];
        }),
      ),
    },
  };
}
if (require.main === module) {
  fs.writeFileSync(
    path.join(root, "results/moscow/city-calculation.json"),
    JSON.stringify(generate(), null, 2) + "\n",
  );
}
module.exports = { generate, loadCity };
