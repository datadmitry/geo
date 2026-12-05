const city = m.city;
const cityModeNames = { metro: "Метро", mcc: "МЦК", mcd: "МЦД" };
let cityStation = null,
  cityRows = [],
  cityPaths = null;
const doorIndex = new Map(city.entrances.map((d) => [d.osm_node, d]));
function normCity(s) {
  return s.toLocaleLowerCase("ru").replace(/ё/g, "е").trim();
}
function metroRefs() {
  const mode = $("cityMode").value;
  return Object.keys(city.lines)
    .filter((ref) => !mode || city.lines[ref].mode === mode)
    .sort((a, b) => a.localeCompare(b, "ru", { numeric: true }));
}
function cityLines() {
  const pick = $("cityLine");
  pick.replaceChildren(new Option("Все линии", ""));
  for (const ref of metroRefs())
    pick.add(new Option(ref + " · " + city.lines[ref].name, ref));
}
function selectedRefs() {
  return $("cityLine").value ? [$("cityLine").value] : metroRefs();
}
function filterCity(limit = 60) {
  clearCard();
  cityStation = null;
  const refs = new Set(selectedRefs()),
    q = normCity($("citySearch").value);
  cityRows = city.stations
    .map((_, i) => i)
    .filter((i) => {
      const st = city.stations[i];
      return (
        refs.has(st.line) &&
        (!$("cityOutside").checked || st.outside_mkad) &&
        normCity(st.name).includes(q)
      );
    })
    .sort((a, b) =>
      city.stations[a].name.localeCompare(city.stations[b].name, "ru"),
    );
  $("count").textContent =
    "Станций на выбранных линиях: " + fmt(cityRows.length);
  const box = $("results");
  box.replaceChildren();
  for (const i of cityRows.slice(0, limit)) {
    const st = city.stations[i],
      e = node("button", undefined, "row");
    e.append(
      node("strong", st.name),
      node(
        "span",
        cityModeNames[st.mode] +
          " · " +
          st.line +
          " · " +
          (st.outside_mkad ? "за МКАД" : "внутри МКАД"),
      ),
    );
    e.onclick = () => cityCard(i);
    box.append(e);
  }
  if (cityRows.length > limit)
    box.append(button("Показать ещё", () => filterCity(limit + 60)));
  draw();
}
function cityCard(i) {
  const st = city.stations[i];
  cityStation = i;
  const c = openCard();
  c.append(
    node(
      "small",
      cityModeNames[st.mode] +
        " · " +
        st.line +
        " · " +
        (st.outside_mkad ? "за МКАД" : "внутри МКАД"),
    ),
    node("h2", st.name),
    node("p", city.lines[st.line].name),
  );
  const doors = st.entrance_ids.map((id) => doorIndex.get(id)).filter(Boolean);
  const eligibleDoors = doors.filter(
    (d) =>
      !["no", "assisted"].includes(d.wheelchair) &&
      !["no", "private", "permit"].includes(d.access) &&
      !["exit", "service", "emergency", "no"].includes(d.entrance),
  );
  const positives = eligibleDoors.filter((d) => d.wheelchair === "yes");
  c.append(
    node(
      "p",
      "Связанных входов и выходов в OSM: " +
        doors.length +
        ". Из них с отметкой wheelchair=yes и без указанного ограничения на вход: " +
        positives.length +
        ".",
    ),
    node(
      "p",
      "Для самостоятельной поездки дополнительно нужны сведения о пути к платформе и посадке в вагон.",
      "note",
    ),
    external(
      "Остановочная точка в OSM",
      "https://www.openstreetmap.org/node/" + st.osm_stop_nodes[0],
    ),
    document.createTextNode(" · "),
    external("Яндекс Карты", yaPoint(st.p)),
  );
  // Each link points to a specific entrance so it can be checked separately.
  if (positives.length) {
    const div = node("div");
    for (const [j, d] of positives.entries()) {
      if (j) div.append(document.createTextNode(" · "));
      div.append(
        external(
          "Вход " + (d.ref || j + 1),
          "https://www.openstreetmap.org/node/" + d.osm_node,
        ),
      );
    }
    c.append(div);
  }
  c.append(
    button("Путь к станции", () => {
      const inside = !st.outside_mkad;
      if (!inside) {
        c.append(
          node(
            "p",
            "Станция за границей уличного расчёта внутри МКАД.",
            "note",
          ),
        );
        return;
      }
      const insideDoors = eligibleDoors.filter((d) => cityInside(d.p));
      if (!insideDoors.length) {
        c.append(
          node(
            "p",
            "Не найден связанный уличный вход внутри МКАД без явного запрета на самостоятельный вход.",
            "note",
          ),
        );
        return;
      }
      loadWalking().then(() => {
        if (tab !== "city" || cityStation !== i) return;
        const reachable = insideDoors.filter((d) => cityGraph.nearest(d.p));
        if (!reachable.length) {
          c.append(
            node(
              "p",
              "До связанного уличного входа нет привязки в пределах 40 м.",
              "note",
            ),
          );
          return;
        }
        const cost = (d) =>
          Math.hypot(d.p[0] - cityStart.p[0], d.p[1] - cityStart.p[1]);
        reachable.sort(
          (a, b) =>
            Number(b.wheelchair === "yes") - Number(a.wheelchair === "yes") ||
            cost(a) - cost(b),
        );
        const door = reachable[0];
        startCityTab("zones");
        chooseCityEnd(
          door.p,
          st.name + " · уличный вход " + (door.ref || "OSM " + door.osm_node),
        );
      });
    }),
  );
  const [x, y] = st.p;
  fit([[x - 1150, y - 850], [x + 1150, y + 850], ...doors.map((v) => v.p)]);
}
function cityOverview() {
  const refs = new Set(selectedRefs());
  const pts = city.stations.filter((s) => refs.has(s.line)).map((s) => s.p);
  if (!$("cityLine").value) pts.push(...city.ring);
  if (pts.length) fit(pts);
}
function getCityPaths() {
  if (cityPaths) return cityPaths;
  function add(path, pts) {
    if (!pts.length) return;
    path.moveTo(...pts[0]);
    for (let i = 1; i < pts.length; i++) path.lineTo(...pts[i]);
  }
  const boundary = new Path2D();
  add(boundary, city.ring);
  boundary.closePath();
  const roads = {};
  for (const [kind, rows] of Object.entries(city.base)) {
    const p = new Path2D();
    for (const pts of rows) add(p, pts);
    roads[kind] = p;
  }
  const rails = {};
  for (const [refs, pts] of city.tracks)
    for (const ref of refs) {
      if (!rails[ref]) rails[ref] = new Path2D();
      add(rails[ref], pts);
    }
  cityPaths = { boundary, roads, rails };
  return cityPaths;
}
function paintCity() {
  if (!W || !k) return;
  const paths = getCityPaths(),
    refs = tab === "city" ? selectedRefs() : [];
  ctx.fillStyle = "#eff1ed";
  ctx.fillRect(0, 0, W, H);
  ctx.save();
  ctx.translate(W / 2 - cx * k, H / 2 + cy * k);
  ctx.scale(k, -k);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.fillStyle = "#faf9ef";
  ctx.fill(paths.boundary);
  ctx.save();
  ctx.clip(paths.boundary);
  for (const [kind, color, width, minK] of [
    ["local", "#e1e3d9", 1, 0.045],
    ["street", "#dadbcb", 1, 0],
    ["artery", "#d8b98e", 1.3, 0],
    ["water", "#9acbd7", 2.5, 0],
  ]) {
    if (k < minK || !paths.roads[kind]) continue;
    ctx.strokeStyle = color;
    ctx.lineWidth = width / k;
    ctx.stroke(paths.roads[kind]);
  }
  ctx.restore();
  ctx.strokeStyle = "#65796e";
  ctx.setLineDash([6 / k, 4 / k]);
  ctx.lineWidth = 1.6 / k;
  ctx.stroke(paths.boundary);
  ctx.setLineDash([]);
  for (const ref of refs) {
    if (!paths.rails[ref]) continue;
    ctx.strokeStyle = "white";
    ctx.lineWidth = 4 / k;
    ctx.stroke(paths.rails[ref]);
    ctx.strokeStyle = city.lines[ref].colour;
    ctx.lineWidth = 2.2 / k;
    ctx.stroke(paths.rails[ref]);
  }
  ctx.restore();
  if (cityCalculation()) {
    paintCalculation();
    cityScale();
    return;
  }
  let labels = [];
  for (const i of cityRows) {
    const s = city.stations[i],
      [x, y] = transformed(s.p);
    if (x < 0 || y < 0 || x > W || y > H) continue;
    circle(
      s.p,
      i === cityStation ? 7 : k > 0.07 ? 4 : 2.7,
      "#fff",
      city.lines[s.line].colour,
      i === cityStation ? 3 : 1.6,
    );
    if (k > 0.055 || i === cityStation) {
      ctx.font = "12px Arial";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const w = ctx.measureText(s.name).width;
      if (
        !labels.some(
          ([u, v, h]) => Math.abs(v - y) < 14 && u < x + w + 9 && x < u + h + 9,
        )
      ) {
        labels.push([x, y, w]);
        ctx.lineWidth = 3;
        ctx.strokeStyle = "white";
        ctx.strokeText(s.name, x + 7, y - 6);
        ctx.fillStyle = "#274438";
        ctx.fillText(s.name, x + 7, y - 6);
      }
    }
  }
  if (cityStation !== null && k > 0.06) {
    for (const id of city.stations[cityStation].entrance_ids) {
      const d = doorIndex.get(id);
      if (d) circle(d.p, 3.8, "#fff", "#433f68", 1.5);
    }
  }
  circle([0, 0], 4, "#234f42", "#fff", 1);
  cityScale();
}
function cityScale() {
  const unit =
    [50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000]
      .filter((n) => n * k < Math.min(115, W * 0.25))
      .pop() || 25;
  $("scale").textContent = lengthLabel(unit);
  $("scale").style.width = unit * k + "px";
}
function cityClick(x, y) {
  let nearest = null,
    best = 13;
  for (const i of cityRows) {
    const [px, py] = transformed(city.stations[i].p),
      d = Math.hypot(px - x, py - y);
    if (d < best) {
      best = d;
      nearest = i;
    }
  }
  if (nearest !== null) cityCard(nearest);
}
$("cityTab").onclick = () => changeTab("city");
$("cityMode").onchange = () => {
  cityLines();
  filterCity();
  cityOverview();
};
$("cityLine").onchange = () => {
  filterCity();
  cityOverview();
};
$("cityOutside").onchange = () => filterCity();
$("citySearch").oninput = () => filterCity();
cityLines();
