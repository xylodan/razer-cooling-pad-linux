import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from razer_cooling_pad.config import ControllerConfig
from razer_cooling_pad.gui import ControlClient, CoolingPadApp, status_is_fresh


class GuiClientTests(unittest.TestCase):
    def test_blank_interval_uses_safe_polling_fallback(self):
        class FakeTclError(Exception):
            pass

        app = SimpleNamespace(
            interval=SimpleNamespace(get=lambda: (_ for _ in ()).throw(FakeTclError())),
            tk=SimpleNamespace(TclError=FakeTclError),
        )
        self.assertEqual(CoolingPadApp._poll_interval(app), 2.0)

    def test_apply_reports_temporarily_invalid_spinbox_text(self):
        class FakeTclError(Exception):
            pass

        errors = []
        app = SimpleNamespace(
            tk=SimpleNamespace(TclError=FakeTclError),
            client=SimpleNamespace(apply=lambda _config: self.fail("unexpected apply")),
            _current_config=lambda: (_ for _ in ()).throw(FakeTclError("expected number")),
            messagebox=SimpleNamespace(
                showerror=lambda title, detail: errors.append((title, detail))
            ),
        )
        CoolingPadApp._apply(app)
        self.assertEqual(errors[0][0], "Unable to apply settings")

    def test_selecting_preset_switches_back_to_automatic_mode(self):
        selected = []
        app = SimpleNamespace(
            mode=SimpleNamespace(set=lambda value: selected.append(("mode", value))),
            _set_curve=lambda value: selected.append(("curve", value)),
        )
        CoolingPadApp._select_preset(app, "away")
        self.assertEqual(selected[0], ("mode", "auto"))
        self.assertIn("40:1800", selected[1][1])

    def test_status_freshness_rejects_missing_invalid_and_old_timestamps(self):
        now = datetime(2026, 8, 6, tzinfo=timezone.utc)
        self.assertFalse(status_is_fresh({}, max_age=10, now=now))
        self.assertFalse(status_is_fresh({"updated_at": "not-a-date"}, max_age=10, now=now))
        self.assertFalse(
            status_is_fresh(
                {"updated_at": (now - timedelta(seconds=11)).isoformat()},
                max_age=10,
                now=now,
            )
        )
        self.assertTrue(
            status_is_fresh(
                {"updated_at": (now - timedelta(seconds=9)).isoformat()},
                max_age=10,
                now=now,
            )
        )

    def test_apply_uses_fixed_pkexec_helper_and_serialized_stdin(self):
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        client = ControlClient(run=run)
        client.apply(ControllerConfig(mode="manual", manual_rpm=1550))
        command, kwargs = calls[0]
        self.assertEqual(
            command,
            ["pkexec", "/usr/local/libexec/razer-cooling-pad-config-helper", "apply"],
        )
        self.assertIn("manual_rpm = 1550", kwargs["input"])
        self.assertTrue(kwargs["text"])
        self.assertTrue(kwargs["check"])
        self.assertNotIn("shell", kwargs)

    def test_start_on_boot_uses_helper_allowlisted_actions(self):
        calls = []

        def run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        client = ControlClient(run=run)
        client.set_start_on_boot(True)
        client.set_start_on_boot(False)
        self.assertEqual(calls[0][-1], "enable")
        self.assertEqual(calls[1][-1], "disable")

    def test_status_reader_tolerates_missing_and_malformed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "status.json"
            client = ControlClient(status_path=path)
            self.assertIsNone(client.read_status())
            path.write_text("not json")
            self.assertIsNone(client.read_status())
            path.write_text(json.dumps({"mode": "auto", "rpm": 1200}))
            self.assertEqual(client.read_status()["rpm"], 1200)
            path.write_text(json.dumps({"mode": "auto", "temperature_c": "hot"}))
            self.assertIsNone(client.read_status())


if __name__ == "__main__":
    unittest.main()
