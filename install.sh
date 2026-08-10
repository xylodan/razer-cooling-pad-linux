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
for command in python3 install cp find rm touch chown udevadm systemctl systemd-analyze groupadd useradd getent; do
    command -v "$command" >/dev/null 2>&1 || {
        echo "Missing required command: $command" >&2
        exit 1
    }
done
for path in \
    "$ROOT/src/razer_cooling_pad" \
    "$ROOT/packaging/razer-cooling-pad" \
    "$ROOT/packaging/razer-cooling-pad-gui" \
    "$ROOT/packaging/razer-cooling-pad-config-helper" \
    "$ROOT/packaging/razer-cooling-pad.desktop" \
    "$ROOT/packaging/org.xylodan.razer-cooling-pad.policy" \
    "$ROOT/packaging/razer-cooling-pad.conf" \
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

# Create the marker directory before creating accounts so provenance survives any
# later installation failure and the uninstaller can safely clean up.
install -d -m 0755 "$DEST"
user_exists=false
if getent passwd razerpad >/dev/null; then
    user_exists=true
fi
if ! getent group razerpad >/dev/null; then
    if [ "$user_exists" = true ]; then
        echo "Existing razerpad user requires an existing razerpad group" >&2
        exit 1
    fi
    groupadd --system razerpad
    touch "$DEST/.created-razerpad-group"
fi

group_entry=$(getent group razerpad)
old_ifs=$IFS
IFS=:
set -- $group_entry
IFS=$old_ifs
group_gid=$3
group_members=${4-}
if [ "$group_gid" -le 0 ] || [ "$group_gid" -ge 1000 ]; then
    echo "Existing razerpad group must use a nonzero system GID" >&2
    exit 1
fi
if [ -n "$group_members" ]; then
    echo "Existing razerpad group has unexpected members" >&2
    exit 1
fi
while IFS=: read -r account_name _ _ primary_gid _; do
    if [ "$primary_gid" = "$group_gid" ] && [ "$account_name" != razerpad ]; then
        echo "Existing razerpad group has unexpected members" >&2
        exit 1
    fi
done <<EOF
$(getent passwd)
EOF

if [ "$user_exists" = false ]; then
    useradd --system --gid razerpad --home-dir /nonexistent --shell "$NOLOGIN" razerpad
    touch "$DEST/.created-razerpad-user"
else
    user_entry=$(getent passwd razerpad)
    old_ifs=$IFS
    IFS=:
    set -- $user_entry
    IFS=$old_ifs
    service_uid=$3
    service_gid=$4
    service_home=$6
    service_shell=$7
    if [ "$service_gid" != "$group_gid" ]; then
        echo "Existing razerpad user does not have razerpad as its primary group" >&2
        exit 1
    fi
    if [ "$service_uid" -ge 1000 ] || [ "$service_uid" -le 0 ] || [ "$service_home" != /nonexistent ] || [ "$service_shell" != "$NOLOGIN" ]; then
        echo "Existing razerpad user must be a locked system account" >&2
        exit 1
    fi
fi

install -d -m 0755 "$DEST/src" /usr/local/libexec /usr/local/share/applications
install -d -m 0755 /usr/share/polkit-1/actions
rm -rf "$DEST/src/razer_cooling_pad"
cp -a "$ROOT/src/razer_cooling_pad" "$DEST/src/razer_cooling_pad"
chown -R root:root "$DEST"
find "$DEST" -type d -exec chmod 0755 {} +
find "$DEST" -type f -exec chmod 0644 {} +

install -m 0755 "$ROOT/packaging/razer-cooling-pad" /usr/local/bin/razer-cooling-pad
install -m 0755 "$ROOT/packaging/razer-cooling-pad-gui" /usr/local/bin/razer-cooling-pad-gui
install -m 0755 "$ROOT/packaging/razer-cooling-pad-config-helper" /usr/local/libexec/razer-cooling-pad-config-helper
install -m 0644 "$ROOT/packaging/razer-cooling-pad.desktop" /usr/local/share/applications/razer-cooling-pad.desktop
install -m 0644 "$ROOT/packaging/org.xylodan.razer-cooling-pad.policy" /usr/share/polkit-1/actions/org.xylodan.razer-cooling-pad.policy
install -m 0644 "$ROOT/packaging/99-razer-cooling-pad.rules" /etc/udev/rules.d/99-razer-cooling-pad.rules
install -m 0644 "$ROOT/packaging/razer-cooling-pad.service" /etc/systemd/system/razer-cooling-pad.service
if [ ! -e /etc/razer-cooling-pad.conf ]; then
    install -m 0644 "$ROOT/packaging/razer-cooling-pad.conf" /etc/razer-cooling-pad.conf
fi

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
  "Test:   sudo razer-cooling-pad daemon --once" \
  "Enable: sudo systemctl enable --now razer-cooling-pad.service" \
  "GUI:    razer-cooling-pad-gui (or open 'Razer Cooling Pad' from Applications)"
if ! /usr/bin/python3 -c 'import tkinter' >/dev/null 2>&1; then
    echo "GUI dependency missing. On Ubuntu: sudo apt install python3-tk" >&2
fi
if ! command -v pkexec >/dev/null 2>&1; then
    echo "GUI authorization helper missing. On Ubuntu: sudo apt install polkitd pkexec" >&2
fi
