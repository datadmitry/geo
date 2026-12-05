const pilotPlanner = new RepairPlanner(m.planning),
  metro = m.metro;
const cityPlanner = new CityRepairPlanner(m.cityCalc);
let planner = cityPlanner,
  pm = m.cityCalc,
  budgetRepairs = m.cityCalc.repairs,
  budgetPlaces = pm.places;
let cityFunded = null;

const nfmt = (v, digits = 0) =>
  v.toLocaleString("ru-RU", { maximumFractionDigits: digits });
const roubles = (v) => nfmt(v) + " ₽",
  approx = (v) => (v > 0 && v < 1 ? "менее 1" : nfmt(v));
const overrides = new Map();
let funded = [],
  influence = [],
  currentPlan = null,
  visibleStations = [],
  pickedStation = null;
const statusNames = {
  documented: "Описана посадка без сопровождения",
  candidate: "Станция и вход отмечены доступными",
  limited: "На станции отмечено ограничение",
  unknown: "Данных о самостоятельном пути недостаточно",
};
const statusColors = {
  documented: "#08664b",
  candidate: "#007e94",
  limited: "#ac583a",
  unknown: "#818b88",
};
function external(label, url) {
  const link = node("a", label);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}
function numInput(id) {
  const e = $(id);
  return e.value !== "" && e.checkValidity() ? e.valueAsNumber : NaN;
}
function assumptions() {
  const [budget, cost, speed, share, trips, limit] = [
    "budget",
    "unitCost",
    "speed",
    "share",
    "trips",
    "minutes",
  ].map(numInput);
  if (
    !$("price").checkValidity() ||
    ![budget, cost, speed, share, trips, limit].every(Number.isFinite)
  )
    return null;
  return {
    budget,
    cost,
    speed,
    share: share / 100,
    trips,
    limit,
    threshold: Math.round((speed * 1000000 * limit) / 60),
  };
}
function hours(score, s) {
  return (
    ((score.saved / 1e6) * s.share * s.trips) /
    pm.services.length /
    (1000 * s.speed)
  );
}
function summaryBox(label, value) {
  let box = node("div", undefined, "stat");
  box.append(node("strong", value), node("small", label));
  return box;
}
function budgetCard(j) {
  if (!currentPlan) return;
  clearCard();
  repair = j;
  const { s, costs, details, plan } = currentPlan,
    a = budgetRepairs[j],
    c = openCard();
  c.append(node("small", "Точка ремонта · " + a.osm), node("h2", a.landmark));
  if (funded.includes(j)) {
    const without = planner.evaluate(
      funded.filter((i) => i !== j),
      true,
      s.threshold,
    );
    c.append(
      node("p", roubles(costs[j]) + " · в выбранном плане"),
      node(
        "p",
        "Если отложить только эту работу, недельная экономия уменьшится на " +
          nfmt(hours(details, s) - hours(without, s), 2) +
          " чел.-ч, число людей с выигрышем во времени — примерно на " +
          approx((details.timePeople - without.timePeople) * s.share) +
          ".",
        "note",
      ),
      node(
        "p",
        "От стартовой точки в полном плане короче " +
          details.home.shorter +
          " маршрутов, без этой работы — " +
          without.home.shorter +
          ".",
        "note",
      ),
    );
  } else
    c.append(
      node(
        "p",
        "Стоимость в сценарии " +
          roubles(costs[j]) +
          ". В выбранный план не входит.",
      ),
    );
  c.append(
    external(
      "Бордюр в OpenStreetMap",
      "https://www.openstreetmap.org/node/" + a.osm,
    ),
    document.createTextNode(" · "),
    external("В Яндекс Картах", yaPoint(a.point)),
  );
  fit([
    a.point,
    [a.point[0] + 300, a.point[1] + 300],
    [a.point[0] - 300, a.point[1] - 300],
  ]);
}
function calculateBudget() {
  if (cityBudget() && !cityPlanner.homeNet) {
    $("budgetOut").textContent = "Загружаем городской расчёт…";
    $("results").replaceChildren();
    $("count").textContent = "";
    loadHome()
      .then(() => {
        if (tab === "budget" && cityBudget()) calculateBudget();
      })
      .catch((e) => {
        $("budgetOut").textContent =
          "Не удалось загрузить расчёт: " + e.message;
      });
    return;
  }

  $("budgetArea").textContent =
    fmt(pm.cells.length) +
    " жилых ячеек · " +
    fmt(pm.gates.length) +
    " точек ремонта";
  const s = assumptions(),
    out = $("budgetOut");
  out.replaceChildren();
  $("results").replaceChildren();
  $("count").textContent = "";
  clearCard();
  funded = [];
  influence = [];
  currentPlan = null;
  if (!s) {
    out.append(node("p", "Проверьте значения в полях расчёта.", "note"));
    if (cityBudget()) cityFunded = [];
    draw();
    return;
  }
  const costs = pm.gates.map((_, i) => overrides.get(pm.gates[i]) ?? s.cost);
  const plan = planner.plan(s.budget, costs),
    details = planner.evaluate(plan.ids, true, s.threshold);
  currentPlan = { s, costs, plan, details };
  funded = plan.ids;
  if (cityBudget()) cityFunded = funded.slice();
  influence = details.cells;
  out.append(
    node("h2", "План ремонта"),
    node(
      "p",
      funded.length +
        " из " +
        pm.gates.length +
        " точек · " +
        roubles(plan.cost) +
        " из " +
        roubles(s.budget),
    ),
    node("small", "Остаток бюджета " + roubles(s.budget - plan.cost) + "."),
  );
  const kpis = node("div", undefined, "kpis");
  kpis.append(
    summaryBox(
      "получат более короткий путь",
      "≈ " + approx(details.timePeople * s.share),
    ),
    summaryBox("чел.-ч за неделю", nfmt(hours(details, s), 1)),
  );
  if (cityBudget())
    kpis.append(
      summaryBox(
        "впервые смогут добраться хотя бы до одного типа услуг",
        "≈ " + approx(details.newPeople * s.share),
      ),
    );
  out.append(
    kpis,
    node(
      "p",
      "Оценка для " +
        nfmt(s.share * 100, 2) +
        "% жителей при " +
        nfmt(s.trips, 1) +
        " поездках в неделю и скорости " +
        nfmt(s.speed, 1) +
        " км/ч. На человека с более коротким путём — " +
        nfmt(
          details.timePeople * s.share
            ? (hours(details, s) * 60) / (details.timePeople * s.share)
            : 0,
          1,
        ) +
        " мин/нед.",
      "note",
    ),
  );
  out.append(
    node(
      "p",
      "От исходной точки проекта достижимо " +
        fmt(pm.home_reachable) +
        " → " +
        fmt(pm.home_reachable + details.home.opened) +
        " мест из " +
        fmt(pm.home_total) +
        ". Сократилось маршрутов на метр и более: " +
        fmt(details.home.shorter) +
        ".",
      "note",
    ),
  );
  if (!funded.length) {
    out.append(
      node(
        "p",
        s.budget < Math.min(...costs)
          ? "Бюджета пока не хватает на одну работу."
          : "В пределах бюджета не найдено работ, улучшающих выбранные показатели.",
        "note",
      ),
    );
  }
  const impact = node("details"),
    head = node("summary", "Доступность услуг за " + s.limit + " мин");
  impact.append(head);
  const table = node("table");
  const tr = node("tr");
  for (const h of ["Ближайшая услуга", "Было, чел.", "Стало, чел.", "Прирост"])
    tr.append(node("th", h));
  table.append(tr);
  pm.services.forEach((v, c) => {
    let before = 0;
    for (let i = 0; i < pm.cells.length; i++)
      if (pm.baseline[i][c] >= 0 && pm.baseline[i][c] <= s.threshold)
        before += pm.cells[i][2];
    let row = node("tr");
    for (const val of [
      m.categories[v],
      nfmt(before * s.share),
      nfmt((before + details.services[c].within) * s.share),
      "+" + nfmt(details.services[c].within * s.share),
    ])
      row.append(node("td", val));
    table.append(row);
  });
  impact.append(
    table,
    node(
      "p",
      "Один житель может быть в нескольких строках. В общем охвате его вес учтён один раз. С учётом впервые доступных услуг любое улучшение затрагивает ≈ " +
        approx(details.people * s.share) +
        " чел.",
      "note",
    ),
  );
  out.append(impact);
  if (funded.length)
    out.append(
      button("Скачать точки плана KML", () =>
        saveKml(
          "План ремонта",
          funded.map((j, i) => ({
            name: i + 1 + ". " + budgetRepairs[j].landmark,
            point: budgetRepairs[j].point,
            note:
              "OSM " +
              budgetRepairs[j].osm +
              " · " +
              roubles(costs[j]) +
              " · дополнительно " +
              nfmt(
                hours(planner.score(funded.slice(0, i + 1)), s) -
                  hours(planner.score(funded.slice(0, i)), s),
                2,
              ) +
              " чел.-ч/нед",
          })),
          [],
          "Бюджет " + roubles(s.budget),
        ),
      ),
    );
  if (details.home.examples.length) {
    const e =
        (cityBudget() && details.home.examples.find((row) => row.old >= 0)) ||
        details.home.examples[0],
      name = budgetPlaces[e.place].name;
    out.append(
      node(
        "p",
        "Пример от стартовой точки: " +
          name +
          " · " +
          (e.old < 0 ? "появился путь" : lengthLabel(e.old / 1000)) +
          " → " +
          lengthLabel(e.now / 1000) +
          ".",
        "note",
      ),
    );
    if (cityBudget())
      out.append(
        button("Сравнить этот маршрут на карте", () => {
          const item = cityData.places[e.place];
          cityStart = { p: [0, 0], name: "Исходная точка проекта" };
          cityEnd = { p: item.p, name: item.name, catalog: e.place };
          $("cityProfile").value = "normal";
          $("cityEndpoint").value = "end";
          $("cityRepaired").checked = false;
          startCityTab("zones");
          loadWalking().then(() => {
            if (cityRide()) renderRide(true);
          });
        }),
      );
  }
  $("count").textContent = funded.length
    ? "Очередь работ и добавочный эффект"
    : "";
  const prefix = [];
  let previous = planner.evaluate([], true, s.threshold, false);
  for (const [rank, i] of funded.entries()) {
    prefix.push(i);
    const step = planner.evaluate(prefix, true, s.threshold, false),
      a = budgetRepairs[i];
    const row = node("button", undefined, "row");
    row.append(
      node("strong", rank + 1 + ". " + a.landmark),
      node("span", "OSM " + a.osm + " · " + roubles(costs[i])),
      node(
        "span",
        "Ещё " +
          nfmt(hours(step, s) - hours(previous, s), 2) +
          " чел.-ч/нед · охват +" +
          approx((step.people - previous.people) * s.share) +
          " чел.",
      ),
      node(
        "span",
        "Новых связей «житель — тип услуги» ≈ " +
          approx(((step.access - previous.access) / 1000) * s.share),
      ),
    );
    row.onclick = () => budgetCard(i);
    $("results").append(row);
    previous = step;
  }
  draw();
}
function updatePrice() {
  const j = Number($("costGate").value),
    v = $("price");
  v.value = overrides.get(pm.gates[j]) ?? "";
  v.placeholder = $("unitCost").value;
}
function budgetMenu() {
  $("costGate").replaceChildren();
  for (const [i, r] of budgetRepairs.entries()) {
    let o = node("option", r.landmark + " · " + r.osm);
    o.value = i;
    $("costGate").append(o);
  }
  updatePrice();
}
budgetMenu();
$("budgetScope").onchange = () => {
  const full = cityBudget();
  planner = full ? cityPlanner : pilotPlanner;
  pm = planner.m;
  budgetRepairs = full ? pm.repairs : m.repairs;
  budgetPlaces = full ? pm.places : places;
  funded = [];
  influence = [];
  currentPlan = null;
  budgetMenu();
  changeTab("budget");
};
$("costGate").onchange = updatePrice;
$("price").oninput = () => {
  const j = Number($("costGate").value),
    v = $("price");
  if (v.value === "") overrides.delete(pm.gates[j]);
  else if (v.checkValidity()) overrides.set(pm.gates[j], v.valueAsNumber);
  else {
    clearCard();
    funded = [];
    influence = [];
    currentPlan = null;
    if (cityBudget()) cityFunded = [];
    $("budgetOut").textContent = "Проверьте индивидуальную стоимость.";
    $("results").replaceChildren();
    $("count").textContent = "";
    draw();
    return;
  }
  calculateBudget();
};
for (const id of ["budget", "unitCost", "speed", "share", "trips", "minutes"])
  $(id).oninput = () => {
    if (id === "unitCost") updatePrice();
    calculateBudget();
  };
updatePrice();
function filterMetro() {
  const status = $("stationStatus").value,
    q = $("stationName")
      .value.trim()
      .toLocaleLowerCase("ru")
      .replace(/ё/g, "е");
  visibleStations = metro.stations
    .map((_, i) => i)
    .filter((i) => {
      const station = metro.stations[i];
      return (
        (!status || station.status === status) &&
        station.name.toLowerCase().replace(/ё/g, "е").includes(q)
      );
    });
  pickedStation = null;
  clearCard();
  $("results").replaceChildren();
  $("count").textContent =
    visibleStations.length +
    " из " +
    metro.stations.length +
    " станционных объектов";
  if (!visibleStations.length)
    $("results").append(
      node(
        "p",
        status === "documented"
          ? "В использованных источниках пока нет датированных подтверждений самостоятельной посадки по всей цепочке от конкретного входа до вагона. Можно посмотреть станции и входы с отметкой доступности."
          : "Совпадений нет.",
        "note",
      ),
    );
  if (visibleStations.length)
    $("results").append(
      button("Скачать станции KML", () =>
        saveKml(
          "Станции метро",
          visibleStations.map((i) => {
            const s = metro.stations[i];
            return {
              name: s.name + " · " + s.lines.join("/"),
              point: s.p,
              note:
                statusNames[s.status] +
                ". Сведения о посадке и работа лифта требуют проверки.",
            };
          }),
          [],
          "Отобранные станции, 10 км",
        ),
      ),
    );
  for (const i of visibleStations) {
    const st = metro.stations[i],
      row = node("button", undefined, "row");
    row.append(
      node("strong", st.name),
      node(
        "span",
        "Линия " + st.lines.join(" / ") + " · " + statusNames[st.status],
      ),
    );
    row.onclick = () => stationCard(i);
    $("results").append(row);
  }
  draw();
}
function stationCard(i) {
  clearCard();
  pickedStation = i;
  const st = metro.stations[i],
    c = openCard();
  c.append(
    node("small", "Метро · линия " + st.lines.join(" / ")),
    node("h2", st.name),
    node("p", statusNames[st.status]),
    node(
      "p",
      "Станция по OSM: " +
        (st.wc || "нет тега") +
        ". Состояние лифтов в реальном времени неизвестно.",
      "note",
    ),
  );
  if (st.note)
    c.append(
      node("p", st.note.year + " · " + st.note.text, "note"),
      external("Описание обследования", st.note.url),
    );
  if (st.crosscheck)
    c.append(
      node(
        "p",
        "Каталог станций на Kaggle: совпали название и линия. Расхождение координат " +
          st.crosscheck.metres +
          " м.",
        "note",
      ),
    );
  for (const proof of st.journeys)
    c.append(external(proof.date + " · " + proof.direction, proof.source));
  const ok = st.entries.filter((e) => e.usable);
  if (ok.length) {
    const d = node("details");
    d.open = true;
    d.append(node("summary", "Входы с wheelchair=yes (" + ok.length + ")"));
    for (const e of ok) {
      const p = node("p", undefined, "note");
      p.append(
        external(
          "Вход " + (e.ref || "без номера"),
          "https://www.openstreetmap.org/node/" + e.id,
        ),
        document.createTextNode(" · "),
        external("Яндекс Карты", yaPoint(e.p)),
      );
      if (e.poi != null && places[e.poi].length != null)
        p.append(
          button("Путь до входа · " + lengthLabel(places[e.poi].length), () => {
            after = false;
            showPlace(e.poi);
          }),
        );
      d.append(p);
    }
    c.append(d);
  }
  c.append(
    node(
      "p",
      "Для самостоятельной поездки нужны доступные вход, турникет, путь на платформу и посадка в нужном направлении. Статус станции не проверяет пересадки и выход на другой станции.",
      "note",
    ),
    external("Справочная метрополитена", metro.operator),
    document.createTextNode(" · "),
    external("Станция в OSM", "https://www.openstreetmap.org/node/" + st.id),
    document.createTextNode(" · "),
    external("Яндекс Карты", yaPoint(st.p)),
  );
  fit([
    st.p,
    ...ok.map((e) => e.p),
    [st.p[0] + 350, st.p[1] + 350],
    [st.p[0] - 350, st.p[1] - 350],
  ]);
}
$("stationStatus").onchange = $("stationName").oninput = filterMetro;
function geoPoint(p) {
  const [lon, lat] = m.summary.origin;
  return [
    lon + p[0] / (111320 * Math.cos((lat * Math.PI) / 180)),
    lat + p[1] / 111132,
  ].map((v) => v.toFixed(7));
}
function yaPoint(p) {
  const coord = geoPoint(p).join(",");
  return (
    "https://yandex.ru/maps/?" +
    new URLSearchParams({ ll: coord, pt: coord + ",pm2rdm", z: "17" })
  );
}
function yaRoute(p) {
  return (
    "https://yandex.ru/maps/?" +
    new URLSearchParams({
      rtext: [geoPoint([0, 0]), geoPoint(p)]
        .map((v) => v.reverse().join(","))
        .join("~"),
      rtt: "pd",
    })
  );
}
function saveKml(name, markers, path, description) {
  const esc = (v) =>
    String(v).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&apos;",
        })[c],
    );
  let items = markers.map(
    (m) =>
      "<Placemark><name>" +
      esc(m.name) +
      "</name><description>" +
      esc(m.note) +
      "</description><Point><coordinates>" +
      geoPoint(m.point).join(",") +
      "</coordinates></Point></Placemark>",
  );
  if (path.length)
    items.push(
      "<Placemark><name>" +
        esc(name) +
        "</name><description>" +
        esc(description) +
        "</description><LineString><tessellate>1</tessellate><coordinates>" +
        path.map((p) => geoPoint(p).join(",")).join(" ") +
        "</coordinates></LineString></Placemark>",
    );
  let data =
    '<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>' +
    esc(name) +
    "</name><description>До двери · модель по данным © OpenStreetMap contributors (ODbL), Overture и GHSL. " +
    esc(description) +
    "</description>" +
    items.join("") +
    "</Document></kml>";
  const url = URL.createObjectURL(
      new Blob([data], { type: "application/vnd.google-earth.kml+xml" }),
    ),
    a = document.createElement("a");
  a.href = url;
  a.download = "До двери — " + name.replace(/[\\/:*?"<>|]/g, " ") + ".kml";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const terrainCanvas = document.createElement("canvas"),
  surface = m.terrain;
terrainCanvas.width = terrainCanvas.height = surface.size;
const rasterContext = terrainCanvas.getContext("2d"),
  raster = rasterContext.createImageData(surface.size, surface.size);
surface.values.forEach((v, i) => {
  if (v === null) return;
  const t = (v - surface.min) / (surface.max - surface.min),
    j = 4 * i;
  raster.data.set(
    [
      Math.round(45 + 165 * t),
      Math.round(134 - 54 * t),
      Math.round(160 - 127 * t),
      255,
    ],
    j,
  );
});
rasterContext.putImageData(raster, 0, 0);
$("terrainLegend").textContent =
  "Сине-зелёный — ниже (" +
  surface.min +
  " м), охристый — выше (" +
  surface.max +
  " м). Средняя высота поверхности в квадрате 100 м включает крыши и деревья. " +
  surface.notice;
$("terrain").onchange = () => {
  $("terrainLegend").hidden = !$("terrain").checked;
  draw();
};
