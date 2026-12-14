"use strict";
function neuroPanel(r) {
  const cfg = r.config,
    d = r.diagnosis,
    risk = r.risk,
    grid = r.energy,
    f = r.firmware,
    when = (x) => (x === null ? "—" : tod(x));
  const choices = [
    [0, "Normal flow"],
    [3, "Pumps offline"],
    [12, "Cutters offline"],
    [16, "Conveyor jam"],
    [32, "Inlet surge"],
    [64, "Level disagreement"],
    [256, "Power loss"],
    [2048, "Quality loss"],
  ];
  const dropdown = (k, label, options) =>
    `<label>${label}<select name="${k}">${options.map(([v, name]) => `<option value="${v}" ${cfg[k] === v ? "selected" : ""}>${E(name)}</option>`).join("")}</select></label>`;
  const numeric = (k, label, min, max) =>
    field(k, label, "number", cfg[k], `min="${min}" max="${max}"`);
  const trial = r.strategies
    .filter((x) => x.eligible)
    .sort((a, b) => a.cost - b.cost)[0];
  const hypothesis = d.hypotheses[0].cause;
  const chart = (data, colors) => {
    const max = Math.max(0.001, ...data.flat());
    return `<svg role="img" aria-label="Simulated time series" viewBox="0 0 650 155" class="nt-chart">
   ${[25, 60, 95, 130].map((y) => `<path d="M4 ${y}h642" stroke="#cfdee8"/>`).join("")}
   ${data.map((row, i) => `<polyline points="${row.map((v, k) => `${4 + (k * 642) / (row.length - 1)},${130 - (110 * v) / max}`).join(" ")}" stroke="${colors[i]}" fill="none" stroke-width="2.5"/>`).join("")}</svg>`;
  };
  const level = (name, x) =>
    `<div class="nt-level"><span>${E(name)}</span><meter value="${x}" min="0" max="1"></meter><b>${pct(x)}</b></div>`;
  $("body").innerHTML = `<div class="nt">
 <section class="box nt-config">
 ${
   offline
     ? `<div class="row"><label>Offline study<select id="nt-presets">${["5 h conveyor jam", "3 h conveyor jam", "Pumps offline", "Normal flow", "Shared power loss", "Jam during off-peak pumping"].map((label, i) => `<option value="${i}" ${r === offline.neuro[i] ? "selected" : ""}>${label}</option>`).join("")}</select></label><span>Inflow ${cfg.inflow} m³/h · Start ${when(cfg.start)} · ${cfg.duration} minutes</span></div>`
     : `
 <form id="nt-run">
 <div class="nt-inputs">
 ${dropdown("mask", "Fault", choices)}
 ${numeric("inflow", "Inflow (m³/h)", 0.1, 35)}
 ${numeric("start", "Start minute", 8, 1372)}
 ${numeric("duration", "Duration (min)", 8, 1432)}
 ${dropdown("policy", "Operating policy", [
   [0, "Fixed rotation"],
   [1, "Off-peak pumping"],
   [2, "Off-peak pumping & cutting"],
 ])}
 <button class="primary" type="submit">Run study</button></div>
 <details><summary>Model assumptions and maintenance costs</summary><div class="fields">
 ${numeric("spread", "Inflow variation (0–0.5)", 0, 0.5)}
 ${numeric("pv", "Solar capacity (kW)", 0, 500)}
 ${numeric("capacity", "Battery (kWh)", 0, 2000)}
 ${dropdown("dc", "Separate DC motor experiment", [
   ["healthy", "Normal load"],
   ["drag", "Shaft friction"],
   ["winding", "Winding resistance"],
 ])}
 ${numeric("repair", "Repair (₹)", 0, 1e9)}
 ${numeric("replacement", "Replacement (₹)", 0, 1e9)}
 ${numeric("loss_hour", "Lost production (₹/h)", 0, 1e9)}
 </div></details></form>`
 }</section>
 <div class="nt-kpis">
 ${stat("Projected first spill", when(risk.nominal), risk.nominal === null ? "None by midnight" : "If the fault persists")}
 ${stat("Time to spill", risk.minutes_left === null ? "—" : risk.minutes_left + " min", "Forecast at " + when(risk.asof))}
 ${stat("Last spill-free clearance", when(risk.last_clear), risk.last_clear !== null ? "Including recovery lag" : risk.windows === 0 ? "No remaining window" : "No single cutoff today")}
 ${stat("Spill in selected replay", fmt(r.outcome.overflow_m3, 3) + " m³", fmt(r.outcome.good_m3) + " m³ accepted")}
 </div>
 <div class="nt-main">
 <section class="box nt-stage"><div class="row"><h2>Plant replay</h2>
 <select id="nt-mode" aria-label="Visualization"><option value="state">Operating state</option><option value="thermal">Thermal estimate</option><option value="vibration">Vibration proxy</option></select></div>
 <div class="nt-deck"><div class="nt-hud"><span>LINE 01 &nbsp; / &nbsp; SIMULATION</span><b id="nt-remaining"></b><strong id="nt-clock"></strong></div>
 <div id="nt-view" aria-label="Treatment plant. Drag to rotate."></div>
 <div class="nt-tools"><span id="nt-label"></span><button aria-label="Zoom out" id="nt-out">−</button><button aria-label="Zoom in" id="nt-in">+</button><button id="nt-reset">Reset view</button></div></div>
 <div class="nt-scrub"><button id="nt-play" class="primary">Play</button><input id="nt-time" aria-label="Trace minute" type="range" min="${r.frames[0][0]}" max="1439" value="${risk.asof}"/><button id="nt-event">Jump to clearance</button></div>
 <div class="nt-telemetry" id="nt-reading"></div>
 <p id="nt-overlay"></p>
 </section>
 <section class="box"><small>GRAPH MODEL &nbsp; / &nbsp; ${when(risk.asof)}</small><h2>${E(hypothesis)}</h2>
 ${d.hypotheses.map((x) => level(x.cause, x.score)).join("")}
 <p>${d.outside_training ? "Outside the training scenarios. Treat this ranking as exploratory." : d.ambiguous ? "Signals overlap. Verify the alternatives." : "Ranked from eight minutes before and after onset."} Scores are uncalibrated.</p>
 <h3>Next-hour event scores</h3>
 ${Object.entries(d.stage_scores)
   .map(([k, v]) => level(k === "Outlet" ? "Outlet stopped" : k + " high", v))
   .join("")}
 <p>Outlet event means no flow for more than half the hour.</p>
 </section></div>
 <div class="box nt-note"><strong>Inflow sensitivity</strong> &nbsp; ${risk.spill_count} of ${risk.trials} scenarios spill by midnight if the fault persists. ${risk.low !== null ? `The 5th percentile is ${when(risk.low)}. ${risk.high === null ? "The 95th lies beyond the day." : "The 95th is " + when(risk.high) + "."}` : ""} This range uses assumed flow variation of ±${fmt(cfg.spread * 100)}%. It gives no operating authorization.</div>
 <div id="nt-tabs" class="row">${["Control", "Power & costs", "Motor calibration", "ECU tests"].map((v, i) => `<button data-panel="${i}" aria-pressed="${i === 0}">${v}</button>`).join("")}<button id="nt-download">Export study</button></div>
 <section class="box" data-nt="0"><h2>Dispatch comparison</h2>
 <p>${E(trial.name)} has the lowest simulated bill among schedules that preserve accepted output and do not increase overflow versus fixed rotation.</p>
 ${table(
   [
     "Strategy",
     "Energy (kWh)",
     "Starts",
     "Spill (m³)",
     "Accepted (m³)",
     "Bill",
     "Comparison",
   ],
   r.strategies.map((x) =>
     cells([
       E(x.name),
       fmt(x.energy, 2),
       x.starts,
       fmt(x.spill, 2),
       fmt(x.accepted, 2),
       cash(x.cost),
       x.eligible ? "Eligible" : badge("Inspect · losses"),
     ]),
   ),
 )}
 <p>Q-learning selects a policy every 15 minutes during peak tariffs. Predictive control compares 27 candidate sequences over 45 minutes and replans.</p>
 </section>
 <div class="grid two" hidden data-nt="1"><section class="box"><h2>Power balance</h2>
 ${chart(
   [1, 2, 3].map((i) => grid.trace.map((p) => p[i])),
   ["#2b5aa0", "#dc831c", "#008979"],
 )}
 <div class="nt-key"><span>Load</span><span>Solar AC</span><span>Grid</span></div>
 <p>Power in kW · 15-minute samples from midnight to midnight</p>
 ${lines({ "Daily demand": fmt(grid.load) + " kWh", "Solar DC": fmt(grid.solar) + " kWh", "Grid energy": fmt(grid.grid) + " kWh", "Stored energy": fmt(grid.initial_kwh) + " → " + fmt(grid.final_kwh) + " kWh", "Conversion losses": fmt(grid.loss, 2) + " kWh", Curtailment: fmt(grid.curtailed, 2) + " kWh", "Grid bill": cash(grid.cost), "Equal-storage estimate": cash(grid.adjusted_cost) })}</section>
 <section class="box"><h2>Five-year cost comparison</h2>
 ${table(
   ["Option", "Capital", "Energy", "Unplanned loss", "Present cost"],
   r.economics.map((x) =>
     cells([
       x.option,
       cash(x.capital),
       cash(x.energy),
       cash(x.unplanned),
       cash(x.present_cost),
     ]),
   ),
 )}
 <p>Assumes this day repeats 365 times per year with an 8% discount rate. Includes planned outage losses. Event rates and efficiencies are illustrative.</p>
 ${table(
   ["Option", "Events per year", "Relative energy", "Planned loss"],
   r.economics.map((x) =>
     cells([
       x.option,
       x.event_rate,
       pct(x.energy_factor),
       cash(x.planned_outage),
     ]),
   ),
 )}
 </section></div>
 <section hidden class="box" data-nt="2"><h2>Motor parameter tracking</h2>
 <p>Separate DC drive simulation · ${E(cfg.dc)} · ${r.motor.trace.length} settled windows · ${r.motor.excluded} windows excluded</p>
 ${table(["Parameter", "Bayesian estimate", "Model 95% half-width", "Physics-informed network"], [cells(["Winding resistance (Ω)", fmt(r.motor.latest.ohm, 4), fmt(r.motor.latest.half_width_95[0], 5), fmt(r.motor.latest.network_ohm, 4)]), cells(["Friction (µN·m·s/rad)", fmt(1e6 * r.motor.latest.friction, 2), fmt(1e6 * r.motor.latest.half_width_95[1], 2), fmt(1e6 * r.motor.latest.network_friction, 2)])])}
 <div class="grid two">${["ohm", "friction"]
   .map(
     (k, i) =>
       `<div><h3>${i ? "Shaft friction" : "Winding resistance"}</h3>${chart(
         [k, "network_" + k].map((col) => r.motor.trace.map((x) => x[col])),
         ["#2b5aa0", "#dc831c"],
       )}</div>`,
   )
   .join("")}</div>
 <div class="nt-key"><span>Recursive estimate</span><span>Physics-informed estimate</span></div><p>Index follows accepted windows only. Estimates leave firmware settings unchanged.</p></section>
 <section hidden class="box" data-nt="3"><h2>Redundant controller test</h2><p>${E(f.source)} · ${f.edge_cases} generated boundary cases · ${f.mismatch_count} mismatches · ${f.passed ? "Passed" : "Review required"}</p>
 <div class="nt-bus">${f.owners.map((v, i) => `<i title="Step ${i}" class="bus${v}">${["–", "P", "B"][v] || "?"}</i>`).join("")}</div><p>P = primary · B = backup · dash = output withheld. Simulation tests heartbeat loss, disagreement and simultaneous loss.</p>
 <h3>Passive CAN FD monitor</h3>${lines({ "Simulated bus load": pct(f.bus.utilization), "Frames inspected": f.bus.records, ...f.bus.counts })}
 <p>Timing estimates exclude bit stuffing and physical bus errors. No device is connected to this simulation.</p></section></div>`;
  const view = buildWorks($("nt-view")),
    slider = $("nt-time");
  let tick;
  function show() {
    const frame = r.frames[+slider.value - r.frames[0][0]],
      mode = $("nt-mode").value;
    const faults =
      frame[0] >= cfg.start && frame[0] < cfg.start + cfg.duration
        ? cfg.mask
        : 0;
    view.set(frame, mode, faults);
    $("nt-clock").textContent = when(frame[0]);
    const t = frame[0];
    $("nt-remaining").textContent =
      t < risk.asof
        ? "Observing"
        : !cfg.mask
          ? "Reference"
          : t >= cfg.start + cfg.duration
            ? "Fault cleared"
            : risk.nominal === null
              ? "No spill forecast"
              : t >= risk.nominal
                ? "Spill threshold reached"
                : risk.nominal - t + " min to spill";
    $("nt-label").textContent =
      $("nt-view").dataset.mode === "3d" ? "Drag to rotate" : "Projected view";
    $("nt-reading").innerHTML = [
      ["Wet well", fmt(frame[1], 2) + " m³"],
      ["Buffer", fmt(frame[2], 2) + " m³"],
      ["Screen", fmt(frame[3], 2) + " m³"],
      ["Outlet", fmt(frame[4]) + " m³/h"],
      ["Load", fmt(frame[5]) + " kW"],
    ]
      .map(([k, v]) => `<div>${k}<b>${v}</b></div>`)
      .join("");
    $("nt-overlay").textContent =
      mode === "thermal"
        ? "Estimated °C · " +
          ["Pump A", "Pump B", "Cutter A", "Cutter B"]
            .map((s, i) => s + " " + fmt(frame[7 + i]))
            .join(" · ")
        : mode === "vibration"
          ? "Illustrative vibration amplified on active drives. No measured accelerometer data."
          : "Green marks active motors. Red marks simulated drive or conveyor outages. Amber surfaces mark high levels.";
  }
  show();
  slider.oninput = show;
  $("nt-mode").onchange = show;
  if ($("nt-view").dataset.mode !== "3d")
    for (const id of ["nt-in", "nt-out", "nt-reset", "nt-mode"])
      $(id).hidden = true;
  $("nt-reset").onclick = view.home;
  $("nt-in").onclick = () => view.zoom(0.25);
  $("nt-out").onclick = () => view.zoom(-0.25);
  const stop = () => {
    clearInterval(tick);
    tick = null;
    if ($("nt-play")) $("nt-play").textContent = "Play";
  };
  $("nt-play").onclick = () => {
    if (tick) return stop();
    $("nt-play").textContent = "Pause";
    tick = setInterval(() => {
      slider.value =
        +slider.value === 1439 ? slider.min : Math.min(1439, +slider.value + 2);
      show();
    }, 110);
  };
  $("nt-event").onclick = () => {
    stop();
    slider.value = cfg.start + cfg.duration;
    show();
  };
  $("nt-download").onclick = () =>
    download(
      "neuro-study.json",
      JSON.stringify(r, null, 2),
      "application/json",
    );
  $("nt-tabs").onclick = (e) => {
    const id = e.target.dataset.panel;
    if (id === undefined) return;
    document
      .querySelectorAll("[data-nt]")
      .forEach((x) => (x.hidden = x.dataset.nt !== id));
    document
      .querySelectorAll("[data-panel]")
      .forEach((x) => x.setAttribute("aria-pressed", x.dataset.panel === id));
  };
  scene = {
    close() {
      stop();
      view.close();
    },
  };
  if (offline)
    $("nt-presets").onchange = (e) => {
      scene.close();
      neuroPanel(offline.neuro[+e.target.value]);
    };
  if (!offline)
    $("nt-run").onsubmit = async (e) => {
      e.preventDefault();
      const frm = e.target;
      const values = Object.fromEntries(
        [...new FormData(frm)].map(([k, v]) => [k, k === "dc" ? v : +v]),
      );
      const b = frm.querySelector("button");
      b.disabled = true;
      b.textContent = "Calculating…";
      try {
        const v = await api("neuro", values);
        if (frm.isConnected) {
          scene.close();
          neuroPanel(v);
        }
      } catch (err) {
        flash(err.message);
      } finally {
        b.disabled = false;
        b.textContent = "Run study";
      }
    };
}
