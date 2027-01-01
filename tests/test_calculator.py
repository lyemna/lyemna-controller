# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.calculator (run: python -m unittest discover tests)."""

import math
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import calculator  # noqa: E402
from cnc_ui.calculator import CalcError, evaluate  # noqa: E402


class EvaluateTest(unittest.TestCase):
    def test_arithmetic(self):
        for text, expected in (
            ("1 + 2 × 3", 7.0), ("(1 + 2) * 3", 9.0), ("10 ÷ 4", 2.5), ("2^10", 1024.0),
            ("50%", 0.5), ("200 × 10%", 20.0),("−5 + 2", -3.0), ("1,5 * 2", 3.0), ("2 * π", 2 * math.pi),
            ("sqrt(16)", 4.0), ("abs(-3)", 3.0), ("log(1000)", 3.0), ("ln(e)", 1.0),
        ):
            with self.subTest(text=text):
                self.assertAlmostEqual(evaluate(text), expected)

    def test_angles_in_degrees(self):
        self.assertAlmostEqual(evaluate("sin(30)"), 0.5)
        self.assertAlmostEqual(evaluate("cos(60)"), 0.5)
        self.assertAlmostEqual(evaluate("atan(1)"), 45.0)

    def test_ans_and_saved(self):
        self.assertEqual(evaluate("ans * 2", ans=21.0), 42.0)
        self.assertEqual(evaluate("dia / 2", saved={"dia": 12.0}), 6.0)

    def test_rejects_anything_but_arithmetic(self):
        for text in (
            "__import__('os').system('ls')", "open('x')", "().__class__", "[1, 2]",
            "x = 1", "lambda: 1", "1 if 1 else 2", "'a' * 3", "True + 1", "1j",
            "sin(1, 2)", "sqrt(x=4)", "dia", "", "   ", "1 +", "2 ** (", None,
            "1" * 500, "(" * 150 + "1" + ")" * 150,
        ):
            with self.subTest(text=text), self.assertRaises(CalcError):
                evaluate(text)

    def test_math_errors(self):
        for text in ("1 / 0", "10 ^ 400", "9 ^ 9 ^ 9", "sqrt(-1)", "asin(2)", "9" * 190 + "^2"):
            with self.subTest(text=text), self.assertRaises(CalcError):
                evaluate(text)

    def test_format(self):
        self.assertEqual(calculator.format_number(0.1 + 0.2), "0.3")
        self.assertEqual(calculator.format_number(-0.0), "0")
        self.assertEqual(calculator.format_number(25.4), "25.4")


class NameTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(calculator.validate_name(" Dia_1 "), "dia_1")
        for bad in ("", "1a", "a-b", "pi", "sin", "ans", "a" * 17, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calculator.validate_name(bad)
        full = {f"v{i}": 0.0 for i in range(calculator.MAX_SAVED)}
        with self.assertRaises(ValueError):
            calculator.validate_name("new", full)
        self.assertEqual(calculator.validate_name("v0", full), "v0")  # replacing is fine


class PersistenceTest(unittest.TestCase):
    def _load(self, loader, raw):
        with mock.patch.object(calculator, "_read_json", return_value=raw):
            return loader()

    def test_bad_data_is_dropped(self):
        self.assertEqual(self._load(calculator.load_history, {"a": 1}), [])
        history = self._load(calculator.load_history, [
            ["1+1", 2], ["x", "2"], ["y", float("nan")], ["z", True], [1, 1], ["2*2", 4.0, 9],
        ])
        self.assertEqual(history, [("1+1", 2.0)])
        saved = self._load(calculator.load_saved, {
            "dia": 12, "pi": 3, "Bad": 1, "x": "1", "r": float("inf"), "ok": 2.5,
        })
        self.assertEqual(saved, {"dia": 12.0, "ok": 2.5})


if __name__ == "__main__":
    unittest.main()
