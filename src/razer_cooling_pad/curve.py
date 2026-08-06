"""Temperature-to-RPM fan curves."""
from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

MIN_RPM = 500
MAX_RPM = 3200
RPM_STEP = 50


def _round_rpm(value: float) -> int:
    rounded = int((value + RPM_STEP / 2) // RPM_STEP) * RPM_STEP
    return max(MIN_RPM, min(MAX_RPM, rounded))


@dataclass(frozen=True)
class FanCurve:
    points: tuple[tuple[float, int], ...]

    def __init__(self, points: list[tuple[float, int]] | tuple[tuple[float, int], ...]):
        normalized = tuple((float(temp), int(rpm)) for temp, rpm in points)
        if len(normalized) < 2:
            raise ValueError("fan curve must contain at least two points")
        if len(normalized) > 20:
            raise ValueError("fan curve must contain at most 20 points")
        if any(not math.isfinite(temp) for temp, _ in normalized):
            raise ValueError("curve temperatures must be finite")
        if any(not MIN_RPM <= rpm <= MAX_RPM for _, rpm in normalized):
            raise ValueError(f"RPM must be between {MIN_RPM} and {MAX_RPM}")
        if any(rpm % RPM_STEP for _, rpm in normalized):
            raise ValueError(f"curve RPM values must use {RPM_STEP}-RPM steps")
        if any(right[0] <= left[0] for left, right in pairwise(normalized)):
            raise ValueError("temperatures must be strictly increasing")
        object.__setattr__(self, "points", normalized)

    def rpm_at(self, temperature_c: float) -> int:
        if temperature_c <= self.points[0][0]:
            return _round_rpm(self.points[0][1])
        if temperature_c >= self.points[-1][0]:
            return _round_rpm(self.points[-1][1])
        for (low_temp, low_rpm), (high_temp, high_rpm) in zip(self.points, self.points[1:]):
            if temperature_c <= high_temp:
                fraction = (temperature_c - low_temp) / (high_temp - low_temp)
                return _round_rpm(low_rpm + fraction * (high_rpm - low_rpm))
        raise AssertionError("unreachable")


def parse_curve(value: str) -> FanCurve:
    try:
        points = []
        for item in value.split(","):
            temperature, rpm = item.split(":", 1)
            points.append((float(temperature.strip()), int(rpm.strip())))
        return FanCurve(points)
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("RPM", "temperatures", "fan curve")):
            raise
        raise ValueError("curve must use TEMP:RPM pairs separated by commas") from exc
