"""Shared base of the tests: every class gets its own screen and its own home folder."""
import os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HANDS = [str(Path(__file__).resolve().parent.parent / "bin/hands")]
WINDOWS = sys.platform == "win32"  # one screen for all tests; it stays on, because every start wants the password
if WINDOWS:
    HANDS = [sys.executable, "-I", *HANDS]


class OnScreen(unittest.TestCase):
    session = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hands-test-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.env = dict(os.environ)
        if not WINDOWS:
            cls.env["HANDS_SESSION"] = f"{cls.session}-{os.getpid()}"
            cls.addClassCleanup(cls.hands, "stop")
        cls.hands("start")

    @classmethod
    def hands(cls, *a, ok=True):
        r = subprocess.run([*HANDS, *map(str, a)], env=cls.env, capture_output=True, encoding="utf-8", timeout=110)
        if ok is not None and (r.returncode == 0) != ok:
            raise AssertionError(f"hands {a} -> {r.returncode}\n{r.stdout}{r.stderr}")
        return r.stdout + r.stderr

    @staticmethod
    def wait(f, what, s=10):
        end = time.monotonic() + s
        while True:
            v = f()
            if v:
                return v
            if time.monotonic() > end:
                raise AssertionError(f"timed out waiting for: {what}")
            time.sleep(0.1)

    @classmethod
    def home(cls, name):
        """A clean profile, so a test neither sees nor changes the user's data."""
        d = cls.tmp / name
        d.mkdir()
        if WINDOWS:
            return d, []
        return d, ["env", f"HOME={d}"] + [f"XDG_{k}_HOME={d}/.{k.lower()}" for k in ("CONFIG", "CACHE", "STATE", "DATA")]

    def screenshot(self):
        from PIL import Image
        c = self.tmp / "screenshot.png"
        self.hands("look", c)
        with Image.open(c) as i:
            return i.convert("RGB")

    def places(self, text):
        """[(x, y, role, name)] from the find command."""
        return [(int(m[1]), int(m[2]), m[3].strip(), m[4]) for m in
                re.finditer(r"^\s*~?(\d+),(\d+)  (.{14,}?) '(.*)'", self.hands("find", text, ok=None), re.M)]

    def tearDown(self):
        result = self._outcome.result
        if any(t is self for t, _ in result.failures + result.errors) or not self._outcome.success:
            c = Path(tempfile.gettempdir()) / f"hands-failed-{self.id().split('.')[-1]}.png"
            self.hands("look", c, ok=None)
            print("\nscreenshot of the failure:", c)
