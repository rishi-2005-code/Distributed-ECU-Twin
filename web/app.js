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
    if (!data.valid[i] || data.state[i] !== 1 || i - estimate?.idx > 50)
      estimate = null;
    frames.push(estimate);
  }
}
function draw() {
  if (!data) return;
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
    $("source").textContent = packet.source;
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
  window.onresize = draw;
  await load();
}
init().catch((e) => message(e.message));
