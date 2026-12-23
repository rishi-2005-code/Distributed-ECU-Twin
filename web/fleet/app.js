"use strict";
const $ = (id) => document.getElementById(id),
  E = (x) =>
    String(x ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const fmt = (x, n = 1) =>
  x == null
    ? "—"
    : Number(x).toLocaleString("en-IN", { maximumFractionDigits: n });
const cash = (x) => (x == null ? "—" : "₹" + fmt(x, 0)),
  pct = (x) => (x == null ? "—" : fmt(x * 100, 2) + "%"),
  date = (x) =>
    x
      ? new Date(x * 1000).toLocaleString("en-GB", {
          dateStyle: "medium",
          timeStyle: "short",
        })
      : "—";
const offline = window.snapshot;
let token = "",
  role = "viewer",
  demo = false,
  data,
  assets = [],
  asset = null,
  tab = document.body.dataset.start || "overview",
  selected = location.hash.slice(1),
  site = "",
  scene = null,
  timer,
  filter = "",
  page = 0,
  epoch = 0,
  activeJob = 0;
const titles = {
  overview: "Fleet overview",
  industry: "Industrial readiness",
  engineering: "Engineering studies",
  water: "Motor & pump twin",
  work: "Work orders",
  stock: "Parts & ERP",
  lab: "Twin & copilot",
  pilot: "Pilot & devices",
  neuro: "Plant simulation",
  line: "Sewage treatment plant",
  plan: "Production & planning",
};
const badge = (s) => `<span class="pill ${E(s.split(" ")[0])}">${E(s)}</span>`;
const state = (a) => (a.stale ? "Offline" : a.condition.state);
const stat = (k, v, u) =>
  `<section class="box"><div class="muted">${k}</div><div class="stat">${v}</div><div>${u}</div></section>`;
const lines = (d) =>
  "<dl>" +
  Object.entries(d)
    .map(([k, v]) => `<div><dt>${E(k)}</dt><dd>${E(v)}</dd></div>`)
    .join("") +
  "</dl>";
const table = (cols, rows) =>
  `<div class="table"><table><thead><tr>${cols.map((k) => "<th>" + E(k) + "</th>").join("")}</tr></thead><tbody>${rows.join("") || `<tr><td colspan="${cols.length}">No matching records</td></tr>`}</tbody></table></div>`;
const cells = (arr, sel = false) =>
  `<tr class="${sel ? "selected" : ""}">${arr.map((v) => "<td>" + v + "</td>").join("")}</tr>`;
const btn = (op, label, id = "", cls = "") =>
  `<button data-do="${op}" data-id="${E(id)}" class="${cls}">${E(label)}</button>`;
const assetBtn = (k) => btn("select", k, k, "text");
const opts = (keys, v) =>
  keys
    .map(
      (x) =>
        `<option ${x === v ? "selected" : ""} value="${E(x)}">${E(x)}</option>`,
    )
    .join("");
const assetSelect = () =>
  `<select id="choose" aria-label="Select asset">${opts(
    assets.map((a) => a.id),
    selected,
  )}</select>`;
const canWrite = !offline;
const edit = () => !offline && ["admin", "engineer"].includes(role);
const field = (k, label, type = "text", v = "", extra = "") =>
  `<label>${E(label)}<input name="${k}" type="${type}" value="${E(v)}" ${type === "number" ? 'step="any"' : ""} ${extra} required></label>`;
function flash(text) {
  $("flash").hidden = false;
  $("flash").textContent = text;
  clearTimeout(timer);
  timer = setTimeout(() => ($("flash").hidden = true), 4500);
}
async function api(op, params = {}) {
  if (offline) {
    if (op === "water") return offline.water;
    if (op === "engineering") return offline.engineering;
    if (op === "industry") return offline.industry[params.asset];
    if (op === "neuro") return offline.neuro[0];
    if (op === "plant") return offline.plant;
    if (op === "network") return offline.network;
    if (op === "operations") return offline.plans[params.site || ""];
    if (op === "fleet") return offline.fleet;
    if (op === "passport") return offline.passports[params.asset];
    if (op === "pilot") return offline.pilot;
    if (["devices", "queue"].includes(op)) return [];
    throw Error("Use the local fleet server for this operation.");
  }
  const r = await fetch("api", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Fleet": "1",
      Authorization: "Bearer " + token,
    },
    body: JSON.stringify({ op, params }),
  });
  const v = await r.json();
  if (!r.ok) {
    if (v.error === "Sign in again") showLogin();
    throw Error(v.error || "Request failed");
  }
  return v;
}
function showLogin() {
  ++epoch;
  token = "";
  data = asset = null;
  role = "viewer";
  $("body").innerHTML = "";
  $("dialog").close();
  scene?.close();
  $("workspace").hidden = true;
  $("login").hidden = false;
  $("signout").hidden = true;
  $("origin").textContent = "Site · authentication required";
}
function sum(key) {
  let xs = assets.map((a) => a.energy[key]).filter((v) => v != null);
  return xs.length ? xs.reduce((a, b) => a + b, 0) : null;
}
function totals() {
  return `<div class="cards">${stat("Machines", fmt(assets.length), "In current selection")}${stat("Review needed", assets.filter((a) => ["Urgent", "Inspect", "Check sensor"].includes(state(a))).length, "Includes sensor faults")}${stat("Energy recorded", fmt(sum("kwh")) + " kWh", cash(sum("rupees")) + " · known tariffs")}${stat("Estimated emissions", fmt(sum("kg_co2e")) + " kg", "CO₂e · configured factors")}</div>`;
}
function chart(rows) {
  if (rows.length < 2) return "<p>Waiting for more observations</p>";
  const values = rows.map((r) => r.x.vibration_mg),
    max = Math.max(...values, 1);
  const points = values
    .map(
      (v, i) => `${5 + (310 * i) / (values.length - 1)},${77 - (65 * v) / max}`,
    )
    .join(" ");
  return `<div class="row"><b>Vibration</b><span>${fmt(values.at(-1))} mg</span></div>
 <svg class="chart" viewBox="0 0 320 83" role="img" aria-label="Vibration by sample, milligravity"><path d="M5 12H315M5 44H315M5 77H315" stroke="#dce7ee"/><polygon points="5,77 ${points} 315,77" fill="#d9f3eb"/><polyline points="${points}" fill="none" stroke="#078170" stroke-width="2.7"/></svg>
 <p>Latest ${rows.length} intervals · 0–${fmt(max)} mg · sample order</p>`;
}
function passport(a) {
  let x = a.reading,
    y = a.condition,
    c = y.causes[0];
  return `<section class="box" id="passport"><div class="row"><small>MACHINE PASSPORT</small>${badge(state(a))}</div>
 <h2>${E(a.id)} · ${E(a.name)}</h2><p>${E(a.site)} / ${E(a.line)} · ${date(a.last)}</p>
 ${a.stale ? '<div class="tip">Data expired. Last readings shown for history.</div>' : c ? `<div class="tip"><strong>${E(y.fault || "Possible " + c.label)}</strong><br>${E(c.note)} · ${E(y.fault ? "Verify sensor before diagnosis" : "Ranked evidence, requires inspection")}</div>` : ""}
 ${chart(a.observations)}${lines({ Speed: fmt(x.rpm) + " rpm", "Case temperature": fmt(x.temp_c) + " °C", "Input power": fmt(x.kw, 5) + " kW", "Operating age": fmt(x.hours) + " h", "Potential loss per outage": cash(a.loss) })}
 <div class="actions">${btn("twin", "Investigate", a.id, "primary")}${btn("work", "Work orders", a.id)}${btn("history", "History & QR")}${edit() && !demo ? btn("ingest", "Log reading") : ""}</div>
 <details id="history" class="details"><summary>Asset history &amp; QR code</summary>
 <img class="qr" alt="Asset passport QR" src="${offline ? offline.tags[a.id] : "tag?id=" + encodeURIComponent(a.id)}">
 <p>${E(a.serial)} · Installed ${E(a.installed)}</p><p>${E(a.family)} · ${E(a.kind)}</p>
 <p>${E(a.observations.at(-1)?.source || "No records")} · Health index ${fmt(a.stale ? null : y.score, 0)} / 100</p>
 <p>${offline ? "Machine identifier" : "Opens the configured fleet address"}</p>
 ${a.jobs.map((j) => `<div class="details"><b>#${j.id} · ${E(j.cause)}</b> ${badge(j.status)}<p>${E(j.repair || j.inspection || "Awaiting review")}</p><p>${j.needs_part ? E(j.part) + " · " : ""}${cash(j.cost)} ${E(j.tech)}</p></div>`).join("")}
 ${a.events
   .slice(0, 8)
   .map((j) => `<p>${date(j.t)} · ${E(j.actor)} · ${E(j.action)}</p>`)
   .join("")}</details></section>`;
}
function list() {
  const shown = assets.filter((a) =>
    [a.id, a.line, a.name, state(a)]
      .join(" ")
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  const last = Math.max(0, Math.ceil(shown.length / 18) - 1);
  page = Math.min(last, page);
  const rows = shown.slice(page * 18, page * 18 + 18);
  $("list").innerHTML =
    table(
      [
        "Machine",
        "Location",
        "Condition",
        "Index",
        "Input",
        "720-hour exposure",
      ],
      rows.map((a) =>
        cells(
          [
            assetBtn(a.id) + " " + E(a.name),
            E(a.site + " / " + a.line),
            badge(state(a)),
            fmt(a.stale ? null : a.condition.score, 0),
            fmt(a.reading.kw, 4) + " kW",
            cash(a.exposure),
          ],
          a.id === selected,
        ),
      ),
    ) +
    `<div class="row mt"><p>Page ${page + 1} of ${last + 1} · ${shown.length} machines</p><div class="tools">${page ? btn("prev", "Previous") : ""}${page < last ? btn("next", "Next") : ""}</div></div>`;
  scene?.close();
  scene = factory($("factory"), rows, selected, (k) => choose(k));
}
function overview() {
  $("body").innerHTML =
    totals() +
    `<div class="grid"><div class="stack"><section class="box map"><div class="row"><div><h2>Plant layout</h2><p>Schematic · drag to rotate · select a machine</p></div><div class="tools">${btn("zoom", "−", "0.8")}${btn("zoom", "+", "1.25")}${btn("zoom", "Reset", "0")}</div></div>
 <canvas id="factory" aria-label="Three-dimensional fleet layout. Select an equivalent row in the asset register."></canvas>
 <div class="key"><span><i class="dot"></i>Normal</span><span><i class="dot amber"></i>Inspect</span><span><i class="dot red"></i>Urgent</span><span><i class="dot blue"></i>Sensor</span></div></section>
 <section class="box"><div class="row"><h2>Asset register</h2><input type="search" id="search" value="${E(filter)}" placeholder="Search machines or status" aria-label="Search assets"></div><div id="list"></div></section></div>${passport(asset)}</div>`;
  $("search").oninput = (e) => {
    filter = e.target.value;
    page = 0;
    list();
  };
  list();
}
function work() {
  let jobs = data.jobs.filter((j) => assets.some((a) => a.id === j.asset));
  if (!jobs.some((j) => j.id === activeJob))
    activeJob = jobs.find((j) => j.asset === selected)?.id || jobs[0]?.id;
  const j = jobs.find((z) => z.id === activeJob);
  const row = (j) =>
    cells(
      [
        btn("job", "#" + j.id, j.id, "text"),
        E(j.asset),
        E(j.cause),
        badge(j.status),
        E(j.tech || "Unassigned"),
      ],
      activeJob === j.id,
    );
  let buttons = "";
  if (j && !offline) {
    if (j.status === "Review" && j.source !== "watchdog") {
      if (role !== "viewer") buttons += btn("inspect", "Inspection");
      if (edit())
        buttons +=
          (j.confirmed
            ? btn("approve", "Approve & schedule", "", "primary")
            : "") + btn("dismiss", "Dismiss");
    }
    if (j.source === "watchdog" && j.status === "Review")
      buttons +=
        "<p>Automatic closure follows three timely packets. Check the data source.</p>";
    if (j.status === "Awaiting parts" && edit())
      buttons += btn("reserve", "Reserve stock");
    if (j.status === "Scheduled") {
      if (role !== "viewer")
        buttons += btn("repair", "Log repair", "", "primary");
      if (edit()) buttons += btn("enqueue", "Prepare ERP order");
    }
    if (j.status === "Verify" && role !== "viewer")
      buttons +=
        (demo && j.source !== "evidence"
          ? btn("recover", "Simulate recovery")
          : "") + btn("verify", "Check recovery", "", "primary");
  }
  $("body").innerHTML =
    `<div class="grid"><section class="box"><div class="row"><h2>Maintenance queue</h2>${edit() ? btn("schedule", "Service window") : ""}</div>
 <p>Inspect, approve, assign and verify. The system never operates a machine.</p>${table(["Order", "Asset", "Finding", "Stage", "Owner"], jobs.map(row))}</section>
 ${
   j
     ? `<section class="box"><div class="row"><small>ORDER #${j.id} · ${E(j.asset)}</small>${badge(j.status)}</div><h2>${E(j.cause)}</h2>
 ${lines({ Created: date(j.created), Reference: j.note, "Proposed part": j.part, Technician: j.tech || "Unassigned", Scheduled: date(j.scheduled), End: date(j.end), "Logged cost": cash(j.cost) })}
 <p>${E(j.inspection)} ${E(j.repair || j.reason)}</p>
 ${j.verification ? `<div class="tip">${j.verification.passed ? "Recovery verified" : "Repeat inspection"} ${j.verification.digest ? "· Repeat inspection" : "· vibration change " + fmt(j.verification.change.vibration_mg) + " mg"}</div>` : ""}
 <div class="actions">${buttons}</div>
 <h3>Timeline</h3>${j.history.map((h) => `<p>${date(h.t)} · ${E(h.by)} · ${E(h.action)}</p>`).join("") || "<p>Awaiting inspection</p>"}</section>`
     : ""
 }</div>`;
}
function stock(queue) {
  queue = queue.filter(
    (r) => !site || assets.some((a) => a.id === JSON.parse(r.payload).asset),
  );
  const stock = data.inventory.filter((z) => !site || z.site === site);
  $("body").innerHTML =
    `<section class="box"><div class="row"><h2>Spare parts</h2>${edit() ? btn("restock", "Receive stock") : ""}</div><p>Demand forecast uses 90-day usage, supplier lead time, reserve quantity and open shortages.</p>
 ${table(
   [
     "Site",
     "SKU",
     "Available",
     "Lead days",
     "Used / 90d",
     "Waiting",
     "Forecast",
     "Reserve",
     "Reorder",
   ],
   stock.map((p) =>
     cells([
       E(p.site),
       E(p.sku),
       p.qty,
       p.lead,
       p.used_90d,
       p.waiting,
       p.forecast,
       p.reserve,
       p.reorder ? badge("Inspect · " + p.reorder) : "0",
     ]),
   ),
 )}</section>
 <section class="box"><h2>Enterprise outbox</h2><p>Prepare an order from Scheduled jobs. Delivery requires a separate authorised host action. Ambiguous responses stay unconfirmed.</p>
 ${table(
   ["Delivery", "Job", "Provider", "State", "External reference"],
   queue.map((r) =>
     cells([
       r.id,
       btn("job", "#" + r.job, r.job, "text"),
       E(r.provider),
       badge(r.state),
       E(r.reference),
     ]),
   ),
 )}
 ${queue
   .slice(0, 5)
   .map(
     (r) =>
       `<details><summary>Payload #${r.id} · ${E(r.provider)}</summary><pre>${E(JSON.stringify(JSON.parse(r.payload), null, 2))}</pre></details>`,
   )
   .join("")}</section>`;
}

function lab() {
  const x = asset.reading,
    y = asset.condition,
    z = asset.energy;
  $("body").innerHTML = `<div class="grid two"><div class="stack">
 <section class="box"><div class="row"><h2>Condition &amp; forecast</h2>${assetSelect()}</div><p>${E(asset.name)} · ${badge(state(asset))}</p>
 ${
   asset.stale
     ? "<p>Readings expired. Investigate the data source.</p>"
     : y.causes
         .map(
           (c) =>
             `<h3>${E(c.label)} · ${E(c.note)}</h3><p>${Object.entries(c.terms)
               .map(([k, v]) => E(k) + " " + fmt(v, 2))
               .join(" · ")}</p>`,
         )
         .join("")
 }
 <p>Evidence weights rank possible explanations. They are not probabilities.</p>
 <h3>Failure risk by operating time</h3>
 ${table(["24 hours", "7 days", "30 days", "90 days"], [cells([24, 168, 720, 2160].map((h) => pct(asset.risk[h])))])}
 <p>${y.transfer_from ? "Conservative screening using a nearby operating point. " : ""}Risk basis · ${E(asset.risk_basis)} at ${fmt(x.hours)} hours. These are operating days at 24 hours per day. Dashes indicate missing or insufficient evidence.</p>
 ${lines({ "Comparable histories at risk": fmt(asset.risk_population, 0), "Median remaining operating hours": fmt(asset.median_remaining_h), "720-hour cost exposure": cash(asset.exposure), "Observed cost": cash(z.rupees), "Energy per unit": fmt(z.kwh_per_unit, 4) + " kWh", "Pump intensity": fmt(z.kwh_m3, 4) + " kWh/m³", "Wire to water": fmt(z.wire_to_water_pct) + "%", "Above target": cash(z.excess_inr), "Idle energy": fmt(z.idle_kwh, 3) + " kWh", "Interval peak": fmt(z.peak_kw, 4) + " kW", "Reactive power": fmt(x.kvar, 2) + " kVAr", "Power factor": fmt(x.pf, 3), "Mean phase voltage": fmt(x.volts, 2) + " V", "Apparent power": fmt(x.kva, 3) + " kVA", "Voltage THD": fmt(x.voltage_thd_pct, 2) + "%", "Current THD": fmt(x.thd_pct, 2) + "%", "Voltage imbalance": fmt(x.voltage_imbalance_pct, 2) + "%", "Current imbalance": fmt(x.imbalance_pct, 2) + "%" })}
 </section><section class="box"><div class="row"><h2>Baseline history</h2>${edit() ? btn("propose", "Fit candidate") : ""}</div><p>Check the measured operating point and healthy examples before accepting any change.</p>
 ${asset.models.map((m) => `<div class="row details">#${m.id} · ${E(m.source)} · ${JSON.parse(m.model).n} samples ${badge(m.state)} ${m.state !== "active" && edit() ? btn("confirm", m.state === "archived" ? "Restore" : "Activate", m.id) : ""}</div>`).join("")}
 </section>${evidenceView(asset)}</div>
 <div class="stack"><section class="box"><h2>What-if study</h2><p>Compare potential operating points with the latest measurement.</p>
 ${
   offline
     ? "<p>Start the local fleet server to calculate scenarios.</p>"
     : `<form id="scenario">${[
         ["speed_pct", "Speed (%)", 50, 120, 95],
         ["load_pct", "Load (%)", 50, 150, 100],
         ["ambient_c", "Ambient (°C)", -30, 70, 25],
         ["hours", "Hours", 1, 72, 8],
       ]
         .map(
           ([k, l, min, max, v]) =>
             `<label>${l} <output>${v}</output><input type="range" min="${min}" max="${max}" value="${v}" name="${k}"></label>`,
         )
         .join(
           "",
         )}<button class="primary">Calculate impact</button></form><div id="impact" aria-live="polite"></div>`
 }</section>
 ${
   !offline && asset.kind === "pump" && x.flow_m3h && x.head_m
     ? `<section class="box"><h2>Pump duty planner</h2>
 <p>Screen fixed speeds from 80 to 100% for the same delivery volume. Uses affinity laws, negligible static head and constant efficiency. Check the pump curve, process limits and condition before relying on a scenario.</p>
 <form id="optimize">
 ${field("volume_m3", "Required volume (m³)", "number", Math.floor(x.flow_m3h * 6))}
 ${field("head_m", "Minimum head (m)", "number", Number((x.head_m * 0.8).toFixed(2)))}
 ${field("hours", "Available hours", "number", 8)}
 ${field("limit_kw", "Peak limit (kW)", "number", Math.ceil(x.kw))}
 <label>Hourly rates (₹/kWh) · optional<input name="tariffs" placeholder="Comma separated or use asset tariff"></label>
 <button>Find lowest cost</button></form><div id="optimal" aria-live="polite"></div></section>`
     : ""
 }
 <section class="box"><div class="row"><h2>Maintenance copilot</h2>${edit() ? btn("manual", "Add reference") : ""}</div>
 ${offline ? "<p>Use the local server to query equipment history.</p>" : `<form id="ask"><label>Ask about ${E(asset.id)} or the fleet<input name="question" required maxlength="500" value="Which five assets need inspection?"></label><button class="primary">Ask copilot</button></form><div id="answer" aria-live="polite"></div>`}</section></div></div>`;
  if (!offline) {
    $("scenario").oninput = (e) =>
      (e.target.previousElementSibling.textContent = e.target.value);
    $("scenario").onsubmit = async (e) => {
      e.preventDefault();
      const out = $("impact");
      try {
        const inputs = Object.fromEntries(
          [...new FormData(e.target)].map(([k, v]) => [k, +v]),
        );
        const m = await api("scenario", { asset: selected, inputs });
        out.innerHTML =
          lines({
            Power: fmt(m.kw, 4) + " kW",
            "Energy change": fmt(m.change_kwh, 4) + " kWh",
            "Cost change": cash(m.change_inr),
            "Emissions change": fmt(m.change_kg, 3) + " kg",
            Volume: fmt(m.m3) + " m³",
            Head: fmt(m.head_m) + " m",
            "Temperature proxy": fmt(m.thermal_proxy_c) + " °C",
          }) +
          "<p>" +
          E(m.assumption) +
          "</p>";
      } catch (err) {
        flash(err.message);
      }
    };
    if ($("optimize"))
      $("optimize").onsubmit = async (e) => {
        e.preventDefault();
        const out = $("optimal");
        out.textContent = "";
        const inputs = Object.fromEntries(new FormData(e.target));
        for (const k in inputs) {
          if (k !== "tariffs") inputs[k] = +inputs[k];
          else if (inputs[k].trim())
            inputs[k] = inputs[k].split(",").map((x) => (x.trim() ? +x : NaN));
          else delete inputs[k];
        }
        try {
          const v = await api("optimize", { asset: selected, inputs });
          out.innerHTML =
            lines({
              "Speed scenario": fmt(v.speed_pct) + "%",
              "Input power": fmt(v.kw, 3) + " kW",
              Cost: cash(v.cost_inr),
              "Energy vs. same volume at current speed":
                fmt(v.delta_kwh, 3) + " kWh",
              "CO₂e change": fmt(v.delta_kg, 3) + " kg",
            }) +
            "<p>Run minutes in each hour · " +
            v.duty_hours.map((h) => fmt(h * 60)).join(" / ") +
            "</p>";
        } catch (err) {
          out.textContent = err.message;
        }
      };
    $("ask").onsubmit = async (e) => {
      e.preventDefault();
      const out = $("answer");
      out.textContent = "Looking up records…";
      try {
        const v = await api("ask", {
          asset: selected,
          question: e.target.question.value,
        });
        out.innerHTML = `<div class="tip">${E(v.answer)}</div><p>${E(v.warning || v.unverified_local_summary)}</p>${v.references.map((r) => `<h3>${E(r.id)} · ${E(r.title)}</h3><p>${E(r.text)}</p>`).join("")}`;
      } catch (err) {
        out.textContent = err.message;
      }
    };
  }
}
function pilot(v, devices, audit, network) {
  $("body").innerHTML =
    `<div class="grid two"><section class="box"><h2>Pilot scorecard · all sites</h2>
 <p>Last ${v.window_days} days. Review findings and supply independent missed-event and cost data.</p>
 ${lines({ "Assets with expected cadence": v.assets_with_cadence, "Valid interval coverage": fmt(v.valid_coverage_pct, 2) + "%", "Reviewed findings": v.reviewed, "Unreviewed findings": v.unreviewed, "Verified recoveries": v.recovered, "Failed recovery checks": v.repeat_checks, "False reports / asset-month": fmt(v.false_per_asset_month, 2), "Detection recall": pct(v.recall), "Verified return": fmt(v.roi_pct) + "%" })}
 ${offline ? "" : `<form id="roi">${field("days", "Evaluation days", "number", 30)}${field("missed", "Confirmed missed events", "number")}${field("verified_benefit_inr", "Verified benefit (₹)", "number")}${field("total_cost_inr", "Total cost (₹)", "number")}<button>Evaluate</button></form>`}
 <p>Inputs are temporary. ROI excludes unverified avoided losses.</p></section>
 ${
   v.model_study
     ? `<section class="box"><h2>Remaining life · research</h2>
 <p>Mean absolute error on ${v.model_study.counts.test} held-out synthetic assets at the same forecast times. Lower is better.</p>
 ${lines(Object.fromEntries(Object.entries({ "Existing forest": v.model_study.existing_forest_matched_mae_h, ...v.model_study.macro_mae_h }).map(([name, val]) => [name, fmt(val, 2) + " h"])))}
 <p>Sequence models use the latest eight readings. The forest uses trends from the available history. This comparison has no effect on site forecasts.</p></section>`
     : ""
 }
 <div class="stack"><section class="box"><h2>Registered devices</h2>
 ${table(
   ["Device", "Asset", "Last seen", "Version", "Update"],
   devices.map((r) =>
     cells([
       E(r.id),
       E(r.asset),
       date(r.online),
       r.version,
       r.enabled ? E(r.state || "None") : "Revoked",
     ]),
   ),
 )}
 <p>Device enrolment, signing and activation stay on the operator host.</p></section>
 <section class="box"><h2>Event journal</h2><p>Chain verified · ${E(audit.head.slice(0, 16))}…</p>
 ${table(
   ["Time", "Operator", "Action", "Asset"],
   audit.entries
     .slice(0, 12)
     .map((r) => cells([date(r.t), E(r.actor), E(r.action), E(r.asset)])),
 )}</section></div></div>`;
  $("body").insertAdjacentHTML("beforeend", securityView(network));
  if (!offline)
    $("roi").onsubmit = async (e) => {
      e.preventDefault();
      try {
        pilot(
          await api(
            "pilot",
            Object.fromEntries(
              [...new FormData(e.target)].map(([k, v]) => [k, +v]),
            ),
          ),
          devices,
          audit,
          network,
        );
      } catch (err) {
        flash(err.message);
      }
    };
}
function choose(id) {
  selected = id;
  if (!offline) history.replaceState(null, "", "#" + encodeURIComponent(id));
  render();
}
async function render(refresh = false) {
  const id = ++epoch;
  scene?.close();
  scene = null;
  try {
    if (!data || refresh) {
      const response = await api("fleet");
      if (id !== epoch) return;
      data = response;
    }
    const sites = [...new Set(data.assets.map((a) => a.site))];
    $("site").innerHTML =
      '<option value="">All sites</option>' + opts(sites, site);
    $("site").hidden = ["pilot", "line", "neuro", "engineering"].includes(tab);
    $("title").textContent = titles[tab];
    $("headline").textContent = demo
      ? "SYNTHETIC DATA   /   TRAINING"
      : "SITE RECORDS   /   " + role.toUpperCase();
    $("add").hidden = !edit() || tab === "line" || tab === "neuro";
    document
      .querySelectorAll("nav button")
      .forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === tab));
    assets = data.assets.filter((a) => !site || a.site === site);
    if (!assets.some((a) => a.id === selected))
      selected = (assets.find((a) => state(a) === "Urgent") || assets[0])?.id;
    if (tab === "neuro") {
      $("headline").textContent = "VIRTUAL COMMISSIONING / SIMULATION";
      $("body").innerHTML =
        "<p>Running the plant, graph model and ECU checks…</p>";
      const n = await api("neuro");
      if (id === epoch) neuroPanel(n);
      return;
    }
    if (tab === "line") {
      $("headline").textContent = "SHADOW SIMULATION   /   NO CONTROL OUTPUTS";
      $("body").innerHTML = "<p>Computing three dispatch strategies…</p>";
      const r = await api("plant");
      if (id === epoch) treatment(r);
      return;
    }
    if (tab === "plan") {
      const v = await api("operations", { site });
      if (id === epoch) planner(v);
      return;
    }
    if (tab === "water") {
      $("site").hidden = demo;
      $("add").hidden = demo || !edit();
      $("headline").textContent = demo ? "TRAINING RIG   /   SYNTHETIC DATA" : "EQUIPMENT STUDY   /   SITE";
      const packet = await api("water", { asset: selected });
      if (id === epoch) scene = pumpDesk(packet);
      return;
    }
    if (tab === "engineering") {
      $("add").hidden = true;
      const packet = await api("engineering", {
        asset: offline ? "P-001" : selected,
      });
      if (id === epoch) engineeringPanel(packet);
      return;
    }
    if (!assets.length && tab !== "pilot") {
      $("body").innerHTML =
        '<section class="box"><h2>No assets registered</h2><p>Register a machine to begin, then import audited measurements on the host.</p></section>';
      return;
    }
    if (tab === "industry") {
      const packet = await api("industry", { asset: selected });
      if (id === epoch) industryPanel(packet);
      return;
    }
    if (tab === "overview" || tab === "lab") {
      const a = await api("passport", { asset: selected });
      if (id !== epoch) return;
      asset = a;
      if (tab === "overview") overview();
      else lab();
    } else if (tab === "work") work();
    else if (tab === "stock") {
      const queue = await api("queue");
      if (id === epoch) stock(queue);
    } else if (tab === "pilot") {
      const v = await Promise.all([
        api("pilot"),
        api("devices"),
        offline ? offline.audit : api("audit"),
        api("network"),
      ]);
      if (id === epoch) pilot(...v);
    }
  } catch (err) {
    flash(err.message);
  }
}
function form(title, fields, submit, fn) {
  $("formTitle").textContent = title;
  $("formFields").innerHTML = fields;
  $("submit").textContent = submit;
  $("formError").textContent = "";
  $("edit").onsubmit = async (e) => {
    e.preventDefault();
    $("submit").disabled = true;
    try {
      const p = Object.fromEntries(new FormData(e.target));
      for (const el of e.target.querySelectorAll('[type="number"]')) {
        if (el.value === "") delete p[el.name];
        else p[el.name] = Number(el.value);
      }
      await fn(p);
      $("dialog").close();
      await render(true);
      flash("Record saved");
    } catch (err) {
      $("formError").textContent = err.message;
    } finally {
      $("submit").disabled = false;
    }
  };
  $("dialog").showModal();
}
function go(t) {
  tab = t;
  render();
}
function action(op, id) {
  const j = data.jobs.find((z) => z.id === activeJob);
  const job = (op, p) => api(op, { asset: j.asset, job: j.id, ...p });
  const select = (k, l, v) =>
    `<label>${l}<select name="${k}">${opts(v)}</select></label>`;
  const text = `<label>Notes<textarea name="text" rows="4" maxlength="950" required></textarea></label>`;
  switch (op) {
    case "zoom":
      scene.change(+id);
      break;
    case "select":
      choose(id);
      break;
    case "twin":
      go("lab");
      break;
    case "history":
      $("history").open = !$("history").open;
      break;
    case "prev":
      page--;
      list();
      break;
    case "next":
      page++;
      list();
      break;
    case "work":
      activeJob = data.jobs.find((z) => z.asset === id)?.id;
      go("work");
      break;
    case "job":
      activeJob = +id;
      go("work");
      break;
    case "schedule":
      form(
        "Daily maintenance window",
        select("site", "Site", [...new Set(assets.map((a) => a.site))]) +
          field("hour", "Start hour (UTC)", "number", 2, 'min="0" max="23"'),
        "Set window",
        (p) => api("schedule", p),
      );
      break;
    case "ingest":
      form(
        "Record measured interval",
        field(
          "t",
          "Interval end (UTC epoch seconds)",
          "number",
          Math.floor(Date.now() / 1000),
        ) +
          '<div class="fields">' +
          [
            ["seconds", "Duration (s)"],
            ["rpm", "Speed (rpm)"],
            ["temp_c", "Case (°C)"],
            ["vibration_mg", "Vibration RMS (mg)"],
            ["amps", "Current (A)"],
            ["kw", "Input (kW)"],
            ["flags", "Fault mask"],
            ["hours", "Total running hours"],
            ["ambient_c", "Ambient (°C)"],
            ["load_pct", "Load (%)"],
            ["flow_m3h", "Flow (m³/h)"],
            ["head_m", "Head (m)"],
          ]
            .map(([k, l], i) => {
              const entry = field(k, l, "number", k === "flags" ? 0 : "");
              return i < 7 ? entry : entry.replace("required", "");
            })
            .join("") +
          "</div><p>Use a non-overlapping interval. Leave unknown optional fields blank.</p>",
        "Record",
        ({ t, ...reading }) => api("ingest", { asset: selected, t, reading }),
      );
      break;
    case "inspect":
      form(
        "Inspection outcome",
        select("outcome", "Finding", ["Confirmed", "False alert"]) + text,
        "Log inspection",
        (p) => job(op, { confirmed: p.outcome === "Confirmed", text: p.text }),
      );
      break;
    case "approve":
      form(
        "Approve maintenance",
        field("tech", "Technician username") +
          field("part", "Spare part", "text", j.part) +
          select(
            "needs",
            "Reserve one unit",
            j.source === "evidence" ? ["No", "Yes"] : ["Yes", "No"],
          ) +
          "<p>The next available site service window will be assigned.</p>",
        "Approve",
        (p) =>
          job(op, {
            tech: p.tech,
            part: p.part,
            needs_part: p.needs === "Yes",
          }),
      );
      break;
    case "dismiss":
      form("Dismiss finding", text, "Dismiss", (p) => job(op, p));
      break;
    case "repair":
      form(
        "Record completed work",
        text + field("cost", "Actual cost (₹)", "number"),
        "Await verification",
        (p) => job(op, p),
      );
      break;
    case "reserve":
    case "verify":
    case "recover":
      form(
        op === "reserve"
          ? "Reserve part"
          : op === "verify"
            ? j.source === "evidence"
              ? "Verify repeat inspection"
              : "Verify against three new intervals"
            : "Generate three healthy demo samples",
        "",
        "Confirm",
        () => job(op, {}),
      );
      break;
    case "enqueue":
      form(
        "Prepare order",
        select("provider", "Destination", [
          "maximo",
          "sap",
          "dynamics",
          "oracle",
          "erpnext",
        ]) + "<p>This saves a local preview only.</p>",
        "Queue locally",
        (p) => job(op, p),
      );
      break;
    case "restock":
      form(
        "Receive parts",
        select("site", "Site", [...new Set(assets.map((a) => a.site))]) +
          field("sku", "Part code") +
          field("qty", "Units received", "number", 1) +
          field("lead", "Lead days", "number", 14) +
          field("reserve", "Reserve quantity", "number", 1),
        "Receive",
        (p) => api(op, p),
      );
      break;
    case "manual":
      form(
        "Add reviewed reference",
        field("id", "Document ID") + field("title", "Title") + text,
        "Add",
        (p) => api("manual", { ...p, asset: selected }),
      );
      break;
    case "propose":
    case "confirm":
      form(
        op === "propose" ? "Fit a new baseline" : "Activate baseline #" + id,
        "<p>Review the source readings and operating range before accepting a change.</p>",
        "Confirm",
        () => api(op, { asset: selected, version: +id }),
      );
      break;
  }
}
$("body").onclick = (e) => {
  const b = e.target.closest("[data-do]");
  if (b) action(b.dataset.do, b.dataset.id);
};
$("body").onchange = (e) => {
  if (e.target.id === "choose") choose(e.target.value);
};
document.querySelector("nav").onclick = (e) => {
  if (e.target.dataset.tab) go(e.target.dataset.tab);
};
$("site").onchange = (e) => {
  site = e.target.value;
  page = 0;
  filter = "";
  activeJob = 0;
  render();
};
$("cancel").onclick = () => $("dialog").close();
$("refresh").onclick = () => render(true);
$("add").onclick = () =>
  form(
    "Register asset",
    field("id", "Machine ID") +
      field("name", "Display name") +
      field("site", "Site", "text", site) +
      field("family", "Comparable family") +
      field("kind", "Type", "text", "pump") +
      field("line", "Line") +
      field("serial", "Serial number") +
      field("installed", "Installed", "date") +
      '<div class="fields">' +
      [
        ["tariff", "₹ per kWh"],
        ["target_kwh_m3", "Target kWh/m³"],
        ["criticality", "Criticality (1–5)"],
        ["carbon", "kg CO₂e per kWh"],
        ["expected_seconds", "Cadence (s)"],
        ["repair_inr", "Repair cost (₹)"],
        ["outage_h", "Outage hours"],
        ["downtime_inr_h", "Loss per hour (₹)"],
      ]
        .map(([k, l]) => field(k, l, "number").replace("required", ""))
        .join("") +
      "</div>",
    "Register",
    async (p) => {
      await api("register", p);
      selected = p.id;
      site = "";
      tab = "overview";
      filter = "";
      page = 0;
    },
  );
$("login").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const r = await api("login", Object.fromEntries(new FormData(e.target)));
    token = r.token;
    role = r.role;
    $("login").reset();
    openWorkspace();
  } catch (err) {
    flash(err.message);
  }
};
$("signout").onclick = async () => {
  try {
    await api("logout");
  } finally {
    showLogin();
    data = null;
    $("body").innerHTML = "";
  }
};
function openWorkspace() {
  $("login").hidden = true;
  $("workspace").hidden = false;
  $("signout").hidden = demo;
  $("origin").textContent = offline
    ? "Offline preview"
    : demo
      ? "Simulation"
      : "Site · " + role;
  $("notice").hidden = !offline;
  $("notice").textContent =
    "Read-only snapshot. Run python -m lab fleet demo for workflows, scenarios and the copilot.";
  render(true);
}
(async () => {
  try {
    const profile = offline
      ? { demo: true }
      : await (await fetch("info")).json();
    demo = profile.demo;
    if (profile.brand) {
      document.querySelector(".head strong").textContent = profile.brand;
      document.title = "Plant operations · " + profile.brand;
      document.documentElement.style.setProperty("--teal", profile.accent);
    }
    if (demo) {
      role = "admin";
      openWorkspace();
    } else showLogin();
  } catch (err) {
    flash(err.message);
  }
})();
