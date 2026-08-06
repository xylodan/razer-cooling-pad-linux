"""Unprivileged Tk control panel for the cooling-pad daemon."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PRESETS, ControllerConfig, load_config, serialize_config
from .curve import FanCurve, parse_curve

CONFIG_PATH = Path("/etc/razer-cooling-pad.conf")
STATUS_PATH = Path("/run/razer-cooling-pad/status.json")
HELPER = "/usr/local/libexec/razer-cooling-pad-config-helper"
SERVICE = "razer-cooling-pad.service"


def status_is_fresh(
    status: dict[str, Any],
    *,
    max_age: float,
    now: datetime | None = None,
) -> bool:
    value = status.get("updated_at")
    if not isinstance(value, str):
        return False
    try:
        updated = datetime.fromisoformat(value)
    except ValueError:
        return False
    if updated.tzinfo is None:
        return False
    current = datetime.now(timezone.utc) if now is None else now
    age = (current - updated.astimezone(timezone.utc)).total_seconds()
    return 0 <= age <= max_age


class ControlClient:
    def __init__(
        self,
        *,
        config_path: Path = CONFIG_PATH,
        status_path: Path = STATUS_PATH,
        run: Callable[..., Any] = subprocess.run,
    ) -> None:
        self.config_path = config_path
        self.status_path = status_path
        self.run = run

    def read_config(self) -> ControllerConfig:
        return load_config(self.config_path)

    def read_status(self) -> dict[str, Any] | None:
        try:
            text = self.status_path.read_text(encoding="utf-8")
            if len(text) > 65_536:
                return None
            value = json.loads(text)
        except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(value, dict):
            return None
        mode = value.get("mode")
        rpm = value.get("rpm")
        temperature = value.get("temperature_c")
        failsafe = value.get("failsafe")
        error = value.get("error")
        if mode is not None and mode not in {"auto", "manual"}:
            return None
        if rpm is not None and (
            isinstance(rpm, bool) or not isinstance(rpm, int) or not 500 <= rpm <= 3200
        ):
            return None
        if temperature is not None and (
            isinstance(temperature, bool)
            or not isinstance(temperature, (int, float))
            or not math.isfinite(temperature)
            or not 0 <= temperature <= 120
        ):
            return None
        if failsafe is not None and not isinstance(failsafe, bool):
            return None
        if error is not None and (not isinstance(error, str) or len(error) > 1024):
            return None
        return value

    def apply(self, config: ControllerConfig) -> None:
        self.run(
            ["pkexec", HELPER, "apply"],
            input=serialize_config(config),
            text=True,
            capture_output=True,
            check=True,
        )

    def set_start_on_boot(self, enabled: bool) -> None:
        self.run(
            ["pkexec", HELPER, "enable" if enabled else "disable"],
            text=True,
            capture_output=True,
            check=True,
        )

    def service_state(self) -> tuple[bool, bool]:
        enabled = (
            self.run(
                ["systemctl", "is-enabled", "--quiet", SERVICE],
                capture_output=True,
            ).returncode
            == 0
        )
        active = (
            self.run(
                ["systemctl", "is-active", "--quiet", SERVICE],
                capture_output=True,
            ).returncode
            == 0
        )
        return enabled, active


class CoolingPadApp:
    def __init__(
        self, root: Any, client: ControlClient, tk: Any, ttk: Any, messagebox: Any
    ):
        self.root = root
        self.client = client
        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.curve_rows: list[tuple[Any, Any]] = []

        root.title("Razer Cooling Pad")
        root.minsize(760, 660)
        root.option_add("*Font", ("Sans", 10))

        try:
            config = client.read_config()
            self.config_warning = None
        except ValueError as exc:
            config = ControllerConfig()
            self.config_warning = str(exc)

        self.mode = tk.StringVar(value=config.mode)
        self.manual_rpm = tk.IntVar(value=config.manual_rpm)
        self.interval = tk.DoubleVar(value=config.interval)
        self.start_on_boot = tk.BooleanVar(value=False)
        self.temperature_text = tk.StringVar(value="—")
        self.rpm_text = tk.StringVar(value="—")
        self.mode_text = tk.StringVar(value=config.mode.title())
        self.service_text = tk.StringVar(value="Checking…")
        self.status_detail = tk.StringVar(value="Waiting for controller status")

        self._build(config)
        self._refresh_service_state()
        self._poll_status()
        if self.config_warning:
            root.after(
                100,
                lambda: messagebox.showwarning(
                    "Invalid settings",
                    f"The saved configuration is invalid; defaults are shown.\n\n{self.config_warning}",
                ),
            )

    def _build(self, config: ControllerConfig) -> None:
        ttk = self.ttk
        container = ttk.Frame(self.root, padding=18)
        container.pack(fill="both", expand=True)

        title = ttk.Label(
            container, text="Razer Cooling Pad", font=("Sans", 20, "bold")
        )
        title.pack(anchor="w")
        ttk.Label(
            container,
            text="Live controller status and temperature-based fan settings",
        ).pack(anchor="w", pady=(0, 14))

        status = ttk.LabelFrame(container, text="Live status", padding=12)
        status.pack(fill="x")
        for column, (label, variable) in enumerate(
            (
                ("CPU temperature", self.temperature_text),
                ("Commanded RPM", self.rpm_text),
                ("Mode", self.mode_text),
                ("Service", self.service_text),
            )
        ):
            cell = ttk.Frame(status)
            cell.grid(row=0, column=column, sticky="ew", padx=8)
            ttk.Label(cell, text=label).pack(anchor="w")
            ttk.Label(cell, textvariable=variable, font=("Sans", 14, "bold")).pack(
                anchor="w"
            )
            status.columnconfigure(column, weight=1)
        ttk.Label(status, textvariable=self.status_detail).grid(
            row=1, column=0, columnspan=4, sticky="w", padx=8, pady=(10, 0)
        )

        controls = ttk.LabelFrame(container, text="Control mode", padding=12)
        controls.pack(fill="x", pady=(14, 0))
        ttk.Radiobutton(
            controls,
            text="Automatic temperature curve",
            variable=self.mode,
            value="auto",
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            controls, text="Manual fixed speed", variable=self.mode, value="manual"
        ).grid(row=1, column=0, sticky="w", pady=(7, 0))
        self.manual_scale = ttk.Scale(
            controls,
            from_=500,
            to=3200,
            variable=self.manual_rpm,
            command=self._round_manual_rpm,
        )
        self.manual_scale.grid(row=1, column=1, sticky="ew", padx=(18, 8))
        ttk.Label(controls, textvariable=self.manual_rpm, width=5).grid(row=1, column=2)
        ttk.Label(controls, text="RPM").grid(row=1, column=3, sticky="w")
        controls.columnconfigure(1, weight=1)

        curve_frame = ttk.LabelFrame(container, text="Automatic fan curve", padding=12)
        curve_frame.pack(fill="both", expand=True, pady=(14, 0))
        presets = ttk.Frame(curve_frame)
        presets.pack(fill="x")
        ttk.Label(presets, text="Presets:").pack(side="left")
        for name in ("quiet", "balanced", "performance", "away"):
            ttk.Button(
                presets,
                text="Away (mining)" if name == "away" else name.title(),
                command=lambda selected=name: self._select_preset(selected),
            ).pack(side="left", padx=(7, 0))
        ttk.Label(presets, text="Update interval:").pack(side="left", padx=(16, 5))
        ttk.Spinbox(
            presets,
            from_=0.25,
            to=60,
            increment=0.25,
            width=6,
            textvariable=self.interval,
        ).pack(side="left")
        ttk.Label(presets, text="seconds").pack(side="left", padx=(4, 0))
        ttk.Label(
            curve_frame,
            text=(
                "Presets load editable starting points. Change any °C or RPM value "
                "below, then Apply settings."
            ),
        ).pack(anchor="w", pady=(8, 0))

        editor = ttk.Frame(curve_frame)
        editor.pack(fill="both", expand=True, pady=(10, 0))
        self.canvas = self.tk.Canvas(
            editor,
            width=500,
            height=230,
            background="#151922",
            highlightthickness=1,
            highlightbackground="#343b49",
        )
        self.canvas.pack(side="left", fill="both", expand=True)
        self.points_frame = ttk.Frame(editor, padding=(12, 0, 0, 0))
        self.points_frame.pack(side="right", fill="y")
        self._set_curve(config.curve)

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(14, 0))
        ttk.Checkbutton(
            footer,
            text="Start controller automatically at boot",
            variable=self.start_on_boot,
            command=self._change_start_on_boot,
        ).pack(side="left")
        ttk.Button(
            footer, text="Restore defaults", command=self._restore_defaults
        ).pack(side="right")
        ttk.Button(footer, text="Apply settings", command=self._apply).pack(
            side="right", padx=(0, 8)
        )

    def _select_preset(self, name: str) -> None:
        self.mode.set("auto")
        self._set_curve(PRESETS[name])

    def _set_curve(self, value: str) -> None:
        curve = parse_curve(value)
        for widget in self.points_frame.winfo_children():
            widget.destroy()
        self.curve_rows.clear()
        self.ttk.Label(self.points_frame, text="°C", font=("Sans", 9, "bold")).grid(
            row=0, column=0
        )
        self.ttk.Label(self.points_frame, text="RPM", font=("Sans", 9, "bold")).grid(
            row=0, column=1
        )
        for row, (temperature, rpm) in enumerate(curve.points, start=1):
            temperature_var = self.tk.DoubleVar(value=temperature)
            rpm_var = self.tk.IntVar(value=rpm)
            temperature_var.trace_add("write", self._redraw_callback)
            rpm_var.trace_add("write", self._redraw_callback)
            self.ttk.Spinbox(
                self.points_frame,
                from_=0,
                to=120,
                increment=1,
                width=5,
                textvariable=temperature_var,
            ).grid(row=row, column=0, padx=(0, 5), pady=2)
            self.ttk.Spinbox(
                self.points_frame,
                from_=500,
                to=3200,
                increment=50,
                width=6,
                textvariable=rpm_var,
            ).grid(row=row, column=1, pady=2)
            self.curve_rows.append((temperature_var, rpm_var))
        self._redraw_curve()

    def _curve(self) -> FanCurve:
        return FanCurve(
            [(temperature.get(), rpm.get()) for temperature, rpm in self.curve_rows]
        )

    def _redraw_callback(self, *_args: Any) -> None:
        try:
            self._redraw_curve()
        except (ValueError, self.tk.TclError):
            pass

    def _redraw_curve(self) -> None:
        curve = self._curve()
        canvas = self.canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 500)
        height = max(canvas.winfo_height(), 230)
        left, right, top, bottom = 42, width - 18, 15, height - 30
        canvas.create_line(
            left, top, left, bottom, right, bottom, fill="#697386", width=1
        )
        for rpm in (500, 1400, 2300, 3200):
            y = bottom - (rpm - 500) / 2700 * (bottom - top)
            canvas.create_line(left, y, right, y, fill="#252b36")
            canvas.create_text(left - 5, y, text=str(rpm), fill="#a9b1c1", anchor="e")
        low_temp, high_temp = curve.points[0][0], curve.points[-1][0]
        span = max(high_temp - low_temp, 1)
        points = []
        for temperature, rpm in curve.points:
            x = left + (temperature - low_temp) / span * (right - left)
            y = bottom - (rpm - 500) / 2700 * (bottom - top)
            points.extend((x, y))
            canvas.create_text(x, bottom + 14, text=f"{temperature:g}°", fill="#a9b1c1")
        canvas.create_line(*points, fill="#55aaff", width=3, smooth=True)
        for index in range(0, len(points), 2):
            canvas.create_oval(
                points[index] - 4,
                points[index + 1] - 4,
                points[index] + 4,
                points[index + 1] + 4,
                fill="#8ec5ff",
                outline="",
            )

    def _round_manual_rpm(self, _value: str) -> None:
        self.manual_rpm.set(round(self.manual_rpm.get() / 50) * 50)

    def _current_config(self) -> ControllerConfig:
        curve = ",".join(
            f"{temperature.get():g}:{rpm.get()}" for temperature, rpm in self.curve_rows
        )
        return ControllerConfig(
            mode=self.mode.get(),
            curve=curve,
            manual_rpm=self.manual_rpm.get(),
            interval=self.interval.get(),
        ).validated()

    def _apply(self) -> None:
        try:
            self.client.apply(self._current_config())
        except (
            ValueError,
            OSError,
            subprocess.CalledProcessError,
            self.tk.TclError,
        ) as exc:
            detail = (
                exc.stderr.strip()
                if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
                else str(exc)
            )
            self.messagebox.showerror("Unable to apply settings", detail)
            return
        self.messagebox.showinfo(
            "Settings applied",
            "The controller has been restarted with the new settings.",
        )
        self._refresh_service_state()

    def _restore_defaults(self) -> None:
        defaults = ControllerConfig()
        self.mode.set(defaults.mode)
        self.manual_rpm.set(defaults.manual_rpm)
        self.interval.set(defaults.interval)
        self._set_curve(defaults.curve)

    def _refresh_service_state(self) -> bool:
        try:
            enabled, active = self.client.service_state()
        except OSError:
            enabled, active = False, False
        self.start_on_boot.set(enabled)
        self.service_text.set("Running" if active else "Stopped")
        return active

    def _change_start_on_boot(self) -> None:
        requested = self.start_on_boot.get()
        try:
            self.client.set_start_on_boot(requested)
        except (OSError, subprocess.CalledProcessError) as exc:
            self.start_on_boot.set(not requested)
            detail = (
                exc.stderr.strip()
                if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
                else str(exc)
            )
            self.messagebox.showerror("Unable to change startup", detail)
        self._refresh_service_state()

    def _poll_status(self) -> None:
        active = self._refresh_service_state()
        status = self.client.read_status()
        max_age = max(10.0, self._poll_interval() * 2.5)
        fresh = bool(status) and status_is_fresh(status, max_age=max_age)
        if not active:
            self.temperature_text.set("—")
            self.rpm_text.set("—")
            self.mode_text.set("—")
            self.status_detail.set("Controller service is stopped")
        elif status and fresh:
            temperature = status.get("temperature_c")
            rpm = status.get("rpm")
            self.temperature_text.set(
                "—" if temperature is None else f"{temperature:.1f} °C"
            )
            self.rpm_text.set("—" if rpm is None else f"{rpm} RPM")
            self.mode_text.set(str(status.get("mode", "—")).title())
            if status.get("failsafe"):
                self.status_detail.set(
                    "Failsafe active: temperature sensor unavailable"
                )
            elif status.get("error"):
                self.status_detail.set(f"Sensor warning: {status['error']}")
            else:
                self.status_detail.set("Controller status is current")
        else:
            self.temperature_text.set("—")
            self.rpm_text.set("—")
            self.mode_text.set("—")
            self.status_detail.set(
                "Controller status is stale"
                if status
                else "No runtime status available"
            )
        self.root.after(2000, self._poll_status)

    def _poll_interval(self) -> float:
        try:
            return self.interval.get()
        except self.tk.TclError:
            return 2.0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    smoke_test = arguments == ["--smoke-test"]
    if arguments and not smoke_test:
        print("usage: razer-cooling-pad-gui [--smoke-test]", file=sys.stderr)
        return 2
    try:
        import tkinter as tk
        from tkinter import messagebox, ttk
    except ImportError:
        print(
            "The GUI requires Tkinter (on Ubuntu: sudo apt install python3-tk)",
            file=sys.stderr,
        )
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"Unable to open the graphical display: {exc}", file=sys.stderr)
        return 1
    CoolingPadApp(root, ControlClient(), tk, ttk, messagebox)
    if smoke_test:
        root.after(100, root.destroy)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
