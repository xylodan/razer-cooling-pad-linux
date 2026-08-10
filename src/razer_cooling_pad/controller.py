"""Temperature-driven fan controller with actuator slew limiting."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .curve import MAX_RPM, MIN_RPM, RPM_STEP, FanCurve
from .protocol import CommandFailed


class PadResponse(Protocol):
    rpm: int


class Pad(Protocol):
    def status(self) -> PadResponse: ...

    def set_rpm(self, rpm: int) -> PadResponse: ...


class Sensor(Protocol):
    def read_celsius(self) -> float: ...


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
        ramp_seconds: float = 4.0,
        monotonic: Callable[[], float] = time.monotonic,
        critical_temperature: float = 90.0,
    ) -> None:
        if not math.isfinite(ramp_seconds) or ramp_seconds <= 0:
            raise ValueError("ramp_seconds must be finite and greater than zero")
        self.pad = pad
        self.sensor = sensor
        self.curve = curve
        self.ramp_seconds = ramp_seconds
        self.monotonic = monotonic
        self.critical_temperature = critical_temperature
        self.last_rpm: int | None = None
        self.target_rpm: int | None = None
        self._slew_updated_at: float | None = None

    def _command_immediately(self, rpm: int) -> bool:
        command_started_at = self.monotonic()
        self._slew_updated_at = command_started_at
        if rpm == self.last_rpm:
            return False
        response = self.pad.set_rpm(rpm)
        self.last_rpm = response.rpm
        return True

    def _initialize_commanded_rpm(self) -> bool:
        """Read the actuator state, falling back safely if it is unavailable."""
        read_started_at = self.monotonic()
        try:
            response = self.pad.status()
        except (OSError, ValueError, CommandFailed):
            self._command_immediately(MAX_RPM)
            return False
        self.last_rpm = response.rpm
        self._slew_updated_at = read_started_at
        return True

    def _apply_slew(self, target_rpm: int, *, one_shot: bool = False) -> bool:
        if self.last_rpm is None:
            initialized_from_status = self._initialize_commanded_rpm()
            # A failed readback establishes a known-safe maximum first. Do not
            # turn that fallback into a downward jump in the same controller step.
            if not initialized_from_status:
                return True
            if not one_shot:
                return False

        now = self.monotonic()
        if target_rpm == self.last_rpm:
            # Do not bank idle time for a future target change.
            self._slew_updated_at = now
            return False

        assert self.last_rpm is not None
        assert self._slew_updated_at is not None
        rpm_per_second = (MAX_RPM - MIN_RPM) / self.ramp_seconds
        direction = 1 if target_rpm > self.last_rpm else -1
        if one_shot:
            commanded_rpm = self.last_rpm + direction * RPM_STEP
            response = self.pad.set_rpm(commanded_rpm)
            self.last_rpm = response.rpm
            # Charge the one native step against future elapsed-time budget if
            # this controller instance is reused after the one-shot call.
            self._slew_updated_at = now + RPM_STEP / rpm_per_second
            return True

        elapsed = max(0.0, now - self._slew_updated_at)
        # Allow only a nanosecond of tolerance so exact step boundaries are not
        # lost to binary floating-point rounding.
        available_steps = int((elapsed + 1e-9) * rpm_per_second / RPM_STEP)
        if available_steps == 0:
            return False

        distance = min(
            abs(target_rpm - self.last_rpm),
            available_steps * RPM_STEP,
        )
        commanded_rpm = self.last_rpm + direction * distance
        command_started_at = now
        response = self.pad.set_rpm(commanded_rpm)
        self.last_rpm = response.rpm

        if self.last_rpm == target_rpm:
            # Discard excess budget once the target is reached. The command's
            # own latency remains part of the next interval.
            self._slew_updated_at = command_started_at
        else:
            consumed_seconds = distance / rpm_per_second
            self._slew_updated_at += consumed_seconds
        return True

    def step(self, *, one_shot: bool = False) -> Sample:
        try:
            temperature = self.sensor.read_celsius()
        except (OSError, ValueError):
            self.target_rpm = MAX_RPM
            changed = self._command_immediately(MAX_RPM)
            return Sample(None, MAX_RPM, changed, failsafe=True)

        self.target_rpm = self.curve.rpm_at(temperature)
        if temperature >= self.critical_temperature:
            self.target_rpm = MAX_RPM
            changed = self._command_immediately(MAX_RPM)
        else:
            changed = self._apply_slew(self.target_rpm, one_shot=one_shot)
        assert self.last_rpm is not None
        return Sample(temperature, self.last_rpm, changed)
