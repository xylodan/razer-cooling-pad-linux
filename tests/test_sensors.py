import tempfile
import unittest
from pathlib import Path

from razer_cooling_pad.sensors import SensorNotFound, TemperatureSensor, discover_sensor


class SensorTests(unittest.TestCase):
    def test_reads_millidegrees_as_celsius(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temp"
            path.write_text("47500\n", encoding="ascii")
            self.assertEqual(TemperatureSensor(path).read_celsius(), 47.5)

    def test_rejects_implausible_temperature(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temp"
            path.write_text("250000\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "implausible"):
                TemperatureSensor(path).read_celsius()

    def test_auto_discovery_prefers_cpu_package_sensor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            acpi = root / "thermal_zone0"
            package = root / "thermal_zone1"
            acpi.mkdir()
            package.mkdir()
            (acpi / "type").write_text("acpitz\n", encoding="ascii")
            (acpi / "temp").write_text("33000\n", encoding="ascii")
            (package / "type").write_text("x86_pkg_temp\n", encoding="ascii")
            (package / "temp").write_text("49000\n", encoding="ascii")
            sensor = discover_sensor(thermal_root=root, hwmon_root=root / "none")
            self.assertEqual(sensor.path, package / "temp")

    def test_auto_discovery_raises_when_no_cpu_sensor_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(SensorNotFound):
                discover_sensor(
                    thermal_root=Path(directory), hwmon_root=Path(directory) / "none"
                )


if __name__ == "__main__":
    unittest.main()
