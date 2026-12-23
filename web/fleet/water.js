"use strict";
// Both views consume the same sampled water circuit. Rotation is slowed for inspection.
function pumpViewer(host) {
  const T = window.Plant3,
    canvas = document.createElement("canvas");
  host.replaceChildren(canvas);
  let renderer;
  try {
    if (!T || !canvas.getContext("webgl2", { alpha: true, antialias: true }))
      throw Error();
    renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true });
  } catch {
    host.dataset.mode = "diagram";
    host.innerHTML =
      `<svg viewBox="0 0 600 285" role="img" aria-label="Motor and pump side elevation">
    <rect x="55" y="221" width="448" height="13" fill="#7894a8"/>
    <path d="M118 220V185H226V220M331 220V185H414V220" stroke="#8dacc3" stroke-width="22" fill="none"/>
    <path d="M375 146V52H553M375 146H562" stroke="#2a808f" stroke-width="38" fill="none"/>
    <path id="wt-water" d="M562 146H375V52H553" stroke="#93fbef" stroke-width="6" stroke-dasharray="21 9" fill="none"/>
    <path d="M241 146H355" stroke="#cbddea" stroke-width="20"/>
    <rect id="wt-wind" x="65" y="84" width="187" height="124" rx="20" fill="#3892c3"/>
    ` +
      Array.from(
        { length: 8 },
        (_, i) =>
          `<rect x="87" y="${99 + i * 13}" width="143" height="5" fill="#124a72" rx="2"/>`,
      ).join("") +
      `
    <circle cx="375" cy="146" r="65" fill="#176773" stroke="#78d5d0" stroke-width="6"/>
    <g id="wt-vanes">` +
      Array.from(
        { length: 8 },
        (_, i) =>
          `<path d="M375 146 Q404 138 423 166" transform="rotate(${45 * i} 375 146)" stroke="#ffb568" stroke-width="10" fill="none"/>`,
      ).join("") +
      `</g>
    <circle cx="375" cy="146" r="13" fill="#cfdfeb"/></svg>`;
    return {
      set(x) {
        $("wt-vanes").setAttribute(
          "transform",
          "rotate(" + x.rpm / 30 + " 375 146)",
        );
        $("wt-wind").setAttribute(
          "fill",
          x.case_c > 50 ? "#da8437" : "#3892c3",
        );
        $("wt-water").setAttribute(
          "stroke-width",
          Math.min(12, x.flow_m3h * 6),
        );
      },
      close() {},
      action() {},
    };
  }
  host.dataset.mode = "3d";
  const world = new T.Scene(),
    cam = new T.OrthographicCamera(-6, 6, 4, -4, 0.05, 90),
    pi = Math.PI,
    metal = 0xb5c7d6,
    rail = 0x4b677d,
    ink = 0x172b3e,
    blue = 0x197dba,
    teal = 0x169d9d,
    brass = 0xe99137,
    light = 0x78ffec;
  function group(x = 0, y = 0, z = 0) {
    const g = new T.Group();
    g.position.set(x, y, z);
    world.add(g);
    return g;
  }
  function mesh(g, c, x, y, z, parent = world, opacity = 1) {
    const m = new T.Mesh(
      g,
      new T.MeshStandardMaterial({
        color: c,
        metalness: c === metal ? 0.62 : 0.27,
        roughness: 0.42,
        transparent: opacity < 1,
        opacity,
        depthWrite: opacity === 1,
      }),
    );
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  }
  function box(w, h, d, c, x, y, z, g) {
    return mesh(new T.BoxGeometry(w, h, d), c, x, y, z, g);
  }
  function tube(r, l, c, x, y, z, axis = "x", g, opacity = 1, n = 40) {
    const m = mesh(new T.CylinderGeometry(r, r, l, n), c, x, y, z, g, opacity);
    if (axis === "x") m.rotation.z = -pi / 2;
    if (axis === "z") m.rotation.x = pi / 2;
    return m;
  }
  function ring(r, b, c, x, y, z, axis = "x", g) {
    const m = mesh(new T.TorusGeometry(r, b, 10, 52), c, x, y, z, g);
    if (axis === "x") m.rotation.y = pi / 2;
    if (axis === "y") m.rotation.x = pi / 2;
    return m;
  }
  function bolts(x, y, r, n, g) {
    for (let i = 0; i < n; i++) {
      const a = (i * 2 * pi) / n;
      tube(
        0.049,
        0.073,
        metal,
        x,
        y + r * Math.cos(a),
        r * Math.sin(a),
        "x",
        g,
        1,
        6,
      );
    }
  }
  const grid = new T.GridHelper(34, 50, 0x26455c, 0x1c394e);
  grid.position.y = -0.03;
  world.add(grid);
  for (const [x, y, z, c, v] of [
    [2, 9, 5, 0xfff5df, 2.4],
    [-4, 3, -5, 0x9fcaff, 3.2],
    [6, 3, -1, 0xaeffff, 1.55],
  ]) {
    const l = new T.DirectionalLight(c, v);
    l.position.set(x, y, z);
    world.add(l);
  }
  world.add(new T.HemisphereLight(0xf5fbff, 0x58768c, 1.55));
  const h = 1.39;
  // Twin skid, removable foot plates, motor cooling jacket and terminal box.
  for (let z of [-0.83, 0.83]) {
    box(7.3, 0.18, 0.18, rail, -0.5, 0.18, z);
    for (let x of [-3.72, -2.05, 0.3, 2.58]) {
      tube(0.14, 0.13, ink, x, 0.07, z, "y");
      tube(0.068, 0.09, metal, x, 0.309, z, "y", world, 1, 6);
    }
  }
  for (let x of [-2.99, -1.25, 0.52, 1.82]) {
    box(0.5, 0.14, 1.77, metal, x, 0.336, 0);
    box(0.36, 0.38, 1.15, rail, x, 0.548, 0);
    for (let z of [-0.72, 0.72])
      tube(0.06, 0.065, ink, x, 0.43, z, "y", world, 1, 6);
  }
  const heat = [],
    motor = group(-2.12, h, 0);
  heat.push(tube(0.833, 2.84, blue, 0, 0, 0, "x", motor));
  for (let i = 0; i < 28; i++) {
    let a = (i * pi) / 14,
      m = box(
        2.22,
        0.102,
        0.051,
        0x4497cf,
        0,
        0.871 * Math.cos(a),
        0.871 * Math.sin(a),
        motor,
      );
    m.rotation.x = a;
    heat.push(m);
  }
  for (let d of [-1, 1]) {
    tube(0.912, 0.18, rail, 1.27 * d, 0, 0, "x", motor);
    ring(0.77, 0.026, metal, 1.373 * d, 0, 0, "x", motor);
  }
  tube(0.81, 0.39, 0x225075, -1.57, 0, 0, "x", motor);
  for (let i = 0; i < 4; i++)
    ring(0.8, 0.021, 0x77a1bd, -1.43 - 0.09 * i, 0, 0, "x", motor);
  bolts(1.43, 0, 0.72, 10, motor);
  box(0.85, 0.45, 0.74, 0x23577e, -0.14, 1.01, 0, motor);
  box(0.91, 0.07, 0.82, metal, -0.14, 1.245, 0, motor);
  for (const x of [-0.48, 0.2])
    for (const z of [-0.28, 0.28])
      tube(0.04, 0.04, ink, x, 1.3, z, "y", motor, 1, 6);
  box(0.73, 0.35, 0.048, metal, -0.55, 0.03, 0.92, motor);
  for (let i = 0; i < 4; i++)
    box(
      i === 0 ? 0.56 : 0.38,
      0.026,
      0.01,
      rail,
      -0.58,
      0.14 - 0.07 * i,
      0.948,
      motor,
    );
  const coupling = group(-0.145, h, 0);
  tube(0.143, 1.45, metal, 0, 0, 0, "x", coupling);
  for (let d of [-1, 1])
    tube(0.325, 0.28, brass, 0.171 * d, 0, 0, "x", coupling);
  tube(0.34, 0.085, ink, 0, 0, 0, "x", coupling);
  for (let i = 0; i < 6; i++)
    box(
      0.59,
      0.06,
      0.06,
      ink,
      0,
      0.31 * Math.cos((i * pi) / 3),
      0.31 * Math.sin((i * pi) / 3),
      coupling,
    );
  // Flanged housing, impeller and volute. Cover, inlet and rotor can separate.
  tube(0.49, 0.83, teal, 0.733, h, 0);
  tube(0.991, 0.54, 0x156375, 1.22, h, 0);
  tube(1.065, 0.15, teal, 1.45, h, 0);
  tube(0.82, 0.069, ink, 1.54, h, 0);
  bolts(1.55, h, 0.957, 16);
  const imp = group(1.63, h, 0);
  tube(0.752, 0.055, 0xb6602e, 0, 0, 0, "x", imp);
  ring(0.736, 0.035, brass, 0.052, 0, 0, "x", imp);
  for (let i = 0; i < 9; i++) {
    const a = (2 * i * pi) / 9;
    for (let j = 0; j < 4; j++) {
      const angle = a + 0.09 * j,
        r = 0.205 + j * 0.142;
      const m = box(
        0.144,
        0.18,
        0.057,
        0xffb457,
        0.081,
        r * Math.cos(angle),
        r * Math.sin(angle),
        imp,
      );
      m.rotation.x = angle + 0.24;
    }
  }
  tube(0.19, 0.35, metal, 0.103, 0, 0, "x", imp);
  tube(0.115, 0.06, rail, 0.29, 0, 0, "x", imp, 1, 6);
  const cover = group(2, h, 0);
  tube(0.82, 0.17, teal, 0, 0, 0, "x", cover, 0.21);
  ring(0.813, 0.05, 0x4ccaca, 0.06, 0, 0, "x", cover);
  tube(0.453, 0.32, teal, 0.18, 0, 0, "x", cover, 0.5);
  const suction = group(2.31, h, 0),
    discharge = group(1.17, 2.01, 0);
  function pipe(g, vertical) {
    function part(r, len, c, t, opacity = 1) {
      tube(
        r,
        len,
        c,
        vertical ? 0 : t,
        vertical ? t : 0,
        0,
        vertical ? "y" : "x",
        g,
        opacity,
      );
    }
    part(0.27, 1.63, 0x56e0e4, 0.81, 0.26);
    for (let t of [0.12, 0.27, 1.545]) {
      part(0.44, 0.101, teal, t);
      part(0.338, 0.049, metal, t + 0.068);
      if (!vertical) bolts(t + 0.072, 0, 0.384, 8, g);
      else
        for (let j = 0; j < 8; j++)
          tube(
            0.044,
            0.06,
            metal,
            0.384 * Math.cos((pi * j) / 4),
            t + 0.07,
            0.384 * Math.sin((pi * j) / 4),
            "y",
            g,
            1,
            6,
          );
    }
    part(0.27, 0.1, ink, 1.603);
    part(0.205, 0.031, 0x246373, 1.656);
  }
  pipe(suction, false);
  pipe(discharge, true);
  // Gauge dial and needle face the operator.
  tube(0.049, 0.67, metal, 1.17, 3.12, 0.45, "z");
  tube(0.309, 0.13, metal, 1.17, 3.12, 0.76, "z");
  tube(0.269, 0.021, 0xf2f0e5, 1.17, 3.12, 0.84, "z");
  for (let j = 0; j < 11; j++) {
    let a = (j - 5) * 0.395;
    const m = box(
      0.013,
      0.056,
      0.018,
      ink,
      1.17 - 0.21 * Math.sin(a),
      3.12 + 0.21 * Math.cos(a),
      0.867,
    );
    m.rotation.z = a;
  }
  const needle = group(1.17, 3.12, 0.887);
  box(0.024, 0.195, 0.02, 0xd23a34, 0, 0.073, 0, needle);
  const beads = [];
  for (let i = 0; i < 12; i++) {
    const m = mesh(
      new T.SphereGeometry(0.076, 10, 8),
      light,
      0,
      0,
      0,
      i < 6 ? suction : discharge,
    );
    m.material.emissive.setHex(0x249584);
    beads.push(m);
  }
  let yaw = 0.61,
    pitch = 0.35,
    zoom = 1,
    drag = null,
    frame = 0,
    closed = false,
    split = false,
    paused = matchMedia("(prefers-reduced-motion: reduce)").matches,
    angle = 0,
    phase = 0,
    prev = 0,
    slow = 0,
    point = { rpm: 0, head_m: 0, flow_m3h: 0, case_c: 25 },
    dirty = true;
  function resize() {
    let w = host.clientWidth,
      h = host.clientHeight;
    if (!w || !h) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, slow >= 3 ? 0.8 : 1.6));
    renderer.setSize(w, h, false);
    let half = (Math.max(2.86, (5 * h) / w) * (split ? 1.19 : 1)) / zoom;
    cam.left = (-half * w) / h;
    cam.right = -cam.left;
    cam.top = half;
    cam.bottom = -half;
    cam.updateProjectionMatrix();
    dirty = true;
  }
  function pose() {
    const r = 16 * Math.cos(pitch);
    cam.position.set(
      r * Math.sin(yaw),
      1.57 + 16 * Math.sin(pitch),
      r * Math.cos(yaw),
    );
    cam.lookAt(split ? 0.55 : 0, 1.57, 0);
    dirty = true;
  }
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    drag = [e.clientX, e.clientY];
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    yaw -= (e.clientX - drag[0]) * 0.009;
    pitch = Math.max(
      0.06,
      Math.min(1.42, pitch + (e.clientY - drag[1]) * 0.008),
    );
    drag = [e.clientX, e.clientY];
    pose();
  };
  canvas.onlostpointercapture = () => (drag = null);
  const ro = new ResizeObserver(resize);
  ro.observe(host);
  resize();
  pose();
  function draw(t) {
    if (closed) return;
    frame = requestAnimationFrame(draw);
    if (
      (!dirty && (paused || t - prev < (slow >= 3 ? 130 : 38))) ||
      document.hidden
    )
      return;
    if (!dirty && slow < 3 && t - prev > 95 && ++slow === 3) resize();
    const dt = Math.min(0.2, (t - prev) / 1000);
    prev = t;
    if (!paused) {
      angle -= dt * point.rpm * 0.00146;
      phase = (phase + dt * point.flow_m3h * 0.52) % 1;
    }
    imp.rotation.x = coupling.rotation.x = angle;
    for (let i = 0; i < 12; i++) {
      let u = (phase + (i % 6) / 6) % 1;
      beads[i].position.set(
        i < 6 ? 1.53 - u * 1.21 : 0,
        i < 6 ? 0 : 0.32 + 1.21 * u,
        0,
      );
    }
    renderer.render(world, cam);
    dirty = false;
  }
  frame = requestAnimationFrame(draw);
  return {
    set(x) {
      point = x;
      needle.rotation.z = 1.97 - Math.min(1, x.head_m / 10) * 3.94;
      for (const m of heat)
        m.material.color
          .setHex(m === heat[0] ? blue : 0x4497cf)
          .lerp(
            new T.Color(0xf2772e),
            Math.min(1, Math.max(0, (x.case_c - 43) / 21)),
          );
      dirty = true;
    },
    action(k) {
      if (k === "home") {
        yaw = 0.61;
        pitch = 0.35;
        zoom = 1;
        split = false;
      }
      if (k === "rotate") yaw += pi * 0.25;
      if (k === "plus" || k === "minus")
        zoom = Math.min(
          2.2,
          Math.max(0.68, zoom * (k === "plus" ? 1.22 : 1 / 1.22)),
        );
      if (k === "split") split = !split;
      if (k === "spin") paused = !paused;
      imp.position.x = split ? 2.23 : 1.63;
      cover.position.x = split ? 3.15 : 2;
      suction.position.x = split ? 3.67 : 2.31;
      motor.position.x = split ? -2.53 : -2.12;
      resize();
      pose();
      return { paused, split };
    },
    close() {
      closed = true;
      cancelAnimationFrame(frame);
      ro.disconnect();
      world.traverse((m) => {
        m.geometry?.dispose();
        m.material?.dispose();
      });
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}

function pumpDesk(pack) {
  let viewer = null,
    timer = null,
    mode = "Restriction",
    speed = 100,
    pos = 60,
    proposal = null;
  const training = pack.exercises.length > 0,
    owner = !demo && role === "admin",
    author = !demo && edit();
  const panel = (title, body) =>
    `<section class="box"><h2>${E(title)}</h2>${body}</section>`;
  const button = (k, t) =>
    `<button type="button" data-wt="${k}">${E(t)}</button>`;
  const sections = [
    "Machine",
    "Diagnosis & life",
    "Maintenance",
    "Field trial",
    "Access",
  ];
  const unit = (name, value, u) =>
    `<div><span>${E(name)}</span><strong>${E(value)} <i>${E(u)}</i></strong></div>`;
  const close = () => {
    clearInterval(timer);
    timer = null;
    viewer?.close();
    viewer = null;
  };
  const item = () =>
    pack.exercises.find((v) => v.mode === mode && v.speed === speed);
  const result = () => (training ? item().result : pack.latest?.result);
  const track = () => (training ? item().trace : [result().measurement]);
  const help = (t) => `<p>${E(t)}</p>`;
  const control = (label, k, values, v) =>
    `<label>${label}<select id="wt-${k}">${opts(values, v)}</select></label>`;
  const current = () => (training ? mode : "Imported study");
  const assetKey = selected;
  const nav = document.querySelector('nav [data-tab="water"]');
  const keepActiveVisible = new ResizeObserver(() => {
    if (nav.getAttribute("aria-selected") === "true") {
      const strip = nav.parentElement;
      strip.scrollLeft =
        nav.offsetLeft -
        strip.offsetLeft -
        (strip.clientWidth - nav.offsetWidth) / 2;
    }
  });

  const jsonBox = (id, title, value) =>
    `<label>${E(title)}<textarea id="wt-${id}" rows="8" spellcheck="false">${E(JSON.stringify(value, null, 2))}</textarea></label>`;
  const none = () =>
    panel(
      "No pump study",
      help(
        "Select an asset and attach a bench study. This view stays empty until a study is available.",
      ),
    );
  $("body").innerHTML =
    `<div class="wt"><div class="wt-top"><div role="group" aria-label="Pump workspace">${sections.map((s, i) => button("page" + i, s)).join("")}</div>${training ? '<span class="wt-id">P1 &nbsp; / &nbsp; WATER LOOP</span>' : assetSelect()}</div><div id="wt-main"></div></div>`;
  function findings(r) {
    const a = r.diagnosis;
    return `<div class="wt-flag" data-state="${E(a.state)}">${E(a.state)} · ${E(a.hypotheses.map((h) => h.name).join(" + ") || a.reason || (a.state === "Matched" ? "Matched running point" : "Check reference"))}</div>
  ${a.hypotheses.map((h) => help(h.inspect)).join("")}
  <div class="wt-tags">${a.signals.map((k) => `<span>${E(k)}</span>`).join("")}</div>`;
  }
  function machine() {
    if (!result()) return none();
    const playback = training
      ? `<div class="wt-time">${button("play", "Replay")}<input aria-label="Simulation time" type="range" id="wt-time" min="0" max="60" value="${pos}"><output id="wt-clock"></output></div>`
      : "";
    return `<div class="wt-grid"><div class="wt-stage"><div class="wt-hud"><span id="wt-caption"></span><span id="wt-view-label"></span></div>
   <div id="wt-scene" aria-label="Motor, coupling and centrifugal pump"></div>
   <div class="wt-bar" id="wt-camera">${button("home", "Reset") + button("rotate", "Rotate") + button("minus", "−") + button("plus", "+") + button("split", "Explode") + button("spin", "Pause shaft")}</div>
   ${playback}<div class="wt-values" id="wt-values"></div></div>
   <section class="box wt-side">
   <small>${training ? "EXPERIMENT" : "UNVERIFIED IMPORT"}</small><h2>Operating point</h2>
   ${training ? control("Condition", "mode", [...new Set(pack.exercises.map((x) => x.mode))], mode) + control("Drive speed · % rated", "speed", [70, 85, 100], speed) : help(pack.latest.reference + " · " + date(pack.latest.t))}
   <div id="wt-compare"></div>
   <div id="wt-summary"></div>
   <div class="wt-next">${button("page1", "View diagnosis & life →")}</div></section></div>
   <div class="wt-cards" id="wt-extra"></div>`;
  }
  function spark(trace, k, color) {
    const a = trace.map((x) => x[k]),
      lo = Math.min(...a),
      hi = Math.max(...a),
      span = hi - lo || 1;
    return `<svg viewBox="0 0 280 47" preserveAspectRatio="none" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="2.3" vector-effect="non-scaling-stroke" points="${a.map((v, i) => [(280 * i) / (a.length - 1), 42 - (36 * (v - lo)) / span].join(",")).join(" ")}"/><line x1="${(pos * 280) / 60}" x2="${(pos * 280) / 60}" y1="0" y2="46" stroke="#698aa1" stroke-dasharray="3 2"/></svg>`;
  }
  function tick() {
    const rows = track(),
      x = rows[training ? pos : 0];
    viewer.set(x);
    $("wt-caption").textContent = current() + "  /  " + fmt(x.rpm, 0) + " rpm";
    if (training) {
      $("wt-time").value = pos;
      $("wt-clock").textContent = fmt(x.seconds / 60) + " / 30 min";
    }
    $("wt-values").innerHTML =
      unit("Water flow", fmt(x.flow_m3h, 3), "m³/h") +
      unit("Head", fmt(x.head_m, 2), "m") +
      unit("Input", fmt(1000 * x.kw, 2), "W") +
      unit("Case", fmt(x.case_c), "°C");
    $("wt-extra").innerHTML = (
      training
        ? [
            ["Shaft torque", "torque_nm", "N·m", "#386da9"],
            ["Hydraulic power", "hydraulic_w", "W", "#007d70"],
            ["Case temperature", "case_c", "°C", "#bf6426"],
            ["Vibration", "vibration_mg", "mg", "#88408d"],
          ]
        : [["Vibration", "vibration_mg", "mg", "#88408d"]]
    )
      .map(
        ([title, k, u, color]) =>
          `<div class="box">${unit(title, fmt(x[k], k === "torque_nm" ? 3 : 1), u)}${training ? spark(rows, k, color) : ""}</div>`,
      )
      .join("");
  }
  function summary() {
    const r = result(),
      s = r.sensorless,
      x = r.measurement;
    $("wt-summary").innerHTML =
      `<h3>${training ? "At 30 minutes" : "Study result"}</h3>${findings(r)}`;
    const width = (q) =>
      Math.min(
        100,
        (100 * q) / Math.max(0.001, x.flow_m3h, s.estimated_m3h || 0),
      );
    $("wt-compare").innerHTML =
      `<h3>Flow comparison · m³/h</h3>` +
      [
        ["Reference", x.flow_m3h],
        ["Drive only", s.estimated_m3h],
      ]
        .map(
          ([k, v]) =>
            `<div class="row"><span>${k}</span><b>${fmt(v, 3)}</b></div><div class="wt-meter"><div style="width:${width(v || 0)}%"></div></div>`,
        )
        .join("") +
      help(
        (training ? "Final sample · " : "") +
          s.status +
          (s.reason ? " · " + s.reason : ""),
      ) +
      (Math.abs(s.measured_difference_m3h) > Math.max(0.01, 0.15 * x.flow_m3h)
        ? help(
            "Drive and reference disagree. Check for drag or a changed circuit.",
          )
        : "");
  }
  function measured() {
    const r = pack.measured;
    if (!training || !r) return "";
    return panel(
      "Measured comparison · UCI 447",
      help(
        fmt(r.cycles, 0) +
          " measured cycles on one oil hydraulic rig. Each test held out a cooler condition.",
      ) +
        lines({
          "Leakage macro F1 · power": fmt(r.leakage_macro_f1.power, 3),
          "Leakage macro F1 · five sensors": fmt(
            r.leakage_macro_f1.combined,
            3,
          ),
          "Power-only flow error": fmt(r.power_flow_mae_lpm, 3) + " L/min",
          "Median baseline error": fmt(r.median_flow_mae_lpm, 3) + " L/min",
        }) +
        help(
          "Power alone was a poor leakage classifier. These results apply to that rig only. P1 and the lifetime model need their own validation.",
        ),
    );
  }
  function diagnosis() {
    const u = result();
    if (!u) return none();
    const d = u.diagnosis,
      s = u.sensorless,
      l = u.life;
    const h = (z) => (z == null ? "Beyond horizon" : fmt(z, 0) + " h");
    return `<div class="wt-pair">${panel(current(), findings(u) + lines({ "Hydraulic efficiency": d.efficiency_pct == null ? "—" : fmt(d.efficiency_pct, 2) + "%", Input: fmt(u.measurement.kw * 1000, 2) + " W", Vibration: fmt(u.measurement.vibration_mg) + " mg", Case: fmt(u.measurement.case_c) + " °C" }) + help("Check matched speed, fluid and system resistance. A hypothesis requires inspection."))}
   ${panel("Drive-only estimate", lines({ "Load screen": s.status, "Estimated flow": s.estimated_m3h != null ? fmt(s.estimated_m3h, 3) + " m³/h" : "Withheld", "Power tolerance": s.power_bounds_m3h?.map((x) => fmt(x, 3)).join(" – ") || "—", "vs. flow meter": s.measured_difference_m3h != null ? fmt(s.measured_difference_m3h, 3) + " m³/h" : "—" }) + help(s.reason || "Only speed and power enter the inverse curve. Drag and a changed hydraulic circuit can give similar readings."))}
   ${panel("Competing life limits", l ? lines({ "Nominal remaining": h(l.hours), "First limit": l.limiting, "Bearing damage": pct(l.damage.bearing), "Winding damage": pct(l.damage.winding), Horizon: h(l.horizon_h) }) + help("Equivalent load and thermal ageing under repeating duty. Excludes hydraulic failure modes.") : help("No load and winding duty history supplied."))}
   ${panel("Parameter sensitivity", l ? lines({ "5th percentile": h(l.sensitivity_h[0]), Median: h(l.sensitivity_h[1]), "95th percentile": h(l.sensitivity_h[2]), "Beyond horizon": pct(l.beyond_fraction) }) + help("2,000 parameter draws. This is an engineering sensitivity range. Field coverage is unknown.") : help("Life sensitivity unavailable."))}${measured()}</div>`;
  }
  function assignments(plan) {
    return `<h3>${cash(plan.spend_inr)} planned spend</h3>${table(
      ["Job", "Asset", "Crew", "Start", "Part", "Cost"],
      [...plan.assignments]
        .sort((a, b) => a.start - b.start)
        .map((j) =>
          cells([
            j.job,
            E(j.asset),
            E(j.tech),
            E(date(j.start)),
            E(j.part || "—"),
            cash(j.cost_inr),
          ]),
        ),
    )}
    ${plan.unassigned.map((x) => help("Job " + x.job + " · " + x.reason)).join("")}`;
  }
  function planning() {
    const t = (Math.floor(Date.now() / 86400000) + 1) * 86400 + 7200;
    const a = data.assets.find((v) => v.id === assetKey);
    const defaults = {
      site: a?.site || "",
      budget_inr: 5000,
      shifts: [
        {
          start: t,
          end: t + 7200,
          capacity: 1,
          crew: [{ tech: "", families: [a?.family || ""] }],
        },
      ],
    };
    return `<div class="wt-pair">${panel(training ? "Training schedule" : "Maintenance windows", help("Choose confirmed inspections within the repair budget. Each line and crew member can take one job per window. Keep reserve stock intact.") + (training ? help("This example assigns four training orders across two windows. One order awaits inspection. Two of the three seals may be used.") : jsonBox("request", "Budget and shutdown windows · Unix seconds", defaults) + button("solve", "Optimize schedule")))}
  ${panel("Proposed assignments", `<div id="wt-proposal">${training ? assignments(pack.plan) : help("A proposal reserves no stock until an engineer approves it.")}</div>` + (!training && author ? '<button data-wt="book" hidden class="primary">Approve & reserve parts</button>' : ""))}</div>`;
  }

  function pilotPage() {
    const r = pack.trial,
      v = pack.evaluator;
    return `<div class="wt-pair">${panel(
      "P1 acquisition",
      help("Motor and pump bench · 10 Hz · six conditioned DC channels") +
        lines({
          "J4 / J5": "Speed and input power",
          "J6 / J7": "Differential head and flow",
          "J8 / J9": "Vibration RMS and case temperature",
          "Reference check": "Stopped + two loaded duties",
        }) +
        help(
          "Use water qualify and water from-bench on the recorder host. Only qualified running windows can be converted by that command.",
        ) +
        (author && assetKey
          ? '<label>Imported study JSON<input id="wt-file" type="file" accept=".json"></label><label>Reference<input id="wt-ref" maxlength="180"></label>' +
            button("import", "Attach study")
          : help(
              "Bench hardware and independent reference records are required.",
            )),
    )}
   ${panel("Independent observation", r ? lines({ "P1 bench": pack.bench?.status || "No reviewed capture", "Eligible days": r.complete + " / 90", Prerequisites: r.missing.join(", ") || "Recorded", Evaluator: v?.organisation || "Unassigned", Signature: v?.receipt ? "Verified against current records" : "No current receipt" }) + help("Register a separately controlled Ed25519 public key before observations begin. Review prerequisites under Readiness.") : help("No trial data in training mode. A trial requires an enrolled site and an independent evaluator."))}
   ${
     owner && assetKey
       ? panel(
           "Evaluator enrollment",
           v
             ? help(v.organisation + " is enrolled for " + assetKey)
             : help(
                 "Enrollment fixes the identity for this asset. Confirm the key with the evaluator first.",
               ) +
                 jsonBox("enroll", "Evaluator and raw hex public key", {
                   organisation: "",
                   public: "",
                 }) +
                 button("pin", "Enroll evaluator"),
         ) +
         panel(
           "External review",
           help(
             "Export the accepted observation record for independent inspection. The evaluator can sign it using water attest. Keep their private key outside the site.",
           ) +
             button("export", "Export review packet") +
             jsonBox("opinion", "Signed opinion", {}) +
             button("accept", "Verify & record"),
         )
       : ""
   }
   </div>`;
  }
  function accessPage() {
    const a = data.assets.find((v) => v.id === assetKey);
    const dev = pack.devices.find((v) => v.asset === assetKey);
    const expiry = Math.floor(Date.now() / 1000) + 30 * 86400;
    const grant = {
      site: a?.site || "",
      client: "",
      expires: expiry,
      assets: [{ asset: assetKey, external: "" }],
    };
    return `<div class="wt-pair">${panel(
      "Recorder policy",
      help(
        "Quarantine blocks telemetry and firmware downloads. An independent administrator must clear the hold.",
      ) +
        table(
          ["Device", "Release", "State", "Renew by"],
          pack.devices.map((v) =>
            cells([E(v.id), v.version, E(v.state), E(date(v.expires))]),
          ),
        ) +
        (author && dev
          ? jsonBox("policy", "Selected device · UTC expiry", {
              floor: dev.floor ?? dev.version,
              expires: expiry,
              reason: "",
            }) +
            (owner ? button("device_policy", "Apply minimum & expiry") : "") +
            (dev.held
              ? owner
                ? button("clear_device", "Clear quarantine")
                : ""
              : button("quarantine", "Quarantine"))
          : help(
              training
                ? "Training mode has no paired devices."
                : "Select a paired asset to manage it.",
            )),
    )}
   ${panel(
     "OEM connections",
     help(
       "Read-only equipment status by external ID. Grants require an isolated tenant with an active agreement. Reissuing a client token replaces its previous access.",
     ) +
       table(
         ["Client", "Site", "Status"],
         pack.clients.map((v) =>
           cells([
             E(v.client),
             E(v.site),
             v.revoked ? "Revoked" : E(date(v.expires)),
           ]),
         ),
       ) +
       (owner && assetKey
         ? jsonBox("grant", "Scope · expiry in Unix seconds", grant) +
           button("issue", "Issue or rotate token") +
           button("revoke", "Revoke client") +
           '<output id="wt-secret"></output>'
         : help("Administrators manage client grants in a site workspace.")),
   )}</div>`;
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    if ($("wt-time"))
      document.querySelector('[data-wt="play"]').textContent = "Replay";
  }
  function page(index) {
    close();
    proposal = null;
    document
      .querySelectorAll(".wt-top button")
      .forEach((b, i) => b.setAttribute("aria-pressed", i === index));
    $("wt-main").innerHTML = [
      machine,
      diagnosis,
      planning,
      pilotPage,
      accessPage,
    ][index]();
    if (index || !result()) return;
    viewer = pumpViewer($("wt-scene"));
    const flat = $("wt-scene").dataset.mode === "diagram";
    $("wt-camera").hidden = flat;
    $("wt-view-label").textContent = flat
      ? "2D elevation"
      : "3D  /  Drag to orbit";
    if (!flat)
      document.querySelector('[data-wt="spin"]').textContent = viewer.action(
        "home",
      ).paused
        ? "Spin shaft"
        : "Pause shaft";
    tick();
    summary();
    if (training) {
      $("wt-time").oninput = (e) => {
        stop();
        pos = Number(e.target.value);
        tick();
      };
      $("wt-mode").onchange = $("wt-speed").onchange = () => {
        stop();
        mode = $("wt-mode").value;
        speed = Number($("wt-speed").value);
        pos = 60;
        tick();
        summary();
      };
    }
  }
  const read = (k) => JSON.parse($("wt-" + k).value);
  async function operate(k, b) {
    if (k.startsWith("page")) {
      page(+k.slice(4));
      return;
    }
    if (k === "play") {
      if (timer) {
        stop();
        return;
      }
      if (pos === 60) pos = 0;
      tick();
      b.textContent = "Pause";
      timer = setInterval(() => {
        pos++;
        tick();
        if (pos >= 60) stop();
      }, 185);
      return;
    }
    if (viewer) {
      const s = viewer.action(k);
      if (!s) return;
      document.querySelector('[data-wt="split"]').textContent = s.split
        ? "Assemble"
        : "Explode";
      document.querySelector('[data-wt="spin"]').textContent = s.paused
        ? "Spin shaft"
        : "Pause shaft";
      return;
    }
    if (training) return;
    const scope = { asset: assetKey };
    if (k === "solve") {
      const request = read("request"),
        r = await api("water_plan", { request });
      if (!b.isConnected) return;
      proposal = { request, digest: r.digest };
      $("wt-proposal").innerHTML = assignments(r);
      const book = document.querySelector('[data-wt="book"]');
      if (book) book.hidden = !r.assignments.length;
      return;
    }
    if (k === "book") {
      if (
        !proposal ||
        JSON.stringify(proposal.request) !== JSON.stringify(read("request"))
      )
        throw Error("Recompute after editing");
      await api("book_plan", proposal);
    }
    if (k === "import") {
      const f = $("wt-file").files[0];
      if (!f || f.size > 490000)
        throw Error("Choose a JSON study under 490 kB");
      const reference = $("wt-ref").value,
        input = JSON.parse(await f.text());
      if (!input.pump_twin) throw Error("Missing pump_twin");
      await api("attach_study", { ...scope, reference, input });
    }
    if (k === "pin")
      await api("enroll_evaluator", { ...read("enroll"), ...scope });
    if (k === "accept")
      await api("accept_opinion", { opinion: read("opinion"), ...scope });
    if (k === "export") {
      const d = await api("review_packet", scope);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }),
      );
      link.download = assetKey + "-review.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1500);
      return;
    }
    if (["quarantine", "clear_device", "device_policy"].includes(k))
      await api(k, {
        ...read("policy"),
        ...scope,
        device: pack.devices.find((v) => v.asset === assetKey).id,
      });
    if (k === "issue") {
      const r = await api("oem_grant", read("grant"));
      if (b.isConnected)
        $("wt-secret").textContent =
          "Copy once to the OEM credential store. " + r.token;
      return;
    }
    if (k === "revoke")
      await api("oem_revoke", { client: read("grant").client });
    flash("Recorded in site history");
    await render(true);
  }
  $("body").querySelector(".wt").onclick = async (e) => {
    const b = e.target.closest("[data-wt]");
    if (!b) return;
    b.disabled = true;
    try {
      await operate(b.dataset.wt, b);
    } catch (err) {
      flash(err.message);
    } finally {
      b.disabled = false;
    }
  };
  page(0);
  keepActiveVisible.observe(nav.parentElement);
  return {
    close() {
      keepActiveVisible.disconnect();
      close();
    },
  };
}
