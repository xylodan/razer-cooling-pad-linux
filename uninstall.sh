#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this uninstaller as root: sudo ./uninstall.sh" >&2
    exit 1
fi

SERVICE=razer-cooling-pad.service
DEST=/opt/razer-cooling-pad-linux
remove_user=false
remove_group=false
[ -f "$DEST/.created-razerpad-user" ] && remove_user=true
[ -f "$DEST/.created-razerpad-group" ] && remove_group=true

# Every operation tolerates an already-absent installation.
if command -v systemctl >/dev/null 2>&1; then
    systemctl disable --now "$SERVICE" >/dev/null 2>&1 || true
fi
rm -f /usr/local/bin/razer-cooling-pad \
    /usr/local/bin/razer-cooling-pad-gui \
    /usr/local/libexec/razer-cooling-pad-config-helper \
    /usr/local/share/applications/razer-cooling-pad.desktop \
    /usr/share/polkit-1/actions/org.xylodan.razer-cooling-pad.policy \
    /etc/udev/rules.d/99-razer-cooling-pad.rules \
    /etc/systemd/system/razer-cooling-pad.service

if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload
    systemctl reset-failed "$SERVICE" >/dev/null 2>&1 || true
fi
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules
    udevadm trigger --subsystem-match=hidraw --action=add
fi
if [ "$remove_user" = true ] && command -v getent >/dev/null 2>&1 && getent passwd razerpad >/dev/null; then
    userdel razerpad
fi
if [ "$remove_group" = true ] && command -v getent >/dev/null 2>&1 && getent group razerpad >/dev/null; then
    groupdel razerpad
fi
rm -rf "$DEST"

printf '%s\n' "Uninstalled razer-cooling-pad-linux."
