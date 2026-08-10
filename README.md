# razer-cooling-pad-linux

Temperature-based fan control for the **Razer Laptop Cooling Pad RC21-02300**
(`1532:0f43`) on Linux.

Razer's pad can follow CPU/GPU temperature under Windows through Synapse 4,
but Razer does not provide Synapse for Linux. This project reads Linux's
CPU-package temperature sensor and sends fixed-RPM commands to the pad over
its hidraw feature-report interface, providing the missing automatic control
loop without Synapse or a kernel module.

> **Alpha hardware support:** currently tested on one RC21-02300 unit under
> Ubuntu. This project is not affiliated with or endorsed by Razer.

## What works

- Automatic CPU-temperature-to-RPM curve
- Linear interpolation between curve points
- Anti-pulsing temperature smoothing, RPM deadband, and asymmetric ramp limits
- Fixed speeds from 500 to 3200 RPM in 50-RPM steps
- Automatic discovery of the correct HID feature interface
- CPU package sensor discovery, with explicit sensor-path override
- Maximum-speed failsafe after three consecutive sensor failures
- Graphical laptop cooling-pad control panel with live temperature/RPM status, presets, manual control, and an editable curve graph
- Persistent settings and start-on-boot control
- Dedicated `razerpad` user/group permissions and a hardened systemd service
- No third-party Python runtime dependencies

RGB and the pad's Synapse Smart-mode profiles are not currently implemented.
The daemon provides equivalent adaptive behavior by calculating the desired
RPM in Linux.

## Quick start

```bash
git clone https://github.com/xylogg/razer-cooling-pad-linux.git
cd razer-cooling-pad-linux
sudo ./install.sh
sudo razer-cooling-pad discover
sudo razer-cooling-pad daemon --once
sudo systemctl enable --now razer-cooling-pad.service
razer-cooling-pad-gui
```

The GUI uses Python's Tk interface and Polkit for narrow, authenticated settings
changes. On Ubuntu desktop these are normally available; if not, install them:

```bash
sudo apt install python3-tk polkitd pkexec
```

Check the service:

```bash
systemctl status razer-cooling-pad.service
journalctl -u razer-cooling-pad.service -f
```

The installer creates a locked-down `razerpad` system user and group. The
systemd service runs as that user and is allowed to access only hidraw character
devices. The GUI itself remains unprivileged; applying settings invokes a fixed,
input-validating helper through Polkit. Configuration is stored in
`/etc/razer-cooling-pad.conf`, while live status is published under
`/run/razer-cooling-pad/status.json`.

## Graphical control panel

Open **Razer Cooling Pad** from the application menu or run:

```bash
razer-cooling-pad-gui
```

The panel provides:

- live CPU temperature, commanded RPM, mode, and service status;
- Quiet, Balanced, Performance, and **Away (mining)** presets;
- an editable temperature/RPM curve with a live graph—every preset is only a starting point, and every temperature and RPM point can be tuned;
- manual fixed-RPM mode;
- configurable sampling interval;
- start-on-boot control and one-click default restoration.

Changes are staged locally until **Apply settings** is selected. Polkit then asks
for administrator authentication, validates the complete configuration, writes it
atomically, and restarts only the cooling-pad service. The whole GUI never runs as
root. “Commanded RPM” is the value confirmed by the pad's software protocol, not a
separate physical tachometer measurement.

## Disable or uninstall

Disable automatic control without removing the software:

```bash
sudo systemctl disable --now razer-cooling-pad.service
```

Remove the service, udev rule, launcher, installed Python files, and dedicated
user/group (safe to run more than once). The uninstaller preserves
`/etc/razer-cooling-pad.conf` so tuned curves survive a reinstall:

```bash
sudo ./uninstall.sh
```

## CLI

The installed service owns automatic control. Stop it before issuing direct
foreground `set` or `auto` commands, then start it again afterward, so two control
loops cannot overwrite each other.

Discover hardware:

```bash
razer-cooling-pad discover
```

Set a fixed speed:

```bash
sudo razer-cooling-pad set 1200
```

Run automatic control in the foreground:

```bash
sudo razer-cooling-pad auto --verbose
```

Use a custom curve:

```bash
sudo razer-cooling-pad auto \
  --curve '40:500,50:800,60:1200,70:1800,80:2500,90:3200'
```

Specify a sensor if automatic discovery does not choose the desired one:

```bash
sudo razer-cooling-pad auto \
  --sensor /sys/class/thermal/thermal_zone6/temp
```

The default curve is:

```text
40 C:  600 RPM
50 C:  900 RPM
60 C: 1300 RPM
70 C: 1800 RPM
80 C: 2400 RPM
90 C: 3000 RPM
95 C: 3200 RPM
```

Speeds are interpolated and rounded to the pad's 50-RPM resolution. Below the
first point or above the last, the nearest endpoint is used. Automatic mode
filters rising temperature at 25% per sample and falling temperature at 10% per
sample. It ignores isolated 50-RPM changes and limits increases to 200 RPM per
update. A decrease is allowed only when the calculated target stays at least
200 RPM below the current command for five consecutive samples; it then steps
down by 100 RPM. At the default two-second interval this provides a ten-second
cooldown confirmation, which prevents the pad's own rapid cooling from causing
immediate fan reversals. The raw CPU temperature still appears in live status.
A raw reading of 90 C or above bypasses all filtering and immediately commands
maximum speed.

## Safety behavior

- The controller rejects speeds outside 500–3200 RPM.
- Every response must match the report, transaction, class, command, reserved
  byte, supported RPM range, requested RPM, Razer status `0x02`, and checksum.
- Failure to discover a temperature sensor commands 3200 RPM before exit.
- A transient sensor error does not alter the fan.
- After three consecutive sensor errors, the controller commands 3200 RPM.
- If the daemon exits, the pad retains its last commanded speed; it does not
  command the fan off.

This is independently developed, unofficial hardware-control software. Watch
temperatures while evaluating it on a new machine and keep the pad unobstructed.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m razer_cooling_pad --help
```

See [docs/protocol.md](docs/protocol.md) for the HID packet format and source
provenance, and [CONTRIBUTING.md](CONTRIBUTING.md) before submitting changes.

## License

MIT © 2026 Dan Paul and contributors.
