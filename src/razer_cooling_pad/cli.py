"""Command-line interface and temperature-control loop."""

from __future__ import annotations

import argparse
import logging
import math
import time
from collections.abc import Sequence
from pathlib import Path

from .config import BALANCED_CURVE, load_config
from .controller import Controller, SensorFailure
from .curve import MAX_RPM, parse_curve
from .daemon import run_daemon
from .device import CoolingPad, discover_device
from .sensors import SensorNotFound, TemperatureSensor, discover_sensor

DEFAULT_CURVE = BALANCED_CURVE
LOG = logging.getLogger("razer-cooling-pad")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="razer-cooling-pad",
        description="Linux control for the Razer Laptop Cooling Pad RC21-02300",
    )
    parser.add_argument(
        "--device", help="hidraw feature interface; auto-discovered by default"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    set_parser = subparsers.add_parser("set", help="set a fixed fan speed")
    set_parser.add_argument("rpm", type=int, help="fan speed from 500 to 3200 RPM")

    subparsers.add_parser("status", help="read the current software-commanded speed")
    subparsers.add_parser(
        "discover", help="show the detected pad and temperature sensor"
    )

    auto_parser = subparsers.add_parser(
        "auto", help="continuously follow a temperature-to-RPM curve"
    )
    auto_parser.add_argument("--curve", default=DEFAULT_CURVE)
    auto_parser.add_argument("--interval", type=float, default=2.0)
    auto_parser.add_argument("--sensor", help="millidegree-Celsius sysfs sensor path")
    auto_parser.add_argument("--once", action="store_true", help=argparse.SUPPRESS)
    auto_parser.add_argument("--verbose", action="store_true")

    daemon_parser = subparsers.add_parser(
        "daemon", help="run the persistent configured controller"
    )
    daemon_parser.add_argument("--config", default="/etc/razer-cooling-pad.conf")
    daemon_parser.add_argument(
        "--status-file", default="/run/razer-cooling-pad/status.json"
    )
    daemon_parser.add_argument("--once", action="store_true", help=argparse.SUPPRESS)
    return parser


def _pad(path: str | None) -> CoolingPad:
    return CoolingPad(Path(path) if path else discover_device())


def _sensor(path: str | None) -> TemperatureSensor:
    return TemperatureSensor(Path(path), Path(path).name) if path else discover_sensor()


def run_auto(args: argparse.Namespace) -> int:
    if not math.isfinite(args.interval) or args.interval <= 0:
        raise ValueError("interval must be finite and greater than zero")
    pad = _pad(args.device)
    try:
        sensor = _sensor(args.sensor)
    except SensorNotFound:
        pad.set_rpm(MAX_RPM)
        raise
    controller = Controller(pad, sensor, parse_curve(args.curve))
    LOG.info("device=%s sensor=%s curve=%s", pad.path, sensor.path, args.curve)
    while True:
        try:
            sample = controller.step()
            if args.verbose or sample.changed or sample.failsafe:
                if sample.failsafe:
                    LOG.error("sensor unavailable; failsafe fan=%d RPM", sample.rpm)
                else:
                    LOG.info(
                        "temperature=%.1f C fan=%d RPM",
                        sample.temperature_c,
                        sample.rpm,
                    )
        except SensorFailure as exc:
            LOG.warning("transient sensor read failure: %s", exc)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(args.interval)


def run_daemon_command(args: argparse.Namespace) -> int:
    config = load_config(Path(args.config))
    pad = _pad(args.device)
    sensor = None
    if config.mode == "auto":
        try:
            sensor = _sensor(None)
        except SensorNotFound:
            pad.set_rpm(MAX_RPM)
            raise
    LOG.info("device=%s mode=%s config=%s", pad.path, config.mode, args.config)
    return run_daemon(
        config,
        pad,
        sensor,
        Path(args.status_file),
        once=args.once,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )

    if args.command == "set":
        response = _pad(args.device).set_rpm(args.rpm)
        print(f"fan={response.rpm} RPM status=success")
        return 0
    if args.command == "status":
        response = _pad(args.device).status()
        print(f"fan={response.rpm} RPM status=success")
        return 0
    if args.command == "discover":
        print(f"device={_pad(args.device).path}")
        print(f"sensor={discover_sensor().path}")
        return 0
    if args.command == "daemon":
        return run_daemon_command(args)
    if args.command == "auto":
        try:
            return run_auto(args)
        except KeyboardInterrupt:
            return 0
    raise AssertionError("unreachable")
