class BudgetOptimizer {
  prepareOptions(components) {
    this.options = components.map((group) => {
      const sets = [[]];
      for (const id of group) sets.push(...sets.map((s) => [...s, id]));
      return sets.map((ids) => ({ ids, ...this.score(ids) }));
    });
  }
  score(ids) {
    const key = [...ids].sort((a, b) => a - b).join(",");
    if (!this.cache.has(key)) this.cache.set(key, this.evaluate(ids));
    return this.cache.get(key);
  }

  compare(a, b) {
    return a.access - b.access || a.saved - b.saved;
  }

  plan(budget, costs) {
    if (
      !Number.isSafeInteger(budget) ||
      budget < 0 ||
      costs.length !== this.m.gates.length ||
      costs.some((c) => !Number.isSafeInteger(c) || c <= 0)
    )
      throw Error("Проверьте бюджет и стоимость работ");
    let frontier = [{ ids: [], cost: 0, access: 0, saved: 0 }];
    for (const group of this.options) {
      const choices = group.map((o) => ({
        ...o,
        cost: o.ids.reduce((s, i) => s + costs[i], 0),
      }));
      const pool = [];
      for (const f of frontier)
        for (const o of choices) {
          const cost = f.cost + o.cost;
          if (cost <= budget)
            pool.push({
              ids: [...f.ids, ...o.ids],
              cost,
              access: f.access + o.access,
              saved: f.saved + o.saved,
            });
        }
      pool.sort(
        (a, b) =>
          a.cost - b.cost || this.compare(b, a) || a.ids.length - b.ids.length,
      );
      frontier = [];
      for (const state of pool)
        if (!frontier.length || this.compare(state, frontier.at(-1)) > 0)
          frontier.push(state);
    }
    const selected = frontier.at(-1);
    // Installation order describes incremental benefits of this already selected package.
    // Ties with no standalone gain use OSM order and are explained as joint work.
    const order = [],
      needs = [...selected.ids];
    let last = { access: 0, saved: 0 };
    while (needs.length) {
      let pick = 0,
        best = this.score([...order, needs[0]]);
      for (let j = 1; j < needs.length; j++) {
        const v = this.score([...order, needs[j]]);
        if (this.compare(v, best) > 0) {
          pick = j;
          best = v;
        }
      }
      order.push(needs.splice(pick, 1)[0]);
      last = best;
    }
    return { ids: order, cost: selected.cost, score: last };
  }
}
/* Shared by the offline map and the reproducible Node checks. Distances are mm. */
class RepairPlanner extends BudgetOptimizer {
  constructor(model) {
    super();
    this.m = model;
    this.base = model.terminal_graph.map((row) =>
      Float64Array.from(row, (x) => (x < 0 ? Infinity : x)),
    );
    this.n = this.base.length;
    this.cache = new Map();
    this.prepareOptions(model.components);
  }

  network(ids) {
    const edges = this.base.map((r) => r.slice());
    const open = new Set(ids);
    for (const [a, b, d, needs] of this.m.switches) {
      if (needs.every((k) => open.has(k)))
        edges[a][b] = edges[b][a] = Math.min(edges[a][b], d);
    }
    return edges;
  }

  distances(edges, initial) {
    const result = Float64Array.from(initial, (x) => (x < 0 ? Infinity : x));
    const used = new Uint8Array(this.n);
    for (let i = 0; i < this.n; i++) {
      let node = -1,
        d = Infinity;
      for (let j = 0; j < this.n; j++)
        if (!used[j] && result[j] < d) {
          node = j;
          d = result[j];
        }
      if (node < 0) break;
      used[node] = 1;
      for (let j = 0; j < this.n; j++)
        result[j] = Math.min(result[j], d + edges[node][j]);
    }
    return result;
  }

  endpoint(initial, row, dist) {
    let best = initial < 0 ? Infinity : initial;
    for (let i = 0; i < row.length; i++)
      if (row[i] >= 0) best = Math.min(best, row[i] + dist[i]);
    return best;
  }

  evaluate(ids, details = false, threshold = 750000) {
    const m = this.m,
      edges = this.network(ids);
    const distances = m.terminal_service.map((s) => this.distances(edges, s));
    let access = 0,
      saved = 0,
      people = 0,
      timePeople = 0;
    const services = m.services.map(() => ({
      closer: 0,
      opened: 0,
      within: 0,
    }));
    const cells = [];
    for (const [j, i] of m.active.entries()) {
      const weight = Math.round(m.cells[i][2] * 1000);
      let benefits = false,
        quicker = false;
      for (let c = 0; c < m.services.length; c++) {
        const old = m.baseline[i][c],
          now = this.endpoint(old, m.terminal_grid[j], distances[c]);
        if (!Number.isFinite(now)) continue;
        if (old < 0) {
          access += weight;
          services[c].opened += weight / 1000;
          benefits = true;
        } else if (old - now >= 1000) {
          saved += weight * (old - now);
          services[c].closer += weight / 1000;
          benefits = quicker = true;
        }
        if ((old < 0 || old > threshold) && now <= threshold)
          services[c].within += weight / 1000;
      }
      if (benefits) {
        people += weight / 1000;
        cells.push(i);
      }
      if (quicker) timePeople += weight / 1000;
    }
    const result = { access, saved };
    if (details) {
      const home = this.distances(edges, m.home_to_terminal);
      let shorter = 0,
        opened = 0,
        homeMetres = 0;
      const examples = [];
      m.targets.forEach((place, j) => {
        const old = m.home_before[j],
          now = this.endpoint(old, m.terminal_targets[j], home);
        if (!Number.isFinite(now)) return;
        if (old < 0) {
          opened++;
          examples.push({ place, old, now });
        } else if (old - now >= 1000) {
          shorter++;
          homeMetres += (old - now) / 1000;
          examples.push({ place, old, now });
        }
      });
      examples.sort(
        (a, b) =>
          (b.old < 0 ? Infinity : b.old - b.now) -
          (a.old < 0 ? Infinity : a.old - a.now),
      );
      Object.assign(result, {
        people,
        timePeople,
        services,
        cells,
        home: { shorter, opened, homeMetres, examples: examples.slice(0, 3) },
      });
    }
    return result;
  }
}
if (typeof module !== "undefined" && module.exports)
  module.exports = RepairPlanner;

if (typeof module !== "undefined" && module.exports)
  module.exports.BudgetOptimizer = BudgetOptimizer;
