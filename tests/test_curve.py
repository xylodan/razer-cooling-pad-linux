import unittest

from razer_cooling_pad.curve import FanCurve, parse_curve


class FanCurveTests(unittest.TestCase):
    def test_interpolates_between_temperature_points(self):
        curve = FanCurve([(40.0, 600), (60.0, 1600)])
        self.assertEqual(curve.rpm_at(50.0), 1100)

    def test_clamps_outside_curve_range(self):
        curve = FanCurve([(40.0, 600), (60.0, 1600)])
        self.assertEqual(curve.rpm_at(20.0), 600)
        self.assertEqual(curve.rpm_at(90.0), 1600)

    def test_rounds_to_supported_50_rpm_steps(self):
        curve = FanCurve([(40.0, 500), (60.0, 3200)])
        self.assertEqual(curve.rpm_at(41.0) % 50, 0)

    def test_parse_curve_accepts_cli_format(self):
        curve = parse_curve("40:600,60:1600,80:2800")
        self.assertEqual(curve.rpm_at(70.0), 2200)

    def test_rejects_non_increasing_temperatures(self):
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            FanCurve([(60.0, 1200), (60.0, 1600)])

    def test_rejects_single_point_curve(self):
        with self.assertRaisesRegex(ValueError, "at least two"):
            FanCurve([(60.0, 1200)])

    def test_rejects_curve_rpm_outside_hardware_steps(self):
        with self.assertRaisesRegex(ValueError, "50-RPM steps"):
            FanCurve([(40.0, 525), (70.0, 2000)])

    def test_rejects_more_points_than_the_gui_can_safely_render(self):
        with self.assertRaisesRegex(ValueError, "at most 20"):
            FanCurve([(float(index), 1000) for index in range(21)])

    def test_rejects_rpm_outside_device_limits(self):
        with self.assertRaisesRegex(ValueError, "500.*3200"):
            FanCurve([(40.0, 400), (80.0, 3000)])

    def test_rejects_non_finite_temperature_points(self):
        for temperature in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(temperature=temperature), self.assertRaisesRegex(
                ValueError, "finite"
            ):
                FanCurve([(temperature, 600), (80.0, 3000)])


if __name__ == "__main__":
    unittest.main()
