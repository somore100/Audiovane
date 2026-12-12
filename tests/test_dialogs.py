import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dialogs


class FolderCommandTest(unittest.TestCase):
    def command(self, installed, desktop="GNOME", platform="linux"):
        with mock.patch.object(dialogs.sys, "platform", platform):
            return dialogs.folder_command(
                "/", "Save to", which=lambda n: f"/usr/bin/{n}" if n in installed else None,
                desktop=desktop)

    def test_picks_the_desktops_chooser(self):
        self.assertEqual(self.command({"zenity", "kdialog"})[0], "/usr/bin/zenity")
        self.assertEqual(self.command({"zenity", "kdialog"}, "KDE")[0], "/usr/bin/kdialog")
        self.assertEqual(self.command({"kdialog"})[0], "/usr/bin/kdialog")

    def test_falls_back_to_tk(self):
        self.assertIsNone(self.command(set()))
        self.assertIsNone(self.command({"zenity"}, platform="win32"))

    def test_packaged_build_does_not_leak_its_libraries(self):
        env = {"LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/sys"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(dialogs.sys, "platform", "linux"), \
                mock.patch.object(dialogs.sys, "frozen", True, create=True):
            self.assertEqual(dialogs.system_env()["LD_LIBRARY_PATH"], "/sys")


if __name__ == "__main__":
    unittest.main()
