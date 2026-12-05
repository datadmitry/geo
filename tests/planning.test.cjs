const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const Planner = require("../src/planner.js");

test("two complementary kerbs, unique residents, and hard budget constraints", () => {
  const m = {
    gates: ["a", "b"],
    components: [[0, 1]],
    services: ["food", "bank"],
    cells: [[0, 0, 100]],
    terminal_graph: [
      [0, 200000],
      [200000, 0],
    ],
    switches: [[0, 1, 100000, [0, 1]]],
    terminal_service: [
      [200000, 0],
      [200000, 0],
    ],
    baseline: [[200000, 200000]],
    active: [0],
    terminal_grid: [[0, -1]],
    targets: [0],
    home_before: [200000],
    home_to_terminal: [0, 200000],
    terminal_targets: [[-1, 0]],
  };
  const p = new Planner(m);
  assert.deepEqual(p.plan(69, [30, 40]).ids, []);
  assert.deepEqual(p.plan(70, [30, 40]).ids, [0, 1]);
  const d = p.evaluate([0, 1], true, 150000);
  assert.equal(d.timePeople, 100);
  assert.equal(d.saved / 1e6, 20000);
  assert.equal(d.home.shorter, 1);
  assert.equal(d.home.opened, 0);
  assert.deepEqual(
    d.services.map((s) => s.within),
    [100, 100],
  );
  m.terminal_graph = [
    [0, -1],
    [-1, 0],
  ];
  m.home_before = [-1];
  m.terminal_service = [
    [-1, 0],
    [-1, 0],
  ];
  m.baseline = [[-1, -1]];
  m.home_to_terminal = [0, -1];
  const open = new Planner(m).evaluate([0, 1], true);
  assert.equal(open.people, 100);
  assert.equal(open.timePeople, 0);
  assert.equal(open.saved, 0);
  assert.equal(open.home.opened, 1);
});

test("Moscow optimizer versus direct exhaustive enumeration under unequal quotes", () => {
  const text = fs.readFileSync(
    path.join(__dirname, "../results/moscow/map.html"),
    "utf8",
  );
  const data = JSON.parse(
    zlib.gunzipSync(
      Buffer.from(text.match(/id="payload"[^>]*>\s*([^<]+)/)[1], "base64"),
    ),
  );
  const p = new Planner(data.planning),
    costs = data.planning.gates.map((_, i) => 235000 + i * 1700),
    budget = 540000;
  let best = { access: 0, saved: 0 };
  for (let i = 0; i < costs.length; i++) {
    for (let j = i; j < costs.length; j++) {
      const ids = i === j ? [i] : [i, j];
      if (ids.reduce((s, k) => s + costs[k], 0) > budget) continue;
      const score = p.evaluate(ids);
      if (p.compare(score, best) > 0) best = score;
    }
  }
  const plan = p.plan(budget, costs);
  assert.deepEqual(plan.score, best);
  assert.ok(plan.cost <= budget);
  assert.deepEqual(p.score(plan.ids), p.evaluate(plan.ids));
  assert.equal(
    data.metro.stations.filter((s) => s.status === "documented").length,
    0,
  );
  for (const s of data.metro.stations.filter((s) => s.status === "candidate")) {
    assert.equal(s.wc, "yes");
    assert.ok(s.entries.some((e) => e.usable && e.wc === "yes"));
  }
});
