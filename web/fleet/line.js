"use strict";
// A fixed orthographic plant view. The liquid surfaces and motor states follow the native trace.
function drawWorks(canvas, frame) {
  const [, wet, buffer, screen, active, levels, off] = frame,
    c = canvas.getContext("2d");
  canvas.width = 2048;
  canvas.height = 680;
  c.scale(2, 2);
  const pt = (x, y, z) => [93 + x - 0.38 * y, 176 + 0.086 * x + 0.46 * y - z],
    poly = (points, fill, stroke) => {
      c.beginPath();
      points.forEach((v, i) => (i ? c.lineTo(...v) : c.moveTo(...v)));
      c.closePath();
      c.fillStyle = fill;
      c.fill();
      if (stroke) {
        c.strokeStyle = stroke;
        c.lineWidth = 1;
        c.stroke();
      }
    };
  function box(x, y, z, w, d, h, colors) {
    const a = pt(x, y, z + h),
      b = pt(x + w, y, z + h),
      e = pt(x + w, y + d, z + h),
      f = pt(x, y + d, z + h);
    poly([f, e, pt(x + w, y + d, z), pt(x, y + d, z)], colors[1]);
    poly([b, e, pt(x + w, y + d, z), pt(x + w, y, z)], colors[2]);
    poly([a, b, e, f], colors[0], "#99b1c440");
  }
  function line(a, b, color, width = 1) {
    c.beginPath();
    c.moveTo(...a);
    c.lineTo(...b);
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke();
  }
  const label = (v, x, y, size = 15, color = "#18344b") => {
    c.fillStyle = color;
    c.font = "600 " + size + "px system-ui";
    c.textAlign = "center";
    c.fillText(v, x, y);
  };
  const blue = ["#ddebf3", "#9eb5c6", "#557688"],
    dark = ["#42607b", "#22415b", "#172c41"];
  c.fillStyle = "#f2f7f9";
  c.fillRect(0, 0, 1024, 340);
  box(-34, -108, -12, 952, 218, 12, ["#dce8ee", "#c6d8e2", "#a7beca"]);
  for (let x = 0; x < 910; x += 45)
    line(pt(x, -106, 1), pt(x, 108, 1), "#b8cfdc80");
  for (let y = -100; y < 110; y += 35)
    line(pt(-30, y, 1), pt(916, y, 1), "#b8cfdc80");
  function tank(x, h, w, fraction, title, volume, cap, sensors) {
    const width = w - 12;
    box(x, -64, 0, w, 128, 8, dark);
    box(x, -60, 8, w, 7, h, blue);
    box(x, -55, 8, 6, 114, h, blue);
    box(x + 6, -52, 8, width, 106, fraction * h, [
      "#6ce3df",
      "#239daa",
      "#13828f",
    ]);
    box(x, -60, h + 8, w, 7, 4, dark);
    box(x, 54, 8, w, 6, h, ["#8faebe8c", "#8eb4c326", "#7a96aa4a"]);
    for (const y of [-57, 57])
      for (const xx of [x, x + w - 5]) box(xx, y, 8, 6, 5, h, dark);
    for (const xx of [x, x + w - 5]) box(xx, -60, h + 8, 6, 120, 4, blue);
    box(x, 54, h + 8, w, 6, 4, dark);
    const mid = pt(x + w / 2, 0, 0)[0];
    label(title, mid, 25, 15);
    label(fmt(volume, 1) + " / " + cap + " m³", mid, 46, 14, "#00766b");
    if (sensors)
      [0.1, 0.3, 0.65, 0.9].forEach((z, i) => {
        let [xx, yy] = pt(x + 16, 65, h * z + 7);
        c.beginPath();
        c.arc(xx, yy, 6, 0, 2 * Math.PI);
        c.fillStyle =
          levels < 0 || levels === 5
            ? "#d65443"
            : levels & (1 << i)
              ? "#08665e"
              : "#f8fbfe";
        c.fill();
        c.strokeStyle = "#16364c";
        c.stroke();
      });
  }
  function pair(x, k, title) {
    for (const y of [-55, 48]) {
      const bit = 1 << k,
        col = off & bit ? "#b4433b" : active & bit ? "#007564" : "#536f85";
      line(pt(x - 53, y, 32), pt(x + 114, y, 32), "#627c90", 12);
      line(pt(x - 53, y, 33), pt(x + 114, y, 33), col, 6);
      box(x - 6, y - 23, 0, 83, 46, 9, dark);
      box(x, y - 20, 10, 65, 40, 41, blue);
      for (let j = 0; j < 6; j++)
        box(x + 5 + 7 * j, y - 21, 13, 3, 43, 42, dark);
      box(x + 49, y - 22, 10, 19, 44, 46, [col, col, "#214150"]);
      const [px, py] = pt(x + 30, y, 68);
      label(
        (k % 2 ? "B" : "A") +
          " · " +
          (off & bit ? "Out" : active & bit ? "Run" : "Ready"),
        px,
        py,
        13,
        col,
      );
      k++;
    }
    label(title, pt(x + 33, 0, 0)[0], 25);
    label("2 × 5 hp", pt(x + 33, 0, 0)[0], 46, 14, "#516b80");
  }
  pair(195, 0, "Inlet pumps");
  pair(485, 2, "Cutters");
  box(712, -30, 10, 160, 64, 19, blue);
  box(712, -30, 30, 160, 64, 7, dark);
  for (let j = 0; j < 8; j++)
    box(713 + j * 20 + ((frame[0] * 3) % 10), -29, 37, 5, 62, 4, blue);
  tank(0, 117, 150, wet / 20, "Wet well", wet, 20, true);
  tank(309, 99, 125, buffer / 8, "Buffer", buffer, 8);
  tank(594, 97, 112, screen / 4, "Screen", screen, 4);
  label("Conveyor", 889, 25);
  label(fmt(frame[8]) + " m³/h", 889, 46, 14, "#00766b");
  label("SIMULATION   /   4 LEVEL INPUTS", 155, 311, 13, "#445e75");
}
function tod(x) {
  return (
    String(Math.floor(x / 60)).padStart(2, "0") +
    ":" +
    String(x % 60).padStart(2, "0")
  );
}
function treatment(r) {
  const faultNames = [
    "Pump A out",
    "Pump B out",
    "Cutter A out",
    "Cutter B out",
    "Conveyor jam",
    "Inlet surge",
    "Level disagreement",
    "Level ECU offline",
    "Shared supply loss",
    "Pump derating",
    "Cutter restriction",
    "Quality loss",
  ];
  const b = r.best;
  $("body").innerHTML = `<div class="cards">
 ${stat("Processed", fmt(b.processed_m3) + " m³", fmt(b.good_m3) + " m³ accepted")}
 ${stat("Overflow", fmt(b.overflow_m3, 2) + " m³", fmt(b.intake_m3) + " m³ intake")}
 ${stat("Line OEE", pct(b.oee), fmt(b.backup_minutes, 0) + " min on backup")}
 ${stat("Electricity", cash(b.cost_inr), fmt(b.energy_kwh) + " kWh")}
 </div>
 <div class="grid"><div class="stack">
 <section class="box works"><div class="row"><h2>Treatment line · 24 hours</h2><b id="clock"></b></div>
 <p>Simulated flows and ECU decisions. No equipment connection.</p>
 <div class="line-scroll"><canvas id="process" aria-label="Two wet-well pumps feed a buffer, two cutters, the screen and a discharge conveyor"></canvas></div>
 <div class="row"><button id="play" class="primary">Play</button><b id="instant"></b></div>
 <label>Minute of day<input type="range" id="minute" min="0" max="1439" value="${Math.min(1439, r.start + 15)}"></label>
 <svg id="tank-chart" role="img" aria-label="Wet well and buffer percentages over 24 hours" viewBox="0 0 720 108">
 <rect width="720" height="108" fill="#eef5f9"/><rect x="${r.start / 2}" width="${Math.min(1440 - r.start, r.duration) / 2}" height="108" fill="#ffe5d4"/>
 ${[
   [1, 20, "#007569"],
   [2, 8, "#396aaf"],
 ]
   .map(
     ([k, cap, col]) =>
       `<polyline stroke="${col}" points="${r.frames
         .filter((_, i) => i % 2 === 0)
         .map((f) => f[0] / 2 + "," + (104 - (f[k] * 98) / cap))
         .join(" ")}" stroke-width="1.7" fill="none"/>`,
   )
   .join("")}
 <line id="cursor" stroke="#122337" stroke-width="2" y1="0" y2="108"/></svg>
 <div class="key"><span><i class="dot"></i>Wet well</span><span><i class="dot blue"></i>Buffer</span><span>Shaded interval · injected faults</span></div>
 </section>
 <section class="box"><h2>Energy and throughput</h2>
 ${table(
   ["Strategy", "Accepted m³", "Spill m³", "Starts", "Cost", "OEE"],
   r.options.map((v, i) =>
     cells(
       [
         E(r.policy_names[i]),
         fmt(v.good_m3),
         fmt(v.overflow_m3),
         v.starts,
         cash(v.cost_inr),
         pct(v.oee),
       ],
       i === b.policy,
     ),
   ),
 )}
 <p>Lowest cost without extra overflow or reduced accepted volume versus fixed rotation. Rates of ₹6 and ₹12 per kWh are illustrative.</p></section></div>
 <div class="stack"><section class="box"><h2>Fault propagation</h2><p>${E(r.faults.join(", ") || "No fault")} · compared with a matching healthy run</p>
 <div id="sequence">${r.cascade.map((e) => `<button data-minute="${e.minute}"><b>${tod(e.minute)}</b> ${E(e.label)}</button>`).join("") || "<p>No additional process events.</p>"}</div></section>
 <section class="box"><h2>Fault injection</h2>${
   offline
     ? "<p>The snapshot contains one replay. Start the local service for new simulations.</p>"
     : `<form id="faults"><div class="fields">
 ${field("inflow", "Base inflow (m³/h)", "number", r.inflow ?? 9.4, 'min=".1" max="35"')}
 ${field("start", "Start minute", "number", r.start, 'min="0" max="1439"')}
 ${field("duration", "Duration (min)", "number", r.duration, 'min="1" max="1440"')}</div>
 <div class="switches">${faultNames.map((name, i) => `<label><input type="checkbox" name="flag" value="${1 << i}" ${r.mask & (1 << i) ? "checked" : ""}>${name}</label>`).join("")}</div>
 <div class="actions"><button class="primary">Run scenario</button><button type="button" id="clearFaults">Clear faults</button></div></form>`
 }
 </section></div></div>`;
  const slider = $("minute"),
    play = $("play");
  let timer;
  const stop = () => {
    clearInterval(timer);
    timer = null;
    play.textContent = "Play";
  };
  function display() {
    if (!slider.isConnected) {
      stop();
      return;
    }
    const f = r.frames[+slider.value];
    drawWorks($("process"), f);
    $("clock").textContent = tod(f[0]);
    $("instant").textContent =
      fmt(f[7], 2) +
      " kW · " +
      fmt(f[8]) +
      " m³/h out" +
      (f[9] ? " · Alarm " + f[9] : "");
    for (const attr of ["x1", "x2"]) $("cursor").setAttribute(attr, f[0] / 2);
  }
  slider.oninput = display;
  display();
  play.onclick = () => {
    if (timer) stop();
    else {
      play.textContent = "Pause";
      timer = setInterval(() => {
        slider.value = (+slider.value + 2) % 1440;
        display();
      }, 100);
    }
  };
  $("sequence").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) {
      stop();
      slider.value = b.dataset.minute;
      display();
    }
  };
  if (offline) return;
  $("clearFaults").onclick = () => {
    for (const f of $("faults").querySelectorAll("input[type=checkbox]"))
      f.checked = false;
  };
  $("faults").onsubmit = async (e) => {
    e.preventDefault();
    stop();
    const d = new FormData(e.target),
      args = {
        mask: d.getAll("flag").reduce((s, k) => s + Number(k), 0),
        inflow: +d.get("inflow"),
        start: +d.get("start"),
        duration: +d.get("duration"),
      };
    try {
      const v = await api("plant", args);
      if (slider.isConnected) treatment({ ...v, inflow: args.inflow });
    } catch (err) {
      flash(err.message);
    }
  };
}
