"""Linux hidraw discovery and transport for the cooling pad."""
from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Callable
from pathlib import Path

from .protocol import (
    REPORT_LENGTH,
    CommandBusy,
    Response,
    build_fixed_rpm_report,
    decode_response,
)

HID_ID = "HID_ID=0003:00001532:00000F43"
FEATURE_SIGNATURE = bytes.fromhex("95 5a b1")

_IOC_NRBITS = 8
_IOC_TYPEBITS = 8
_IOC_SIZEBITS = 14
_IOC_NRSHIFT = 0
_IOC_TYPESHIFT = _IOC_NRSHIFT + _IOC_NRBITS
_IOC_SIZESHIFT = _IOC_TYPESHIFT + _IOC_TYPEBITS
_IOC_DIRSHIFT = _IOC_SIZESHIFT + _IOC_SIZEBITS
_IOC_READ = 2
_IOC_WRITE = 1


class DeviceNotFound(FileNotFoundError):
    """No supported cooling-pad feature interface was found."""


def _ioc(direction: int, kind: int, number: int, size: int) -> int:
    return (
        (direction << _IOC_DIRSHIFT)
        | (kind << _IOC_TYPESHIFT)
        | (number << _IOC_NRSHIFT)
        | (size << _IOC_SIZESHIFT)
    )


def _hid_ioctl(number: int, length: int) -> int:
    return _ioc(_IOC_READ | _IOC_WRITE, ord("H"), number, length)


def discover_device(
    sysfs_root: Path = Path("/sys/class/hidraw"),
    dev_root: Path = Path("/dev"),
) -> Path:
    for entry in sorted(sysfs_root.glob("hidraw*")):
        device_dir = entry / "device"
        try:
            uevent = (device_dir / "uevent").read_text(encoding="utf-8")
            descriptor = (device_dir / "report_descriptor").read_bytes()
        except (FileNotFoundError, PermissionError, OSError):
            continue
        if HID_ID in uevent.splitlines() and FEATURE_SIGNATURE in descriptor:
            return dev_root / entry.name
    raise DeviceNotFound(
        "Razer Laptop Cooling Pad 1532:0f43 feature interface was not found"
    )


class CoolingPad:
    def __init__(
        self,
        path: Path,
        *,
        ioctl: Callable[..., int] = fcntl.ioctl,
    ) -> None:
        self.path = path
        self._ioctl = ioctl

    def _set_feature(self, fd: int, report: bytes) -> None:
        data = bytearray(report)
        returned = self._ioctl(fd, _hid_ioctl(0x06, len(data)), data, True)
        if returned != len(data):
            raise OSError(f"short SET_FEATURE: {returned} of {len(data)} bytes")

    def _get_feature(self, fd: int) -> bytes:
        data = bytearray(REPORT_LENGTH)
        returned = self._ioctl(fd, _hid_ioctl(0x07, REPORT_LENGTH), data, True)
        if returned != REPORT_LENGTH:
            raise OSError(f"short GET_FEATURE: {returned} of {REPORT_LENGTH} bytes")
        return bytes(data)

    def set_rpm(self, rpm: int) -> Response:
        report = build_fixed_rpm_report(rpm)
        expected_rpm = report[11] * 50
        fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._set_feature(fd, report)
            for attempt in range(4):
                try:
                    return decode_response(
                        self._get_feature(fd), expected_rpm=expected_rpm
                    )
                except CommandBusy:
                    if attempt == 3:
                        raise
                    time.sleep(0.05 * (attempt + 1))
            raise AssertionError("unreachable")
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def status(self) -> Response:
        fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return decode_response(self._get_feature(fd))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
