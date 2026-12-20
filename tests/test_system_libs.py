import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import system_libs  # noqa: E402

OWN = "/tmp/.mount_new/usr/bin/_internal"
PARENT = "/tmp/.mount_old/usr/bin/_internal"


@unittest.skipUnless(os.name == "posix", "library paths are only cleaned on Linux")
class Clean(unittest.TestCase):
    def test_engine_started_by_another_copy_of_the_app(self):
        # what the background engine really had: the "original" path was the parent's bundle
        env = {"LD_LIBRARY_PATH": OWN + ":" + PARENT, "LD_LIBRARY_PATH_ORIG": PARENT}
        system_libs.clean(env, OWN)
        self.assertNotIn("LD_LIBRARY_PATH", env)
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)
        self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_the_users_own_folders_are_kept(self):
        env = {"LD_LIBRARY_PATH": OWN + ":/opt/cuda/lib", "LD_LIBRARY_PATH_ORIG": "/opt/cuda/lib"}
        system_libs.clean(env, OWN)
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/cuda/lib")
        self.assertEqual(env["LD_LIBRARY_PATH_ORIG"], "/opt/cuda/lib")

    def test_started_without_any_library_path(self):
        env = {"LD_LIBRARY_PATH": OWN}
        system_libs.clean(env, OWN)
        self.assertNotIn("LD_LIBRARY_PATH", env)


if __name__ == "__main__":
    unittest.main()
