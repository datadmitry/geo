const ac = m.access;
const hues = ["#83909a", "#c73642", "#d39b00", "#16804b", "#b73b9b"];
const descriptions = [
  "Недостаточно данных",
  "Нет самостоятельного пути до ремонта",
  "Трудный участок",
  "Проезд проверен",
  "Требуется помощь",
];
const accessParents = Object.fromEntries(
  Object.entries(ac.profiles).map(([id, v]) => [id, new Map(v.parents)]),
);
const accessCells = new Map(ac.cells.map((c) => [c[0] + "," + c[1], c]));
const zoneSurface = document.createElement("canvas");
const halfCells = Math.ceil(10000 / ac.size),
  pixels = 10;
zoneSurface.width = zoneSurface.height = 2 * halfCells * pixels;
const zoneCtx = zoneSurface.getContext("2d");
for (const [x, y, ...counts] of ac.cells) {
  const total = counts.reduce((a, b) => a + b, 0);
  let edge = 0;
  counts.forEach((v, i) => {
    if (!v) return;
    const w = (v / total) * pixels;
    zoneCtx.fillStyle = hues[i];
    zoneCtx.fillRect(
      (x + halfCells) * pixels + edge,
      (halfCells - 1 - y) * pixels,
      w,
      pixels,
    );
    edge += w;
  });
}
function paintZones(l, r, b, t) {
  const [x, y] = transformed([-halfCells * ac.size, halfCells * ac.size]);
  ctx.save();
  ctx.globalAlpha = k < 0.13 ? 0.47 : 0.19;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(
    zoneSurface,
    x,
    y,
    2 * halfCells * ac.size * k,
    2 * halfCells * ac.size * k,
  );
  ctx.restore();
  if (k < 0.09) return;
  for (const [state, x1, y1, x2, y2] of ac.lines) {
    if (
      Math.min(x1, x2) > r ||
      Math.max(x1, x2) < l ||
      Math.min(y1, y2) > t ||
      Math.max(y1, y2) < b
    )
      continue;
    line(
      [
        [x1, y1],
        [x2, y2],
      ],
      hues[state],
      Math.min(5, Math.max(1.35, k * 2.9)),
    );
  }
}
function zoneDest(i) {
  return ac.profiles[$("rideProfile").value].dest[i];
}
function updateProfile() {
  const name = $("rideProfile").value;
  const detail = {
    careful: "Трудные участки исключены. Серые допускаются.",
    normal: "Трудные и непроверенные участки допускаются.",
    verified: "На всём пути, включая подход, нужна свежая проверка проезда.",
  };
  $("profileInfo").textContent =
    detail[name] +
    " Подход найден к " +
    fmt(ac.stats.routes[name]) +
    " объектам из " +
    fmt(places.length) +
    ".";
}
function zoneTrip(i, zoomTo = true) {
  selected = i;
  repair = null;
  after = false;
  late = false;
  alternate = [];
  route = [];
  inspected = [];
  const p = places[i],
    rec = zoneDest(i),
    profile = $("rideProfile").value;
  if (rec) {
    const src = m.points.length,
      parents = accessParents[profile];
    let n = rec[1];
    const path = [p.q];
    for (let steps = 0; n >= 0 && n < src && steps < src; steps++) {
      path.push(m.points[n]);
      inspected.push(n);
      n = parents.has(n) ? parents.get(n) : m.parents[n];
    }
    if (n === src) {
      path.push(m.originSnap);
      route = path;
    }
  }
  const c = openCard();
  c.append(
    node("small", "Проходимость · до ремонта"),
    node("h2", p.name),
    node("div", route.length ? lengthLabel(rec[0]) : "Путь не найден", "km"),
    node("p", $("rideProfile").selectedOptions[0].textContent),
  );
  const normal = ac.profiles.normal.dest[i],
    careful = ac.profiles.careful.dest[i];
  if (normal && careful && Math.abs(normal[0] - careful[0]) > 0.5)
    c.append(
      node(
        "p",
        "С трудными участками " +
          fmt(Math.round(normal[0])) +
          " м. В объезд " +
          fmt(Math.round(careful[0])) +
          " м. Разница " +
          fmt(Math.round(careful[0] - normal[0])) +
          " м.",
      ),
    );
  if (route.length) {
    c.append(
      node(
        "p",
        "Длина до проекции входа или места на сеть. Промежуток от линии до точки — " +
          lengthLabel(p.gap) +
          ". Доступность внутри здания проверяется отдельно.",
        "note",
      ),
    );
    if (profile !== "verified")
      c.append(
        node(
          "p",
          "На пути могут быть серые участки, для которых нет проверки проезда.",
          "note",
        ),
      );
    c.append(
      button("Скачать путь KML", () =>
        saveKml(
          p.name,
          [{ name: p.name, point: p.p, note: p.entry }],
          route.slice().reverse(),
          "Проходимость · " + $("rideProfile").selectedOptions[0].textContent,
        ),
      ),
    );
  } else {
    c.append(
      node(
        "p",
        profile === "verified" && !ac.profiles.verified.start
          ? "Для начала поездки отсутствует непрерывный проверенный подход от исходной точки."
          : profile === "careful" && ac.profiles.normal.dest[i]
            ? "С допуском трудных участков путь существует."
            : "В доступной сети путь по выбранным условиям отсутствует.",
      ),
    );
  }
  if (p.wc === "no" || p.entry_wc === "no")
    c.append(
      node(
        "p",
        "В данных OSM у объекта или входа указано ограничение для коляски.",
      ),
    );
  for (const item of ac.services.filter((v) => v.place === i))
    c.append(
      node("p", item.label + ". " + item.condition, "note"),
      external("Источник условий", item.url),
    );
  c.append(external("Открыть место в Яндекс Картах", yaPoint(p.p)));
  if (zoomTo) fit(route.length ? route : [p.p, [0, 0]]);
  else draw();
}
$("rideProfile").onchange = () => {
  const i = selected;
  updateProfile();
  filter();
  if (i !== null) zoneTrip(i, false);
};

$("assistOverlay").onchange = draw;
$("sampleRoute").onclick = () => {
  const i = places.findIndex((p) => p.source.includes("n4237372092"));
  if (i >= 0) zoneTrip(i, true);
};
let serviceHits = [];
function shownServices() {
  const wanted =
    tab === "services"
      ? $("assistKind").value
      : $("assistOverlay").checked
        ? ""
        : "place";
  return ac.services.filter((v) => !wanted || wanted === v.kind);
}
function drawServices() {
  serviceHits = [];
  const bins = new Map(),
    cell = tab === "zones" && k < 0.12 ? 22 : 14;
  for (const v of shownServices()) {
    const [x, y] = transformed(places[v.place].p);
    if (x < 0 || y < 0 || x > W || y > H) continue;
    const key = Math.floor(x / cell) + "," + Math.floor(y / cell);
    const group = bins.get(key) || [];
    group.push({ v, x, y });
    bins.set(key, group);
  }
  for (const group of bins.values()) {
    const { x, y } = group[0];
    const d = tab === "zones" ? 4 : 6;
    ctx.beginPath();
    ctx.moveTo(x, y - d);
    ctx.lineTo(x + d, y);
    ctx.lineTo(x, y + d);
    ctx.lineTo(x - d, y);
    ctx.closePath();
    ctx.fillStyle = hues[4];
    ctx.fill();
    ctx.strokeStyle = "white";
    ctx.lineWidth = 1;
    ctx.stroke();
    serviceHits.push({ x, y, group });
  }
}
function listServices(limit = 70) {
  clearCard();
  const rows = shownServices().sort(
    (a, b) => places[a.place].air - places[b.place].air,
  );
  const box = $("results");
  box.replaceChildren();
  $("count").textContent = "Отметок с источником: " + fmt(rows.length);
  for (const v of rows.slice(0, limit)) {
    const e = node("button", undefined, "row");
    e.append(node("strong", places[v.place].name), node("span", v.label));
    e.onclick = () => serviceCard(v, true);
    box.append(e);
  }
  if (limit < rows.length)
    box.append(button("Показать ещё", () => listServices(limit + 70)));
  draw();
}
function serviceCard(v, zoomTo) {
  clearCard();
  const p = places[v.place],
    c = openCard();
  c.append(
    node("small", "Фиолетовый · помощь на конкретном этапе"),
    node("h2", p.name),
    node("strong", v.label),
    node("p", v.condition),
    external("Правило или исходная отметка", v.url),
    node("p", "Источник сверён 5 декабря 2026 г.", "note"),
    button("Построить подход", () => {
      $("rideScope").value = "pilot";
      changeTab("zones");
      zoneTrip(v.place, true);
    }),
  );
  if (zoomTo) fit([p.p]);
  else draw();
}
function accessClick(x, y) {
  const hit = serviceHits.find((v) => Math.hypot(v.x - x, v.y - y) < 7);
  if (hit) {
    if (hit.group.length === 1 || k >= 3) serviceCard(hit.group[0].v, false);
    else zoom(2.5, x, y);
    return;
  }
  if (tab !== "zones") return;
  const [gx, gy] = world(x, y);
  let closest = null,
    best = Math.min(9 / k, 35);
  for (const rec of ac.lines) {
    const [, ax, ay, bx, by] = rec;
    if (
      gx < Math.min(ax, bx) - best ||
      gx > Math.max(ax, bx) + best ||
      gy < Math.min(ay, by) - best ||
      gy > Math.max(ay, by) + best
    )
      continue;
    const dx = bx - ax,
      dy = by - ay,
      t = Math.max(
        0,
        Math.min(
          1,
          ((gx - ax) * dx + (gy - ay) * dy) / (dx * dx + dy * dy || 1),
        ),
      );
    const dist = Math.hypot(gx - ax - t * dx, gy - ay - t * dy);
    if (dist < best) {
      closest = rec;
      best = dist;
    }
  }
  clearCard();
  const c = openCard();
  if (closest && k >= 0.09) {
    const [state, , , , , ref] = closest;
    const reason =
      ref === -1
        ? "Участок отделён от старта в пешеходном графе. Возможен пробел в карте."
        : ref === -2
          ? "Отмеченный высокий бордюр закрывает ребро до ремонта."
          : ref === -4
            ? "На узле пути отмечена необходимость помощи."
            : ac.evidence[ref]?.[1];
    c.append(node("h2", descriptions[state]), node("p", reason));
    if (ref >= 0)
      c.append(
        external(
          "Участок в OpenStreetMap",
          "https://www.openstreetmap.org/" + ac.evidence[ref][0],
        ),
      );
    return;
  }
  const cell = accessCells.get(
    Math.floor(gx / ac.size) + "," + Math.floor(gy / ac.size),
  );
  c.append(
    node("h2", "Ячейка 100 × 100 м"),
    node(
      "p",
      cell
        ? "Доли точек на линиях пешеходной сети. Цвет относится к участкам внутри ячейки."
        : "В этой ячейке нет образцов сети пилота.",
    ),
  );
  if (cell) {
    const counts = cell.slice(2),
      sum = counts.reduce((a, b) => a + b, 0);
    counts.forEach((v, i) => {
      if (v)
        c.append(
          node("p", descriptions[i] + " · " + nfmt((100 * v) / sum, 1) + "%"),
        );
    });
  }
}
$("assistKind").onchange = () => listServices();
for (const name of ["zones", "services", "help"])
  $(name + "Tab").onclick = () => changeTab(name);

let helpMarker = null,
  locationRecord = null,
  pickingPoint = false,
  locateAttempt = 0;
function clearLocation() {
  locateAttempt++;
  helpMarker = null;
  locationRecord = null;
  pickingPoint = false;
  $("userLon").value =
    $("userLat").value =
    $("helpText").value =
    $("locStatus").textContent =
      "";
  $("smsHelp").removeAttribute("href");
  $("outgoing").hidden = true;
  draw();
}
function helpPreview() {
  if (!locationRecord) return;
  const { lat, lon, detail } = locationRecord;
  const msg =
    $("incident").value +
    ". Прошу связаться со мной.\nМоя точка: " +
    lat.toFixed(6) +
    ", " +
    lon.toFixed(6) +
    ". " +
    detail +
    "\nhttps://yandex.ru/maps/?pt=" +
    lon.toFixed(6) +
    "," +
    lat.toFixed(6) +
    "&z=17";
  $("helpText").value = msg;
  $("smsHelp").href = "sms:?body=" + encodeURIComponent(msg);
}
function setPoint(lat, lon, detail) {
  locateAttempt++;
  pickingPoint = false;
  if (
    !Number.isFinite(lat) ||
    !Number.isFinite(lon) ||
    Math.abs(lat) > 90 ||
    Math.abs(lon) > 180
  ) {
    $("locStatus").textContent = "Проверьте диапазон широты и долготы.";
    return;
  }
  locationRecord = { lat, lon, detail };
  const [lo, la] = m.summary.origin;
  helpMarker = [
    (lon - lo) * 111320 * Math.cos((la * Math.PI) / 180),
    (lat - la) * 111132,
  ];
  $("locStatus").textContent =
    detail +
    (Math.hypot(...helpMarker) > 10000
      ? " Точка за пределами карты пилота."
      : "");
  $("outgoing").hidden = false;
  helpPreview();
  if (Math.hypot(...helpMarker) <= 10000) fit([helpMarker]);
  else draw();
}
function useMapPoint(p) {
  const [lon, lat] = geoPoint(p).map(Number);
  setPoint(lat, lon, "Отмечено вручную на карте.");
}
$("locate").onclick = () => {
  clearLocation();
  const ticket = locateAttempt;
  const failed = () => {
    if (ticket === locateAttempt)
      $("locStatus").textContent =
        "Браузер не определил точку. Укажите её на карте или введите координаты.";
  };
  $("locStatus").textContent = "Ожидаем разрешение и координаты устройства…";
  if (!navigator.geolocation) {
    failed();
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      if (ticket !== locateAttempt) return;
      const time = new Date(pos.timestamp).toLocaleTimeString("ru-RU", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Europe/Moscow",
      });
      setPoint(
        pos.coords.latitude,
        pos.coords.longitude,
        "По геолокации устройства, точность около " +
          Math.ceil(pos.coords.accuracy) +
          " м, " +
          time +
          " мск.",
      );
    },
    failed,
    { enableHighAccuracy: true, maximumAge: 0, timeout: 12000 },
  );
};
$("manualPin").onclick = () => {
  clearLocation();
  pickingPoint = true;
  $("locStatus").textContent = "Нажмите на своё место на карте.";
};
$("useCoords").onclick = () => {
  const parse = (id) => {
    const s = $(id).value.trim().replace(",", ".");
    return s ? Number(s) : NaN;
  };
  const lat = parse("userLat"),
    lon = parse("userLon");
  if (
    !Number.isFinite(lat) ||
    !Number.isFinite(lon) ||
    Math.abs(lat) > 90 ||
    Math.abs(lon) > 180
  ) {
    clearLocation();
    $("locStatus").textContent =
      "Введите широту от −90 до 90 и долготу от −180 до 180.";
    return;
  }
  setPoint(lat, lon, "Координаты введены вручную.");
};
$("incident").onchange = helpPreview;
$("forgetPoint").onclick = clearLocation;
$("shareHelp").onclick = async () => {
  if (!locationRecord) return;
  if (!navigator.share) {
    $("helpText").select();
    $("locStatus").textContent =
      "Выберите «Копировать» или откройте SMS и укажите получателя.";
    return;
  }
  try {
    await navigator.share({ text: $("helpText").value });
    $("locStatus").textContent =
      "Окно отправки закрыто. Получение сообщения может подтвердить только адресат.";
  } catch (e) {
    $("locStatus").textContent =
      e.name === "AbortError"
        ? "Отправка отменена."
        : "Окно отправки недоступно. Скопируйте сообщение.";
  }
};
$("copyHelp").onclick = async () => {
  if (!locationRecord) return;
  try {
    await navigator.clipboard.writeText($("helpText").value);
    $("locStatus").textContent =
      "Сообщение скопировано. Вставьте его в разговор с выбранным человеком.";
  } catch {
    $("helpText").select();
    $("locStatus").textContent = "Текст выделен для ручного копирования.";
  }
};
let stage = 0;
function updateDispatch() {
  $("dispatchStage").textContent = [
    "Учебная заявка ещё не создана.",
    "Учебная заявка получена · DEMO-01 · 55.639864, 37.500928.",
    "Учебная заявка принята волонтёром · DEMO-01.",
    "Учебная заявка завершена · DEMO-01.",
  ][stage];
  $("dispatchNext").textContent = [
    "Создать учебную заявку",
    "В роли волонтёра: принять",
    "Отметить помощь завершённой",
    "Повторить",
  ][stage];
  $("dispatchReset").hidden = stage === 0;
}
$("dispatchNext").onclick = () => {
  stage = (stage + 1) % 4;
  updateDispatch();
};
$("dispatchReset").onclick = () => {
  stage = 0;
  updateDispatch();
};
updateDispatch();
