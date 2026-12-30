#!/usr/bin/python3 -I
"""Check hands-desktop on the real desktop. Covers the screen for about 20 seconds: run it only when the user knows.
Needs: hands-desktop start. It also opens a system password dialog on purpose; do not enter the password.
isolated_gnome.py runs the same check without touching the real desktop."""
import json, os, subprocess, sys, tempfile, time

DIR = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(DIR, "../bin/hands-desktop")
bad = 0


def tool(*a):
    return subprocess.run([TOOL, *a], capture_output=True, text=True, timeout=30)


def report(what, ok, seen=""):
    global bad
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else seen)


def main():
    status = tool("status")
    if status.returncode:
        sys.exit(status.stderr.strip())
    width, height = map(int, status.stdout.split("desktop ")[1].split(",")[0].split("x"))
    f = tempfile.TemporaryFile("w+")
    window = subprocess.Popen([os.path.join(DIR, "desktop_window.py")], stdout=f, stderr=subprocess.DEVNULL)

    def log():
        return [json.loads(r) for r in os.pread(f.fileno(), 10**6, 0).decode().splitlines()]

    def active():
        return ([z[1] for z in log() if z[0] == "active"] or [False])[-1]

    def new(n, kind):
        return [z[1:] for z in log()[n:] if z[0] == kind]

    def act(*a, fail_ok=False):
        if not active():
            sys.exit("the test window lost focus, stopping so that other windows stay untouched")
        n, r = len(log()), tool(*a)
        if r.returncode and not fail_ok:
            sys.exit(r.stderr)
        time.sleep(.25)
        return n, r

    def near(a, b):
        return abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1

    try:
        end = time.time() + 8
        while not active() and time.time() < end:
            time.sleep(.1)
        time.sleep(.8)
        for x, y in ((300, 300), (width // 2, height // 2), (width - 60, height - 40), (100, height - 20), (width - 20, 60)):
            n, _ = act("click", str(x), str(y))
            s = new(n, "press")
            report(f"click {x},{y}", len(s) == 1 and s[0][0] == 1 and near(s[0][2:], (x, y)), s)
        time.sleep(.6)
        n, _ = act("click", "900", "600", "--double")
        report("double click", [q[1] for q in new(n, "press")] == [1, 2], new(n, "press"))
        n, _ = act("scroll", "down", "3", "--at", "900,600")
        report("wheel down", sum(q[1] for q in new(n, "wheel")) == 3, new(n, "wheel"))
        n, _ = act("scroll", "up", "2")
        report("wheel up", sum(q[1] for q in new(n, "wheel")) == -2, new(n, "wheel"))
        n, _ = act("drag", "400,500", "1200,650")
        s, u = new(n, "press"), new(n, "release")
        report("drag", bool(s and u) and near(s[0][2:], (400, 500)) and near(u[-1][1:], (1200, 650)), (s, u))
        # Composed letters used to overtake plain ones, so mix them.
        for t in ("aďbťcňdóeĎfŤgŇhÓ iďjťkňlómĎnŤoŇpÓ " * 3, "Hello World 123 @#${}[]\\|~<>&*'\"", "Příliš žluťoučký kůň úpěl ďábelské ódy", "ŽLUŤOUČKÝ KŮŇ ĎŤŇ Ó"):
            act("key", "ctrl+a", "delete")
            _, r = act("type", t, fail_ok=True)
            if "cannot be typed" in r.stderr:
                print("skip ", f"text {t} (not on this keyboard layout)")
                continue
            time.sleep(.4)
            s = new(0, "text")
            report(f"text {t}", not r.returncode and bool(s) and s[-1][0] == t, (r.stderr, s[-1:]))
        n, r = act("type", "a😀", fail_ok=True)
        report("an unknown character refuses the whole text", "cannot be typed" in r.stderr and not new(n, "text"), r.stderr)
        n, _ = act("key", "ctrl+s")
        report("ctrl+s", ["s", True] in new(n, "key"), new(n, "key"))
        n, _ = act("click", "900", "600", "--right")
        s = new(n, "press")
        report("right button", bool(s) and s[0][0] == 3, s)
        dialog = subprocess.Popen([os.path.join(DIR, "isolated_gnome.py"), "_dialog"] if os.environ.get("HANDS_ISOLATED")
                                  else ["pkexec", "--disable-internal-agent", "/usr/bin/true"], stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.5)
            n = len(log())
            r = tool("type", "x")
            report("a password dialog stops typing", "wants a password" in r.stderr and not new(n, "text"), r.stderr)
            with tempfile.TemporaryDirectory() as d:
                r = tool("look", d + "/screenshot.png")
            report("a screenshot warns about the password", "WARNING" in r.stdout, r.stdout + r.stderr)
        finally:
            dialog.terminate()
            dialog.wait(5)
    finally:
        window.terminate()
        window.wait(5)
    print("failures:", bad)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
