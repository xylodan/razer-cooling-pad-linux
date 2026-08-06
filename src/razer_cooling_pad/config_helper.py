"""Narrow root helper for validated settings and systemd state changes."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from .config import parse_config, serialize_config

CONFIG_PATH = Path("/etc/razer-cooling-pad.conf")
SERVICE = "razer-cooling-pad.service"
MAX_CONFIG_BYTES = 16_384
Runner = Callable[[list[str]], None]


def _subprocess_runner(command: list[str]) -> None:
    subprocess.run(command, check=True)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def apply_config(
    text: str,
    *,
    path: Path = CONFIG_PATH,
    run: Runner = _subprocess_runner,
) -> None:
    if len(text.encode("utf-8")) > MAX_CONFIG_BYTES:
        raise ValueError(f"configuration exceeds {MAX_CONFIG_BYTES} bytes")
    canonical = serialize_config(parse_config(text))
    try:
        previous = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        previous = None
    _atomic_write(path, canonical)
    restart = ["systemctl", "try-restart", SERVICE]
    try:
        run(restart)
    except (OSError, subprocess.CalledProcessError):
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            _atomic_write(path, previous)
        try:
            run(restart)
        except (OSError, subprocess.CalledProcessError) as rollback_error:
            print(
                f"Warning: unable to restart restored cooling-pad configuration: {rollback_error}",
                file=sys.stderr,
            )
        raise


def run_system_action(action: str, *, run: Runner = _subprocess_runner) -> None:
    commands = {
        "enable": ["systemctl", "enable", "--now", SERVICE],
        "disable": ["systemctl", "disable", "--now", SERVICE],
    }
    try:
        command = commands[action]
    except KeyError as exc:
        raise ValueError("action must be enable or disable") from exc
    run(command)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if os.geteuid() != 0:
        print("This helper must be authorized through pkexec", file=sys.stderr)
        return 1
    if len(arguments) != 1 or arguments[0] not in {"apply", "enable", "disable"}:
        print(
            "usage: razer-cooling-pad-config-helper {apply|enable|disable}",
            file=sys.stderr,
        )
        return 2
    try:
        if arguments[0] == "apply":
            data = sys.stdin.buffer.read(MAX_CONFIG_BYTES + 1)
            if len(data) > MAX_CONFIG_BYTES:
                raise ValueError(f"configuration exceeds {MAX_CONFIG_BYTES} bytes")
            apply_config(data.decode("utf-8"))
        else:
            run_system_action(arguments[0])
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Unable to change cooling-pad settings: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
