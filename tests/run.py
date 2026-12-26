#!/usr/bin/python3
"""Run all tests in parallel groups: run.py [PART_OF_NAME]"""
import subprocess, sys, unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
GROUPS = {"Chrome": 4, "ChromeModal": 1, "Blender": 3}


def flatten(s):
    for t in s:
        yield from flatten(t) if isinstance(t, unittest.TestSuite) else [t]


sys.path.insert(0, str(DIR))
classes = {}
for t in flatten(unittest.defaultTestLoader.discover(str(DIR))):
    if len(sys.argv) < 2 or sys.argv[1] in t.id():
        classes.setdefault(type(t).__name__, []).append(t.id())
runs = [subprocess.Popen([sys.executable, "-B", "-m", "unittest", "-v", *ids[i::n]], cwd=DIR, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for cls, ids in classes.items() for n in [GROUPS.get(cls, 1)] for i in range(n) if ids[i::n]]
if not runs:
    sys.exit("no test matches")
failed = 0
for r in runs:
    out, _ = r.communicate(timeout=300)
    failed += r.returncode != 0
    print(out if r.returncode else "\n".join(l for l in out.splitlines() if " ... " in l))
print("ALL PASSED" if not failed else f"FAILED groups: {failed}")
sys.exit(bool(failed))
