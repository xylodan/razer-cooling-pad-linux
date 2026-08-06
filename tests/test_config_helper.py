import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from razer_cooling_pad.config import ControllerConfig, serialize_config
from razer_cooling_pad.config_helper import apply_config, run_system_action


class ConfigHelperTests(unittest.TestCase):
    def test_apply_writes_valid_config_and_restarts_service(self):
        calls = []
        config = ControllerConfig(mode="manual", manual_rpm=1500)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "controller.conf"
            apply_config(
                serialize_config(config),
                path=path,
                run=lambda command: calls.append(command),
            )
            saved = path.read_text()
            mode = stat.S_IMODE(path.stat().st_mode)
        self.assertEqual(saved, serialize_config(config))
        self.assertEqual(mode, 0o644)
        self.assertEqual(calls, [["systemctl", "try-restart", "razer-cooling-pad.service"]])

    def test_invalid_apply_preserves_existing_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "controller.conf"
            path.write_text(serialize_config(ControllerConfig()))
            before = path.read_text()
            with self.assertRaises(ValueError):
                apply_config(
                    "[controller]\nmode=unsafe\n",
                    path=path,
                    run=lambda command: self.fail(f"unexpected call: {command}"),
                )
            self.assertEqual(path.read_text(), before)

    def test_restart_failure_rolls_back_previous_config(self):
        calls = []

        def restart(command):
            calls.append(command)
            if len(calls) == 1:
                raise subprocess.CalledProcessError(1, command)

        old = serialize_config(ControllerConfig())
        new = serialize_config(ControllerConfig(mode="manual", manual_rpm=1800))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "controller.conf"
            path.write_text(old)
            with self.assertRaises(subprocess.CalledProcessError):
                apply_config(new, path=path, run=restart)
            self.assertEqual(path.read_text(), old)
        self.assertEqual(len(calls), 2)

    def test_service_actions_use_fixed_systemctl_arguments(self):
        calls = []
        run_system_action("enable", run=lambda command: calls.append(command))
        run_system_action("disable", run=lambda command: calls.append(command))
        self.assertEqual(
            calls,
            [
                ["systemctl", "enable", "--now", "razer-cooling-pad.service"],
                ["systemctl", "disable", "--now", "razer-cooling-pad.service"],
            ],
        )

    def test_unknown_service_action_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "action"):
            run_system_action("erase", run=lambda command: None)


if __name__ == "__main__":
    unittest.main()
