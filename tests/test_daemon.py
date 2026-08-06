import json
import tempfile
import unittest
from pathlib import Path

from razer_cooling_pad.config import PRESETS, ControllerConfig
from razer_cooling_pad.daemon import run_control_once, run_daemon


class FakePad:
    def __init__(self):
        self.commands = []

    def set_rpm(self, rpm):
        self.commands.append(rpm)
        return type("Response", (), {"rpm": rpm})()


class FakeSensor:
    path = Path("/sys/fake/temp")

    def __init__(self, temperature):
        self.temperature = temperature

    def read_celsius(self):
        return self.temperature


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

    def test_auto_mode_uses_curve_and_writes_temperature(self):
        pad = FakePad()
        sensor = FakeSensor(70.0)
        config = ControllerConfig(mode="auto", curve=PRESETS["quiet"])
        with tempfile.TemporaryDirectory() as directory:
            status_path = Path(directory) / "status.json"
            run_control_once(config, pad, sensor, status_path)
            status = json.loads(status_path.read_text())
        self.assertEqual(pad.commands, [1300])
        self.assertEqual(status["mode"], "auto")
        self.assertEqual(status["temperature_c"], 70.0)
        self.assertEqual(status["rpm"], 1300)


if __name__ == "__main__":
    unittest.main()
