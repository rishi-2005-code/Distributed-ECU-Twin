"use strict";
let engineeringView = "Station",
  rainCase = 0;
function engineeringPanel(packet) {
  const { examples, latest, templates, terms, dossier, review, benchmark } =
    packet;
  const sample = examples[0] || latest?.result || {};
  let station = examples[rainCase] || sample;
  const siteMode = !demo && !offline;
  const writable = siteMode && edit();
  const owner = siteMode && role === "admin";
  const views = [
    "Station",
    "Motor & power",
    "Investment",
    "Edge & AI",
    "Pilot records",
  ];
  const action = (k, t, cls = "") =>
    `<button data-eng="${E(k)}" class="${cls}">${E(t)}</button>`;
  const box = (title, body, extra = "") =>
    `<section class="box en-card ${extra}"><h2>${E(title)}</h2>${body}</section>`;
  const desc = (t) => `<p class="muted">${E(t)}</p>`;
  const dual = (a, b) => `<div class="en-grid">${a}${b}</div>`;
  const empty = (title) =>
    box(
      title,
      desc(
        "No study attached for this asset. Use Pilot records to import a measurement file. Imported studies remain unverified.",
      ),
    );
  function chart(rows, capacity) {
    const w = 650,
      h = 192,
      peak =
        Math.ceil(Math.max(1, capacity, ...rows.map((r) => r.inflow[2])) / 20) *
        20;
    const x = (i) => 48 + ((w - 65) * i) / Math.max(1, rows.length - 1);
    const y = (v) => h + 10 - (v * h) / peak;
    const points = (k) => rows.map((r, i) => x(i) + "," + y(r.inflow[k]));
    return `<svg role="img" aria-label="Hourly inlet flow, 5th to 95th percentile range and modeled pump capacity" viewBox="0 0 650 242" class="en-plot">
   ${[0, 0.25, 0.5, 0.75, 1].map((p) => `<path stroke="#e0e9ed" d="M48 ${y(p * peak)}H633"/><text x="38" y="${y(p * peak) + 5}" text-anchor="end">${fmt(p * peak)}</text>`).join("")}
   <polygon fill="#cceee7" points="${points(0).concat(points(2).reverse()).join(" ")}"/>
   <path d="M48 ${y(capacity)}H633" stroke="#bd5716" stroke-dasharray="7 5" stroke-width="2"/>
   <polyline fill="none" stroke="#037c74" stroke-width="3.4" points="${points(1).join(" ")}"/>
   ${rows.map((r, i) => `<circle cx="${x(i)}" cy="${y(r.inflow[1])}" r="3" fill="#037c74"><title>Hour ${r.hour} · ${fmt(r.inflow[1])} m³/h</title></circle>${i % Math.max(1, Math.ceil(rows.length / 6)) === 0 ? `<text x="${x(i)}" y="228" text-anchor="middle">${r.hour}h</text>` : ""}`).join("")}</svg>`;
  }
  function stationPanel() {
    const s = station.station,
      f = s?.forecast;
    if (!s) return empty("Station measurements");
    const picker = demo
      ? `<div class="en-picker"><b>Scenario</b><select id="en-case" aria-label="Pump and rainfall scenario">${["Storm · Pump 2 restricted", "Light rain · Both available", "Storm · Both available", "Heavy storm · Pump 2 restricted"].map((t, i) => `<option ${i === rainCase ? "selected" : ""} value="${i}">${t}</option>`).join("")}</select></div>`
      : "";
    const findings = signals(s.alerts);
    if (!f) return picker + box("Forecast withheld", desc(s.reason)) + findings;
    const best = s.recovery.reduce((a, b) =>
      a.spill_fraction < b.spill_fraction ? a : b,
    );
    const drop = f.spill_fraction - best.spill_fraction;
    const mode = s.candidate;
    const key = (v, k) =>
      `<div><strong>${E(v)}</strong><span>${E(k)}</span></div>`;
    const banner = `<div class="en-hero">
   <div><small>${demo ? "SIMULATED" : "IMPORTED INPUTS"} &nbsp; / &nbsp; ${fmt(f.draws)} WEATHER SCENARIOS</small><h2>${drop > 0.01 ? "How much would restoring Pump " + best.pump + " help?" : "Can the station handle the inflow?"}</h2>
   <p>${drop > 0.01 ? `Restoring the modeled flow curve cuts overflow frequency by ${fmt(drop * 100)} percentage points. ${pct(best.spill_fraction)} of runs still overflow.` : "Compare the simulated inflow with available capacity. A zero count does not rule out overflow."}</p></div>
   <div class="en-kpis">${key(pct(f.spill_fraction), "Runs with overflow")}${key(fmt(f.capacity_m3h) + " m³/h", "Full-speed capacity")}${key(fmt(f.spill_m3[2]) + " m³", "95th percentile spill")}</div></div>`;
    const graph = box(
      "Inlet flow and pump capacity",
      `<div class="en-key"><span>Median m³/h</span><span>5th–95th percentile</span><span>Full speed</span></div>` +
        chart(f.hourly, f.capacity_m3h) +
        desc(
          `${fmt(station.rain_mm.reduce((v, a) => a + v, 0))} mm of rain over ${f.hourly.length} hours · ${fmt(station.storage_m3)} m³ storage · ${fmt(station.head_m)} m fixed head`,
        ),
    );
    const bars = box(
      "Capacity by pump",
      s.scale
        .map(
          (a, i) =>
            `<div class="en-bar"><div class="row"><b>Pump ${i + 1}</b><strong>${pct(a)}</strong></div><div><i style="width:${Math.min(100, 100 * a)}%;background:${a < 0.85 ? "#cb6823" : "#09867b"}"></i></div><span>${E(s.standby[i])}</span></div>`,
        )
        .join("") +
        desc(
          "Fitted against the reference curve using inlet flow and wet-well volume.",
        ) +
        lines({
          "Observed / held out": s.intervals + " / " + s.validation_intervals,
          "Earlier fit on holdout": fmt(s.validation_mae_m3h, 2) + " m³/h MAE",
          "Recent fit on holdout": fmt(s.proposed_mae_m3h, 2) + " m³/h MAE",
        }),
    );
    const choices = box(
      "Restore one pump at a time",
      table(
        ["Flow curve", "Capacity", "Runs with overflow"],
        [
          cells([
            "Current",
            fmt(f.capacity_m3h) + " m³/h",
            pct(f.spill_fraction),
          ]),
          ...s.recovery.map((a) =>
            cells([
              "Restore P" + a.pump,
              fmt(a.capacity_m3h) + " m³/h",
              pct(a.spill_fraction),
            ]),
          ),
        ],
      ) +
        desc(
          "Each comparison reuses the same weather and derating draws. This tests a model assumption. It cannot establish a repair outcome.",
        ),
    );
    const duty = box(
      "Fixed-head operating point",
      mode
        ? lines({
            "Flow target": fmt(station.target_m3h) + " m³/h",
            "Modeled flow": fmt(mode.flow) + " m³/h",
            "Estimated input": fmt(mode.kw, 2) + " kW",
            "Pump 1 / 2 speed": mode.speed.map(pct).join(" / "),
            "Flow relative to best efficiency": mode.bep
              .map((v, i) => (mode.speed[i] ? pct(v) : "Off"))
              .join(" / "),
          }) +
            desc(
              "Lowest modeled input among eligible speed pairs. No setpoints are written.",
            )
        : desc("No modeled pair meets the duty and efficiency limits."),
    );
    return picker + banner + dual(graph, bars) + dual(choices, duty) + findings;
  }
  function signals(rows) {
    return box(
      "Findings to investigate",
      table(
        ["Area", "Observation", "Value", "Independent check"],
        rows.map((a) =>
          cells([
            E(a.component),
            E(a.signal),
            fmt(a.value, 3) + " " + E(a.unit),
            E(a.verify),
          ]),
        ),
      ) +
        desc(
          "Several causes can coexist. A screening result requires confirmation.",
        ),
    );
  }
  function power() {
    const r = sample.recorder,
      m = sample.motor;
    if (!r && !m) return empty("Electrical observations");
    let html = "";
    if (r) {
      const max = Math.max(1, ...r.current_a);
      const bars =
        r.current_a.length > 500
          ? ""
          : `<div class="en-cycles">${r.current_a.map((a, i) => `<i style="height:${Math.max(1, (a / max) * 100)}%;background:${r.voltage_min_pu[i] < 0.9 ? "#c36121" : "#148279"}" title="Cycle ${i + 1} · ${fmt(a)} A"></i>`).join("")}</div>`;
      html += dual(
        box(
          "Motor start",
          bars +
            desc(
              "Maximum RMS phase current by cycle. Orange indicates low voltage.",
            ) +
            lines({
              "Peak cycle": fmt(r.peak_rms_a) + " A",
              "Star–delta gap":
                r.transitions
                  .map((t) =>
                    t.gap_ms == null ? "Unknown" : fmt(t.gap_ms) + " ms",
                  )
                  .join(", ") || "No transition",
              "Peak voltage THD": fmt(r.peak_voltage_thd_pct) + "%",
              "Bearing current": fmt(r.bearing_rms_a, 3) + " A RMS",
              "Flux peak":
                r.flux_peak_hz == null
                  ? "Unknown"
                  : fmt(r.flux_peak_hz) + " Hz",
            }),
        ),
        box(
          "Event recorder",
          table(
            ["Signal", "Start", "Duration"],
            r.events
              .slice(0, 50)
              .map((e) =>
                cells([
                  E(e.kind),
                  fmt(e.start_ms) + " ms",
                  fmt(e.duration_ms) + " ms",
                ]),
              ),
          ) +
            desc(
              "Cycle-synchronous screening. The report includes all events.",
            ),
        ),
      );
    }
    if (m)
      html += dual(
        box(
          "Thermal exposure",
          lines({
            "Last winding estimate": fmt(m.history.at(-1).winding_c) + " °C",
            "Equivalent reference hours": fmt(m.equivalent_hot_h, 3),
            "Comparable insulation change": fmt(m.ir_change_pct) + "%",
          }),
        ),
        box(
          "Mechanical estimates",
          lines({
            "Last shaft torque": fmt(m.history.at(-1).shaft_nm) + " N·m",
            "Coulomb friction": fmt(m.coulomb_nm, 3) + " N·m",
            "Viscous coefficient": fmt(m.viscous_nms, 4) + " N·m·s",
          }),
        ),
      );
    return html + signals(sample.findings.filter((x) => x.study !== "station"));
  }
  function business() {
    const p = sample.portfolio,
      l = sample.life;
    if (!p && !l && !sample.service) return empty("Lifecycle planning");
    let html = "";
    if (p) {
      html += dual(
        box(
          "Discounted lifecycle cost",
          lines({
            "Defer all work": cash(p.defer_inr),
            "Selected plan": cash(p.cost_inr),
            "Modeled difference": cash(p.difference_inr),
          }) + desc(p.scope),
        ),
        box(
          "Annual capital limits",
          table(
            ["Year", "Budget", "Allocated", "Remaining"],
            p.spent.map((v, i) =>
              cells([
                i + 1,
                cash(p.budgets[i]),
                cash(v),
                cash(p.budgets[i] - v),
              ]),
            ),
          ),
        ),
      );
      html += box(
        "Intervention plan",
        table(
          [
            "Asset",
            "Action",
            "Year",
            "Capital",
            "Lost hours",
            "Production loss",
          ],
          p.plan.map((r) =>
            cells([
              E(r.asset),
              E(r.action),
              r.year || "—",
              cash(r.capex_inr),
              fmt(r.lost_h.reduce((x, y) => x + y, 0)),
              cash(r.production_loss_inr),
            ]),
          ),
        ) +
          desc(
            "Production loss is undiscounted over the full horizon. The model assumes one intervention per machine at most.",
          ),
      );
    }
    if (l)
      html += box(
        "Time to loss of service",
        lines({
          "Median remaining":
            l.median_h === null
              ? "Outside observed follow-up"
              : fmt(l.median_h) + " h",
          "Restricted mean": fmt(l.restricted_mean_h) + " h",
          "Observation limit": fmt(l.support_h) + " h",
        }) + desc(l.assumptions),
      );
    if (sample.service)
      html += box(
        "Repair follow-up",
        table(
          [
            "Vendor",
            "Repairs",
            "30 days observed",
            "Repeat rate",
            "Mean days",
            "Spend",
          ],
          sample.service.map((v) =>
            cells([
              E(v.vendor),
              v.repairs,
              v.assessed,
              pct(v.repeat_fraction),
              fmt(v.mean_days),
              cash(v.cost),
            ]),
          ),
        ) +
          desc(
            "Only jobs with a complete 30-day follow-up enter the repeat rate.",
          ),
      );
    return html;
  }
  function evidence() {
    const d = sample.capture,
      t = sample.timing;
    let html = box(
      "Independent diagnostic comparison",
      table(
        [
          "Synthetic cases",
          "Original",
          "Second model",
          "Correct among retained",
          "For review",
        ],
        benchmark.assessments.map((r) =>
          cells([
            fmt(r.size),
            r.original,
            r.challenger,
            r.correct_when_retained + " / " + r.agreed_confident,
            r.review,
          ]),
        ),
      ) + desc(benchmark.scope),
    );
    if (d)
      html += box(
        "Process image capture",
        lines({
          "PTP master": d.master,
          "Corrected skew": fmt(d.skew_ns) + " ns",
          ...Object.fromEntries(
            Object.entries(d.values).map(([k, x]) => [k, x.value]),
          ),
        }) + desc("Decoded snapshot only. No fieldbus master is running here."),
      );
    if (t)
      html += box(
        "Task timing",
        table(
          [
            "Task",
            "Observations",
            "Peak jitter",
            "Max response",
            "Deadline misses",
          ],
          t.map((a) =>
            cells([
              E(a.task),
              a.count,
              a.max_jitter_us + " µs",
              a.max_response_us + " µs",
              a.misses,
            ]),
          ),
        ),
      );
    const buttons = (row) =>
      row.verdict
        ? E(row.verdict)
        : row.proposed
          ? writable
            ? action("decision-" + row.id, "Review")
            : "Pending"
          : siteMode && role !== "viewer"
            ? action("label-" + row.id, "Label")
            : "Open";
    html += box(
      "Cases needing review",
      desc(
        "Disagreement and low confidence move cases up the queue. A second person must review each label.",
      ) +
        (writable
          ? action("incident", "Import incident") +
            action("learn", "Evaluate candidate")
          : "") +
        table(
          [
            "Asset",
            "Reference",
            "First model",
            "Second model",
            "Site candidate",
            "Proposed",
            "Status",
          ],
          review.items.map((r) =>
            cells([
              E(r.asset),
              E(r.ref),
              E(r.first),
              E(r.second),
              E(r.shadow) || "—",
              E(r.proposed) || "—",
              buttons(r),
            ]),
          ),
        ) +
        (review.model
          ? desc(
              `${review.model.correct} / ${review.model.cases} correct with one asset held out at a time. Original model correct on ${review.model.baseline}. Candidate only.`,
            )
          : ""),
    );
    return html;
  }
  function pilot() {
    const k = dossier?.checks;
    const status = k
      ? table(
          ["Area", "Accepted", "Open or missing"],
          Object.entries(k).map(([name, o]) =>
            cells([
              E(name),
              o.Accepted || 0,
              Object.values(o).reduce((a, b) => a + b, 0) - (o.Accepted || 0),
            ]),
          ),
        )
      : desc("Choose or register an asset to review evidence.");
    return (
      box(
        "Pilot evidence",
        status +
          desc(
            "A study or forecast cannot close a field check. Only reviewed records count toward acceptance.",
          ) +
          (dossier
            ? action("dossier", "Export evidence summary") +
              action("readiness", "Open readiness")
            : "") +
          (writable && selected
            ? action("upload", "Attach study") +
              action("claim", "Draft warranty claim")
            : ""),
      ) +
      dual(
        box(
          "New site",
          `<label>Industry<select id="en-template">${opts(Object.keys(templates), "Wastewater")}</select></label><p id="en-preview"></p>` +
            (owner
              ? action("onboard", "Register these assets")
              : desc(
                  "Template preview. Registration requires a site administrator.",
                )),
        ),
        box(
          "Subscription",
          terms
            ? lines({
                Plan: terms.plan,
                Active: terms.active ? "Yes" : "No",
                Expiry: date(terms.expires),
                Assets: terms.registered + " / " + terms.seats,
              }) + (owner ? action("terms", "Update agreement") : "")
            : desc(
                "No agreement recorded. Existing operations remain available.",
              ) + (owner ? action("terms", "Record agreement") : ""),
        ),
      )
    );
  }
  function draw() {
    const content = {
      Station: stationPanel,
      "Motor & power": power,
      Investment: business,
      "Edge & AI": evidence,
      "Pilot records": pilot,
    }[engineeringView]();
    $("body").innerHTML =
      `<div class="en"><div class="en-tabs">${views.map((k, i) => action("panel-" + i, k, k === engineeringView ? "primary" : "")).join("")}<span class="grow"></span>${siteMode && assets.length ? assetSelect() : ""}${sample.source ? action("export", "Download study") : ""}</div><div class="en-meta">${demo ? "Synthetic training data · Separate example studies · Read only" : latest ? "Unverified study · " + E(latest.reference) + " · " + date(latest.t) : "Site workspace · No imported study"}</div>${content}</div>`;
    document
      .querySelectorAll("[data-eng]")
      .forEach(
        (b) =>
          (b.onclick = () => run(b.dataset.eng).catch((e) => flash(e.message))),
      );
    if ($("en-case"))
      $("en-case").onchange = (e) => {
        rainCase = Number(e.target.value);
        station = examples[rainCase] || sample;
        draw();
      };
    if ($("en-template")) {
      const show = () =>
        ($("en-preview").textContent =
          templates[$("en-template").value].join(" · "));
      $("en-template").onchange = show;
      show();
    }
  }
  function save(label, obj) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
    );
    a.download = "NeuroTwin-" + label + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  async function run(k) {
    if (k.startsWith("panel-")) {
      engineeringView = views[+k.split("-")[1]];
      draw();
      return;
    }
    if (k === "export")
      return save("Study", engineeringView === "Station" ? station : sample);
    if (k === "dossier") return save("Evidence", dossier);
    if (k === "readiness") return go("industry");
    if (k === "learn") {
      await api("learn");
      return render(true);
    }
    const asset = selected,
      id = Number(k.split("-")[1]);
    if (k === "upload" || k === "incident") {
      if (!asset) throw Error("Choose an asset first");
      return form(
        "Import for " + asset,
        field("reference", "Source reference") +
          '<label>JSON file<input id="en-file" type="file" accept=".json" required></label>',
        "Import",
        async (p) => {
          const file = $("en-file").files[0];
          if (file.size > 500000)
            throw Error("Use the host CLI for large files.");
          const input = JSON.parse(await file.text());
          return k === "upload"
            ? api("attach_study", { asset, ...p, input })
            : api("incident", {
                asset,
                ...p,
                origin: input.origin,
                frame: input.frame,
              });
        },
      );
    }
    if (k === "claim")
      return form(
        "Warranty claim draft",
        field("job", "Closed work order", "number"),
        "Create draft",
        async (p) => save("Claim", await api("claim", { asset, ...p })),
      );
    if (k.startsWith("label-"))
      return form(
        "Technician finding",
        `<label>Cause<select name="cause">${opts(review.labels, "")}</select></label>`,
        "Propose",
        (p) => api("label", { id, ...p }),
      );
    if (k.startsWith("decision-"))
      return form(
        "Independent review",
        field("reason", "Evidence for decision") +
          '<label>Decision<select name="decision"><option>Reject</option><option>Accept</option></select></label>',
        "Record",
        (p) =>
          api("decide_label", {
            id,
            reason: p.reason,
            accept: p.decision === "Accept",
          }),
      );
    if (k === "onboard") {
      const template = $("en-template").value;
      return form(
        "Register " + template + " assets",
        field("site", "Site") +
          field("line", "Line") +
          field("prefix", "Asset ID prefix") +
          desc(templates[template].join(" · ")),
        "Register three assets",
        (p) => api("onboard", { ...p, template, commit: true }),
      );
    }
    if (k === "terms")
      return form(
        "Local agreement",
        '<label>Plan<select name="plan"><option>Pilot</option><option>Annual</option><option>Cancelled</option></select></label>' +
          field("until", "Expiry date (UTC)", "date") +
          field("assets", "Asset limit", "number") +
          field("reference", "Agreement reference"),
        "Record",
        (p) =>
          api("agreement", {
            ...p,
            expires: Math.floor(Date.parse(p.until + "T23:59:59Z") / 1000),
          }),
      );
  }
  draw();
}
