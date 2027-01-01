# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""tools/run_tests.py: a failure is never taken for a success."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("run_tests", ROOT / "tools" / "run_tests.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

FAILED = "FAIL: test_a (tests.test_x.T.test_a) [part]\n...\nRan 3 tests in 0.1s\n\nFAILED (failures=1)\n"


class JudgeTest(unittest.TestCase):
    def test_new_and_known(self):
        self.assertEqual(tool.judge("test_x", 1, FAILED, set()), ({"test_x.T.test_a"}, set()))
        self.assertEqual(tool.judge("test_x", 1, FAILED, {"test_x.T.test_a"}), (set(), {"test_x.T.test_a"}))

    def test_success(self):
        self.assertEqual(tool.judge("test_x", 0, "Ran 3 tests in 0.1s\n\nOK\n", set()), (set(), set()))

    def test_a_crash_is_a_failure(self):
        self.assertEqual(tool.judge("test_x", -11, "Segmentation fault", set())[0], {"test_x"})
        self.assertEqual(tool.judge("test_x", -11, "Ran 3 tests in 0.1s\n\nOK\n", set())[0], {"test_x"})

    def test_known_list_names_real_tests(self):
        self.assertEqual(tool.read_known("# note\na.B.c  # why\n\n"), {"a.B.c"})
        for name in tool.read_known(tool.KNOWN.read_text(encoding="utf-8")):
            module, _cls, test = name.split(".")
            path = ROOT / "tests" / f"{module}.py"
            if path.is_file():             # a plugin's tests may be left out
                self.assertIn(f"def {test}(", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
