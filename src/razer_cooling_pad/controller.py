"""Temperature-driven fan controller."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .curve import MAX_RPM, FanCurve


class Pad(Protocol):
    def set_rpm(self, rpm: int): ...


class Sensor(Protocol):
    def read_celsius(self) -> float: ...


class SensorFailure(RuntimeError):
    """A transient temperature-sensor read failed."""


@dataclass(frozen=True)
class Sample:
    temperature_c: float | None
    rpm: int
    changed: bool
    failsafe: bool = False


class Controller:
    def __init__(
        self,
        pad: Pad,
        sensor: Sensor,
        curve: FanCurve,
        *,
        failures_before_failsafe: int = 3,
    ) -> None:
        self.pad = pad
        self.sensor = sensor
        self.curve = curve
        self.failures_before_failsafe = failures_before_failsafe
        self.last_rpm: int | None = None
        self.consecutive_sensor_failures = 0

    def _apply(self, rpm: int) -> bool:
        if rpm == self.last_rpm:
            return False
        response = self.pad.set_rpm(rpm)
        self.last_rpm = response.rpm
        return True

    def step(self) -> Sample:
        try:
            temperature = self.sensor.read_celsius()
        except (OSError, ValueError) as exc:
            self.consecutive_sensor_failures += 1
            if self.consecutive_sensor_failures < self.failures_before_failsafe:
                raise SensorFailure(str(exc)) from exc
            changed = self._apply(MAX_RPM)
            return Sample(None, MAX_RPM, changed, failsafe=True)

        self.consecutive_sensor_failures = 0
        rpm = self.curve.rpm_at(temperature)
        changed = self._apply(rpm)
        return Sample(temperature, rpm, changed)
