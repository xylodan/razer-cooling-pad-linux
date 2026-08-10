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
        smoothing_factor: float = 0.25,
        cooling_smoothing_factor: float = 0.10,
        minimum_rpm_change: int = 100,
        minimum_rpm_decrease: int = 200,
        maximum_rpm_increase: int = 200,
        maximum_rpm_decrease: int = 100,
        cooling_samples_before_decrease: int = 5,
        critical_temperature: float = 90.0,
    ) -> None:
        self.pad = pad
        self.sensor = sensor
        self.curve = curve
        self.failures_before_failsafe = failures_before_failsafe
        self.smoothing_factor = smoothing_factor
        self.cooling_smoothing_factor = cooling_smoothing_factor
        self.minimum_rpm_change = minimum_rpm_change
        self.minimum_rpm_decrease = minimum_rpm_decrease
        self.maximum_rpm_increase = maximum_rpm_increase
        self.maximum_rpm_decrease = maximum_rpm_decrease
        self.cooling_samples_before_decrease = cooling_samples_before_decrease
        self.critical_temperature = critical_temperature
        self.last_rpm: int | None = None
        self.smoothed_temperature: float | None = None
        self.consecutive_cooling_samples = 0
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
            self.consecutive_cooling_samples = 0
            self.consecutive_sensor_failures += 1
            if self.consecutive_sensor_failures < self.failures_before_failsafe:
                raise SensorFailure(str(exc)) from exc
            changed = self._apply(MAX_RPM)
            return Sample(None, MAX_RPM, changed, failsafe=True)

        self.consecutive_sensor_failures = 0
        if temperature >= self.critical_temperature:
            self.smoothed_temperature = temperature
            self.consecutive_cooling_samples = 0
            changed = self._apply(MAX_RPM)
            return Sample(temperature, MAX_RPM, changed)
        if self.smoothed_temperature is None:
            self.smoothed_temperature = temperature
        else:
            smoothing_factor = (
                self.smoothing_factor
                if temperature >= self.smoothed_temperature
                else self.cooling_smoothing_factor
            )
            self.smoothed_temperature += smoothing_factor * (
                temperature - self.smoothed_temperature
            )
        rpm = self.curve.rpm_at(self.smoothed_temperature)
        if self.last_rpm is not None:
            if rpm > self.last_rpm:
                self.consecutive_cooling_samples = 0
                rpm = min(rpm, self.last_rpm + self.maximum_rpm_increase)
            elif rpm <= self.last_rpm - self.minimum_rpm_decrease:
                self.consecutive_cooling_samples += 1
                if (
                    self.consecutive_cooling_samples
                    < self.cooling_samples_before_decrease
                ):
                    rpm = self.last_rpm
                else:
                    self.consecutive_cooling_samples = 0
                    rpm = max(rpm, self.last_rpm - self.maximum_rpm_decrease)
            else:
                self.consecutive_cooling_samples = 0
                rpm = self.last_rpm
            if abs(rpm - self.last_rpm) < self.minimum_rpm_change:
                rpm = self.last_rpm
        changed = self._apply(rpm)
        return Sample(temperature, rpm, changed)
