"""Online condition estimates. Only the frozen reference drives the baseline classifier."""

import numpy as np

from .twin import Motor


class RLS:
    """Forgetting-factor scalar recursive least squares with physical bounds."""

    def __init__(self, initial, lo, hi):
        self.x = initial
        self.lo, self.hi = lo, hi
        self.p = 2.0

    def update(self, h, y):
        gain = self.p * h / (0.98 + self.p * h * h)
        self.x = float(np.clip(self.x + gain * (y - h * self.x), self.lo, self.hi))
        self.p = (1 - gain * h) * self.p / 0.98


def track(d, motor=None, method="ekf"):
    """EKF for armature current, speed and case temperature, plus slow RLS identification.

    Electrical and mechanical equations use an implicit step. The thermal row of
    the Jacobian differentiates copper and friction losses. RLS only sees settled
    data. A gap resets all states, including parameter history.
    """
    if method not in ("ekf", "ukf"):
        raise ValueError("Choose ekf or ukf")
    motor = motor or Motor()
    n = len(d["ms"])
    fields = (
        "current_a",
        "rpm",
        "case_c",
        "r_ohm",
        "b_uNms",
        "generator_nm",
        "power_w",
        "speed_sigma",
        "updates",
    )
    result = {k: np.full(n, np.nan) for k in fields}
    eye = np.eye(3)
    x = None
    for k in range(n):
        if not d["valid"][k] or d["state"][k] == 2 or not 2 <= d["load_ohm"][k] <= 25:
            x = None
            continue
        z = d["bus_a"][k], d["rpm"][k] * np.pi / 30, d["temp_c"][k]
        j = k - 1
        h = (d["ms"][k] - d["ms"][j]) * 0.001
        if (
            x is None
            or not 0.004 <= h <= 0.016
            or (d["seq"][k] - d["seq"][j]) % 256 != 1
        ):
            speed = z[1]
            x = np.array([max(0, z[0]) / max(0.1, d["duty"][k]), speed, z[2]])
            cov = np.diag([0.25, 1.0, 0.05])
            ambient = min(35.0, max(15.0, z[2]))
            r = RLS(motor.resistance, 0.5, 3.5)
            b = RLS(motor.friction * 1e6, 20, 600)
            settled = updates = 0
            continue
        u = d["duty"][j]
        load = 0.026**2 / (1 + d["load_ohm"][j])
        damping = b.x * 1e-6
        a = 1 + h * r.x / 0.01
        g = h * 0.032 / 0.01
        c = h * 0.032 / 0.00024
        e = 1 + h * (load + damping) / 0.00024
        f = 0.17 + 0.65 * d["fan_rpm"][j] / 3200
        jac = np.array([[e, -g, 0.0], [c, a, 0.0], [0.0, 0.0, 0.0]])
        jac[:2] /= a * e + g * c
        jac[2] = [h * 2 * r.x * x[0] / 8, h * 0.7 * damping * x[1] / 8, 1 - h * f / 8]

        # All sigma points use the same measured command, fan and load.
        def dynamics(
            state, jac=jac, h=h, u=u, j=j, r=r, damping=damping, f=f, ambient=ambient
        ):
            y = jac @ state
            y[:2] += jac[:2, 0] * h * u * d["bus_v"][j] / 0.01
            y[:2] = np.maximum(0, y[:2])
            y[2] = (
                state[2]
                + h
                * (
                    r.x * state[0] ** 2
                    + 0.35 * damping * state[1] ** 2
                    - f * (state[2] - ambient)
                )
                / 8
            )
            return y

        if method == "ukf":
            # Unscented transform with alpha=1, beta=2, kappa=0 in 3D.
            delta = np.linalg.cholesky(3 * (cov + 1e-12 * eye)).T
            points = np.array([dynamics(z) for z in np.vstack([x + delta, x - delta])])
            pred = points.mean(0)
            offset = dynamics(x) - pred
            cov = (points - pred).T @ (points - pred) / 6 + 2 * np.outer(offset, offset)
        else:
            pred = dynamics(x)
            cov = jac @ cov @ jac.T
        cov += np.diag([0.025, 0.15, 0.0002]) * (h / 0.01)
        obs = np.diag([u, 1.0, 1.0])
        noise = np.diag([0.0016, 0.09, 0.04])
        gain = np.linalg.solve(obs @ cov @ obs.T + noise, obs @ cov).T
        x = pred + gain @ (z - obs @ pred)
        x[:2] = np.maximum(x[:2], 0.0)
        rem = eye - gain @ obs
        cov = rem @ cov @ rem.T + gain @ noise @ gain.T
        steady = (
            d["state"][k] == 1
            and d["target_rpm"][k] >= 1000
            and u > 0.35
            and abs(d["rpm"][k] - d["target_rpm"][k]) < 12
            and abs(d["load_ohm"][k] - d["load_ohm"][j]) < 0.05
            and abs(z[1] - speed) < 1.5
            and z[0] > 0.2
        )
        speed = z[1]
        settled = settled + 1 if steady else 0
        if settled >= 30:
            ia = z[0] / u
            r.update(ia, u * d["bus_v"][j] - 0.032 * speed)
            b.update(speed / 200, (0.032 * ia - load * speed) * 5000)
            updates += 1
        values = (
            *[x[0], x[1] * 30 / np.pi, x[2]],
            r.x,
            b.x,
            load * x[1],
            d["bus_v"][k] * z[0],
            np.sqrt(max(0, cov[1, 1])) * 30 / np.pi,
            updates,
        )
        for key, v in zip(fields, values):
            result[key][k] = v
    return result


def history(d, motor=None):
    values = track(d, motor)
    indices = set(range(0, len(d["ms"]), 25))
    indices.add(len(d["ms"]) - 1)
    for i in np.flatnonzero(np.diff(np.isfinite(values["rpm"]))):
        indices.add(int(i + 1))
    return [
        dict(
            idx=k,
            **{
                key: round(float(a[k]), 5) if np.isfinite(a[k]) else None
                for key, a in values.items()
            },
        )
        for k in sorted(indices)
    ]
