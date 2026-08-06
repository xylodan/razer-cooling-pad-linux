#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this installer as root: sudo ./install.sh" >&2
    exit 1
fi

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST=/opt/razer-cooling-pad-linux
SERVICE=razer-cooling-pad.service

# Fail before changing the system if the target or installation payload is unsuitable.
[ "$(uname -s)" = Linux ] || { echo "This installer supports Linux only" >&2; exit 1; }
for command in python3 install cp find rm touch udevadm systemctl systemd-analyze groupadd useradd getent; do
    command -v "$command" >/dev/null 2>&1 || {
        echo "Missing required command: $command" >&2
        exit 1
    }
done
for path in \
    "$ROOT/src/razer_cooling_pad" \
    "$ROOT/packaging/razer-cooling-pad" \
    "$ROOT/packaging/99-razer-cooling-pad.rules" \
    "$ROOT/packaging/razer-cooling-pad.service"; do
    [ -e "$path" ] || { echo "Missing installation payload: $path" >&2; exit 1; }
done
python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' || {
    echo "Python 3.10 or newer is required" >&2
    exit 1
}
NOLOGIN=$(command -v nologin) || {
    echo "Missing required command: nologin" >&2
    exit 1
}

was_active=false
if systemctl is-active --quiet "$SERVICE"; then
    was_active=true
fi

created_group=false
created_user=false
if ! getent group razerpad >/dev/null; then
    groupadd --system razerpad
    created_group=true
fi
if ! getent passwd razerpad >/dev/null; then
    useradd --system --gid razerpad --home-dir /nonexistent --shell "$NOLOGIN" razerpad
    created_user=true
elif [ "$(id -gn razerpad)" != razerpad ]; then
    echo "Existing razerpad user does not have razerpad as its primary group" >&2
    exit 1
fi

install -d -m 0755 "$DEST/src"
rm -rf "$DEST/src/razer_cooling_pad"
cp -a "$ROOT/src/razer_cooling_pad" "$DEST/src/razer_cooling_pad"
if [ "$created_user" = true ]; then
    touch "$DEST/.created-razerpad-user"
fi
if [ "$created_group" = true ]; then
    touch "$DEST/.created-razerpad-group"
fi
find "$DEST" -type d -exec chmod 0755 {} +
find "$DEST" -type f -exec chmod 0644 {} +

install -m 0755 "$ROOT/packaging/razer-cooling-pad" /usr/local/bin/razer-cooling-pad
install -m 0644 "$ROOT/packaging/99-razer-cooling-pad.rules" /etc/udev/rules.d/99-razer-cooling-pad.rules
install -m 0644 "$ROOT/packaging/razer-cooling-pad.service" /etc/systemd/system/razer-cooling-pad.service

/usr/bin/python3 -m compileall -q "$DEST/src"
systemd-analyze verify /etc/systemd/system/razer-cooling-pad.service
udevadm control --reload-rules
udevadm trigger --subsystem-match=hidraw --action=add
systemctl daemon-reload
if [ "$was_active" = true ]; then
    systemctl restart "$SERVICE"
fi

printf '%s\n' \
  "Installed razer-cooling-pad-linux." \
  "Test:   sudo razer-cooling-pad auto --once --verbose" \
  "Enable: sudo systemctl enable --now razer-cooling-pad.service"
