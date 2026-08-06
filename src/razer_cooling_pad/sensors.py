"""Linux CPU-temperature sensor discovery."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

THERMAL_PRIORITIES = (
    "x86_pkg_temp",
    "cpu-thermal",
    "cpu_thermal",
    "soc_thermal",
)
HWMON_LABEL_PRIORITIES = (
    "package id 0",
    "tctl",
    "tdie",
    "cpu",
)


class SensorNotFound(FileNotFoundError):
    """No suitable CPU temperature sensor was found."""


@dataclass(frozen=True)
class TemperatureSensor:
    path: Path
    name: str = "temperature"

    def read_celsius(self) -> float:
        value = float(self.path.read_text(encoding="ascii").strip()) / 1000.0
        if not -20.0 <= value <= 150.0:
            raise ValueError(f"implausible temperature from {self.path}: {value:.1f} C")
        return value


def discover_sensor(
    thermal_root: Path = Path("/sys/class/thermal"),
    hwmon_root: Path = Path("/sys/class/hwmon"),
) -> TemperatureSensor:
    thermal_candidates: dict[str, Path] = {}
    for zone in thermal_root.glob("thermal_zone*"):
        try:
            kind = (zone / "type").read_text(encoding="ascii").strip().lower()
            temp = zone / "temp"
            if temp.is_file():
                thermal_candidates[kind] = temp
        except (FileNotFoundError, PermissionError, OSError):
            continue
    for kind in THERMAL_PRIORITIES:
        if kind in thermal_candidates:
            return TemperatureSensor(thermal_candidates[kind], kind)

    hwmon_candidates: dict[str, Path] = {}
    for hwmon in hwmon_root.glob("hwmon*"):
        for label_path in hwmon.glob("temp*_label"):
            try:
                label = label_path.read_text(encoding="ascii").strip().lower()
                input_path = label_path.with_name(label_path.name.replace("_label", "_input"))
                if input_path.is_file():
                    hwmon_candidates[label] = input_path
            except (FileNotFoundError, PermissionError, OSError):
                continue
    for label in HWMON_LABEL_PRIORITIES:
        if label in hwmon_candidates:
            return TemperatureSensor(hwmon_candidates[label], label)

    raise SensorNotFound(
        "no CPU package temperature sensor found; pass --sensor /sys/.../temp*_input"
    )
