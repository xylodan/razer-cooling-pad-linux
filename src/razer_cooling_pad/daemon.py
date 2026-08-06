"""Persistent controller loop and GUI-readable runtime status."""

from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .config import ControllerConfig
from .controller import Controller, Pad, Sensor, SensorFailure
from .curve import parse_curve


def write_status(
    path: Path,
    *,
    mode: str,
    rpm: int | None,
    temperature_c: float | None,
    failsafe: bool = False,
    error: str | None = None,
) -> None:
    payload = {
        "mode": mode,
        "rpm": rpm,
        "temperature_c": temperature_c,
        "failsafe": failsafe,
        "error": error,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def run_control_once(
    config: ControllerConfig,
    pad: Pad,
    sensor: Sensor | None,
    status_path: Path,
) -> None:
    config = config.validated()
    if config.mode == "manual":
        response = pad.set_rpm(config.manual_rpm)
        write_status(
            status_path,
            mode="manual",
            rpm=response.rpm,
            temperature_c=None,
        )
        return
    if sensor is None:
        raise ValueError("automatic mode requires a temperature sensor")
    sample = Controller(pad, sensor, parse_curve(config.curve)).step()
    write_status(
        status_path,
        mode="auto",
        rpm=sample.rpm,
        temperature_c=sample.temperature_c,
        failsafe=sample.failsafe,
    )


def run_daemon(
    config: ControllerConfig,
    pad: Pad,
    sensor: Sensor | None,
    status_path: Path,
    *,
    once: bool = False,
    sleeper: Callable[[float], None] = time.sleep,
) -> int:
    config = config.validated()
    if config.mode == "manual":
        while True:
            run_control_once(config, pad, None, status_path)
            if once:
                return 0
            sleeper(config.interval)
    if sensor is None:
        raise ValueError("automatic mode requires a temperature sensor")

    controller = Controller(pad, sensor, parse_curve(config.curve))
    while True:
        try:
            sample = controller.step()
            write_status(
                status_path,
                mode="auto",
                rpm=sample.rpm,
                temperature_c=sample.temperature_c,
                failsafe=sample.failsafe,
            )
        except SensorFailure as exc:
            write_status(
                status_path,
                mode="auto",
                rpm=controller.last_rpm,
                temperature_c=None,
                error=str(exc),
            )
            if once:
                return 1
        if once:
            return 0
        sleeper(config.interval)
