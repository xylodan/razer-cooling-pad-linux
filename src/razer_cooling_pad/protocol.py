"""Razer 90-byte feature-report protocol for RC21-02300 fan control."""
from __future__ import annotations

from dataclasses import dataclass

from .curve import MAX_RPM, MIN_RPM, RPM_STEP

REPORT_LENGTH = 91  # report ID byte + 90-byte Razer packet
SUCCESS = 0x02
STATUS_NAMES = {
    0x00: "new command",
    0x01: "busy",
    0x02: "success",
    0x03: "failure",
    0x04: "timeout",
    0x05: "unsupported",
}


class CommandFailed(RuntimeError):
    """The pad rejected a command or returned an invalid response."""


class CommandBusy(CommandFailed):
    """The pad is still processing the most recent command."""


@dataclass(frozen=True)
class Response:
    status: int
    rpm: int
    command_class: int
    command_id: int


def _checksum(report: bytes | bytearray) -> int:
    value = 0
    for byte in report[3:89]:
        value ^= byte
    return value


def normalize_rpm(rpm: int) -> int:
    if not MIN_RPM <= rpm <= MAX_RPM:
        raise ValueError(f"RPM must be between {MIN_RPM} and {MAX_RPM}")
    return int((rpm + RPM_STEP / 2) // RPM_STEP) * RPM_STEP


def build_fixed_rpm_report(rpm: int) -> bytes:
    normalized = normalize_rpm(rpm)
    raw = normalized // RPM_STEP
    report = bytearray(REPORT_LENGTH)
    report[2] = 0x02  # transaction ID
    report[6] = 0x03  # argument length
    report[7] = 0x0D  # fan command class
    report[8] = 0x01  # fixed-speed command
    report[9] = 0x01
    report[10] = 0x05
    report[11] = raw & 0xFF
    report[12] = 0x00  # padding; RPM is a one-byte value
    report[89] = _checksum(report)
    return bytes(report)


def decode_response(report: bytes, *, expected_rpm: int | None = None) -> Response:
    if len(report) != REPORT_LENGTH:
        raise CommandFailed(f"expected {REPORT_LENGTH}-byte response, got {len(report)}")
    if report[0] != 0:
        raise CommandFailed(f"unexpected feature report ID 0x{report[0]:02x}")
    if report[2] != 0x02:
        raise CommandFailed(f"unexpected transaction ID 0x{report[2]:02x}")
    if report[7] != 0x0D:
        raise CommandFailed(f"unexpected command class 0x{report[7]:02x}")
    if report[8] != 0x01:
        raise CommandFailed(f"unexpected command ID 0x{report[8]:02x}")
    if report[12] != 0:
        raise CommandFailed(f"response padding byte is 0x{report[12]:02x}, expected zero")
    if report[90] != 0:
        raise CommandFailed(f"reserved response byte is 0x{report[90]:02x}, expected zero")
    if _checksum(report) != report[89]:
        raise CommandFailed("device response checksum mismatch")
    status = report[1]
    if status != SUCCESS:
        name = STATUS_NAMES.get(status, "unknown status")
        if status == 0x01:
            raise CommandBusy(f"device reported {name} (0x{status:02x})")
        raise CommandFailed(f"device reported {name} (0x{status:02x})")
    raw_rpm = report[11]
    rpm = raw_rpm * RPM_STEP
    if not MIN_RPM <= rpm <= MAX_RPM:
        raise CommandFailed(
            f"device response RPM must be between {MIN_RPM} and {MAX_RPM}, got {rpm}"
        )
    if expected_rpm is not None and rpm != expected_rpm:
        raise CommandFailed(f"device returned {rpm} RPM, requested {expected_rpm} RPM")
    return Response(
        status=status,
        rpm=rpm,
        command_class=report[7],
        command_id=report[8],
    )
