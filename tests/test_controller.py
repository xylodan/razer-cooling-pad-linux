import unittest

from razer_cooling_pad.controller import Controller, SensorFailure
from razer_cooling_pad.curve import FanCurve


class FakeSensor:
    def __init__(self, values):
        self.values = iter(values)

    def read_celsius(self):
        value = next(self.values)
        if isinstance(value, Exception):
            raise value
        return value


class FakePad:
    def __init__(self):
        self.rpms = []

    def set_rpm(self, rpm):
        self.rpms.append(rpm)
        return type("Response", (), {"rpm": rpm})()


class ControllerTests(unittest.TestCase):
    def test_applies_interpolated_curve(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0]),
            FanCurve([(40, 600), (60, 1600)]),
        )
        sample = controller.step()
        self.assertEqual(sample.rpm, 1100)
        self.assertEqual(pad.rpms, [1100])

    def test_smooths_short_temperature_spikes(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0, 60.0]),
            FanCurve([(40, 600), (60, 1600)]),
        )
        controller.step()
        sample = controller.step()
        self.assertEqual(sample.rpm, 1250)
        self.assertEqual(pad.rpms, [1100, 1250])

    def test_ignores_one_step_rpm_changes(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0, 51.0]),
            FanCurve([(40, 600), (60, 1600)]),
            smoothing_factor=1.0,
        )
        controller.step()
        sample = controller.step()
        self.assertEqual(sample.rpm, 1100)
        self.assertEqual(pad.rpms, [1100])

    def test_limits_rpm_changes_and_slows_decreases_more_than_increases(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0, 80.0, 40.0]),
            FanCurve([(40, 600), (80, 2600)]),
            smoothing_factor=1.0,
            cooling_smoothing_factor=1.0,
            minimum_rpm_decrease=100,
            cooling_samples_before_decrease=1,
        )
        controller.step()
        rising = controller.step()
        falling = controller.step()
        self.assertEqual(rising.rpm, 1300)
        self.assertEqual(falling.rpm, 1200)
        self.assertEqual(pad.rpms, [1100, 1300, 1200])

    def test_critical_raw_temperature_bypasses_smoothing_and_ramp_limit(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0, 90.0]),
            FanCurve([(40, 600), (90, 2800)]),
        )
        controller.step()
        sample = controller.step()
        self.assertEqual(sample.rpm, 3200)
        self.assertEqual(pad.rpms, [1050, 3200])

    def test_requires_sustained_cooling_before_decreasing_speed(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([60.0, 50.0, 50.0, 50.0, 50.0, 50.0]),
            FanCurve([(40, 600), (60, 1600)]),
            smoothing_factor=1.0,
            cooling_smoothing_factor=1.0,
        )
        samples = [controller.step() for _ in range(6)]
        self.assertEqual([sample.rpm for sample in samples], [1600] * 5 + [1500])
        self.assertEqual(pad.rpms, [1600, 1500])

    def test_cooling_temperature_is_smoothed_more_slowly_than_heating(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([60.0, 50.0]),
            FanCurve([(40, 600), (60, 1600)]),
            cooling_samples_before_decrease=1,
        )
        first = controller.step()
        second = controller.step()
        self.assertEqual(first.rpm, 1600)
        self.assertEqual(second.rpm, 1600)
        self.assertEqual(pad.rpms, [1600])

    def test_requires_two_hundred_rpm_gap_before_decreasing_speed(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([60.0, 58.0]),
            FanCurve([(40, 600), (60, 1600)]),
            cooling_smoothing_factor=1.0,
            cooling_samples_before_decrease=1,
        )
        first = controller.step()
        second = controller.step()
        self.assertEqual(first.rpm, 1600)
        self.assertEqual(second.rpm, 1600)
        self.assertEqual(pad.rpms, [1600])

    def test_critical_override_restarts_cooling_confirmation(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([60.0, 50.0, 50.0, 50.0, 50.0, 90.0] + [50.0] * 5),
            FanCurve([(40, 600), (90, 2800)]),
            smoothing_factor=1.0,
            cooling_smoothing_factor=1.0,
        )
        samples = [controller.step() for _ in range(11)]
        self.assertEqual([sample.rpm for sample in samples[5:]], [3200] * 5 + [3100])

    def test_sensor_failure_restarts_cooling_confirmation(self):
        pad = FakePad()
        error = OSError("sensor vanished")
        controller = Controller(
            pad,
            FakeSensor([60.0] + [50.0] * 4 + [error] * 3 + [50.0]),
            FanCurve([(40, 600), (60, 1600)]),
            smoothing_factor=1.0,
            cooling_smoothing_factor=1.0,
        )
        for _ in range(5):
            controller.step()
        with self.assertRaises(SensorFailure):
            controller.step()
        with self.assertRaises(SensorFailure):
            controller.step()
        failsafe = controller.step()
        recovered = controller.step()
        self.assertTrue(failsafe.failsafe)
        self.assertEqual(failsafe.rpm, 3200)
        self.assertEqual(recovered.rpm, 3200)

    def test_does_not_resend_unchanged_speed(self):
        pad = FakePad()
        controller = Controller(
            pad,
            FakeSensor([50.0, 50.1]),
            FanCurve([(40, 600), (60, 1600)]),
        )
        controller.step()
        controller.step()
        self.assertEqual(pad.rpms, [1100])

    def test_uses_maximum_rpm_after_three_sensor_failures(self):
        pad = FakePad()
        error = OSError("sensor vanished")
        controller = Controller(
            pad,
            FakeSensor([error, error, error]),
            FanCurve([(40, 600), (80, 2800)]),
        )
        with self.assertRaises(SensorFailure):
            controller.step()
        with self.assertRaises(SensorFailure):
            controller.step()
        sample = controller.step()
        self.assertTrue(sample.failsafe)
        self.assertEqual(sample.rpm, 3200)
        self.assertEqual(pad.rpms, [3200])


if __name__ == "__main__":
    unittest.main()
