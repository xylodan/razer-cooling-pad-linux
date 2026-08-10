import unittest
from argparse import Namespace
from unittest.mock import patch

from razer_cooling_pad.cli import (
    DEFAULT_CURVE,
    build_parser,
    run_auto,
    run_daemon_command,
)
from razer_cooling_pad.config import ControllerConfig
from razer_cooling_pad.controller import Sample
from razer_cooling_pad.sensors import SensorNotFound


class CliTests(unittest.TestCase):
    def test_auto_uses_safe_default_curve(self):
        args = build_parser().parse_args(["auto"])
        self.assertEqual(args.curve, DEFAULT_CURVE)
        self.assertEqual(args.interval, 2.0)

    def test_set_command_accepts_rpm(self):
        args = build_parser().parse_args(["set", "1250"])
        self.assertEqual(args.rpm, 1250)

    def test_explicit_sensor_path_is_preserved(self):
        args = build_parser().parse_args(
            ["auto", "--sensor", "/sys/class/thermal/thermal_zone6/temp"]
        )
        self.assertEqual(args.sensor, "/sys/class/thermal/thermal_zone6/temp")

    def _auto_args(self, **overrides):
        values = {
            "device": None,
            "sensor": None,
            "curve": DEFAULT_CURVE,
            "interval": 2.0,
            "once": True,
            "verbose": False,
        }
        values.update(overrides)
        return Namespace(**values)

    def test_auto_rejects_non_finite_interval(self):
        for interval in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(interval=interval), self.assertRaisesRegex(
                ValueError, "finite"
            ):
                run_auto(self._auto_args(interval=interval))

    def test_auto_rejects_interval_below_actuator_tick(self):
        with self.assertRaisesRegex(ValueError, "0.25"):
            run_auto(self._auto_args(interval=0.1))

    @patch("razer_cooling_pad.cli._sensor", side_effect=SensorNotFound("missing"))
    @patch("razer_cooling_pad.cli._pad")
    def test_sensor_discovery_failure_commands_failsafe_before_exit(
        self, pad_factory, _sensor
    ):
        pad = pad_factory.return_value
        with self.assertRaises(SensorNotFound):
            run_auto(self._auto_args())
        pad.set_rpm.assert_called_once_with(3200)

    @patch("razer_cooling_pad.cli._sensor")
    @patch("razer_cooling_pad.cli._pad")
    def test_once_commands_failsafe_on_first_sensor_read_failure(
        self, pad_factory, sensor_factory
    ):
        sensor_factory.return_value.read_celsius.side_effect = OSError("read failed")
        result = run_auto(self._auto_args())
        self.assertEqual(result, 0)
        pad_factory.return_value.set_rpm.assert_called_once_with(3200)

    @patch("razer_cooling_pad.cli.Controller")
    @patch("razer_cooling_pad.cli._sensor")
    @patch("razer_cooling_pad.cli._pad")
    def test_auto_once_requests_one_safe_slew_step(
        self,
        _pad_factory,
        _sensor_factory,
        controller_factory,
    ):
        controller_factory.return_value.step.return_value = Sample(50.0, 550, True)

        result = run_auto(self._auto_args(once=True))

        self.assertEqual(result, 0)
        controller_factory.return_value.step.assert_called_once_with(one_shot=True)

    @patch("razer_cooling_pad.cli.time.sleep", side_effect=KeyboardInterrupt)
    @patch("razer_cooling_pad.cli.Controller")
    @patch("razer_cooling_pad.cli._sensor")
    @patch("razer_cooling_pad.cli._pad")
    def test_auto_cli_uses_quarter_second_actuator_ticks(
        self,
        _pad_factory,
        _sensor_factory,
        controller_factory,
        sleep,
    ):
        controller_factory.return_value.step.return_value = Sample(50.0, 900, False)

        with self.assertRaises(KeyboardInterrupt):
            run_auto(self._auto_args(once=False, interval=2.0))

        sleep.assert_called_once_with(0.25)

    @patch("razer_cooling_pad.cli.run_daemon")
    @patch("razer_cooling_pad.cli._pad")
    @patch("razer_cooling_pad.cli.load_config")
    def test_daemon_manual_mode_does_not_discover_sensor(
        self, load, pad_factory, daemon_runner
    ):
        load.return_value = ControllerConfig(mode="manual", manual_rpm=1400)
        args = build_parser().parse_args(["daemon", "--once"])
        with patch("razer_cooling_pad.cli._sensor") as sensor_factory:
            result = run_daemon_command(args)
        self.assertEqual(result, daemon_runner.return_value)
        sensor_factory.assert_not_called()
        daemon_runner.assert_called_once()

    def test_daemon_uses_fixed_config_and_status_defaults(self):
        args = build_parser().parse_args(["daemon"])
        self.assertEqual(args.config, "/etc/razer-cooling-pad.conf")
        self.assertEqual(args.status_file, "/run/razer-cooling-pad/status.json")


if __name__ == "__main__":
    unittest.main()
