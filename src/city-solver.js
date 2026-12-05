/* Integer millimetres in all cost fields. Same solver in the browser and in Node. */
const CityOptimizerBase =
  typeof module !== "undefined" && module.exports
    ? require("./planner.js").BudgetOptimizer
    : BudgetOptimizer;
class DistanceHeap {
  constructor(capacity = 512) {
    this.ids = new Int32Array(capacity);
    this.keys = new Float64Array(capacity);
    this.size = 0;
  }
  add(id, key) {
    if (this.size === this.ids.length) {
      const a = new Int32Array(this.size * 2),
        b = new Float64Array(this.size * 2);
      a.set(this.ids);
      b.set(this.keys);
      this.ids = a;
      this.keys = b;
    }
    let i = this.size++;
    while (i) {
      const p = (i - 1) >> 1;
      if (this.keys[p] <= key) break;
      this.ids[i] = this.ids[p];
      this.keys[i] = this.keys[p];
      i = p;
    }
    this.ids[i] = id;
    this.keys[i] = key;
  }
  pop() {
    const id = this.ids[0];
    this.last = this.keys[0];
    const n = --this.size,
      key = this.keys[n],
      x = this.ids[n];
    let i = 0;
    while (i * 2 + 1 < n) {
      let j = i * 2 + 1;
      if (j + 1 < n && this.keys[j + 1] < this.keys[j]) j++;
      if (this.keys[j] >= key) break;
      this.ids[i] = this.ids[j];
      this.keys[i] = this.keys[j];
      i = j;
    }
    this.ids[i] = x;
    this.keys[i] = key;
    return id;
  }
}
function unpackColumns(buffer, layout) {
  const types = {
    "<i4": Int32Array,
    "<u4": Uint32Array,
    "<i2": Int16Array,
    u1: Uint8Array,
  };
  return Object.fromEntries(
    layout.map(([name, type, offset, size]) => [
      name,
      new types[type](buffer, offset, size),
    ]),
  );
}
class CityRepairPlanner extends CityOptimizerBase {
  constructor(m) {
    super();
    this.m = m;
    this.cache = new Map();
    this.prepareOptions(m.components);
    this.groupScores = this.options.map(
      (opts) => new Map(opts.map((v) => [v.ids.join(","), v])),
    );
  }
  score(ids) {
    if (!this.groupScores) return super.score(ids);
    const open = new Set(ids);
    let access = 0,
      saved = 0;
    this.m.components.forEach((g, i) => {
      const v = this.groupScores[i].get(
        g.filter((id) => open.has(id)).join(","),
      );
      access += v.access;
      saved += v.saved;
    });
    return { access, saved };
  }
  fromHome(ids) {
    const key = ids
      .slice()
      .sort((a, b) => a - b)
      .join(",");
    if (this.homeKey === key) return this.homeResult;
    const h = this.homeNet,
      open = new Set(ids),
      dist = h.base.slice(),
      queue = new DistanceHeap();
    function relax(v, d) {
      if (dist[v] < 0 || d < dist[v]) {
        dist[v] = d;
        queue.add(v, d);
      }
    }
    const allowed = (a, b) => (a < 0 || open.has(a)) && (b < 0 || open.has(b));
    for (const [v, d, a, b] of this.m.home.seeds)
      if (allowed(a, b)) relax(v, d);
    while (queue.size) {
      const u = queue.pop();
      if (queue.last !== dist[u]) continue;
      for (let j = h.offsets[u]; j < h.offsets[u + 1]; j++)
        if (allowed(h.g[j], h.h[j])) relax(h.v[j], dist[u] + h.weight[j]);
    }
    let shorter = 0,
      opened = 0,
      homeMetres = 0;
    const examples = [];
    for (const [place, old, u, du, v, dv] of this.m.home.rows) {
      const now = Math.min(
        old < 0 ? Infinity : old,
        u >= 0 && dist[u] >= 0 ? dist[u] + du : Infinity,
        v >= 0 && dist[v] >= 0 ? dist[v] + dv : Infinity,
      );
      if (!Number.isFinite(now)) continue;
      if (old < 0) {
        opened++;
        examples.push({ place, old, now });
      } else if (old - now >= 1000) {
        shorter++;
        homeMetres += (old - now) / 1000;
        examples.push({ place, old, now });
      }
    }
    examples.sort(
      (a, b) =>
        (b.old < 0 ? Infinity : b.old - b.now) -
        (a.old < 0 ? Infinity : a.old - a.now),
    );
    this.homeKey = key;
    return (this.homeResult = {
      shorter,
      opened,
      homeMetres,
      examples: examples.slice(0, 3),
    });
  }
  evaluate(ids, details = false, threshold = 750000, includeHome = true) {
    const m = this.m,
      open = new Set(ids),
      benefits = new Set(),
      quicker = new Set(),
      newlyConnected = new Set(),
      services = m.services.map(() => ({ closer: 0, opened: 0, within: 0 }));
    let access = 0,
      saved = 0;
    m.changes.forEach((changes, c) => {
      for (const [i, old, choices] of changes) {
        let now = old < 0 ? Infinity : old;
        for (const [need, d] of choices)
          if (d < now && need.every((x) => open.has(x))) now = d;
        if (!Number.isFinite(now)) continue;
        const weight = Math.round(m.cells[i][2] * 1000);
        if (old < 0) {
          access += weight;
          if (details) {
            services[c].opened += weight / 1000;
            newlyConnected.add(i);
            benefits.add(i);
          }
        } else if (old - now >= 1000) {
          saved += weight * (old - now);
          if (details) {
            benefits.add(i);
            quicker.add(i);
            services[c].closer += weight / 1000;
          }
        }
        if (details && (old < 0 || old > threshold) && now <= threshold)
          services[c].within += weight / 1000;
      }
    });
    const result = { access, saved };
    if (details) {
      const people = (set) =>
        Array.from(set).reduce((s, i) => s + m.cells[i][2], 0);
      Object.assign(result, {
        people: people(benefits),
        timePeople: people(quicker),
        newPeople: people(newlyConnected),
        services,
        cells: [...benefits],
      });
      if (includeHome) result.home = this.fromHome(ids);
    }
    return result;
  }
}
class CityWalkingGraph {
  constructor(data) {
    Object.assign(this, data);
    const n = this.x.length,
      ne = this.a.length;
    this.first = new Int32Array(n + 1);
    this.length = new Int32Array(ne);
    let xmin = Infinity,
      xmax = -Infinity,
      ymin = Infinity,
      ymax = -Infinity;
    for (let i = 0; i < n; i++) {
      xmin = Math.min(xmin, this.x[i]);
      xmax = Math.max(xmax, this.x[i]);
      ymin = Math.min(ymin, this.y[i]);
      ymax = Math.max(ymax, this.y[i]);
    }
    this.tile = 2560;
    this.x0 = Math.floor(xmin / this.tile);
    this.y0 = Math.floor(ymin / this.tile);
    this.nx = Math.floor(xmax / this.tile) - this.x0 + 1;
    this.ny = Math.floor(ymax / this.tile) - this.y0 + 1;
    this.bins = new Int32Array(this.nx * this.ny + 1);
    const tileRange = (e, fn) => {
      const a = this.a[e],
        b = this.b[e];
      this.tiles(this.x[a], this.y[a], this.x[b], this.y[b], fn);
    };
    for (let e = 0; e < ne; e++) {
      const a = this.a[e],
        b = this.b[e];
      this.first[a + 1]++;
      this.first[b + 1]++;
      this.length[e] = Math.round(
        100 * Math.hypot(this.x[a] - this.x[b], this.y[a] - this.y[b]),
      );
      tileRange(e, (i) => {
        this.bins[i + 1]++;
      });
    }
    for (const v of [this.first, this.bins])
      for (let i = 1; i < v.length; i++) v[i] += v[i - 1];
    this.incident = new Int32Array(2 * ne);
    this.mapped = new Int32Array(this.bins.at(-1));
    this.seen = new Int32Array(ne);
    this.serial = 0;
    const next = this.first.slice(),
      slots = this.bins.slice();
    for (let e = 0; e < ne; e++) {
      this.incident[next[this.a[e]]++] = e;
      this.incident[next[this.b[e]]++] = e;
      tileRange(e, (i) => {
        this.mapped[slots[i]++] = e;
      });
    }
    this.dist = new Float64Array(n);
    this.pred = new Int32Array(n);
  }
  tiles(x1, y1, x2, y2, fn) {
    const l = Math.max(0, Math.floor(Math.min(x1, x2) / this.tile) - this.x0),
      r = Math.min(
        this.nx - 1,
        Math.floor(Math.max(x1, x2) / this.tile) - this.x0,
      );
    const b = Math.max(0, Math.floor(Math.min(y1, y2) / this.tile) - this.y0),
      t = Math.min(
        this.ny - 1,
        Math.floor(Math.max(y1, y2) / this.tile) - this.y0,
      );
    for (let j = b; j <= t; j++)
      for (let i = l; i <= r; i++) fn(j * this.nx + i);
  }
  around(x1, y1, x2, y2, fn) {
    const serial = ++this.serial;
    this.tiles(x1 * 10, y1 * 10, x2 * 10, y2 * 10, (i) => {
      for (let j = this.bins[i]; j < this.bins[i + 1]; j++) {
        const e = this.mapped[j];
        if (this.seen[e] === serial) continue;
        this.seen[e] = serial;
        fn(e);
      }
    });
  }
  point(i) {
    return [this.x[i] / 10, this.y[i] / 10];
  }
  projection(e, t) {
    const a = this.a[e],
      b = this.b[e];
    return [
      (this.x[a] + (this.x[b] - this.x[a]) * t) / 10,
      (this.y[a] + (this.y[b] - this.y[a]) * t) / 10,
    ];
  }
  project(e, p) {
    const a = this.a[e],
      b = this.b[e],
      dx = this.x[b] - this.x[a],
      dy = this.y[b] - this.y[a];
    const t = Math.max(
      0,
      Math.min(
        1,
        ((p[0] * 10 - this.x[a]) * dx + (p[1] * 10 - this.y[a]) * dy) /
          (dx * dx + dy * dy),
      ),
    );
    const q = this.projection(e, t);
    return { e, t, q, gap: Math.hypot(q[0] - p[0], q[1] - p[1]) };
  }
  nearest(p, limit = 40, inspection = false) {
    let best = null;
    this.around(p[0] - limit, p[1] - limit, p[0] + limit, p[1] + limit, (e) => {
      if (
        !inspection &&
        (this.mode[e] === 2 ||
          this.state[e] === 1 ||
          this.state[e] === 4 ||
          this.g[e] >= 0 ||
          this.h[e] >= 0)
      )
        return;
      const rec = this.project(e, p);
      if (rec.gap <= limit && (!best || rec.gap < best.gap)) best = rec;
    });
    return best;
  }
  available(e, profile, open) {
    const s = this.state[e];
    return (
      s !== 1 &&
      s !== 4 &&
      (profile !== "careful" || s !== 2) &&
      (profile !== "verified" || (s === 3 && this.g[e] < 0 && this.h[e] < 0)) &&
      (this.g[e] < 0 || open.has(this.g[e])) &&
      (this.h[e] < 0 || open.has(this.h[e]))
    );
  }
  route(start, end, profile, open = new Set()) {
    if (
      !start ||
      !end ||
      !this.available(start.e, profile, open) ||
      !this.available(end.e, profile, open) ||
      (profile === "verified" && (start.gap > 0.05 || end.gap > 0.05))
    )
      return null;
    const d = this.dist,
      pr = this.pred;
    d.fill(Infinity);
    pr.fill(-1);
    const que = new DistanceHeap(),
      sp = this.projection(start.e, start.t),
      ep = this.projection(end.e, end.t);
    const heuristic = (n) =>
      Math.hypot(this.x[n] - ep[0] * 10, this.y[n] - ep[1] * 10) * 99;
    function put(n, cost, parent) {
      if (cost < d[n]) {
        d[n] = cost;
        pr[n] = parent;
        que.add(n, cost + heuristic(n));
      }
    }
    const ea = this.a[end.e],
      eb = this.b[end.e],
      dl = Math.round(end.t * this.length[end.e]),
      dr = this.length[end.e] - dl;
    const sl = Math.round(start.t * this.length[start.e]);
    put(this.a[start.e], sl, -1);
    put(this.b[start.e], this.length[start.e] - sl, -1);
    let best = start.e === end.e ? Math.abs(sl - dl) : Infinity,
      finish = -1;
    while (que.size) {
      const n = que.pop();
      if (que.last >= best) break;
      if (que.last > d[n] + heuristic(n) + 1e-5) continue;
      if (n === ea || n === eb) {
        const v = d[n] + (n === ea ? dl : dr);
        if (v < best) {
          best = v;
          finish = n;
        }
      }
      for (let j = this.first[n]; j < this.first[n + 1]; j++) {
        const e = this.incident[j];
        if (!this.available(e, profile, open)) continue;
        const u = this.a[e] === n ? this.b[e] : this.a[e];
        put(u, d[n] + this.length[e], n);
      }
    }
    if (!Number.isFinite(best)) return null;
    const path = [ep];
    for (let n = finish; n >= 0; n = pr[n]) path.push(this.point(n));
    path.push(sp);
    return { metres: best / 1000 + start.gap + end.gap, path: path.reverse() };
  }
}
if (typeof module !== "undefined" && module.exports)
  module.exports = { CityRepairPlanner, CityWalkingGraph, unpackColumns };
