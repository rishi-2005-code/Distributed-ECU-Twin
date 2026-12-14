"use strict";
// The front-end receives only a simulated trace. No device API.
function buildWorks(host) {
  const T = window.Plant3;
  let renderer,
    canvas = document.createElement("canvas");
  host.replaceChildren(canvas);
  try {
    if (!T || !canvas.getContext("webgl2", { antialias: true, alpha: true }))
      throw Error("No WebGL");
    renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true });
  } catch {
    const flat = document.createElement("canvas");
    host.replaceChildren(flat);
    host.dataset.mode = "projection";
    return {
      set(f) {
        drawWorks(flat, [
          f[0],
          f[1],
          f[2],
          f[3],
          f[6],
          f[12],
          f[13],
          f[5],
          f[4],
          f[11],
        ]);
      },
      home() {},
      zoom() {},
      close() {},
    };
  }
  host.dataset.mode = "3d";
  const world = new T.Scene(),
    cam = new T.OrthographicCamera(-10, 10, 5, -5, 0.01, 150);
  const grid = new T.GridHelper(30, 60, 0x3f627c, 0x183b54);
  grid.position.y = -0.25;
  world.add(grid);
  const light = new T.DirectionalLight(0xfff3cf, 2.8);
  light.position.set(-5, 9, 6);
  world.add(light);
  const rim = new T.DirectionalLight(0x86ddff, 2.5);
  rim.position.set(3, 5, -6);
  world.add(rim);
  world.add(new T.HemisphereLight(0xe5f7ff, 0x426780, 2));
  const silver = 0x94b5c4,
    base = 0x264960,
    pipe = 0x6092ac,
    trim = 0xffb552;
  const shape = (geometry, color, x, y, z, parent = world, alpha = 1) => {
    const m = new T.Mesh(
      geometry,
      new T.MeshStandardMaterial({
        color,
        metalness: 0.26,
        roughness: 0.54,
        transparent: alpha < 1,
        opacity: alpha,
        depthWrite: alpha === 1,
      }),
    );
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  };
  const box = (w, h, d, c, x, y, z, p, a) =>
    shape(new T.BoxGeometry(w, h, d), c, x, y, z, p, a);
  function cylinder(rad, len, color, x, y, z, axis, p, a) {
    const m = shape(
      new T.CylinderGeometry(rad, rad, len, 32),
      color,
      x,
      y,
      z,
      p,
      a,
    );
    if (axis === "x") m.rotation.z = Math.PI / 2;
    if (axis === "z") m.rotation.x = Math.PI / 2;
    return m;
  }
  const tanks = [],
    drives = [],
    rollers = [];
  box(16.5, 0.31, 4.35, base, 0, -0.05, 0);
  for (let x = -8; x <= 8; x += 0.4)
    box(0.16, 0.045, 0.12, trim, x, 0.12, 2.09);
  for (const [i, x] of [-6.45, -1.38, 3.55].entries()) {
    const radius = [1.47, 1.19, 1.04][i],
      height = [2.95, 2.42, 2.02][i];
    cylinder(radius + 0.09, 0.24, silver, x, 0.22, 0);
    cylinder(
      radius,
      height,
      0x9adcf2,
      x,
      0.36 + height / 2,
      0,
      "y",
      world,
      0.14,
    );
    const liquid = cylinder(
      radius - 0.04,
      1,
      0x00a7ac,
      x,
      0.4,
      0,
      "y",
      world,
      0.9,
    );
    const surface = cylinder(radius - 0.04, 0.04, 0x40f6df, x, 0.4, 0);
    tanks.push({ liquid, surface, height });
    for (const h of [0, 0.48, 1]) {
      const ring = shape(
        new T.TorusGeometry(radius, 0.055, 8, 48),
        silver,
        x,
        0.36 + h * height,
        0,
      );
      ring.rotation.x = Math.PI / 2;
    }
    for (let a = 0; a < 6; a++)
      cylinder(
        0.04,
        height,
        pipe,
        x + radius * Math.cos((a * Math.PI) / 3),
        0.36 + height / 2,
        radius * Math.sin((a * Math.PI) / 3),
      );
    for (let j = 0; j <= 8; j++)
      box(
        j % 2 ? 0.12 : 0.23,
        0.025,
        0.035,
        0xebffff,
        x,
        0.42 + (j * height) / 8,
        radius + 0.04,
      );
    for (const z of [-0.84, 0.84]) {
      if (i == 2) continue;
      cylinder(0.103, 2.96, pipe, x + 2.65, 0.58, z, "x");
      cylinder(0.102, 0.86, silver, x + 1.34, 0.89, z, "y");
      cylinder(0.104, 0.85, pipe, x + 3.9, 0.9, z, "y");
      for (const dx of [1.35, 3.9])
        shape(new T.SphereGeometry(0.105, 14, 10), silver, x + dx, 0.58, z);
    }
  }
  for (const x of [-3.72, 1.23])
    for (const z of [0.84, -0.84]) {
      box(1.71, 0.22, 1.08, 0x60788a, x, 0.23, z);
      const motor = new T.Group();
      motor.position.set(x, 0.95, z);
      world.add(motor);
      const housing = cylinder(0.5, 1.1, 0x25838b, 0, 0, 0, "x", motor);
      const fins = [];
      for (let j = 0; j < 14; j++) {
        const a = (2 * j * Math.PI) / 14;
        const fin = box(
          1.04,
          0.078,
          0.08,
          0x33a6ad,
          0,
          Math.cos(a) * 0.5,
          Math.sin(a) * 0.5,
          motor,
        );
        fin.rotation.x = a;
        fins.push(fin);
      }
      for (const sign of [-1, 1])
        cylinder(0.51, 0.13, silver, sign * 0.58, 0, 0, "x", motor);
      cylinder(0.37, 0.2, base, 0.73, 0, 0, "x", motor);
      const blade = box(0.055, 0.54, 0.085, trim, 0.85, 0, 0, motor);
      const led = box(0.43, 0.075, 0.11, trim, 0.03, 0.6, 0, motor);
      drives.push({ motor, housing, fins, blade, led });
    }
  const rails = [];
  for (const z of [-0.7, 0.7]) {
    rails.push(box(3.26, 0.18, 0.13, trim, 6.34, 0.9, z));
    for (const x of [5, 7.56]) box(0.15, 0.92, 0.15, silver, x, 0.55, z);
  }
  for (let x = 4.94; x <= 7.88; x += 0.28) {
    cylinder(0.125, 1.36, silver, x, 0.94, 0, "z");
    rollers.push(box(0.075, 0.18, 0.035, base, x, 0.94, 0.69));
  }
  const aim = new T.Vector3(0, 1.1, 0);
  let yaw = 0.32,
    pitch = 0.44,
    zoom = 1,
    drag,
    last,
    mode = "state",
    raf = 0,
    alive = true,
    previous = 0;
  function camera() {
    const w = Math.max(50, host.clientWidth),
      h = Math.max(60, host.clientHeight),
      ratio = w / h;
    const span = Math.max(3.8, 9.65 / ratio) / zoom;
    cam.left = -span * ratio;
    cam.right = -cam.left;
    cam.top = span;
    cam.bottom = -span;
    cam.position.set(
      26 * Math.sin(yaw) * Math.cos(pitch),
      1.1 + 26 * Math.sin(pitch),
      26 * Math.cos(yaw) * Math.cos(pitch),
    );
    cam.lookAt(aim);
    cam.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
    renderer.setSize(w, h, false);
    paint(performance.now());
  }
  function paint(ms) {
    if (!alive) return;
    if (last)
      drives.forEach(({ motor, blade }, i) => {
        const run = last[6] & (1 << i);
        if (run) blade.rotation.x = ms * 0.007;
        motor.position.y =
          0.95 +
          (mode === "vibration" && run ? 0.045 * Math.sin(ms * 0.054 + i) : 0);
      });
    if (last && last[4] > 0)
      rollers.forEach((r) => (r.rotation.z = -ms * 0.005));
    renderer.render(world, cam);
  }
  function animate(ms) {
    if (!alive) return;
    if (ms - previous >= 54 && !document.hidden) {
      paint(ms);
      previous = ms;
    }
    raf = requestAnimationFrame(animate);
  }
  function set(f, m = mode, faults = 0) {
    rails.forEach((obj) => {
      obj.material.color.set(faults & (16 | 256) ? 0xff4222 : trim);
      obj.material.emissive.set(faults & (16 | 256) ? 0x992211 : 0);
    });
    last = f;
    mode = m;
    tanks.forEach(({ liquid, surface, height }, i) => {
      const h = Math.max(0.015, ((height - 0.08) * f[i + 1]) / [20, 8, 4][i]);
      liquid.scale.y = h;
      liquid.position.y = 0.35 + h / 2;
      surface.position.y = 0.36 + h;
      surface.material.color.set(h / height > 0.89 ? 0xff9a56 : 0x50ffde);
    });
    drives.forEach(({ housing, led, fins }, i) => {
      const active = f[6] & (1 << i),
        t = (f[7 + i] - 25) / 37;
      const c = new T.Color(active ? 0x15b8a4 : 0x476379);
      if (mode === "thermal") c.setHSL(0.6 * (1 - Math.min(1, t)), 0.87, 0.54);
      const disabled = f[13] & (1 << i);
      if (disabled && mode !== "thermal") c.set(0xec4435);
      housing.material.color.copy(c);
      fins.forEach((fin) => fin.material.color.copy(c).multiplyScalar(1.2));
      led.material.color.set(active ? 0x4affcb : 0x627486);
      led.material.emissive.set(disabled ? 0xfc2100 : active ? 0x07bb83 : 0);
    });
    paint(performance.now());
  }
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    drag = [e.clientX, e.clientY, yaw, pitch];
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    yaw = drag[2] + (drag[0] - e.clientX) * 0.008;
    pitch = Math.max(
      0.06,
      Math.min(1.49, drag[3] + (e.clientY - drag[1]) * 0.008),
    );
    camera();
  };
  canvas.onlostpointercapture = canvas.onpointerup = () => (drag = null);
  const ro = new ResizeObserver(camera);
  ro.observe(host);
  camera();
  raf = requestAnimationFrame(animate);
  return {
    set,
    home() {
      zoom = 1;
      yaw = 0.32;
      pitch = 0.44;
      camera();
    },
    zoom(step) {
      zoom = Math.min(3, Math.max(0.7, zoom + step));
      camera();
    },
    close() {
      alive = false;
      cancelAnimationFrame(raf);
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
