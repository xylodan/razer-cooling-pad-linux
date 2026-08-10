import unittest
from unittest.mock import patch

from razer_cooling_pad.controller import Controller
from razer_cooling_pad.curve import FanCurve
from razer_cooling_pad.protocol import CommandFailed


class ManualClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeSensor:
    def __init__(self, values):
        self.values = iter(values)

    def read_celsius(self):
        value = next(self.values)
        if isinstance(value, Exception):
            raise value
        return value


class FakePad:
    def __init__(self, current_rpm=500, *, clock=None, command_latency=0.0):
        self.rpms = []
        self.current_rpm = current_rpm
        self.status_reads = 0
        self.clock = clock
        self.command_latency = command_latency

    def status(self):
        self.status_reads += 1
        return type("Response", (), {"rpm": self.current_rpm})()

    def set_rpm(self, rpm):
        self.rpms.append(rpm)
        self.current_rpm = rpm
        if self.clock is not None:
            self.clock.advance(self.command_latency)
        return type("Response", (), {"rpm": rpm})()


class BrokenStatusPad(FakePad):
    def __init__(self, error, **kwargs):
        super().__init__(**kwargs)
        self.error = error

    def status(self):
        self.status_reads += 1
        raise self.error


class ControllerTests(unittest.TestCase):
    def make_controller(self, pad, temperatures, clock, **kwargs):
        return Controller(
            pad,
            FakeSensor(temperatures),
            FanCurve([(40, 500), (80, 3200)]),
            monotonic=clock,
            **kwargs,
        )

    def test_rejects_non_finite_ramp_duration(self):
        for ramp_seconds in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(ramp_seconds=ramp_seconds), self.assertRaisesRegex(
                ValueError, "finite"
            ):
                self.make_controller(
                    FakePad(),
                    [40.0],
                    ManualClock(),
                    ramp_seconds=ramp_seconds,
                )

    def test_one_shot_advances_one_native_step_toward_target(self):
        for start_rpm, temperature, expected_rpm in (
            (500, 80.0, 550),
            (3200, 40.0, 3150),
        ):
            with self.subTest(start_rpm=start_rpm):
                controller = self.make_controller(
                    FakePad(current_rpm=start_rpm),
                    [temperature],
                    ManualClock(),
                )

                sample = controller.step(one_shot=True)

                self.assertEqual(sample.rpm, expected_rpm)
                self.assertTrue(sample.changed)

    def test_full_range_slew_uses_four_seconds_of_elapsed_time(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=500)
        controller = self.make_controller(pad, [80.0, 80.0, 80.0], clock)

        initial = controller.step()
        clock.advance(2.0)
        halfway = controller.step()
        clock.advance(2.0)
        complete = controller.step()

        self.assertEqual(initial.rpm, 500)
        self.assertEqual(halfway.rpm, 1850)
        self.assertEqual(complete.rpm, 3200)
        self.assertEqual(pad.rpms, [1850, 3200])
        self.assertEqual(controller.target_rpm, 3200)

    def test_full_range_slew_finishes_at_four_seconds_with_quarter_second_ticks(self):
        for start_rpm, temperature, expected_rpm in (
            (500, 80.0, 3200),
            (3200, 40.0, 500),
        ):
            with self.subTest(start_rpm=start_rpm):
                clock = ManualClock()
                pad = FakePad(current_rpm=start_rpm)
                controller = self.make_controller(
                    pad,
                    [temperature] * 17,
                    clock,
                )

                sample = controller.step()
                for _ in range(16):
                    clock.advance(0.25)
                    sample = controller.step()

                self.assertEqual(clock.now, 4.0)
                self.assertEqual(sample.rpm, expected_rpm)

    def test_target_change_redirects_slew_from_current_command(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=500)
        controller = self.make_controller(pad, [80.0, 80.0, 40.0], clock)

        controller.step()
        clock.advance(2.0)
        controller.step()
        clock.advance(0.2)
        redirected = controller.step()

        self.assertEqual(pad.rpms, [1850, 1750])
        self.assertEqual(redirected.rpm, 1750)
        self.assertEqual(controller.target_rpm, 500)

    def test_critical_temperature_preempts_a_downward_ramp_immediately(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=3200)
        controller = self.make_controller(pad, [40.0, 40.0, 90.0], clock)

        controller.step()
        clock.advance(1.0)
        controller.step()
        critical = controller.step()

        self.assertEqual(pad.rpms, [2550, 3200])
        self.assertEqual(critical.rpm, 3200)
        self.assertEqual(controller.target_rpm, 3200)

    def test_hid_call_latency_counts_toward_elapsed_slew_time(self):
        clock = ManualClock()
        pad = FakePad(
            current_rpm=500,
            clock=clock,
            command_latency=0.5,
        )
        controller = self.make_controller(pad, [80.0, 80.0, 80.0], clock)

        controller.step()
        clock.advance(1.0)
        controller.step()
        controller.step()

        self.assertEqual(pad.rpms, [1150, 1500])

    def test_sensor_is_read_before_startup_status(self):
        events = []
        clock = ManualClock()

        class OrderedSensor:
            def read_celsius(self):
                events.append("temperature")
                return 80.0

        class OrderedPad(FakePad):
            def status(self):
                events.append("status")
                return super().status()

        controller = Controller(
            OrderedPad(),
            OrderedSensor(),
            FanCurve([(40, 500), (80, 3200)]),
            monotonic=clock,
        )

        controller.step()

        self.assertEqual(events, ["temperature", "status"])

    def test_status_failures_start_at_maximum_instead_of_unthrottled_decrease(self):
        for error in (OSError("status unavailable"), CommandFailed("bad response")):
            with self.subTest(error=type(error).__name__):
                clock = ManualClock()
                pad = BrokenStatusPad(error, current_rpm=1800)
                controller = self.make_controller(pad, [40.0, 40.0], clock)

                initial = controller.step()
                clock.advance(1.0)
                descending = controller.step()

                self.assertEqual(initial.rpm, 3200)
                self.assertEqual(descending.rpm, 2550)
                self.assertEqual(pad.rpms, [3200, 2550])

    def test_critical_temperature_commands_maximum_even_if_status_fails(self):
        clock = ManualClock()
        pad = BrokenStatusPad(CommandFailed("bad response"), current_rpm=1050)
        controller = self.make_controller(pad, [90.0], clock)

        sample = controller.step()

        self.assertEqual(sample.rpm, 3200)
        self.assertEqual(pad.rpms, [3200])
        self.assertEqual(pad.status_reads, 0)

    def test_first_sensor_failure_preempts_a_downward_ramp_immediately(self):
        clock = ManualClock()
        error = OSError("sensor vanished")
        pad = FakePad(current_rpm=3200)
        controller = self.make_controller(
            pad,
            [40.0, 40.0, error],
            clock,
        )

        controller.step()
        clock.advance(1.0)
        controller.step()
        failsafe = controller.step()

        self.assertEqual(pad.rpms, [2550, 3200])
        self.assertEqual(failsafe.rpm, 3200)
        self.assertTrue(failsafe.failsafe)

    def test_each_step_uses_the_direct_curve_target(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=1100)
        controller = Controller(
            pad,
            FakeSensor([50.0, 60.0]),
            FanCurve([(40, 600), (60, 1600)]),
            monotonic=clock,
        )

        first = controller.step()
        clock.advance(1.0)
        second = controller.step()

        self.assertEqual(first.rpm, 1100)
        self.assertEqual(second.rpm, 1600)
        self.assertEqual(controller.target_rpm, 1600)
        self.assertEqual(pad.rpms, [1600])

    def test_does_not_resend_unchanged_speed(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=1100)
        controller = Controller(
            pad,
            FakeSensor([50.0, 50.0]),
            FanCurve([(40, 600), (60, 1600)]),
            monotonic=clock,
        )

        controller.step()
        clock.advance(1.0)
        controller.step()

        self.assertEqual(pad.rpms, [])
        self.assertEqual(pad.status_reads, 1)

    def test_normal_slew_never_uses_blocking_sleep(self):
        clock = ManualClock()
        pad = FakePad(current_rpm=500)
        controller = self.make_controller(pad, [80.0, 80.0], clock)

        with patch(
            "razer_cooling_pad.controller.time.sleep",
            side_effect=AssertionError("blocking sleep called"),
        ):
            controller.step()
            clock.advance(4.0)
            controller.step()

        self.assertEqual(pad.rpms, [3200])


if __name__ == "__main__":
    unittest.main()
