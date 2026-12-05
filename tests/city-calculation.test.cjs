const test = require("node:test");
const assert = require("node:assert/strict");
const {
  CityWalkingGraph,
  CityRepairPlanner,
} = require("../src/city-solver.js");
const { generate } = require("../src/city-example.cjs");
const published = require("../results/moscow/city-calculation.json");

test("route keeps partial-edge lengths, both curb dependencies and profile restrictions", () => {
  const g = new CityWalkingGraph({
    x: [0, 100, 200, 300, 100],
    y: [0, 0, 0, 0, 150],
    a: [0, 1, 2, 1, 4],
    b: [1, 2, 3, 4, 2],
    state: [3, 3, 3, 2, 0],
    mode: [0, 2, 0, 0, 0],
    g: [-1, 0, -1, -1, -1],
    h: [-1, 1, -1, -1, -1],
  });
  const a = { e: 0, t: 0.5, gap: 0 },
    b = { e: 2, t: 0.5, gap: 0 },
    both = new Set([0, 1]);
  assert.equal(g.route(a, { ...a, t: 0.7 }, "normal").metres, 2);
  assert.equal(g.route(a, b, "normal").metres, 43.028);
  assert.equal(g.route(a, b, "careful", new Set([0])), null);
  assert.equal(g.route(a, b, "careful", both).metres, 20);
  assert.equal(g.route(a, b, "verified", both), null);
  assert.equal(g.route({ ...a, gap: 2 }, a, "verified"), null);
  assert.equal(g.nearest([200, 200]), null);
});
test("joint repairs and site-specific bids change the optimal affordable package", () => {
  const m = {
    components: [[0, 1], [2]],
    cells: [
      [0, 0, 10],
      [200, 0, 5],
    ],
    gates: ["a", "b", "c"],
    services: ["med"],
    changes: [
      [
        [0, -1, [[[0, 1], 4000]]],
        [1, 20000, [[[2], 2000]]],
      ],
    ],
  };
  const p = new CityRepairPlanner(m);
  assert.deepEqual(p.plan(0, [100, 100, 100]).ids, []);
  assert.deepEqual(p.plan(100, [100, 100, 100]).ids, [2]);
  assert.deepEqual(new Set(p.plan(200, [100, 100, 100]).ids), new Set([0, 1]));
  assert.deepEqual(p.plan(200, [100, 250, 100]).ids, [2]);
  assert.equal(p.evaluate([0, 1], true, 750000, false).people, 10);
});
test("citywide results and interactive A* routes reproduce the published scenarios", () => {
  const actual = generate();
  assert.deepEqual(actual, published);
  const city = actual.scenarios.at(-1);
  assert.equal(city.works.length, 4);
  assert.equal(city.reference_shorter, 1464);
  assert.equal(city.reference_newly_reachable, 2);
  assert.equal(city.estimated_person_hours_per_week, 67.194);
  assert.equal(city.estimated_people_with_shorter_paths, 471.24);
  assert.ok(city.works.some((w) => w.latlon[0] > 55.83)); // North of the old 10 km pilot.
  assert.equal(actual.central_example.lengths_m.verified, null);
  for (const route of actual.coverage_examples)
    assert.ok(route.metres > 1000, route.area);
});
