import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hardware

GB = hardware.GB


def info(**kw):
    base = dict(system="Linux 6", cpu="x", cores=16, ram=16 * GB, ram_free=10 * GB,
                gpus=[("RTX 3060", 12 * GB, 11 * GB)], apps=[], cuda=True, disk_free=50 * GB)
    base.update(kw)
    return base


class HardwareTest(unittest.TestCase):
    def verdicts(self, **kw):
        return {name.split()[0]: v for name, v, _why in hardware.features(info(**kw))}

    def test_a_good_computer(self):
        v = self.verdicts()
        self.assertEqual((v["Kokoro"], v["XTTS"], v["Qwen3-TTS"]), ("Good", "Slow", "Good"))

    def test_full_graphics_memory_and_no_card(self):
        self.assertEqual(self.verdicts(gpus=[("a", 12 * GB, GB)], bnb=True)["Qwen3-TTS"],
                         "Low memory")
        short = [("a", 12 * GB, 4 * GB)]
        self.assertEqual(self.verdicts(gpus=short, bnb=True)["Qwen3-TTS"], "Lighter")
        self.assertEqual(self.verdicts(gpus=short)["Qwen3-TTS"], "Low memory")
        self.assertEqual([hardware.qwen_bits(n * GB) for n in (6, 4, 3, 1)], [16, 8, 4, None])
        self.assertEqual(self.verdicts(gpus=[], cuda=False)["Qwen3-TTS"], "No")

    def test_little_free_memory(self):
        v = self.verdicts(ram_free=2.5 * GB)
        self.assertEqual((v["Kokoro"], v["XTTS"]), ("Good", "Low memory"))

    def test_reading_nvidia_smi(self):
        self.assertEqual(hardware.parse_gpus("RTX 3060, 12288, 100\njunk\n"),
                         [("RTX 3060", 12288 * 1024 ** 2, 100 * 1024 ** 2)])
        self.assertEqual(hardware.parse_apps("7, 100, /usr/bin/a\n8, 900, python\n9, 5, me\n", 9),
                         [(8, "python", 900 * 1024 ** 2), (7, "a", 100 * 1024 ** 2)])

    def test_a_program_listed_as_exe_gets_its_name(self):
        with mock.patch.object(hardware, "process_name", lambda pid: "discord"):
            self.assertEqual(hardware.parse_apps("7, 100, /proc/self/exe\n", 9)[0][1], "discord")

    def test_report_names_who_holds_the_card(self):
        text = hardware.report(info(apps=[(4696, "python3", 6 * GB)]))
        self.assertIn("python3 (process 4696), 6.0 GB", text)


if __name__ == "__main__":
    unittest.main()
