"use strict";

let industryView = "checks";

function industryPanel(r) {
  const canEdit = edit() && !demo;
  const c = r.screening,
    spec = r.passport,
    y = r.twin;
  const tabs = {
    checks: "Readiness",
    signals: "Signals & twin",
    savings: "Savings",
    records: "Evidence register",
  };
  const tracks = ["Physical hardware", "Commercial", "Deployment"].map((k) => [
    k,
    r.checks[k],
  ]);
  const verified = r.records.filter((row) => row.status === "Accepted");
  const names = Object.fromEntries(
    tracks.flatMap(([, a]) => a.map((x) => [x.kind, x.label])),
  );
  const extras = {
    diagram: "Drawing extract",
    component: "Component replacement",
    maintenance: "Maintenance record",
    calibration: "Calibration",
    warranty: "Warranty",
    "calibration-rul": "Life interval evaluation",
    release: "Release inventory",
  };
  const labels = { ...names, ...extras };
  const cell = (x) =>
    `<span class="iv-state ${E(x.replaceAll(" ", "-"))}">${E(x)}</span>`;
  const h = r.history,
    readings = h.map((x) => x.kw).filter((x) => x != null),
    peak = Math.max(0.01, ...readings);
  const bars = h
    .map(
      (x, i) =>
        `<rect x="${i * 6}" width="4" y="${49 - ((x.kw || 0) * 46) / peak}" height="${Math.max(1, ((x.kw || 0) * 46) / peak)}" fill="${x.kw == null ? "#899bad" : x.t >= c.onset && c.onset ? "#f6b96e" : "#73dfc2"}" rx="1"><title>${E(date(x.t))} · ${fmt(x.kw, 2)} kW</title></rect>`,
    )
    .join("");
  const signal = `<div class="iv-meter"><div><small>INPUT POWER</small><strong>${fmt(h.at(-1)?.kw, 2)} kW</strong></div><svg viewBox="0 0 ${Math.max(6, h.length * 6)} 51" role="img" aria-label="Power, latest ${h.length} readings">${bars}</svg></div>`;
  const hero = `<section class="iv-head">
 <div><small>${E(r.site)} &nbsp;/&nbsp; ${E(r.asset)}</small><h2>${E(r.name)}</h2><div>${spec ? E(spec.model) + " · " + E(spec.serial) : "No pump curve on file"}</div></div>
 ${signal}
 <div><small>CONDITION REVIEW</small><strong>${E(c.state)}</strong><div>${E(c.cause || c.reason)}</div></div>
 <div><small>LAST READING</small><strong>${E(date(r.latest))}</strong><div>${r.demo ? "Simulated asset" : "Site observation"}</div></div>
 </section>`;
  function checks() {
    const headings = [
      "Physical hardware validation",
      "Commercial readiness",
      "Industrial deployment readiness",
    ];
    const icons = [
      "M4 7h16v11H4z M8 4v3m4-3v3m4-3v3M8 18v3m4-3v3m4-3v3 M9 11h6v3H9z",
      "M6 3h12v18H6z M9 8h6m-6 4h6m-6 4h3",
      "M3 4h18v6H3z M3 14h18v6H3z M7 7h2m-2 10h2",
    ];
    const sample = r.examples;
    const figures = sample
      ? [
          [
            "PCB design review",
            fmt(sample.design.drc_violations) + " DRC violations",
            fmt(sample.design.unconnected) +
              " unconnected pads · fabrication pending",
          ],
          [
            "Illustrative calculation",
            fmt(sample.commercial.reduction.change_kwh) + " kWh reduction",
            fmt(sample.commercial.reduction.expected_kwh) +
              " → " +
              fmt(sample.commercial.reduction.observed_kwh) +
              " kWh · same pumped volume",
          ],
          [
            "Accelerated queue replay",
            fmt(sample.deployment.delivered) + " readings delivered",
            fmt(sample.deployment.duplicate_rows) +
              " duplicates · " +
              fmt(sample.deployment.lost_acknowledgements) +
              " lost acknowledgements",
          ],
        ]
      : [];
    const cards = tracks
      .map(([, rows], i) => {
        const n = rows.filter((x) => x.status === "Accepted").length;
        return `<section class="box iv-card"><div class="iv-title"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[i]}"/></svg><h2>${headings[i]}</h2></div>
    ${sample ? `<div class="iv-demo"><small>${E(figures[i][0])}</small><strong>${E(figures[i][1])}</strong><span>${E(figures[i][2])}</span></div>` : ""}
    <div class="iv-accepted"><strong>Field approvals</strong><span>${n} of ${rows.length}</span></div>
    <div class="iv-steps">${rows.map((x) => `<i class="${E(x.status)}"></i>`).join("")}</div>
    ${rows.map((x) => `<div class="iv-item"><span>${E(x.label)}</span>${cell(x.status)}</div>`).join("")}</section>`;
      })
      .join("");
    const first = tracks
      .flatMap(([, items]) => items)
      .find((x) => x.status !== "Accepted");
    return `<div class="iv-cards">${cards}</div>
   <section class="box iv-next"><div><small>${r.demo ? "SIMULATION ONLY" : "NEXT REVIEW"}</small><h2>${r.demo ? "Start with a measured baseline" : E(first?.label || "Review the site dossier")}</h2>
   <p>${r.demo ? "The simulation exercises the dashboard. Only independently reviewed site records count toward acceptance." : "These checks track evidence. Site engineers decide whether a machine is ready to operate."}</p></div><button data-panel="records">View register →</button></section>
   <section class="box"><h2>90-day pilot targets</h2><p>Qualified days at 99% coverage · ${r.observation.complete} / 90 · ${r.observation.missing.length ? "Awaiting " + E(r.observation.missing.join(", ")) : "Monitoring window"}</p><p>Site-wide rates require a current reviewed pilot with at least five monitored assets. Savings cover the selected machine.</p>
   ${table(
     ["Measure", "Goal", "Observed", "Assessment"],
     r.targets.map((v, i) =>
       cells([
         E(v.label),
         E(v.goal),
         v.value == null
           ? "—"
           : i === 0
             ? fmt(v.value, 2) + "%"
             : i < 4
               ? pct(v.value)
               : i === 5
                 ? cash(v.value)
                 : fmt(v.value, 3),
         cell(v.status),
       ]),
     ),
   )}</section>`;
  }
  function signals() {
    const s = c.signals || [];
    const names = {
      vibration_mg: "Vibration · mg",
      rise_c: "Temperature rise · °C",
      kw: "Input · kW",
      amps: "Current · A",
    };
    return `<div class="iv-pair"><section class="box"><h2>Sensor agreement</h2><p>${E(c.reason)}</p>
  <div class="iv-tags">${Object.entries(c.modalities || {})
    .map(([k, v]) => cell(k + " · " + (v ? "changed" : "within band")))
    .join("")}</div>
  ${lines({ "First persistent change": date(c.onset), "Model revision": c.version || "—", Drift: c.drift_assessed ? c.drift.join(", ") || "No shift" : "Need 12 matched intervals", "Peer model": c.donor?.asset || "—", "Related inspections": c.inspections?.join(", ") || "—" })}
  <h3>Channel reconstruction</h3>${table(
    ["Signal", "Measured", "Expected", "Scaled error"],
    s.map((v) =>
      cells([
        E(names[v.sensor]),
        fmt(v.observed, 3),
        fmt(v.expected, 3),
        fmt(v.residual, 2),
      ]),
    ),
  )}
  <p>Each prediction uses the other channels. Scaled error measures deviation from the learned baseline.</p></section>
  <section class="box"><div class="row"><h2>Pump passport</h2>${!spec && canEdit ? '<button id="iv-plate">Add nameplate</button>' : ""}</div>
  ${spec ? lines({ Manufacturer: spec.manufacturer, Model: spec.model, Serial: spec.serial, "Warranty until": spec.warranty_until, Source: spec.datasheet, "Rated output": fmt(spec.rated_kw, 2) + " kW", "Rated speed": fmt(spec.rated_rpm) + " rpm", "Rated supply": fmt(spec.rated_volts) + " V · " + fmt(spec.rated_amps) + " A", "Curve points": spec.curve.length }) : "<p>Register a pump and its manufacturer curve to estimate operating head.</p>"}
  <h3>Operating point</h3>${lines({ "Curve check": y?.status || "Unavailable", "Predicted head (m)": fmt(y?.head_m, 2), "Measured minus predicted (m)": fmt(y?.deviation_m, 2), "Wire to water": pct(y?.wire_to_water), "Rated current used": pct(y?.current_fraction) })}
  <p>${E(r.energy_flags.join(" · ") || "No energy flags in the latest usable data.")}</p></section></div>`;
  }
  function savings() {
    let claims = verified.filter((x) => x.kind === "savings");
    return `<section class="box"><div class="row"><h2>Matched operating windows</h2>${canEdit ? '<button class="primary" id="iv-value">Submit comparison</button>' : ""}</div><p>Equal periods before and after a repair are compared at similar speed, head, ambient temperature and load. At least 80% of each period must match. Values include energy increases and repair costs.</p>
  <div class="iv-count"><strong>${cash(r.billing.net_inr)}</strong> reviewed comparison balance · ${claims.length} comparisons</div>
  ${table(
    [
      "Intervention",
      "Coverage",
      "Expected kWh",
      "Metered kWh",
      "Cost",
      "Net",
      "Payback (months)",
    ],
    claims.map((x) => {
      const a = x.body.comparison;
      return cells([
        date(a.intervention),
        pct(a.coverage),
        fmt(a.expected_kwh),
        fmt(a.observed_kwh),
        cash(a.cost),
        cash(a.net_inr),
        fmt(a.payback_months, 2),
      ]);
    }),
  )}
  <h3>Independent meter review</h3>
  ${r.billing.reconciled?.length ? lines(Object.fromEntries(r.billing.reconciled.map((m) => ["Record #" + m.id, cash(m.net_inr) + " · lower estimate " + cash(m.lower_inr)]))) : "<p>No accepted meter reconciliation. Comparison values remain unverified by an independent meter.</p>"}
  <h3>Energy review</h3><p>${E(r.energy_flags.join(" · ") || "No outstanding energy flags.")} Potential savings are excluded from the ledger.</p></section>`;
  }
  function records() {
    return `<section class="box"><div class="row"><h2>Evidence register</h2>${canEdit ? '<button class="primary" id="iv-submit">Submit evidence</button>' : ""}</div>
  <p>Hardware records come from the host qualification command. A second reviewer must check the source and its SHA-256 digest before accepting an entry.</p>
  ${r.records.map((x) => `<details class="iv-record"><summary>${cell(x.status)} #${x.id} ${E(labels[x.kind])} · ${E(x.body.reference)}</summary><p>${E(x.body.summary)}</p>${lines({ Submitted: date(x.submitted) + " · " + x.author, Expires: date(x.expires), Reviewer: x.reviewer || "—", Comment: x.decision || "—", "SHA-256": x.digest })}<pre>${E(JSON.stringify(x.body, null, 2))}</pre>${role === "admin" && canEdit && x.status === "Pending" ? `<button data-review="${x.id}">Review record</button>` : ""}</details>`).join("") || '<p class="iv-empty">No site evidence has been submitted for this asset.</p>'}
  <h3>External orders</h3>${table(
    ["System", "Reference", "Status", "Updated"],
    r.orders.map((o) =>
      cells([E(o.provider), E(o.reference), E(o.status), date(o.updated)]),
    ),
  )}</section>`;
  }
  function submit(kind) {
    const dataFields = {
      meter: field("claim", "Accepted comparison ID", "number"),
      savings:
        field("intervention", "Intervention · UTC seconds", "number") +
        field("days", "Days per window", "number", 7) +
        field("tariff", "Tariff · INR/kWh", "number") +
        field("cost", "All intervention costs · INR", "number"),
      pilot:
        field("days", "Pilot days", "number", 90, "readonly") +
        field("missed", "Missed events", "number") +
        field("downtime_min", "Downtime in minutes", "number"),
      offline: field("days", "Days replayed", "number"),
      erp: field("item", "Delivered queue ID", "number"),
    };
    form(
      labels[kind],
      field("reference", "Document or sheet reference") +
        field("summary", "Findings or extract") +
        `<label>Original evidence · hashed locally<input id="iv-file" type="file" required></label><label>Expiry date (UTC)<input name="until" type="date" ${["calibration", "warranty"].includes(kind) ? "required" : ""}></label>` +
        (dataFields[kind] || ""),
      "Send for review",
      async (p) => {
        const file = $("iv-file").files[0];
        if (!file.size || file.size > 50 * 1024 * 1024)
          throw Error("Choose a nonempty file up to 50 MB");
        const hash = await crypto.subtle.digest(
          "SHA-256",
          await file.arrayBuffer(),
        );
        if (kind === "meter") p.document = await file.text();
        p.sha256 = Array.from(new Uint8Array(hash), (b) =>
          b.toString(16).padStart(2, "0"),
        ).join("");
        if (p.until) p.expires = Date.parse(p.until + "T23:59:59Z") / 1000;
        delete p.until;
        await api("proof", { ...p, kind, asset: r.asset });
        industryView = "records";
      },
    );
  }
  function draw() {
    $("body").innerHTML =
      `<div class="iv"><div class="iv-toolbar"><div class="iv-tabs">${Object.entries(
        tabs,
      )
        .map(
          ([k, label]) =>
            `<button data-panel="${k}" aria-pressed="${industryView === k}">${label}</button>`,
        )
        .join(
          "",
        )}</div><div class="tools">${assetSelect()}<button id="iv-download">Export JSON</button></div></div>${hero}<div id="industry-view">${{ checks, signals, savings, records }[industryView]()}</div></div>`;
    $("body")
      .querySelectorAll("[data-panel]")
      .forEach(
        (el) =>
          (el.onclick = () => {
            industryView = el.dataset.panel;
            draw();
          }),
      );
    $("iv-download").onclick = () => {
      const url = URL.createObjectURL(
          new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }),
        ),
        a = document.createElement("a");
      a.href = url;
      a.download =
        "NeuroTwin-" +
        r.asset +
        "-" +
        (r.demo ? "simulation" : "evidence") +
        ".json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
    if ($("iv-value")) $("iv-value").onclick = () => submit("savings");
    if ($("iv-submit"))
      $("iv-submit").onclick = () => {
        const choices = Object.entries(labels).filter(
          ([k]) =>
            !["instrument", "hil", "serial-test", "opc-test"].includes(k),
        );
        $("formTitle").textContent = "Evidence type";
        $("formFields").innerHTML =
          `<label>Record<select name="kind">${choices.map(([k, v]) => `<option value="${E(k)}">${E(v)}</option>`).join("")}</select></label>`;
        $("formError").textContent = "";
        $("submit").textContent = "Continue";
        $("edit").onsubmit = (e) => {
          e.preventDefault();
          const kind = new FormData(e.target).get("kind");
          $("dialog").close();
          submit(kind);
        };
        $("dialog").showModal();
      };
    if ($("iv-plate"))
      $("iv-plate").onclick = () =>
        form(
          "Manufacturer curve",
          '<label>JSON nameplate<input type="file" id="iv-spec" accept=".json" required></label>',
          "Import",
          async () =>
            api("nameplate", {
              ...JSON.parse(await $("iv-spec").files[0].text()),
              asset: r.asset,
            }),
        );
    $("body")
      .querySelectorAll("[data-review]")
      .forEach(
        (el) =>
          (el.onclick = () =>
            form(
              "Independent review",
              '<label>Decision<select name="decision"><option>Rejected</option><option>Accepted</option></select></label>' +
                field("comment", "Review note"),
              "Record decision",
              (p) =>
                api("judge", {
                  ...p,
                  asset: r.asset,
                  id: Number(el.dataset.review),
                }),
            )),
      );
  }
  draw();
}
