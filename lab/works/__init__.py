"""Read-only engineering studies. Outputs are not control or release commands."""

from ..fleet.analysis import number


def items(x, low=1, high=2000):
    if not isinstance(x, list) or not low <= len(x) <= high:
        raise ValueError(f"Expected {low} to {high} records")
    return x


def whole(x, lo=0, hi=1_000_000):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError(f"Expected integer from {lo} to {hi}")
    return x


def flag(x):
    if type(x) is not bool:
        raise ValueError("Expected boolean")
    return x


def series(x, n, lo=0, hi=1e9):
    return [number(v, lo, hi) for v in items(x, n, n)]


def finding(component, reason, value, unit, check):
    return dict(
        component=component,
        signal=reason,
        value=round(float(value), 4),
        unit=unit,
        verify=check,
    )
