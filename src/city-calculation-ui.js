const cityData = m.cityCalc,
  colours = ["#83909a", "#bc3542", "#d19610", "#16804b", "#aa418f"];
let cityGraph = null,
  homeLoading = null,
  networkLoading = null,
  cityPicking = false,
  rideResult = null,
  cityRaster = null;
let cityStart = { p: [0, 0], name: "Исходная точка проекта" },
  cityEnd = null;
const osmSearch = cityData.places.map((p) => normCity(p.name));
function cityBudget() {
  return $("budgetScope").value === "city";
}
function cityRide() {
  return tab === "zones" && $("rideScope").value === "city";
}
function cityCalculation() {
  return cityRide() || (tab === "budget" && cityBudget());
}
async function binary(id, layout) {
  const element = $(id),
    bytes = Uint8Array.from(atob(element.textContent.trim()), (c) =>
      c.charCodeAt(0),
    );
  const result = await new Response(
    new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer();
  const columns = unpackColumns(result, layout);
  element.remove();
  return columns;
}
function loadHome() {
  if (!homeLoading)
    homeLoading = binary("homeBytes", cityData.home.layout).then(
      (cols) => (cityPlanner.homeNet = cols),
    );
  return homeLoading;
}
function loadWalking() {
  if (!networkLoading)
    networkLoading = binary("networkBytes", cityData.layout).then((cols) => {
      cityGraph = new CityWalkingGraph(cols);
      return cityGraph;
    });
  return networkLoading;
}
function cityInside([x, y]) {
  let hit = false;
  const ring = city.ring;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [u, v] = ring[i],
      [p, q] = ring[j];
    if (v > y !== q > y && x < ((p - u) * (y - v)) / (q - v) + u) hit = !hit;
  }
  return hit;
}
function projectCity(lat, lon) {
  return [
    (lon - m.summary.origin[0]) *
      111320 *
      Math.cos((m.summary.origin[1] * Math.PI) / 180),
    (lat - m.summary.origin[1]) * 111132,
  ];
}
function startCityTab(mode) {
  if (mode === "budget" && !cityBudget()) {
    $("budgetScope").value = "city";
    $("budgetScope").onchange();
    return;
  }
  if (mode === "zones") $("rideScope").value = "city";
  changeTab(mode);
}
function chooseCityEnd(p, name) {
  loadWalking().then(() => {
    if (!cityRide()) return;
    assignCity({ p, name }, "end");
  });
}
function anchorOf(pt) {
  if (pt.anchor !== undefined) return pt.anchor;
  const r = pt.catalog;
  if (r !== undefined) {
    const p = cityData.places[r];
    pt.anchor = p.anchor
      ? { e: p.anchor[0], t: p.anchor[1], gap: p.gap }
      : null;
  } else pt.anchor = cityGraph.nearest(pt.p);
  return pt.anchor;
}
function selectedWorks() {
  return new Set($("cityRepaired").checked && cityFunded ? cityFunded : []);
}
function assignCity(item, role) {
  cityPicking = false;
  if (!cityInside(item.p)) {
    $("cityRideStatus").textContent =
      "Точка за МКАД. Выберите точку внутри границы.";
    return;
  }
  if (role === "start") {
    cityStart = item;
    filterCityPlaces();
    $("cityEndpoint").value = "end";
  } else cityEnd = item;
  renderRide(true);
}
function renderRide(zoomTo = false) {
  if (!cityGraph || !cityRide()) return;
  clearCard();
  rideResult = null;
  const profile = $("cityProfile").value,
    works = selectedWorks(),
    start = anchorOf(cityStart);
  $("cityEndpoints").textContent =
    "Откуда: " +
    cityStart.name +
    " → Куда: " +
    (cityEnd?.name || "выберите точку");
  $("ridePlanLabel").textContent =
    cityFunded === null
      ? "Откройте «Бюджет», чтобы выбрать работы для сравнения."
      : "В последнем городском плане: " + cityFunded.length + " работ.";
  $("cityRepaired").disabled = cityFunded === null;
  const status = $("cityRideStatus");
  status.textContent = "";
  if (!cityEnd) {
    status.textContent = start
      ? "Выберите место назначения."
      : "Старт дальше 40 м от подходящего участка сети.";
    draw();
    return;
  }
  const end = anchorOf(cityEnd);
  rideResult = cityGraph.route(start, end, profile, works);
  const card = openCard();
  card.append(
    node(
      "small",
      "Москва внутри МКАД · " +
        (works.size ? "модель после ремонта" : "до ремонта"),
    ),
    node("h2", cityEnd.name),
  );
  if (rideResult) {
    status.textContent =
      lengthLabel(rideResult.metres) +
      " · " +
      $("cityProfile").selectedOptions[0].textContent;
    card.append(
      node("div", lengthLabel(rideResult.metres), "km"),
      node("p", cityStart.name + " → " + cityEnd.name),
      node(
        "p",
        "Подход от старта до линии " +
          nfmt(start.gap, 1) +
          " м, от линии до цели " +
          nfmt(end.gap, 1) +
          " м. Эти промежутки включены в длину. Их проходимость требует проверки.",
        "note",
      ),
      button("Скачать городской маршрут KML", () =>
        saveKml(
          cityEnd.name,
          [
            { name: cityStart.name, point: cityStart.p, note: "Старт" },
            { name: cityEnd.name, point: cityEnd.p, note: "Цель" },
          ],
          [cityStart.p, ...rideResult.path, cityEnd.p],
          status.textContent,
        ),
      ),
    );
  } else {
    status.textContent = "Путь не найден";
    card.append(
      node(
        "p",
        !start || !end
          ? "Для одной из точек нет привязки к пешеходной линии в пределах 40 м."
          : profile === "verified"
            ? "Нет непрерывной цепочки датированных проверок проезда от старта до цели."
            : "По выбранному профилю точки не связаны. Попробуйте разрешить трудные участки или выбрать другой вход.",
      ),
    );
  }
  card.append(
    external(
      "Открыть точки в Яндекс Картах",
      "https://yandex.ru/maps/?" +
        new URLSearchParams({
          rtext: [cityStart.p, cityEnd.p]
            .map((p) => geoPoint(p).reverse().join(","))
            .join("~"),
          rtt: "pd",
        }),
    ),
    node(
      "small",
      "Яндекс построит свой пешеходный путь. Наша линия сохраняется в KML.",
    ),
  );
  if (cityEnd.catalog !== undefined) {
    const p = cityData.places[cityEnd.catalog],
      label = p.door ? "Выбран вход здания." : "Использована отметка места.";
    card.append(
      node(
        "p",
        label +
          " Доступность самого объекта: " +
          ({
            yes: "отмечена в OSM",
            no: "указан запрет",
            limited: "есть ограничения",
            assisted: "нужна помощь",
          }[p.wc] || "данных недостаточно") +
          ".",
        "note",
      ),
      external(
        "Объект в OSM",
        "https://www.openstreetmap.org/" +
          { n: "node/", w: "way/", r: "relation/" }[p.osm[0]] +
          p.osm.slice(1),
      ),
    );
  }
  if (zoomTo)
    fit(
      rideResult
        ? [cityStart.p, ...rideResult.path, cityEnd.p]
        : [cityStart.p, cityEnd.p],
    );
  else draw();
}
function filterCityPlaces(limit = 45) {
  const text = normCity($("cityPoiQuery").value),
    cat = $("cityPoiCat").value;
  const indexes = [];
  cityData.places.forEach((p, i) => {
    if ((!cat || cat === p.cat) && (!text || osmSearch[i].includes(text)))
      indexes.push(i);
  });
  const distances = (i) => {
    const p = cityData.places[i].p;
    return (p[0] - cityStart.p[0]) ** 2 + (p[1] - cityStart.p[1]) ** 2;
  };
  indexes.sort((a, b) => distances(a) - distances(b));
  const box = $("results");
  box.replaceChildren();
  $("count").textContent = "Мест по фильтру: " + fmt(indexes.length);
  for (const i of indexes.slice(0, limit)) {
    const p = cityData.places[i];
    const btn = node("button", undefined, "row");
    btn.append(
      node("strong", p.name),
      node(
        "span",
        m.categories[p.cat] +
          " · " +
          lengthLabel(Math.sqrt(distances(i))) +
          " от старта по прямой",
      ),
    );
    btn.onclick = () =>
      loadWalking().then(() => {
        if (cityRide())
          assignCity(
            { p: p.p, name: p.name, catalog: i },
            $("cityEndpoint").value,
          );
      });
    box.append(btn);
  }
  if (indexes.length > limit)
    box.append(button("Показать ещё", () => filterCityPlaces(limit + 45)));
}
function activateCityRide() {
  cityPicking = false;
  $("cityRideStatus").textContent = "Загружаем пешеходную сеть Москвы…";
  filterCityPlaces();
  loadWalking()
    .then(() => {
      if (cityRide()) renderRide();
    })
    .catch((err) => {
      $("cityRideStatus").textContent =
        "Ошибка загрузки городской сети: " + err.message;
    });
}
function mapConnectivity(works, root) {
  const graph = cityGraph,
    unions = new Map();
  function find(i) {
    while (unions.has(i)) {
      const n = unions.get(i);
      if (unions.has(n)) unions.set(i, unions.get(n));
      i = n;
    }
    return i;
  }
  if (works.size)
    for (let i = 0; i < graph.a.length; i++)
      if (
        (graph.g[i] >= 0 || graph.h[i] >= 0) &&
        graph.available(i, "normal", works)
      ) {
        const a = find(graph.component[graph.a[i]]),
          b = find(graph.component[graph.b[i]]);
        if (a !== b) unions.set(a, b);
      }
  const origin = find(root);
  return (e) => {
    if (graph.state[e] === 4) return 4;
    if (!graph.available(e, "normal", works)) return 1;
    if (root >= 0 && find(graph.component[graph.a[e]]) !== origin) return 1;
    return graph.state[e];
  };
}
function buildSurface() {
  const g = cityGraph,
    start = anchorOf(cityStart),
    works = selectedWorks();
  const root = start ? g.component[g.a[start.e]] : -1,
    key = root + ":" + [...works].join(",");
  if (cityRaster?.key === key) return cityRaster;
  const state = mapConnectivity(works, root),
    grid = 100,
    x0 = Math.floor(Math.min(...city.ring.map((p) => p[0])) / grid) - 1,
    y0 = Math.floor(Math.min(...city.ring.map((p) => p[1])) / grid) - 1;
  const nx = Math.ceil(Math.max(...city.ring.map((p) => p[0])) / grid) - x0 + 1,
    ny = Math.ceil(Math.max(...city.ring.map((p) => p[1])) / grid) - y0 + 1;
  const counts = new Uint32Array(nx * ny * 5),
    canvas = document.createElement("canvas");
  canvas.width = nx * 5;
  canvas.height = ny * 5;
  for (let e = 0; e < g.a.length; e++) {
    const a = g.a[e],
      b = g.b[e],
      n = Math.max(1, Math.ceil(g.length[e] / 45000)),
      s = state(e);
    for (let j = 0; j < n; j++) {
      const f = (j + 0.5) / n;
      const col =
          Math.floor((g.x[a] + (g.x[b] - g.x[a]) * f) / (10 * grid)) - x0,
        row = Math.floor((g.y[a] + (g.y[b] - g.y[a]) * f) / (10 * grid)) - y0;
      counts[(row * nx + col) * 5 + s]++;
    }
  }
  const ct = canvas.getContext("2d");
  for (let i = 0; i < nx * ny; i++) {
    const o = i * 5,
      sum =
        counts[o] +
        counts[o + 1] +
        counts[o + 2] +
        counts[o + 3] +
        counts[o + 4];
    if (!sum) continue;
    let left = (i % nx) * 5;
    for (let s = 0; s < 5; s++) {
      const w = (counts[o + s] * 5) / sum;
      if (w) {
        ct.fillStyle = colours[s];
        ct.fillRect(left, (ny - 1 - Math.floor(i / nx)) * 5, w, 5);
        left += w;
      }
    }
  }
  return (cityRaster = {
    key,
    canvas,
    state,
    nx,
    ny,
    x: x0 * grid,
    y: (y0 + ny) * grid,
  });
}
function paintCalculation() {
  if (tab === "budget") {
    for (const i of influence) {
      const c = pm.cells[i],
        [x, y] = transformed([
          Math.floor(c[0] / 200) * 200,
          (Math.floor(c[1] / 200) + 1) * 200,
        ]);
      ctx.fillStyle = "#168b7159";
      ctx.fillRect(x, y, 200 * k, 200 * k);
    }
    for (const p of budgetRepairs) circle(p.point, 2.7, "#919e97");
    funded.forEach((j, i) => {
      const p = budgetRepairs[j];
      circle(p.point, 8, "#a74729", "#fff", 1.5);
      const [x, y] = transformed(p.point);
      ctx.font = "bold 10px Arial";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "white";
      ctx.fillText(String(i + 1), x, y);
    });
    if (repair !== null && budgetRepairs[repair])
      circle(budgetRepairs[repair].point, 9, "#a74729", "#fff", 2);
    return;
  }
  if (!cityGraph) return;
  const surface = buildSurface(),
    [x, y] = transformed([surface.x, surface.y]);
  ctx.save();
  ctx.globalAlpha = k < 0.1 ? 0.5 : 0.22;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(
    surface.canvas,
    x,
    y,
    surface.nx * 100 * k,
    surface.ny * 100 * k,
  );
  ctx.restore();
  if (k > 0.12) {
    const [l, t] = world(0, 0),
      [r, b] = world(W, H);
    cityGraph.around(l, b, r, t, (e) => {
      const s = surface.state(e);
      if (!s && k < 0.32) return;
      line(
        [cityGraph.point(cityGraph.a[e]), cityGraph.point(cityGraph.b[e])],
        colours[s],
        s ? Math.min(4, 1.4 + k) : 1,
      );
    });
  }
  if (rideResult) {
    line(rideResult.path, "#fff", 6);
    line(rideResult.path, "#155574", 3);
    line([cityStart.p, rideResult.path[0]], "#78544a", 2, [3, 3]);
    line([rideResult.path.at(-1), cityEnd.p], "#78544a", 2, [3, 3]);
  }
  circle(cityStart.p, 6, "#233e31", "#fff", 2);
  if (cityEnd) circle(cityEnd.p, 6, "#fff", "#145974", 2);
}
function calculationClick(x, y) {
  if (tab === "budget") {
    const ids = [...funded, ...budgetRepairs.map((_, i) => i)];
    const j = ids.find((i) => {
      const [u, v] = transformed(budgetRepairs[i].point);
      return Math.hypot(u - x, v - y) < 10;
    });
    if (j !== undefined) budgetCard(j);
    return;
  }
  if (!cityGraph) return;
  const p = world(x, y);
  if (cityPicking) {
    assignCity({ p, name: "Точка на карте" }, $("cityEndpoint").value);
    return;
  }
  const hit = cityGraph.nearest(p, Math.min(35, 12 / k), true);
  if (!hit) return;
  const e = hit.e,
    s = buildSurface().state(e),
    c = openCard();
  c.append(
    node(
      "h2",
      [
        "Мало данных",
        "Нет самостоятельного проезда",
        "Трудный участок",
        "Проезд проверен",
        "Нужна помощь",
      ][s],
    ),
  );
  const g = cityGraph;
  let note =
    s === 1
      ? g.state[e] === 1
        ? "Разметка участка или его узла содержит препятствие."
        : g.g[e] >= 0 || g.h[e] >= 0
          ? "Здесь отмечен высокий бордюр; проезд зависит от ремонта и связности сети."
          : "Участок не связан со стартом по доступной сети."
      : s === 2
        ? "Профиль объезда исключает этот участок по отметке о покрытии, уклоне, ширине или ограниченной доступности."
        : "Цвет отражает сведения из текущей выгрузки OSM.";
  c.append(
    node("p", note),
    external(
      "Проверить исходный участок",
      "https://www.openstreetmap.org/way/" + g.way[e],
    ),
  );
}
for (const [id, title] of Object.entries(m.categories))
  if (id !== "other") $("cityPoiCat").add(new Option(title, id));
$("rideScope").onchange = () => changeTab("zones");
$("cityPoiQuery").oninput = $("cityPoiCat").onchange = () => filterCityPlaces();
$("cityProfile").onchange = $("cityRepaired").onchange = () => renderRide();
$("cityEndpoint").onchange = () => {
  cityPicking = false;
};
$("pickCityPoint").onclick = () => {
  cityPicking = true;
  $("cityRideStatus").textContent =
    "Нажмите на карту — " +
    $("cityEndpoint").selectedOptions[0].textContent.toLowerCase() +
    " едем.";
};
$("originReset").onclick = () =>
  loadWalking().then(() =>
    assignCity({ p: [0, 0], name: "Исходная точка проекта" }, "start"),
  );
$("useCityCoord").onclick = () => {
  const parts = $("cityCoord")
    .value.trim()
    .split(/[,;\s]+/)
    .filter(Boolean)
    .map(Number);
  if (parts.length !== 2 || parts.some((x) => !Number.isFinite(x))) {
    $("cityRideStatus").textContent =
      "Введите широту и долготу через запятую, например 55.753200, 37.617700.";
    return;
  }
  loadWalking().then(() =>
    assignCity(
      { p: projectCity(...parts), name: parts.join(", ") },
      $("cityEndpoint").value,
    ),
  );
};
$("cityExample").onclick = () =>
  loadWalking().then(() => {
    const i = cityData.places.findIndex((p) => p.osm === "n7011710226");
    if (i < 0) return;
    cityStart = { p: projectCity(55.7532, 37.6177), name: "Красная площадь" };
    const p = cityData.places[i];
    assignCity({ p: p.p, name: p.name, catalog: i }, "end");
    filterCityPlaces();
  });
$("toCityRide").onclick = () => startCityTab("zones");
$("toCityBudget").onclick = () => startCityTab("budget");
