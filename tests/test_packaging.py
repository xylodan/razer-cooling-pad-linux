import unittest
from pathlib import Path

from razer_cooling_pad import __version__

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_runtime_version_matches_package_metadata(self):
        metadata = (ROOT / "pyproject.toml").read_text()
        self.assertIn(f'version = "{__version__}"', metadata)

    def test_service_runs_configured_daemon_with_runtime_directory(self):
        unit = (ROOT / "packaging/razer-cooling-pad.service").read_text()
        self.assertIn("ExecStart=/usr/local/bin/razer-cooling-pad daemon", unit)
        self.assertIn("RuntimeDirectory=razer-cooling-pad", unit)
        self.assertIn("DevicePolicy=closed", unit)
        self.assertIn("NoNewPrivileges=true", unit)

    def test_desktop_launcher_uses_installed_gui_command(self):
        desktop = (ROOT / "packaging/razer-cooling-pad.desktop").read_text()
        self.assertIn("Exec=razer-cooling-pad-gui", desktop)
        self.assertIn("TryExec=razer-cooling-pad-gui", desktop)
        self.assertIn("Terminal=false", desktop)

    def test_privileged_helper_wrapper_has_fixed_module(self):
        wrapper = (ROOT / "packaging/razer-cooling-pad-config-helper").read_text()
        self.assertIn("python3 -I -c", wrapper)
        self.assertIn('sys.path.insert(0, "/opt/razer-cooling-pad-linux/src")', wrapper)
        self.assertIn("razer_cooling_pad.config_helper", wrapper)
        self.assertIn("cd /", wrapper)
        self.assertNotIn("PYTHONPATH=", wrapper)
        self.assertNotIn("eval", wrapper)

    def test_main_cli_wrapper_uses_isolated_fixed_path_bootstrap(self):
        wrapper = (ROOT / "packaging/razer-cooling-pad").read_text()
        self.assertIn("python3 -I -c", wrapper)
        self.assertIn('sys.path.insert(0, "/opt/razer-cooling-pad-linux/src")', wrapper)
        self.assertIn("razer_cooling_pad.cli", wrapper)
        self.assertIn("cd /", wrapper)
        self.assertNotIn("PYTHONPATH=", wrapper)

    def test_installer_root_owns_application_code_and_validates_service_identity(self):
        installer = (ROOT / "install.sh").read_text()
        self.assertIn('chown -R root:root "$DEST"', installer)
        self.assertIn(
            "Existing razerpad user must be a locked system account", installer
        )
        self.assertIn(
            "Existing razerpad group must use a nonzero system GID", installer
        )
        self.assertIn("Existing razerpad group has unexpected members", installer)
        self.assertIn("primary_gid", installer)

    def test_installer_accepts_group_entry_with_no_supplementary_members(self):
        installer = (ROOT / "install.sh").read_text()
        self.assertIn("group_members=${4-}", installer)

    def test_installer_records_account_provenance_immediately(self):
        installer = (ROOT / "install.sh").read_text()
        self.assertLess(
            installer.index('touch "$DEST/.created-razerpad-group"'),
            installer.index("useradd --system"),
        )
        self.assertLess(
            installer.index('touch "$DEST/.created-razerpad-user"'),
            installer.index('install -d -m 0755 "$DEST/src"'),
        )

    def test_uninstaller_preserves_configuration(self):
        uninstaller = (ROOT / "uninstall.sh").read_text()
        self.assertNotIn("/etc/razer-cooling-pad.conf", uninstaller)

    def test_uninstaller_keeps_account_markers_until_deletion_succeeds(self):
        uninstaller = (ROOT / "uninstall.sh").read_text()
        self.assertGreater(
            uninstaller.index('rm -rf "$DEST"'),
            uninstaller.index("groupdel razerpad"),
        )

    def test_polkit_policy_is_bound_to_fixed_helper_path(self):
        policy = (ROOT / "packaging/org.xylodan.razer-cooling-pad.policy").read_text()
        self.assertIn("/usr/local/libexec/razer-cooling-pad-config-helper", policy)
        self.assertIn("auth_admin_keep", policy)

    def test_installer_includes_gui_helper_policy_and_preserves_existing_config(self):
        installer = (ROOT / "install.sh").read_text()
        self.assertIn("razer-cooling-pad-gui", installer)
        self.assertIn("razer-cooling-pad-config-helper", installer)
        self.assertIn("org.xylodan.razer-cooling-pad.policy", installer)
        self.assertIn("razer-cooling-pad.conf", installer)
        self.assertIn("if [ ! -e /etc/razer-cooling-pad.conf ]", installer)

    def test_python_package_exports_gui_command(self):
        pyproject = (ROOT / "pyproject.toml").read_text()
        self.assertIn('razer-cooling-pad-gui = "razer_cooling_pad.gui:main"', pyproject)


if __name__ == "__main__":
    unittest.main()
