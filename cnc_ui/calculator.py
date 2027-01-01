# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Calculator page's arithmetic, history and saved values.

Expressions are parsed with `ast` and walked node by node against an
allow list - never eval()'d - so a typed line can only do arithmetic:
numbers, + - * / ^, % (percent: 50% = 0.5), parentheses, pi / e / ans, saved value names, and
the one-argument functions in FUNCTIONS (angles in degrees, as on a
drawing). All maths is float, so no input can build a huge integer.

History and saved values persist in QSettings (group "calculator") as
JSON, re-validated on load.
"""

import ast
import json
import math
import operator
import re

from PySide6.QtCore import QSettings

from .radial_menu_config import APP, ORG

MAX_EXPRESSION = 200
MAX_HISTORY = 50
MAX_SAVED = 30
MAX_DEPTH = 40

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,15}$")

FUNCTIONS = {
    "sin": lambda x: math.sin(math.radians(x)),
    "cos": lambda x: math.cos(math.radians(x)),
    "tan": lambda x: math.tan(math.radians(x)),
    "asin": lambda x: math.degrees(math.asin(x)),
    "acos": lambda x: math.degrees(math.acos(x)),
    "atan": lambda x: math.degrees(math.atan(x)),
    "sqrt": math.sqrt,
    "abs": abs,
    "ln": math.log,
    "log": math.log10,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
RESERVED = set(FUNCTIONS) | set(CONSTANTS) | {"ans"}

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: math.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}

# Keypad symbols -> Python syntax.
_SYMBOLS = str.maketrans({
    "×": "*", "÷": "/", "−": "-", "^": "**", "π": "pi", "√": "sqrt", ",": ".", "%": "/100",
})


class CalcError(ValueError):
    """An expression that can't be calculated; str() is for the operator."""


def evaluate(text, ans=0.0, saved=None):
    """`text`'s value as a finite float. `ans` is the last result;
    `saved` maps saved value names to numbers."""
    if not isinstance(text, str):
        raise CalcError("Type a calculation.")
    source = text.strip().translate(_SYMBOLS)
    if not source:
        raise CalcError("Type a calculation.")
    if len(source) > MAX_EXPRESSION:
        raise CalcError(f"Too long (at most {MAX_EXPRESSION} characters).")
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError):
        raise CalcError("Check the calculation - something is missing or extra.") from None
    names = dict(CONSTANTS)
    names.update(saved or {})
    names["ans"] = float(ans)
    try:
        value = _eval(tree.body, names, 0)
    except ZeroDivisionError:
        raise CalcError("Division by zero.") from None
    except OverflowError:
        raise CalcError("The result is too large.") from None
    except (ValueError, TypeError):
        raise CalcError("Out of range for that function (e.g. sqrt of a negative).") from None
    if not math.isfinite(value):
        raise CalcError("The result is not a number.")
    return value


def _eval(node, names, depth):
    if depth > MAX_DEPTH:
        raise CalcError("Too many nested parts.")
    depth += 1
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalcError("Only numbers can be calculated.")
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left = _eval(node.left, names, depth)
        right = _eval(node.right, names, depth)
        return float(_BINARY[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand, names, depth))
    if isinstance(node, ast.Name):
        if node.id in names:
            return float(names[node.id])
        raise CalcError(f"Unknown name: {node.id[:20]}")
    if isinstance(node, ast.Call):
        func = node.func.id if isinstance(node.func, ast.Name) else None
        if func not in FUNCTIONS:
            raise CalcError("Unknown function.")
        if len(node.args) != 1 or node.keywords:
            raise CalcError(f"{func}() takes one value.")
        return float(FUNCTIONS[func](_eval(node.args[0], names, depth)))
    raise CalcError("Only arithmetic is allowed.")


def format_number(value):
    """Up to 10 significant digits; never "-0"."""
    text = f"{value:.10g}"
    return "0" if text in ("-0", "0") else text


def validate_name(text, existing=()):
    """A saved value's name: lowercase letters, digits, _ (starts with a letter)."""
    name = (text or "").strip().lower()
    if not NAME_PATTERN.match(name):
        raise ValueError("Use 1-16 lowercase letters, digits or _, starting with a letter.")
    if name in RESERVED:
        raise ValueError(f"“{name}” is a built-in name.")
    if name not in existing and len(existing) >= MAX_SAVED:
        raise ValueError(f"At most {MAX_SAVED} saved values - delete one first.")
    return name


# -- persistence --------------------------------------------------------------

def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _read_json(key):
    settings = QSettings(ORG, APP)
    settings.beginGroup("calculator")
    raw = settings.value(key, "")
    settings.endGroup()
    try:
        return json.loads(raw) if isinstance(raw, str) and raw else None
    except ValueError:
        return None


def _write_json(key, value):
    settings = QSettings(ORG, APP)
    settings.beginGroup("calculator")
    settings.setValue(key, json.dumps(value))
    settings.endGroup()


def load_history():
    """[(expression, result), ...], newest first."""
    data = _read_json("history")
    if not isinstance(data, list):
        return []
    history = []
    for entry in data:
        if (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str)
                and len(entry[0]) <= MAX_EXPRESSION and _finite(entry[1])):
            history.append((entry[0], float(entry[1])))
    return history[:MAX_HISTORY]


def save_history(history):
    _write_json("history", [[expr, value] for expr, value in history[:MAX_HISTORY]])


def load_saved():
    """{name: value}, in the order they were saved."""
    data = _read_json("saved")
    if not isinstance(data, dict):
        return {}
    saved = {}
    for name, value in data.items():
        if (isinstance(name, str) and NAME_PATTERN.match(name) and name not in RESERVED
                and _finite(value) and len(saved) < MAX_SAVED):
            saved[name] = float(value)
    return saved


def save_saved(saved):
    _write_json("saved", dict(list(saved.items())[:MAX_SAVED]))
