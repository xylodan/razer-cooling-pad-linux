"""Validated persistent settings shared by the daemon and desktop UI."""

from __future__ import annotations

import configparser
import math
from dataclasses import dataclass
from pathlib import Path

from .curve import MAX_RPM, MIN_RPM, RPM_STEP, FanCurve, parse_curve

BALANCED_CURVE = "40:600,50:900,60:1300,70:1800,80:2400,90:3000,95:3200"
PRESETS = {
    "quiet": "40:500,50:650,60:900,70:1300,80:1900,90:2700,95:3200",
    "balanced": BALANCED_CURVE,
    "performance": "40:800,50:1100,60:1500,70:2100,80:2700,90:3200,95:3200",
    "away": "40:1800,50:2200,60:2700,70:3200,80:3200,90:3200,95:3200",
}
_ALLOWED_KEYS = {"mode", "curve", "manual_rpm", "interval"}


def format_curve(curve: FanCurve) -> str:
    return ",".join(f"{temperature:g}:{rpm}" for temperature, rpm in curve.points)


@dataclass(frozen=True)
class ControllerConfig:
    mode: str = "auto"
    curve: str = BALANCED_CURVE
    manual_rpm: int = 1200
    interval: float = 2.0

    def validated(self) -> ControllerConfig:
        if self.mode not in {"auto", "manual"}:
            raise ValueError("mode must be auto or manual")
        curve = format_curve(parse_curve(self.curve))
        if not MIN_RPM <= self.manual_rpm <= MAX_RPM:
            raise ValueError(f"manual_rpm must be between {MIN_RPM} and {MAX_RPM}")
        if self.manual_rpm % RPM_STEP:
            raise ValueError(f"manual_rpm must use {RPM_STEP}-RPM steps")
        if not math.isfinite(self.interval) or not 0.25 <= self.interval <= 60:
            raise ValueError("interval must be finite and between 0.25 and 60 seconds")
        return ControllerConfig(self.mode, curve, self.manual_rpm, self.interval)


def parse_config(text: str) -> ControllerConfig:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text or "[controller]\n")
    except configparser.Error as exc:
        raise ValueError(f"invalid configuration: {exc}") from exc
    unknown_sections = set(parser.sections()) - {"controller"}
    if unknown_sections:
        raise ValueError(
            f"unknown configuration section: {min(unknown_sections)}"
        )
    values = parser["controller"] if parser.has_section("controller") else {}
    unknown_keys = set(values) - _ALLOWED_KEYS
    if unknown_keys:
        raise ValueError(f"unknown configuration setting: {min(unknown_keys)}")
    defaults = ControllerConfig()
    try:
        config = ControllerConfig(
            mode=values.get("mode", defaults.mode).strip().lower(),
            curve=values.get("curve", defaults.curve).strip(),
            manual_rpm=int(values.get("manual_rpm", str(defaults.manual_rpm))),
            interval=float(values.get("interval", str(defaults.interval))),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid configuration value: {exc}") from exc
    return config.validated()


def serialize_config(config: ControllerConfig) -> str:
    config = config.validated()
    return (
        "[controller]\n"
        f"mode = {config.mode}\n"
        f"curve = {config.curve}\n"
        f"manual_rpm = {config.manual_rpm}\n"
        f"interval = {config.interval:g}\n"
    )


def load_config(path: Path) -> ControllerConfig:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ControllerConfig()
    if len(text) > 16_384:
        raise ValueError("configuration exceeds 16384 bytes")
    return parse_config(text)
