"""Three-phase induction motor and centrifugal pump plus an independent fast DAQ path."""

import numpy as np
from scipy import signal

PROFILES = ("nominal", "valve", "sag", "friction", "rotor", "bearing")
COLUMNS = ("s", "x_mg", "y_mg", "z_mg", "ia", "ib", "ic", "rpm")


def pump(case="nominal"):
    """Quasi-steady per-phase stator and referred rotor with a dynamic rigid shaft."""
    if case not in PROFILES:
        raise ValueError("Unknown profile")
    hz = 50.0
    sync = 2 * np.pi * hz / 2
    zs = 1.12 + 1.45j
    zm = 39j
    w = 0.0
    points = []
    for k in range(6000):
        t = k / 1000
        active = t >= 3.0
        v = 400 / np.sqrt(3) * (0.8 if active and case == "sag" else 1)
        slip = max(1e-5, 1 - w / sync)
        zr = 0.92 / slip + 1.25j
        parallel = zm * zr / (zm + zr)
        amps = v / (zs + parallel)
        rotor = amps * parallel / zr
        te = 3 * abs(rotor) ** 2 * 0.92 / (slip * sync)
        # Head [m] = 32*n^2 - .35*q^2. System curve has 4 m static lift.
        n = w / sync
        system = 2.8 if active and case == "valve" else 0.65
        flow = np.sqrt(max(0, (32 * n * n - 4) / (0.35 + system)))
        head = max(0, 32 * n * n - 0.35 * flow**2)
        power = 9.81 * flow * head
        load = power / (0.68 * max(w, 0.1)) + 0.7 * n * n
        drag = (0.035 if active and case == "friction" else 0.005) * w
        if k % 10 == 0:
            points.append(
                [
                    t,
                    w * 30 / np.pi,
                    slip,
                    te,
                    load,
                    abs(amps),
                    3 * v * amps.real,
                    flow,
                    head,
                    power,
                ]
            )
        w = max(0, w + 0.001 * (te - drag - load) / 0.048)
    names = (
        "s rpm slip torque_nm load_nm line_a input_w flow_lps head_m water_w".split()
    )
    return dict(zip(names, np.array(points).T))


def burst(case="nominal", fs=6400, seed=42):
    """Four seconds of synthetic synchronously sampled, settled operation."""
    p = pump(case)
    rng = np.random.default_rng(seed)
    t = np.arange(4 * fs) / fs
    rpm = p["rpm"][-1]
    slip = p["slip"][-1]
    shaft = 2 * np.pi * t * rpm / 60
    a = 2 * np.pi * 50 * t
    envelope = 1 + 0.16 * np.cos(2 * slip * a) if case == "rotor" else 1
    current = [
        p["line_a"][-1] * np.sqrt(2) * envelope * np.sin(a + phase)
        + rng.normal(0, 0.015, len(t))
        for phase in (0, -2 * np.pi / 3, 2 * np.pi / 3)
    ]
    carrier = (
        42 * (1 + 0.8 * np.cos(3.6 * shaft)) * np.sin(2 * np.pi * 1450 * t)
        if case == "bearing"
        else 0.0
    )
    x = (45 if case == "friction" else 20) * np.sin(shaft) + carrier
    vib = [
        v + rng.normal(0, 3, len(t))
        for v in (x, 9 * np.sin(shaft + 0.3), 7 * np.cos(2 * shaft))
    ]
    return dict(zip(COLUMNS, [t, *vib, *current, np.full(len(t), rpm)]))


def read_burst(path):
    a = np.genfromtxt(path, delimiter=",", names=True, dtype=float, encoding="utf-8")
    if a.dtype.names != COLUMNS:
        raise ValueError("Expected " + ",".join(COLUMNS))
    return {key: np.atleast_1d(a[key]) for key in COLUMNS}


def fft(x, fs):
    win = signal.windows.hann(len(x))
    return np.fft.rfftfreq(len(x), 1 / fs), 2 * abs(
        np.fft.rfft((x - x.mean()) * win)
    ) / win.sum()


def peak(f, a, low, high):
    ids = np.flatnonzero((f >= low) & (f <= high))
    if not len(ids):
        return [None, None]
    idx = ids[a[ids].argmax()]
    return [round(float(f[idx]), 3), round(float(a[idx]), 9)]


def analyze(d, mains=50, poles=4):
    t = d["s"]
    dt = np.diff(t)
    if len(t) < 2 or not all(
        len(v) == len(t) and np.isfinite(v).all() for v in d.values()
    ):
        raise ValueError("Incomplete or non-finite acquisition")
    if dt.min() <= 0 or np.max(abs(dt / np.median(dt) - 1)) > 0.015:
        raise ValueError("Nonuniform sampling or missing samples")
    fs = 1 / np.mean(dt)
    if fs < 4999 or fs > 100000 or t[-1] - t[0] < 1.99:
        raise ValueError("Supply at least 2 s of synchronous 5–100 kHz DAQ samples")
    if mains not in (50, 60) or poles < 2 or poles % 2:
        raise ValueError("Invalid frequency or pole count")
    speed = d["rpm"]
    if speed.min() <= 0 or speed.max() > 120 * mains / poles:
        raise ValueError("Expected positive motoring speed")
    rev = np.cumsum(speed / 60 / fs)
    if rev[-1] < 10:
        raise ValueError("Insufficient revolutions")
    x = d["x_mg"]
    angles = np.arange(rev[0], rev[-1], 1 / 128)
    order, amp = fft(np.interp(angles, rev, x), 128)
    sos = signal.butter(4, [950, 2000], btype="bandpass", fs=fs, output="sos")
    env = abs(signal.hilbert(signal.sosfiltfilt(sos, x)))
    freq, mag = fft(env, fs)
    f, current = fft(d["ia"], fs)
    slip = 1 - speed.mean() * poles / (120 * mains)
    delta = 2 * slip * mains
    fundamental = peak(f, current, mains - 0.5, mains + 0.5)[1]
    resolvable = (
        delta > 3 * f[1]
        and fundamental
        and fundamental > 0.001
        and np.ptp(speed) < 0.01 * speed.mean()
        and slip < 0.45
    )
    side = []
    if resolvable:
        for fc in (mains - delta, mains + delta):
            width = max(f[1], min(0.5, delta * 0.2))
            hit = peak(f, current, fc - width, fc + width)
            side.append(
                dict(
                    hz=hit[0],
                    dbc=round(float(20 * np.log10(max(hit[1], 1e-8) / fundamental)), 2),
                )
            )

    def rms(a):
        return round(float(np.sqrt(np.mean((a - a.mean()) ** 2))), 4)

    fr, _, m = signal.stft(
        x, fs=fs, nperseg=1024, noverlap=512, boundary=None, padded=False
    )
    # Peak hold over uniform frequency cells.
    use = abs(m[fr <= 2200])
    bounds = np.round(np.linspace(0, len(use), min(len(use), 64) + 1)).astype(int)
    image = np.maximum.reduceat(use, bounds[:-1], axis=0)
    image = image[:, :: max(1, int(np.ceil(image.shape[1] / 120)))]
    # Haar detail-band energies, finest first.
    wave = []
    approx = x - x.mean()
    for _ in range(6):
        z = approx[: len(approx) // 2 * 2].reshape(-1, 2)
        wave.append(float(np.mean((z[:, 0] - z[:, 1]) ** 2) / 2))
        approx = z.sum(axis=1) / np.sqrt(2)
    sk = np.mean(use**4, axis=1) / np.maximum(1e-15, np.mean(use**2, axis=1) ** 2) - 2
    return dict(
        sample_hz=round(fs, 2),
        rms_mg=[rms(d[k]) for k in COLUMNS[1:4]],
        phase_a_rms=[rms(d[k]) for k in COLUMNS[4:7]],
        shaft_order=peak(order, amp, 0.85, 1.15),
        envelope_peak=peak(freq, mag, 10, 500),
        sidebands=side,
        slip=round(float(slip), 6),
        haar_energy=wave,
        excess_spectral_kurtosis=float(sk.max()),
        stft_mg=image.round(3).tolist(),
        span_s=float(t[-1] - t[0]),
        max_hz=float(fr[fr <= 2200][-1]),
    )


def experiments():
    profiles = {}
    for name in PROFILES:
        wave = analyze(burst(name))
        sim = pump(name)
        profiles[name] = dict(
            spectrum=wave,
            points={
                k: v.round(5).tolist()
                for k, v in sim.items()
                if k in ("rpm", "flow_lps", "line_a", "head_m", "torque_nm", "water_w")
            },
        )
    return profiles
