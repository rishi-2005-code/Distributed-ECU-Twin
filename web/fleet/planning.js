"use strict";
function download(name, content, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([content], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function planner(v) {
  const target = site || v.sites[0] || "",
    precision = v.precision;
  const values = v.shifts;
  const can = edit() && !!site;
  $("body").innerHTML = `<div class="grid two">
 <section class="box"><div class="row"><h2>Shift performance</h2>${can ? '<button id="shift">Log shift</button>' : ""}</div>
 <p>Up to 60 shifts in 30 days · availability × performance × quality</p>
 ${table(
   ["Site and line", "Ended", "Availability", "Performance", "Quality", "OEE"],
   values.map((x) =>
     cells([
       E(x.site + " / " + x.line),
       date(x.end),
       ...[x.availability, x.performance, x.quality, x.oee].map(pct),
     ]),
   ),
 )}
 </section>
 <section class="box"><div class="row"><h2>Engineering review</h2>${offline ? "" : '<button id="exportReport" class="primary">Download report</button>'}</div>
 ${lines({ "Adjudicated alerts": precision.reviewed, "Last 20 confirmed": pct(precision.recent), "Previous 20 confirmed": pct(precision.prior) })}
 <p>${precision.review ? "Confirmation rate dropped by at least 15 percentage points. Check the labels and baselines." : "Changes in alert precision use two complete groups of 20. Inspect individual baselines under Twin & copilot."}</p></section></div>
 <section class="box" id="scheduleBoard"><div class="row"><h2>Maintenance allocation</h2>${can ? '<button id="calendar">Production profile</button>' : ""}</div>
 ${
   offline
     ? "<p>Start the site or demonstration console for scheduling.</p>"
     : !site
       ? "<p>Choose one site above to plan service and log production.</p>"
       : !v.calendar
         ? "<p>An engineer must supply hourly demand for this site.</p>"
         : `<p>Next 48 hours · up to 24 priority reviews · one technician · parts constrained</p><div class="bars" aria-label="Hourly UTC production demand">${v.calendar.map((x, i) => `<div title="${i} UTC · ${x === -1 ? "Unavailable" : x + "%"}" style="height:${x === -1 ? 100 : Math.max(4, x)}%;background:${x === -1 ? "#b53c31" : "#168278"}"></div>`).join("")}</div>
 <p>00:00 to 24:00 UTC · red hours are unavailable</p>
 <form id="optPlan" class="row">${field("tech", "Technician username", "text", demo ? "operator" : "")}<button>Propose slots</button></form><div id="proposals" aria-live="polite"></div>`
 }
 </section>
 <section class="box"><div class="row"><h2>Procurement forecast</h2><button id="csvDraft">Download draft CSV</button></div>
 <p>Lead time consumption, unreserved reviews, condition risk and safety stock. No orders are sent.</p>
 ${table(
   [
     "Site",
     "Part",
     "Stock",
     "Waiting",
     "Reviews",
     "Risk units",
     "Lead days",
     "Draft quantity",
   ],
   v.spares.map((x) =>
     cells([
       E(x.site),
       E(x.sku),
       x.qty,
       x.waiting,
       x.review_units,
       fmt(x.risk_units, 3),
       x.lead,
       x.suggested ? badge("Inspect · " + x.suggested) : "0",
     ]),
   ),
 )}
 </section>`;
  $("csvDraft").onclick = () =>
    download(
      "procurement-review.csv",
      [
        "site,sku,recommended_quantity,available_stock,lead_days,estimated_arrival_utc",
        ...v.spares
          .filter((x) => x.suggested > 0)
          .map((x) =>
            [
              x.site,
              x.sku,
              x.suggested,
              x.qty,
              x.lead,
              new Date(x.earliest_arrival * 1000).toISOString(),
            ].join(","),
          ),
      ].join("\r\n"),
      "text/csv",
    );
  if (offline) return;
  $("exportReport").onclick = async () => {
    try {
      const r = await api("report", { site });
      download("engineering-review.html", r.html, "text/html;charset=utf-8");
    } catch (e) {
      flash(e.message);
    }
  };
  if (can) {
    $("shift").onclick = () =>
      form(
        "Log completed shift",
        field("line", "Line ID", "text", assets[0]?.line) +
          field(
            "end",
            "End time (UTC epoch seconds)",
            "number",
            Math.floor(Date.now() / 1000),
          ) +
          field("planned_min", "Planned minutes", "number") +
          field("run_min", "Running minutes", "number") +
          field("ideal_hourly", "Ideal output per hour", "number") +
          field("output", "Total units", "number") +
          field("accepted", "Accepted units", "number"),
        "Record shift",
        (p) => api("production", { ...p, site: target }),
      );
    $("calendar").onclick = () =>
      form(
        "Hourly production demand",
        "<p>Enter 24 whole percentages from midnight UTC. Use −1 to block maintenance during an hour.</p>" +
          field(
            "profile",
            "Demand for hours 00–23",
            "text",
            (v.calendar || []).join(","),
          ),
        "Save profile",
        (p) =>
          api("demand", {
            site: target,
            hourly: p.profile.split(",").map((k) => (k.trim() ? +k : null)),
          }),
      );
  }
  if ($("optPlan"))
    $("optPlan").onsubmit = async (e) => {
      e.preventDefault();
      const out = $("proposals");
      out.textContent = "Checking stock and available hours…";
      try {
        const p = await api("allocation", {
          site: target,
          tech: e.target.tech.value,
        });
        out.innerHTML =
          table(
            [
              "Job",
              "Machine",
              "Start",
              "End",
              "Estimated production loss",
              "Decision",
            ],
            p.assignments.map((x) =>
              cells([
                btn("job", "#" + x.job, x.job, "text"),
                E(x.asset),
                date(x.start),
                date(x.end),
                cash(x.cost),
                can && x.confirmed
                  ? `<button data-book="${x.job}">Review slot</button>`
                  : x.confirmed
                    ? "Proposed"
                    : "Inspect first",
              ]),
            ),
          ) + `<p>Deferred jobs · ${p.deferred.join(", ") || "none"}</p>`;
        out.onclick = (ev) => {
          const n = ev.target.dataset.book;
          if (n) {
            const candidate = p.assignments.find((j) => j.job === +n);
            form(
              "Book proposed maintenance",
              `<p>${E(candidate.asset)} · ${date(candidate.start)} · ${E(candidate.tech)}. This rechecks the schedule, approves the job and reserves required stock.</p>`,
              "Approve & book",
              () => api("book", { ...candidate, site: target }),
            );
          }
        };
      } catch (err) {
        out.textContent = err.message;
      }
    };
}
function securityView(v) {
  return `<section class="box"><div class="row"><h2>Site monitoring</h2>${demo ? "" : '<a href="mobile/" target="_blank" rel="noopener">Technician app ↗</a>'}</div>
 <p>Authenticated aggregate reports · expired after 15 minutes</p>
 ${table(
   [
     "Remote factory",
     "Last update",
     "Machines",
     "Urgent",
     "Offline",
     "Pending jobs",
     "Recorded kWh",
   ],
   v.peers.map((r) =>
     cells([
       E(r.site),
       r.expired ? badge("Offline") : date(r.t),
       Object.values(r.counts).reduce((a, b) => a + b, 0),
       r.expired ? "—" : r.counts.Urgent || 0,
       r.expired ? "—" : r.counts.Offline || 0,
       r.pending,
       fmt(r.kwh),
     ]),
   ),
 )}
 <h3>Security events · last 15 minutes</h3>
 ${table(
   ["Event", "Count", "Last seen", "Review"],
   v.events.map((r) =>
     cells([
       E(r.action),
       r.events,
       date(r.last),
       r.review ? badge("Inspect") : "Recorded",
     ]),
   ),
 )}</section>`;
}
function evidenceView(a) {
  return `<section class="box"><h2>Inspection evidence</h2>
 <p>Use the fleet sense command to attach a current burst, thermal grid, registered image pair or acoustic comparison.</p>
 ${(a.evidence || []).map((r) => `<details><summary>${date(r.t)} · ${E(r.kind)} · ${r.metrics.review ? "Inspect" : "Recorded"}</summary><pre>${E(JSON.stringify(r.metrics, null, 2))}</pre></details>`).join("")}
 <h3>Baseline drift</h3>
 ${a.drift ? `<p>${a.drift.samples} matched observations · ${a.drift.review.length ? "Review " + E(a.drift.review.join(", ")) : "No sustained shift flagged"}</p>${lines(a.drift.median_shift)}` : "<p>Requires 12 recent observations for the active version.</p>"}
 </section>`;
}
