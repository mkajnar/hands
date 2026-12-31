#!/usr/bin/python3
"""Run all tests: run.py [PART_OF_NAME]. In parallel groups; one by one on Windows, which has a single screen."""
import subprocess, sys, unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
GROUPS = {} if WINDOWS else {"Chrome": 6, "ChromeModal": 1, "Blender": 5}


def flatten(s):
    for t in s:
        yield from flatten(t) if isinstance(t, unittest.TestSuite) else [t]


sys.path.insert(0, str(DIR))
classes = {}
for t in flatten(unittest.defaultTestLoader.discover(str(DIR))):
    if len(sys.argv) < 2 or sys.argv[1] in t.id():
        classes.setdefault(type(t).__name__, []).append(t.id())
groups = [ids[i::n] for cls, ids in classes.items() for n in [GROUPS.get(cls, 1)] for i in range(n) if ids[i::n]]
if not groups:
    sys.exit("no test matches")
runs = (subprocess.Popen([sys.executable, "-B", "-m", "unittest", "-v", *ids], cwd=DIR, encoding="utf-8", errors="replace",
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for ids in groups)
if WINDOWS:
    sys.stdout.reconfigure(encoding="utf-8")
else:
    runs = list(runs)  # all at once
failed = 0
for r in runs:
    out, _ = r.communicate(timeout=300)
    failed += r.returncode != 0
    print(out if r.returncode else "\n".join(l for l in out.splitlines() if " ... " in l))
print("ALL PASSED" if not failed else f"FAILED groups: {failed}")
sys.exit(bool(failed))
