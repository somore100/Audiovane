import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import espeak_shim  # noqa: E402


@unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "needs a POSIX shell")
class Shim(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.sys_dir = os.path.join(self.dir, "system")
        os.makedirs(self.sys_dir)
        real = os.path.join(self.sys_dir, "espeak-ng")
        with open(real, "w") as f:       # a stand-in that reports what it was given
            f.write('#!/bin/sh\necho "libs=${LD_LIBRARY_PATH-unset} args=$*"\n')
        os.chmod(real, 0o755)
        self.real = real
        self.mine = os.path.join(self.dir, "bin")

    def run_shim(self, **env):
        base = {"PATH": self.sys_dir + os.pathsep + "/usr/bin:/bin"}
        with mock.patch.dict(os.environ, base, clear=True):
            self.assertEqual(espeak_shim.install(self.mine), self.real)
            self.assertTrue(os.environ["PATH"].startswith(self.mine))
        env = dict(os.environ, **env)
        env["PATH"] = self.mine + os.pathsep + "/usr/bin:/bin"
        r = subprocess.run([os.path.join(self.mine, "espeak-ng"), "-q", "--voices"],
                           env=env, capture_output=True, text=True)
        return r.stdout.strip()

    def test_original_library_path_is_restored(self):
        out = self.run_shim(LD_LIBRARY_PATH="/bundle", LD_LIBRARY_PATH_ORIG="/system/lib")
        self.assertEqual(out, "libs=/system/lib args=-q --voices")

    def test_library_path_is_removed_when_there_was_none(self):
        env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH_ORIG"}
        with mock.patch.dict(os.environ, env, clear=True):
            out = self.run_shim(LD_LIBRARY_PATH="/bundle")
        self.assertEqual(out, "libs=unset args=-q --voices")

    def test_nothing_is_done_without_a_system_program(self):
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}, clear=True):
            self.assertIsNone(espeak_shim.install(self.mine))
        self.assertFalse(os.path.exists(self.mine))

    def test_second_start_does_not_wrap_itself(self):
        with mock.patch.dict(os.environ, {"PATH": self.sys_dir}, clear=True):
            espeak_shim.install(self.mine)
            self.assertIsNone(espeak_shim.install(self.mine, path=self.mine))


if __name__ == "__main__":
    unittest.main()
