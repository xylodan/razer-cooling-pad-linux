import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from razer_cooling_pad.config import PRESETS, ControllerConfig
from razer_cooling_pad.daemon import run_control_once, run_daemon


class FakePad:
    def __init__(self, current_rpm=500):
        self.commands = []
        self.current_rpm = current_rpm

    def status(self):
        return type("Response", (), {"rpm": self.current_rpm})()

    def set_rpm(self, rpm):
        self.commands.append(rpm)
        self.current_rpm = rpm
        return type("Response", (), {"rpm": rpm})()


class FakeSensor:
    path = Path("/sys/fake/temp")

    def __init__(self, temperature):
        self.temperature = temperature

    def read_celsius(self):
        if isinstance(self.temperature, BaseException):
            raise self.temperature
        return self.temperature


class ManualClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class DaemonTests(unittest.TestCase):
    def test_manual_mode_commands_selected_rpm_and_writes_status(self):
        pad = FakePad()
        config = ControllerConfig(mode="manual", manual_rpm=1450)
        with tempfile.TemporaryDirectory() as directory:
            status_path = Path(directory) / "status.json"
            run_control_once(config, pad, None, status_path)
            status = json.loads(status_path.read_text())
        self.assertEqual(pad.commands, [1450])
        self.assertEqual(status["mode"], "manual")
        self.assertEqual(status["rpm"], 1450)
        self.assertIsNone(status["temperature_c"])

    def test_manual_daemon_refreshes_command_and_status_each_interval(self):
        pad = FakePad()
        config = ControllerConfig(mode="manual", manual_rpm=1450, interval=2.0)
        sleeps = []

        def stop_after_two_intervals(interval):
            sleeps.append(interval)
            if len(sleeps) == 2:
                raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as directory:
            status_path = Path(directory) / "status.json"
            with self.assertRaises(KeyboardInterrupt):
                run_daemon(
                    config,
                    pad,
                    None,
                    status_path,
                    sleeper=stop_after_two_intervals,
                )

        self.assertEqual(pad.commands, [1450, 1450])
        self.assertEqual(sleeps, [2.0, 2.0])

    def test_auto_daemon_uses_quarter_second_actuator_ticks(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=500)
        sensor = FakeSensor(80.0)
        config = ControllerConfig(
            mode="auto",
            curve="40:500,80:3200",
            interval=2.0,
        )
        sleeps = []

        def advance_then_stop(interval):
            sleeps.append(interval)
            clock.advance(interval)
            if len(sleeps) == 5:
                raise KeyboardInterrupt

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("razer_cooling_pad.daemon.write_status") as status_writer,
            self.assertRaises(KeyboardInterrupt),
        ):
            status_path = Path(directory) / "status.json"
            run_daemon(
                config,
                pad,
                sensor,
                status_path,
                sleeper=advance_then_stop,
                monotonic=clock,
            )

        self.assertEqual(sleeps, [0.25] * 5)
        self.assertEqual(pad.commands, [650, 800, 1000, 1150])
        self.assertEqual(status_writer.call_count, 5)

    def test_auto_daemon_throttles_steady_state_status_writes(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=500)
        sensor = FakeSensor(40.0)
        config = ControllerConfig(
            mode="auto",
            curve="40:500,80:3200",
            interval=2.0,
        )
        sleeps = []

        def advance_then_stop(interval):
            sleeps.append(interval)
            clock.advance(interval)
            if len(sleeps) == 5:
                raise KeyboardInterrupt

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("razer_cooling_pad.daemon.write_status") as status_writer,
            self.assertRaises(KeyboardInterrupt),
        ):
            run_daemon(
                config,
                pad,
                sensor,
                Path(directory) / "status.json",
                sleeper=advance_then_stop,
                monotonic=clock,
            )

        self.assertEqual(sleeps, [0.25] * 5)
        status_writer.assert_called_once()

    def test_auto_mode_uses_curve_and_writes_temperature(self):
        pad = FakePad()
        sensor = FakeSensor(70.0)
        config = ControllerConfig(mode="auto", curve=PRESETS["quiet"])
        with tempfile.TemporaryDirectory() as directory:
            status_path = Path(directory) / "status.json"
            run_control_once(config, pad, sensor, status_path)
            status = json.loads(status_path.read_text())
        self.assertEqual(pad.commands, [550])
        self.assertEqual(status["mode"], "auto")
        self.assertEqual(status["temperature_c"], 70.0)
        self.assertEqual(status["rpm"], 550)

    def test_auto_once_commands_and_records_first_sensor_failure_failsafe(self):
        pad = FakePad(current_rpm=900)
        sensor = FakeSensor(OSError("sensor vanished"))
        config = ControllerConfig(mode="auto", curve=PRESETS["quiet"])
        with tempfile.TemporaryDirectory() as directory:
            status_path = Path(directory) / "status.json"
            result = run_daemon(config, pad, sensor, status_path, once=True)
            status = json.loads(status_path.read_text())

        self.assertEqual(result, 0)
        self.assertEqual(pad.commands, [3200])
        self.assertEqual(status["rpm"], 3200)
        self.assertTrue(status["failsafe"])


if __name__ == "__main__":
    unittest.main()
