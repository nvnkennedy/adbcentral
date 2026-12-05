#!/usr/bin/env python
"""Run the test suite in batches of test files, each batch in a fresh Python.

    python scripts/run_tests.py [pytest options]      e.g.  -q

One long pytest process gets slower and slower with the GUI tests: every
window and widget the earlier tests left alive is repainted when a later test
changes the theme, and walked by each test's garbage collection.  Run as one
process the suite took over an hour (the last fifth most of it); in batches
it takes minutes.  The batches run one after another, in the usual order.
Exit status: 0 when every batch passed, else that of the first that failed.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import time

BATCH = 25  # test files per process


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = sorted(glob.glob(os.path.join(root, "tests", "test_*.py")))
    batches = [files[i:i + BATCH] for i in range(0, len(files), BATCH)]
    failed = []
    started = time.monotonic()
    for number, batch in enumerate(batches, 1):
        names = [os.path.relpath(f, root) for f in batch]
        print(f"== batch {number}/{len(batches)}: {names[0]} .. {names[-1]}", flush=True)
        code = subprocess.call([sys.executable, "-m", "pytest", *names, *args], cwd=root)
        if code not in (0, 5):  # 5: every test of the batch was skipped / deselected
            failed.append((number, code))
    took = time.monotonic() - started
    if failed:
        print(f"== {len(failed)} of {len(batches)} batches failed "
              f"({', '.join(str(n) for n, _ in failed)}) in {took:.0f} s", flush=True)
        return failed[0][1]
    print(f"== all {len(batches)} batches passed in {took:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
