import fcntl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from razer_cooling_pad.device import CoolingPad, DeviceNotFound, discover_device


class DeviceDiscoveryTests(unittest.TestCase):
    def test_finds_feature_report_interface_not_button_interface(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, descriptor in (
                ("hidraw2", bytes.fromhex("05 0c 95 0e 81 00")),
                ("hidraw3", bytes.fromhex("05 0c 95 5a b1 01")),
            ):
                device = root / name / "device"
                device.mkdir(parents=True)
                (device / "uevent").write_text(
                    "HID_ID=0003:00001532:00000F43\n", encoding="utf-8"
                )
                (device / "report_descriptor").write_bytes(descriptor)
            self.assertEqual(
                discover_device(sysfs_root=root, dev_root=Path("/dev")),
                Path("/dev/hidraw3"),
            )

    def test_raises_clear_error_when_pad_is_missing(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(
            DeviceNotFound
        ):
            discover_device(sysfs_root=Path(directory))


class CoolingPadTests(unittest.TestCase):
    def test_set_rpm_sends_report_then_decodes_returned_state(self):
        calls = []
        state = bytearray(91)

        def fake_ioctl(_fd, request, buffer, _mutate):
            calls.append(request)
            if len(calls) == 1:  # SET_FEATURE
                self.assertEqual(buffer[11], 16)
                state[:] = buffer
                return len(buffer)
            buffer[:] = state
            buffer[1] = 0x02
            return len(buffer)

        with tempfile.NamedTemporaryFile() as file:
            pad = CoolingPad(Path(file.name), ioctl=fake_ioctl)
            self.assertEqual(pad.set_rpm(800).rpm, 800)
        self.assertEqual(len(calls), 2)

    def test_set_rpm_retries_a_busy_response_on_same_locked_descriptor(self):
        calls = []
        state = bytearray(91)

        def fake_ioctl(fd, _request, buffer, _mutate):
            calls.append(fd)
            if len(calls) == 1:
                state[:] = buffer
            else:
                buffer[:] = state
                buffer[1] = 0x01 if len(calls) == 2 else 0x02
            return len(buffer)

        with (
            tempfile.NamedTemporaryFile() as file,
            patch("razer_cooling_pad.device.time.sleep") as slept,
        ):
            pad = CoolingPad(Path(file.name), ioctl=fake_ioctl)
            self.assertEqual(pad.set_rpm(800).rpm, 800)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(set(calls)), 1)
        slept.assert_called_once_with(0.05)

    def test_set_and_get_share_one_locked_file_descriptor(self):
        calls = []
        locks = []
        state = bytearray(91)

        def fake_ioctl(fd, _request, buffer, _mutate):
            calls.append(fd)
            if len(calls) == 1:
                state[:] = buffer
            else:
                buffer[:] = state
                buffer[1] = 0x02
            return len(buffer)

        with (
            patch("razer_cooling_pad.device.os.open", return_value=42) as opened,
            patch("razer_cooling_pad.device.os.close") as closed,
            patch(
                "razer_cooling_pad.device.fcntl.flock",
                side_effect=lambda fd, op: locks.append((fd, op)),
            ),
        ):
            pad = CoolingPad(Path("/dev/hidraw-test"), ioctl=fake_ioctl)
            pad.set_rpm(800)
        opened.assert_called_once()
        closed.assert_called_once_with(42)
        self.assertEqual(calls, [42, 42])
        self.assertEqual(locks[0], (42, fcntl.LOCK_EX))
        self.assertEqual(locks[-1], (42, fcntl.LOCK_UN))


if __name__ == "__main__":
    unittest.main()
