"use strict";
const $ = (id) => document.getElementById(id);
const fmt = (v, n = 0) =>
  v == null
    ? "—"
    : v.toLocaleString("en-US", {
        minimumFractionDigits: n,
        maximumFractionDigits: n,
      });
const titles = {
  healthy: "Normal signature",
  drag: "Shaft friction",
  imbalance: "Rotor imbalance",
  winding: "Winding resistance",
  bias: "Temperature drift",
};
const tips = {
  healthy:
    "Measurements resemble the healthy training runs. Check the residuals for changes under load.",
  drag: "The speed loop may mask rising friction. Compare current at the same speed and generator load.",
  imbalance:
    "Vibration is elevated near shaft frequency. Inspect the coupling and rotor balance with power isolated.",
  winding:
    "Check the voltage model and compare winding resistance with a cold reference measurement.",
  bias: "Compare the temperature channel with an independent reference before diagnosing the motor.",
};
const states = ["Idle", "Running", "Tripped"];
let config,
  packet,
  data,
  cursor = 0,
  signal = "rpm",
  frames = [],
  events = [],
  player,
  lastTick,
  request = 0;
const seconds = (i) => (data.ms[i] - data.ms[0]) / 1000;
const faultText = (i) =>
  Object.entries(config.faults)
    .filter(([b]) => data.faults[i] & b)
    .map(([, t]) => t)
    .join(", ");
const line = (a, b) => "<div><dt>" + a + "</dt><dd>" + b + "</dd></div>";
function indexEvents() {
  frames = [];
  events = [];
  let k = 0,
    estimate = null,
    prev = null;
  for (let i = 0; i < data.ms.length; i++) {
    if (!i || data.state[i] !== data.state[i - 1])
      events.push([i, "Control", states[data.state[i]], ""]);
    if (data.faults[i] && data.faults[i] !== data.faults[i - 1])
      events.push([i, "Trip", faultText(i), "trip"]);
    if (!data.valid[i] && (!i || data.valid[i - 1]))
      events.push([i, "CAN", "Invalid or missing sample", "trip"]);
    if (
      i &&
      data.valid[i] &&
      data.valid[i - 1] &&
      data.load_ohm[i] !== data.load_ohm[i - 1]
    )
      events.push([i, "Load", fmt(data.load_ohm[i], 1) + " Ω", ""]);
    if (k < packet.estimates.length && i === packet.estimates[k].idx) {
      estimate = packet.estimates[k++];
      if (estimate.label !== prev)
        events.push([i, "Model", titles[estimate.label], "ml"]);
      prev = estimate.label;
    }
    if (
      !data.valid[i] ||
      data.state[i] !== 1 ||
      i - estimate?.idx >= 50 ||
      (i &&
        ((data.seq[i] - data.seq[i - 1] + 256) % 256 !== 1 ||
          data.ms[i] - data.ms[i - 1] > 16 ||
          data.ms[i] - data.ms[i - 1] < 4))
    )
      estimate = null;
    frames.push(estimate);
  }
}
function draw() {
  if (!data || $("bench").hidden) return;
  const cv = $("chart"),
    w = cv.clientWidth,
    h = cv.clientHeight,
    dpr = window.devicePixelRatio || 1;
  cv.width = w * dpr;
  cv.height = h * dpr;
  const ctx = cv.getContext("2d");
  ctx.scale(dpr, dpr);
  const l = 45,
    r = w - 14,
    b = h - 30,
    top = 13,
    est = frames[cursor],
    fft = signal === "fft";
  const raw = fft ? est?.mag : data[signal],
    twin = packet.model[signal];
  ctx.font = "11px monospace";
  ctx.fillStyle = "#52657c";
  if (!raw) {
    ctx.fillText("Waiting for a steady 1 s window", l, h / 2);
    return;
  }
  let max = 0,
    min = 0;
  for (let i = 0; i < raw.length; i++) {
    if (fft || data.valid[i]) {
      max = Math.max(max, raw[i], twin?.[i] ?? 0);
      min = Math.min(min, raw[i], twin?.[i] ?? 0);
    }
  }
  if (min > -0.1) min = 0;
  let round = signal === "rpm" ? 200 : signal === "bus_a" ? 0.25 : fft ? 5 : 5;
  max = Math.max(round, Math.ceil((max * 1.03) / round) * round);
  const end = fft
    ? (raw.length - 1) * est.step
    : Math.max(0.01, seconds(raw.length - 1));
  const X = (i) => l + ((r - l) * (fft ? i * est.step : seconds(i))) / end;
  const Y = (y) => b - ((y - min) / (max - min)) * (b - top);
  ctx.strokeStyle = "#e2e9f0";
  ctx.lineWidth = 1;
  ctx.textAlign = "right";
  for (let j = 0; j <= 4; j++) {
    let v = min + (j * (max - min)) / 4,
      y = Y(v);
    ctx.fillText(
      fmt(v, signal === "bus_a" ? 2 : 1).replace(/\.0$/, ""),
      l - 7,
      y + 3,
    );
    ctx.beginPath();
    ctx.moveTo(l, y);
    ctx.lineTo(r, y);
    ctx.stroke();
  }
  for (let j = 0; j <= 4; j++) {
    ctx.textAlign = j === 4 ? "right" : "center";
    ctx.fillText(
      fmt((end * j) / 4, end < 5 ? 1 : 0) + (fft ? " Hz" : " s"),
      l + (j * (r - l)) / 4,
      b + 18,
    );
  }
  if (fft) {
    ctx.fillStyle = "#007c71";
    raw.forEach((v, i) =>
      ctx.fillRect(X(i) - 2, Y(v), Math.max(2, (r - l) / 70), b - Y(v)),
    );
    return;
  }
  function trace(values, col, dash) {
    ctx.beginPath();
    ctx.strokeStyle = col;
    ctx.lineWidth = 2.2;
    ctx.setLineDash(dash);
    let pen = false;
    for (let i = 0; i < raw.length; i++) {
      if (values[i] == null || !data.valid[i]) {
        pen = false;
        continue;
      }
      if (pen && data.ms[i] - data.ms[i - 1] <= 25)
        ctx.lineTo(X(i), Y(values[i]));
      else ctx.moveTo(X(i), Y(values[i]));
      pen = true;
    }
    ctx.stroke();
  }
  trace(raw, "#007c71", []);
  trace(twin, "#e37b20", [6, 4]);
  ctx.setLineDash([]);
  ctx.strokeStyle = "#667b97";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(X(cursor), top);
  ctx.lineTo(X(cursor), b);
  ctx.stroke();
  if (data.valid[cursor]) {
    ctx.beginPath();
    ctx.arc(X(cursor), Y(raw[cursor]), 4, 0, Math.PI * 2);
    ctx.fillStyle = "#007c71";
    ctx.fill();
  }
}
function render() {
  const i = cursor,
    ok = data.valid[i],
    est = frames[i],
    trip = faultText(i);
  const val = (k, n = 0) => (ok ? fmt(data[k][i], n) : "—");
  const stat = (k, v, u, t) =>
    '<div class="stat">' +
    k +
    "<b>" +
    v +
    " <small>" +
    u +
    "</small></b><span>" +
    t +
    "</span></div>";
  $("metrics").innerHTML =
    stat(
      "Shaft speed",
      val("rpm"),
      "RPM",
      "Target " + fmt(data.target_rpm[i]),
    ) +
    stat("Bus current", val("bus_a", 2), "A", val("bus_v", 2) + " V supply") +
    stat(
      "Motor temperature",
      val("temp_c", 1),
      "°C",
      "Fan " + fmt(data.fan[i] * 100) + "%",
    ) +
    stat(
      "Drive duty",
      fmt(data.duty[i] * 100, 1),
      "%",
      val("load_ohm", 1) + " Ω load",
    );
  $("scrub").value = i;
  $("time").textContent =
    seconds(i).toFixed(2) +
    " / " +
    seconds(data.ms.length - 1).toFixed(1) +
    " s";
  $("state").textContent = states[data.state[i]];
  $("state").className = trip ? "trip" : "";
  $("type").textContent = trip ? "LATCHED FAULT" : "MODEL ADVISORY";
  $("finding").textContent =
    trip ||
    (!ok ? "Missing data" : est ? titles[est.label] : "Collecting samples");
  $("tip").textContent = trip
    ? "Drive command is zero. Review the first trip in the event log before a local reset."
    : !ok
      ? "No usable measurement pair."
      : est
        ? tips[est.label]
        : "The classifier waits for one second of valid data at a stable setpoint.";
  $("scores").innerHTML =
    line("Forest agreement", est ? fmt(est.vote * 100, 1) + "%" : "—") +
    line(
      "Isolation forest",
      est ? (est.outlier ? "Outlier" : "In range") : "—",
    ) +
    line("Vibration RMS", est ? fmt(est.rms, 1) + " mg" : "—") +
    line("Dominant frequency", est ? fmt(est.freq, 1) + " Hz" : "—") +
    line("Time to 80 mg", est?.eta != null ? fmt(est.eta, 1) + " s" : "—");
  const list = events.filter((e) => e[0] <= i).reverse();
  $("count").textContent = list.length + " entries";
  $("events").innerHTML = list
    .map(
      ([idx, tag, msg, c]) =>
        '<div class="event ' +
        c +
        '"><time>' +
        seconds(idx).toFixed(2) +
        " s</time><b>" +
        tag +
        "</b><strong>" +
        msg +
        "</strong></div>",
    )
    .join("");
  $("sequence").textContent = "SEQ " + data.seq[i];
  $("bus").innerHTML =
    line("Sample pair", ok ? "Valid" : "Invalid") +
    line("Fan feedback", val("fan_rpm") + " RPM") +
    line("Fault mask", "0x" + data.faults[i].toString(16).padStart(3, "0")) +
    line("Sample interval", i ? fmt(data.ms[i] - data.ms[i - 1]) + " ms" : "—");
  const units = { rpm: "RPM", bus_a: "A", temp_c: "°C" };
  const pred = packet.model[signal]?.[i];
  $("legend").innerHTML =
    signal === "fft"
      ? "<span><i></i>Acceleration amplitude · mg</span><b>Hann window</b>"
      : '<span><i></i>Telemetry</span><span><i class="pred"></i>Digital twin</span><b>Residual ' +
        (pred == null
          ? "—"
          : fmt(data[signal][i] - pred, signal === "rpm" ? 0 : 2)) +
        " " +
        units[signal] +
        "</b>";
  reportState();
  draw();
}
function stop() {
  clearInterval(player);
  player = null;
  $("play").textContent =
    data && cursor === data.ms.length - 1 ? "Replay" : "Play";
}
function seek(i) {
  stop();
  cursor = i;
  render();
  stop();
}
$("play").onclick = () => {
  if (player) {
    stop();
    return;
  }
  if (cursor === data.ms.length - 1) cursor = 0;
  $("play").textContent = "Pause";
  lastTick = performance.now() - data.ms[cursor];
  player = setInterval(() => {
    while (
      cursor < data.ms.length - 1 &&
      data.ms[cursor + 1] <= performance.now() - lastTick
    )
      cursor++;
    render();
    if (cursor === data.ms.length - 1) stop();
  }, 45);
};
$("scrub").oninput = (e) => seek(+e.target.value);
$("tabs").onclick = (e) => {
  if (!e.target.dataset.key) return;
  signal = e.target.dataset.key;
  document
    .querySelectorAll("#tabs button")
    .forEach((b) => b.classList.toggle("active", b === e.target));
  render();
};
$("chart").onclick = (e) => {
  if (signal === "fft" || !data || $("case").value === "live") return;
  const x = Math.max(0, (e.offsetX - 45) / ($("chart").clientWidth - 59));
  let i = data.ms.findIndex(
    (t) => t - data.ms[0] >= x * (data.ms.at(-1) - data.ms[0]),
  );
  seek(i < 0 ? data.ms.length - 1 : i);
};
$("save").onclick = () => {
  const keys = Object.keys(data),
    csv = [
      keys.join(","),
      ...data.ms.map((_, i) => keys.map((k) => data[k][i]).join(",")),
    ].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = "ecu-" + $("case").value + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
};
function message(msg) {
  $("notice").hidden = !msg;
  $("notice").textContent = msg;
}
function controls(enabled) {
  for (const id of ["save", "play", "scrub"])
    $(id).disabled = !enabled || ($("case").value === "live" && id !== "save");
  document
    .querySelectorAll("#tabs button")
    .forEach((b) => (b.disabled = !enabled));
}
async function load(refresh = false) {
  const id = ++request,
    which = $("case").value;
  stop();
  if (!refresh) {
    message("Loading experiment…");
    controls(false);
  }
  $("rpm").disabled =
    !!window.offlineData || ["record", "live"].includes(which);
  try {
    const resp = window.offlineData
      ? { ok: true, json: () => window.offlineData.cases[which] }
      : await fetch("/run?case=" + which + "&rpm=" + $("rpm").value);
    const obj = await resp.json();
    if (id !== request) return;
    if (!resp.ok) throw Error(obj.error);
    packet = obj;
    data = packet.raw;
    cursor = data.ms.length - 1;
    setSource();
    $("scrub").max = cursor;
    indexEvents();
    render();
    stop();
    controls(true);
    message("");
  } catch (e) {
    if (id === request) {
      message(e.message);
      controls(false);
      $("source").textContent = "Unavailable";
    }
  }
  if (which === "live" && id === request)
    setTimeout(() => {
      if (id === request) load(true);
    }, 1000);
}
async function init() {
  controls(false);
  config =
    window.offlineData?.config || (await (await fetch("/config")).json());
  Object.entries(config.cases).forEach(([id, name]) =>
    $("case").add(new Option(name, id)),
  );
  if (config.record) $("case").add(new Option("Imported session", "record"));
  if (config.live) $("case").add(new Option("Live USB gateway", "live"));
  $("case").value = config.live ? "live" : config.record ? "record" : "drag";
  $("case").onchange = $("rpm").onchange = () => load();
  initViews();
  await load();
}
init().catch((e) => message(e.message));

function reportState() {
  const a = packet.adaptive.findLast((x) => x.idx <= cursor),
    q = packet.diagnostics;
  $("adapt").innerHTML =
    line(
      "Resistance",
      a.updates
        ? fmt(a.r_ohm, 3) + " Ω"
        : a.updates == null
          ? "Unavailable"
          : "Learning",
    ) +
    line(
      "Viscous friction",
      a.updates
        ? fmt(a.b_uNms, 1) + " µN·m·s"
        : a.updates == null
          ? "Unavailable"
          : "Learning",
    ) +
    line("Estimated shaft speed", fmt(a.rpm, 1) + " RPM") +
    line(
      "Estimated generator torque",
      fmt(a.generator_nm == null ? null : 1000 * a.generator_nm, 1) + " mN·m",
    ) +
    line("Settled updates", fmt(a.updates));
  $("quality").innerHTML =
    line("P99 interval", fmt(q.p99_interval_ms, 1) + " ms") +
    line("Longest interval", fmt(q.max_interval_ms, 1) + " ms") +
    line("Sequence jumps", fmt(q.jumps)) +
    line("Duplicate sequence", fmt(q.duplicate)) +
    line("Invalid rows", fmt(q.invalid));
  const f = q.freeze_frames.findLast((x) => x.idx <= cursor);
  $("freeze").textContent = f
    ? "Last trip at " +
      fmt(seconds(f.idx), 2) +
      " s · " +
      f.reasons.join(", ") +
      (f.previous
        ? " · Previous valid reading " +
          fmt(f.previous.rpm) +
          " RPM, " +
          fmt(f.previous.bus_a, 2) +
          " A"
        : "")
    : "No trip through the current position.";
  if (!$("service").hidden) showNotes();
}
function setSource() {
  $("source").textContent = !$("pump").hidden
    ? "Simulation"
    : !$("service").hidden
      ? "Reference"
      : packet?.source || "Loading";
}
function showNotes() {
  if (!data) return;
  const context =
    faultText(cursor) || titles[frames[cursor]?.label] || "No active diagnosis";
  $("context").textContent = [
    packet.source,
    config.cases[$("case").value],
    fmt(seconds(cursor), 2) + " s",
    context,
  ]
    .filter(Boolean)
    .join(" · ");
  const query = $("search").value.toLowerCase().trim();
  const words = (query || context.toLowerCase())
    .split(/\s+/)
    .filter((x) => x.length > 2);
  const candidates = config.notes
    .map((note) => ({
      note,
      score: words.reduce(
        (sum, w) =>
          sum +
          (note.title.toLowerCase().includes(w)
            ? 4
            : note.text.toLowerCase().includes(w)
              ? 1
              : 0),
        0,
      ),
    }))
    .sort((a, b) => b.score - a.score);
  const box = $("answers");
  box.replaceChildren();
  for (const { note, score } of candidates.slice(0, 3)) {
    if (!score && query) continue;
    const h = document.createElement("h3"),
      p = document.createElement("p");
    h.textContent = note.id + " · " + note.title;
    p.textContent = note.text;
    box.append(h, p);
  }
  if (!box.children.length)
    box.textContent = "No matching reference. Try another term.";
}
function plotPump(id, spectrum, points) {
  const canvas = $(id),
    ctx = canvas.getContext("2d"),
    w = canvas.clientWidth,
    h = canvas.clientHeight,
    dpr = window.devicePixelRatio || 1;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  ctx.scale(dpr, dpr);
  const L = 47,
    T = 16,
    W = w - L - 14,
    H = h - T - 30;
  ctx.font = "11px monospace";
  ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const y = T + (i * H) / 4;
    ctx.fillStyle = "#52657c";
    ctx.fillText(
      fmt((1 - i / 4) * (spectrum ? spectrum.max_hz : 6), spectrum ? 0 : 1),
      L - 7,
      y + 4,
    );
    ctx.fillStyle = "#e7edf3";
    ctx.fillRect(L, y, W, 1);
  }
  if (spectrum) {
    const img = spectrum.stft_mg,
      dh = H / img.length,
      dw = W / img[0].length;
    img.forEach((row, j) =>
      row.forEach((v, i) => {
        const t = Math.max(0, Math.min(1, (Math.log10(v + 0.001) + 1.1) / 2.5));
        ctx.fillStyle =
          "hsl(" +
          (218 - 66 * t) +
          ", " +
          (50 + 32 * t) +
          "%, " +
          (14 + 63 * t) +
          "%)";
        ctx.fillRect(L + i * dw, T + H - (j + 1) * dh, dw + 0.5, dh + 0.5);
      }),
    );
  } else {
    ctx.fillStyle = "#f1f6fc";
    ctx.fillRect(L + W / 2, T, W / 2, H);
    ctx.setLineDash([4, 3]);
    ctx.strokeStyle = "#8e9eb0";
    ctx.beginPath();
    ctx.moveTo(L + W / 2, T);
    ctx.lineTo(L + W / 2, T + H);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.strokeStyle = "#007c71";
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    points.forEach((v, i) =>
      ctx.lineTo(L + (W * i) / 600, T + H * (1 - v / 6)),
    );
    ctx.stroke();
  }
  ctx.fillStyle = "#52657c";
  ctx.fillText(spectrum ? "Hz" : "L/s", L - 7, 10);
  const count = spectrum ? 4 : 6;
  for (let i = 0; i <= count; i++) {
    ctx.textAlign = "center";
    ctx.fillText(i + " s", L + (i * W) / count, h - 7);
  }
}
function showPump() {
  const name = $("profile").value,
    { points: p, spectrum: s } = config.pumps[name];
  const stat = (k, v, u) =>
    '<div class="stat">' +
    k +
    "<b>" +
    v +
    " <small>" +
    u +
    "</small></b></div>";
  $("pumpStats").innerHTML =
    stat("Shaft speed", fmt(p.rpm.at(-1)), "RPM") +
    stat("Flow", fmt(p.flow_lps.at(-1), 2), "L/s") +
    stat("Head", fmt(p.head_m.at(-1), 1), "m") +
    stat("Slip", fmt(100 * s.slip, 2), "%");
  $("pumpHint").textContent = {
    nominal: "The nominal run continues under a fixed system curve.",
    valve:
      "The simulated restriction increases at 3 s. Flow falls while head rises.",
    sag: "Supply voltage drops by 20% at 3 s.",
    friction: "Viscous shaft losses rise at 3 s.",
    rotor:
      "The settled current burst includes slip sidebands. Hydraulic load is unchanged.",
    bearing:
      "The settled vibration burst includes a modulated carrier at 1,450 Hz. Flow is unchanged.",
  }[name];
  $("loads").innerHTML =
    line("Line current", fmt(p.line_a.at(-1), 2) + " A") +
    line("Motor torque", fmt(p.torque_nm.at(-1), 2) + " N·m") +
    line("Hydraulic power", fmt(p.water_w.at(-1), 0) + " W") +
    line("Peak current", fmt(Math.max(...p.line_a), 1) + " A") +
    line("Synchronous speed", "1,500 RPM");
  $("spectral").innerHTML =
    line("X acceleration", fmt(s.rms_mg[0], 1) + " mg RMS") +
    line("Shaft peak", fmt(s.shaft_order[0], 2) + " ×") +
    line("Envelope peak", fmt(s.envelope_peak[0], 1) + " Hz") +
    s.sidebands
      .map((b) => line(fmt(b.hz, 2) + " Hz", fmt(b.dbc, 1) + " dBc"))
      .join("");
  plotPump("flow", null, p.flow_lps);
  plotPump("heatmap", s);
}
function plotBearing() {
  const b = config.reports.bearings,
    row = b.folds[$("bearing").selectedIndex],
    points = row.rms_trace;
  const xmax = points.at(-1)[0],
    ymax = Math.max(...points.flatMap((p) => p.slice(1))) || 1;
  const plot = $("bearingPlot");
  plot.replaceChildren();
  function add(tag, attrs, txt = "") {
    const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, v] of Object.entries(attrs)) e.setAttribute(key, v);
    e.textContent = txt;
    plot.append(e);
  }
  for (let i = 0; i <= 4; i++) {
    const y = 132 - 29 * i;
    add("line", { x1: 54, x2: 476, y1: y, y2: y, stroke: "#dbe5ee" });
    add(
      "text",
      { x: 47, y: y + 4, "text-anchor": "end" },
      fmt((ymax * i) / 4, 2),
    );
  }
  for (const [x, anchor, t] of [
    [54, "start", 0],
    [265, "middle", Math.round(xmax / 2)],
    [476, "end", xmax],
  ])
    add("text", { x, y: 154, "text-anchor": anchor }, t + " min");
  for (const [k, color] of [
    [1, "#007c71"],
    [2, "#965327"],
  ])
    add("polyline", {
      fill: "none",
      stroke: color,
      "stroke-width": 2.2,
      points: points
        .map((p) =>
          [54 + (422 * p[0]) / xmax, 132 - (116 * p[k]) / ymax].join(","),
        )
        .join(" "),
    });
  $("bearingStats").innerHTML =
    line(
      "Operating condition",
      row.condition.replace("Hz", " Hz · ").replace("kN", " kN"),
    ) +
    line("Snapshots scored", fmt(row.snapshots - 6)) +
    line("Model error", fmt(row.mae_minutes, 1) + " min") +
    line("Matched baseline error", fmt(row.baseline_minutes, 1) + " min");
  const wins = b.folds.filter((x) => x.mae_minutes < x.baseline_minutes).length;
  $("bearingSummary").textContent =
    "Across " +
    b.assets +
    " bearings and " +
    fmt(b.snapshots) +
    " recordings, mean error was " +
    fmt(b.asset_mean_mae_minutes, 1) +
    " min versus " +
    fmt(b.matched_median_mae_minutes, 1) +
    " min for the baseline. The model won " +
    wins +
    " of " +
    b.assets +
    " comparisons. Traces show up to 100 snapshots per bearing from an external rig.";
}
function initViews() {
  for (const row of config.reports.bearings.folds)
    $("bearing").add(new Option(row.bearing, row.bearing));
  $("bearing").onchange = plotBearing;
  plotBearing();
  const { hydraulics: h, life: l } = config.reports;
  $("hydraulic").innerHTML =
    line("Cycles", fmt(h.cycles)) +
    line("Pooled macro F1", fmt(h.macro_f1, 3)) +
    h.folds
      .map((x) =>
        line(x.unseen_cooler_pct + "% cooler held out", fmt(x.macro_f1, 3)),
      )
      .join("");
  $("life").innerHTML =
    line("Test assets", fmt(l.test_assets)) +
    line("Mean absolute error", fmt(l.asset_mean_mae_h, 1) + " h") +
    line(
      "Median baseline error",
      fmt(l.median_lifetime_baseline_mae_h, 1) + " h",
    ) +
    line("Mean interval width", fmt(l.mean_interval_width_h, 1) + " h") +
    line("Width in the last fifth", fmt(l.final_fifth_width_h, 1) + " h");
  $("coverage").textContent =
    l.test_assets_fully_covered +
    " of " +
    l.test_assets +
    " test histories were fully covered by the target 90% band. The second simulation covered " +
    l.independent_audit.test_assets_fully_covered +
    " of " +
    l.independent_audit.test_assets +
    ". A fresh run covered " +
    fmt(l.confirmation.test_assets_fully_covered) +
    " of " +
    fmt(l.confirmation.test_assets) +
    ". These bands are too wide to schedule service.";
  const buttons = document.querySelectorAll("#views button");
  buttons.forEach(
    (b) =>
      (b.onclick = () => {
        stop();
        buttons.forEach((t) => {
          const active = b === t;
          $(t.dataset.view).hidden = !active;
          t.setAttribute("aria-pressed", String(active));
        });
        setSource();
        if (!$("pump").hidden) showPump();
        else if (!$("service").hidden) showNotes();
        else draw();
      }),
  );
  $("profile").onchange = showPump;
  $("search").oninput = showNotes;
  window.onresize = () => {
    if (!$("pump").hidden) showPump();
    else draw();
  };
}

if(window.offlineData?.fleetDocument){
  $("operations").href=URL.createObjectURL(new Blob([window.offlineData.fleetDocument],{type:"text/html;charset=utf-8"}));
}
