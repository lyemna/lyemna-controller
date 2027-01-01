#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Run the whole test suite, one process per test file, a few at a time.

    python3 tools/run_tests.py              # everything
    python3 tools/run_tests.py zones theme  # files whose name contains a word
    python3 tools/run_tests.py --jobs 4

Used by the GitHub workflows and by contributors. The exit code is 0 only
when nothing failed except the tests listed in tests/known_failures.txt;
those are still run and printed, never hidden. Each file gets its own
settings folders, so a run can't change the controller's settings.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
KNOWN = TESTS / "known_failures.txt"
TIMEOUT_S = 600

# "FAIL: test_name (tests.test_file.Class.test_name) [subtest]"
_FAILED = re.compile(r"^(?:FAIL|ERROR): \S+ \(([\w.]+)\)", re.MULTILINE)
_RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)


def read_known(text):
    """The listed test ids ('#' starts a comment)."""
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return {line for line in lines if line}


def failed_ids(output):
    """Ids of the failed tests, without the 'tests.' package."""
    return {name.removeprefix("tests.") for name in _FAILED.findall(output)}


def judge(module, returncode, output, known):
    """(new failures, known failures) of one file. A file that stopped
    without naming a failed test (crash, timeout, import error, no tests
    run) counts as a new failure of the file itself."""
    failed = failed_ids(output)
    new, old = failed - known, failed & known
    if not _RAN.search(output) or (returncode != 0 and not failed):
        new = new | {module}
    return new, old


def run_file(path):
    with tempfile.TemporaryDirectory(prefix="lyemna-test-") as tmp:
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=f"{tmp}/config",
                   XDG_STATE_HOME=f"{tmp}/state", XDG_CACHE_HOME=f"{tmp}/cache")
        start = time.monotonic()
        try:
            done = subprocess.run([sys.executable, "-m", "unittest", f"tests.{path.stem}"], cwd=ROOT, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  errors="replace", timeout=TIMEOUT_S, check=False)
            code, output = done.returncode, done.stdout
        except subprocess.TimeoutExpired:
            code, output = -1, f"stopped after {TIMEOUT_S} s"
        return path.stem, code, output, time.monotonic() - start


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("words", nargs="*", help="only the test files whose name contains one of these")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 2) - 1)))
    args = parser.parse_args(argv)
    files = [p for p in sorted(TESTS.glob("test_*.py")) if not args.words or any(w in p.stem for w in args.words)]
    if not files:
        parser.error("no test file matches")
    known = read_known(KNOWN.read_text(encoding="utf-8")) if KNOWN.is_file() else set()
    all_new, all_old, tests = set(), set(), 0
    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        for module, code, output, seconds in pool.map(run_file, files):
            new, old = judge(module, code, output, known)
            ran = _RAN.search(output)
            tests += int(ran.group(1)) if ran else 0
            print(f"{'FAIL' if new else 'known' if old else 'ok':5} {module} ({seconds:.0f} s)", flush=True)
            if new:
                print(output[-8000:], flush=True)
            all_new |= new
            all_old |= old
    print(f"\n{tests} tests in {len(files)} files.")
    for title, names in (("Known failures", all_old), ("NEW FAILURES", all_new)):
        if names:
            print(f"{title}:\n  " + "\n  ".join(sorted(names)))
    modules = {p.stem for p in files}
    fixed = {k for k in known if k.split(".")[0] in modules} - all_old - all_new
    if fixed:
        print("Listed as known failures but not failing here:\n  " + "\n  ".join(sorted(fixed)))
    return 1 if all_new else 0


if __name__ == "__main__":
    sys.exit(main())
