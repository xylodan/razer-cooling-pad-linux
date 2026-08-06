import unittest
from argparse import Namespace
from unittest.mock import patch

from razer_cooling_pad.cli import DEFAULT_CURVE, build_parser, run_auto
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
        values = dict(
            device=None,
            sensor=None,
            curve=DEFAULT_CURVE,
            interval=2.0,
            once=True,
            verbose=False,
        )
        values.update(overrides)
        return Namespace(**values)

    def test_auto_rejects_non_finite_interval(self):
        for interval in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(interval=interval):
                with self.assertRaisesRegex(ValueError, "finite"):
                    run_auto(self._auto_args(interval=interval))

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
    def test_once_returns_nonzero_on_sensor_read_failure(
        self, pad_factory, sensor_factory
    ):
        sensor_factory.return_value.read_celsius.side_effect = OSError("read failed")
        result = run_auto(self._auto_args())
        self.assertNotEqual(result, 0)
        pad_factory.return_value.set_rpm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
