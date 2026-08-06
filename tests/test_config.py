import tempfile
import unittest
from pathlib import Path

from razer_cooling_pad.config import (
    BALANCED_CURVE,
    PRESETS,
    ControllerConfig,
    load_config,
    parse_config,
    serialize_config,
)
from razer_cooling_pad.curve import parse_curve


class ConfigTests(unittest.TestCase):
    def test_missing_config_uses_balanced_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load_config(Path(directory) / "missing.conf")
        self.assertEqual(config.mode, "auto")
        self.assertEqual(config.curve, BALANCED_CURVE)
        self.assertEqual(config.manual_rpm, 1200)
        self.assertEqual(config.interval, 2.0)

    def test_config_round_trip_preserves_valid_values(self):
        original = ControllerConfig(
            mode="manual", curve=PRESETS["quiet"], manual_rpm=1450, interval=3.5
        )
        self.assertEqual(parse_config(serialize_config(original)), original)

    def test_away_preset_keeps_a_high_floor_and_reaches_full_power_early(self):
        away = parse_config(
            serialize_config(ControllerConfig(curve=PRESETS["away"]))
        )
        curve = parse_curve(away.curve)
        self.assertGreaterEqual(curve.rpm_at(40), 1800)
        self.assertEqual(curve.rpm_at(70), 3200)

    def test_invalid_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "mode"):
            parse_config("[controller]\nmode = turbo\n")

    def test_invalid_curve_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "RPM"):
            parse_config("[controller]\ncurve = 40:100,90:3200\n")

    def test_unknown_setting_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown"):
            parse_config("[controller]\nmode = auto\ncommand = rm -rf /\n")
        with self.assertRaisesRegex(ValueError, "unknown"):
            parse_config("[DEFAULT]\ncommand = rm -rf /\n[controller]\nmode = auto\n")

    def test_non_finite_interval_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            parse_config("[controller]\ninterval = nan\n")


if __name__ == "__main__":
    unittest.main()
