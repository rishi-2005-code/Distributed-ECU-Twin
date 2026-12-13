// Orthographic 3D projection. Asset centres are a schematic, not surveyed locations.
function factory(canvas, assets, selected, onSelect) {
  const ctx = canvas.getContext("2d");
  let yaw = -0.36,
    pitch = 0.69,
    zoom = 1,
    drag = null,
    clicks = [],
    dirty = false;
  const C = {
    Normal: "#0b8973",
    Inspect: "#e39727",
    Urgent: "#d43e39",
    "Check sensor": "#447aca",
  };
  const cols = Math.max(1, Math.ceil(Math.sqrt(assets.length * 1.65))),
    rows = Math.ceil(assets.length / cols);
  const xsize = cols * 3.3,
    ysize = rows * 3.15;
  function draw() {
    dirty = false;
    if (!canvas.isConnected) return;
    const w = canvas.clientWidth,
      h = canvas.clientHeight,
      dpr = Math.min(2, devicePixelRatio || 1);
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx.scale(dpr, dpr);
    const cy = Math.cos(yaw),
      sy = Math.sin(yaw),
      sp = Math.sin(pitch),
      cp = Math.cos(pitch);
    const scale =
      zoom *
      Math.min(
        (w - 26) / (xsize * Math.abs(cy) + ysize * Math.abs(sy)),
        (h - 33) /
          (sp * (xsize * Math.abs(sy) + ysize * Math.abs(cy)) + 2 * cp),
      );
    const project = ([x, y, z]) => [
      w / 2 + (x * cy - y * sy) * scale,
      h * 0.53 + ((x * sy + y * cy) * sp - z * cp) * scale,
      (x * sy + y * cy) * cp + z * sp,
    ];
    function polygon(points, c, edge) {
      ctx.beginPath();
      points.forEach((p) => {
        const [x, y] = project(p);
        ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.fillStyle = c;
      ctx.fill();
      if (edge) {
        ctx.strokeStyle = edge;
        ctx.lineWidth = 0.7;
        ctx.stroke();
      }
    }
    const faces = [];
    function face(pts, color) {
      faces.push([
        pts.reduce((s, p) => s + project(p)[2], 0) / pts.length,
        pts,
        color,
      ]);
    }
    function block(x, y, z, a, b, d, colors) {
      const v = [
        [x, y, z],
        [x + a, y, z],
        [x + a, y + b, z],
        [x, y + b, z],
      ];
      const u = v.map(([i, j, k]) => [i, j, k + d]);
      face(u, colors[0]);
      for (let i = 0; i < 4; i++) {
        const j = (i + 1) % 4;
        face([v[i], v[j], u[j], u[i]], colors[1 + (i % 2)]);
      }
    }
    function drum(x, y, z, r, length, c) {
      const ring = (t) =>
        Array.from({ length: 14 }, (_, i) => [
          t,
          y + r * Math.cos((i * Math.PI) / 7),
          z + r * Math.sin((i * Math.PI) / 7),
        ]);
      const a = ring(x),
        b = ring(x + length);
      face(a, c[2]);
      face(b, c[2]);
      a.forEach((p, i) => {
        let j = (i + 1) % 14;
        face(
          [p, b[i], b[j], a[j]],
          c[Math.sin(((i + 0.5) * Math.PI) / 7) > 0.4 ? 0 : 1],
        );
      });
    }
    clicks = [];
    let labels = [];
    const dark = ["#52738a", "#335366", "#253f55"],
      metal = ["#aac0cd", "#809bad", "#69879a"];
    for (let i = 0; i < cols * rows; i++) {
      const x = ((i % cols) - (cols - 1) / 2) * 3.3,
        y = (Math.floor(i / cols) - (rows - 1) / 2) * 3.15;
      const a = assets[i],
        chosen = a?.id === selected;
      polygon(
        [
          [x - 1.65, y - 1.575, 0],
          [x + 1.65, y - 1.575, 0],
          [x + 1.65, y + 1.575, 0],
          [x - 1.65, y + 1.575, 0],
        ],
        chosen
          ? "#c5e7df"
          : (i + Math.floor(i / cols)) % 2
            ? "#e2eaf0"
            : "#dce7ee",
        chosen ? "#16806d" : "#c5d4df",
      );
      if (!a) continue;
      const color = C[a.stale ? "Offline" : a.condition.state] || "#8497a8";
      block(x - 1.3, y - 0.7, 0, 2.6, 1.45, 0.16, metal);
      block(x - 1.17, y - 0.48, 0.16, 1.3, 0.96, 0.18, dark);
      drum(x - 1.16, y, 0.77, 0.48, 1.17, dark);
      for (let t = 0; t < 4; t++)
        drum(x - 1 + t * 0.22, y, 0.77, 0.51, 0.055, metal);
      drum(x + 0.02, y, 0.77, 0.14, 0.42, metal);
      block(x - 0.89, y - 0.28, 1.17, 0.6, 0.56, 0.26, [
        color,
        color,
        "#4c7180",
      ]);
      if (a.kind === "pump") {
        drum(x + 0.42, y, 0.78, 0.56, 0.57, [color, color, "#426981"]);
        drum(x + 0.99, y, 0.78, 0.22, 0.32, metal);
        block(x + 0.52, y - 0.21, 1.13, 0.36, 0.42, 0.47, metal);
        block(x + 0.43, y - 0.28, 1.53, 0.54, 0.56, 0.09, dark);
      } else if (a.kind === "fan") {
        drum(x + 0.46, y, 0.91, 0.74, 0.41, metal);
        drum(x + 0.87, y, 0.91, 0.59, 0.09, dark);
        drum(x + 0.96, y, 0.91, 0.18, 0.13, [color, color, color]);
      } else {
        block(x + 0.48, y - 0.39, 0.16, 0.59, 0.8, 0.94, metal);
        drum(x + 0.49, y, 0.76, 0.33, 0.72, [color, color, "#587684"]);
      }
      const [px, py] = project([x, y, 0.87]);
      clicks.push([px, py, a.id]);
      labels.push([x, y, color, a.id, chosen]);
    }
    faces.sort((a, b) => a[0] - b[0]).forEach(([, v, c]) => polygon(v, c, c));
    for (const [x, y, c, id, chosen] of labels) {
      if (!chosen && (scale < 23 || w < 560)) continue;
      const [px, py] = project([x, y + 0.99, 0]);
      ctx.fillStyle = chosen ? "#0d293f" : "#f9fcff";
      ctx.beginPath();
      ctx.roundRect(px - 25, py - 8, 50, 16, 4);
      ctx.fill();
      ctx.fillStyle = c;
      ctx.beginPath();
      ctx.arc(px - 18, py, 3, 0, 2 * Math.PI);
      ctx.fill();
      ctx.fillStyle = chosen ? "#fff" : "#24415b";
      ctx.font = "bold 10px monospace";
      ctx.textAlign = "center";
      ctx.fillText(id, px + 4, py + 3);
    }
  }
  function invalidate() {
    if (!dirty) {
      dirty = true;
      requestAnimationFrame(draw);
    }
  }
  canvas.onpointerdown = (e) => {
    drag = [e.offsetX, e.offsetY, yaw, pitch];
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    yaw = drag[2] + (e.offsetX - drag[0]) * 0.008;
    pitch = Math.min(
      1.35,
      Math.max(0.3, drag[3] + (e.offsetY - drag[1]) * 0.005),
    );
    invalidate();
  };
  canvas.onpointercancel = () => {
    drag = null;
  };
  canvas.onpointerup = (e) => {
    if (drag && Math.hypot(e.offsetX - drag[0], e.offsetY - drag[1]) < 6) {
      const f = ([x, y]) => Math.hypot(x - e.offsetX, y - e.offsetY);
      const nearest = clicks.sort((a, b) => f(a) - f(b))[0];
      if (nearest && f(nearest) < 54) onSelect(nearest[2]);
    }
    drag = null;
  };
  const obs = new ResizeObserver(invalidate);
  obs.observe(canvas);
  draw();
  return {
    close: () => obs.disconnect(),
    change: (n) => {
      if (!n) {
        yaw = -0.36;
        pitch = 0.69;
        zoom = 1;
      } else zoom = Math.min(3, Math.max(0.6, zoom * n));
      invalidate();
    },
  };
}
