"""Check hands-desktop on the real Windows desktop. Covers the screen for about 30 seconds: run it only when the user knows.

  py bin/hands-desktop start
  py tests/check_desktop_windows.py
  py bin/hands-desktop stop

Do not touch the mouse and keyboard meanwhile. It also opens a Windows Security dialog on purpose; do not enter the password.
Run it as administrator to include the check that windows of administrators are refused.
"""
import ctypes, json, os, shutil, struct, subprocess, sys, tempfile, time, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hands.windows.api import P, I32, U32, WSTR, start_ordinary, win  # noqa: E402
TOOL = [sys.executable, "-I", str(ROOT / "bin/hands-desktop")]
COLOUR = (32, 160, 96)
bad = 0


# ---------- the windows under test ----------
def window(file):
    """Full screen, prints the events that really reached it. Closes by itself."""
    import tkinter
    win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
    out = open(file, "a", encoding="utf-8", buffering=1)

    def log(*a):
        out.write(json.dumps(a) + "\n")
    root = tkinter.Tk()
    root.title("hands-desktop check")
    root.attributes("-fullscreen", True, "-topmost", True)
    tkinter.Label(root, text="Test of hands-desktop: if nothing happens, click here once. Then do not touch the mouse and keyboard. "
                             "This window closes by itself.", font=("Segoe UI", 14)).pack(pady=30)
    text = tkinter.Text(root, font=("Segoe UI", 14), undo=False)
    text.pack(fill="both", expand=True, padx=60)
    patch = tkinter.Frame(root, bg="#%02x%02x%02x" % COLOUR, width=300, height=100)
    patch.pack(pady=20)
    root.update()
    field = win("user32", "CreateWindowExW", P, U32, WSTR, WSTR, U32, I32, I32, I32, I32, P, P, P, P)(  # a password field
        0, "EDIT", "", 0x50800020, 40, 20, 300, 40, root.winfo_id(), None, None, None)

    def changed(_):
        if text.edit_modified():
            text.edit_modified(False)
            log("text", text.get("1.0", "end-1c"))
    text.bind("<<Modified>>", changed)
    for b in (1, 3):
        root.bind_all(f"<ButtonPress-{b}>", lambda e, b=b: log("press", b, 1, e.x_root, e.y_root))
        root.bind_all(f"<Double-ButtonPress-{b}>", lambda e, b=b: log("press", b, 2, e.x_root, e.y_root))
        root.bind_all(f"<ButtonRelease-{b}>", lambda e, b=b: log("release", b, e.x_root, e.y_root))
    root.bind_all("<MouseWheel>", lambda e: log("wheel", e.delta))
    root.bind_all("<KeyPress>", lambda e: log("key", e.keysym, bool(e.state & 4)))

    def secret():
        length = win("user32", "GetWindowTextLengthW", I32, P)(field)
        if length:
            log("secret", length)
        root.after(100, secret)
    secret()
    root.after(150000, root.destroy)
    root.after(300, lambda: log("ready", patch.winfo_rootx() + 150, patch.winfo_rooty() + 50))
    root.mainloop()


def administrator():
    import tkinter
    win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
    root = tkinter.Tk()
    root.title("administrator check")
    root.geometry("300x200+100+300")
    root.attributes("-topmost", True)
    root.after(20000, root.destroy)
    root.mainloop()


def credentials():
    """The dialog that Windows itself uses when a program needs a password."""
    class Info(ctypes.Structure):
        _fields_ = [("size", U32), ("parent", P), ("message", WSTR), ("caption", WSTR), ("banner", P)]
    info = Info(ctypes.sizeof(Info), None, "Test of Hands. Do not enter the password, this closes by itself.", "hands-desktop check", None)
    package, data, size, save = U32(), P(), U32(), I32()
    win("credui", "CredUIPromptForWindowsCredentialsW", U32, P, U32, P, P, U32, P, P, P, U32)(
        ctypes.byref(info), 0, ctypes.byref(package), None, 0, ctypes.byref(data), ctypes.byref(size), ctypes.byref(save), 1)


# ---------- the check ----------
def tool(*a, **k):
    return subprocess.run([*TOOL, *map(str, a)], capture_output=True, encoding="utf-8", timeout=60, **k)


def report(what, ok, seen=""):
    global bad
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else seen, flush=True)


def png(file):
    """(width, height, function returning the colour of a pixel)"""
    d = Path(file).read_bytes()
    w, h = struct.unpack(">II", d[16:24])
    n = struct.unpack(">I", d[33:37])[0]
    rows = zlib.decompress(d[41:41 + n])
    return w, h, lambda x, y: tuple(rows[y * (3 * w + 1) + 1 + 3 * x:][:3])


def foreground():
    pid = U32()
    win("user32", "GetWindowThreadProcessId", U32, P, P)(win("user32", "GetForegroundWindow", P)(), ctypes.byref(pid))
    return pid.value


def title(window):
    text = ctypes.create_unicode_buffer(256)
    win("user32", "GetWindowTextW", I32, P, P, I32)(window, text, 256)
    return text.value


def titled(part):
    found = []

    @ctypes.WINFUNCTYPE(I32, P, P)
    def look_at(window, _):
        if part in title(window) and win("user32", "IsWindowVisible", I32, P)(window):
            found.append(window)
        return 1
    win("user32", "EnumWindows", I32, P, P)(look_at, None)
    return found[0] if found else None


def on_top(x, y):
    """The top-level window at a real pixel."""
    return win("user32", "GetAncestor", P, P, U32)(win("user32", "WindowFromPoint", P, ctypes.c_int64)(y << 32 | x), 2)


def chrome(folder, k):
    """A fresh Chrome builds its accessibility tree only when first asked, so a password field could be missed."""
    program = Path(os.environ["PROGRAMFILES"], "Google/Chrome/Application/chrome.exe")
    if not program.exists():
        return print("skip  Chrome is not installed")
    for kind in ("password", "text"):
        page = folder / f"{kind}.html"
        page.write_text(f"<title>HANDSCHECK 0</title><input type={kind} style='position:fixed;inset:0;width:100%;height:100%' "
                        "oninput=\"document.title='HANDSCHECK '+this.value.length\">", encoding="utf-8")
        start_ordinary([str(program), f"--user-data-dir={folder / kind}", "--no-first-run", "--no-default-browser-check",
                        "--window-position=200,150", "--window-size=900,600", page.as_uri()])
        window = wait(lambda: titled("HANDSCHECK"), 15)
        if not window:
            report(f"Chrome, {kind} field", False, "it did not open")
            continue
        time.sleep(1)
        win("user32", "SetWindowPos", I32, P, P, I32, I32, I32, I32, U32)(window, P(-1), 0, 0, 0, 0, 3)  # topmost
        time.sleep(0.3)
        r = (I32 * 4)()
        win("user32", "GetWindowRect", I32, P, P)(window, r)
        x, y = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        if on_top(x, y) != window:
            report(f"Chrome, {kind} field", False, f"covered by {title(on_top(x, y))!r}, nothing was typed")
        else:
            # The text field gets Enter too: before it, the tool reads the field back.
            r = tool("click", int(x / k), int(y / k), "--then", "type", "ěšč 12", *(["--enter"] if kind == "text" else []))
            time.sleep(0.5)
            seen = title(window), r.stdout, r.stderr
            if kind == "password":
                report("Chrome, a password field refuses text", "for a password" in r.stderr and "HANDSCHECK 0" in seen[0], seen)
            else:
                report("Chrome, a text field", not r.returncode and "HANDSCHECK 6" in seen[0], seen)
                page.write_text("<title>HANDSCHECK 0</title><input style='position:fixed;inset:0;width:100%;height:100%' "
                                "onkeydown=\"if(event.key=='Enter')document.title='HANDSCHECK ENTER'\" "
                                "oninput=\"this.value=this.value.replace('b','')\">", encoding="utf-8")
                tool("key", "F5", "--then", "wait")
                r = tool("click", int(x / k), int(y / k), "--then", "type", "abc", "--enter")
                time.sleep(0.5)
                report("a field that loses a letter does not get Enter", "Enter was not pressed" in r.stderr and "ENTER" not in title(window),
                       (title(window), r.stdout, r.stderr))
        win("user32", "PostMessageW", I32, P, U32, P, P)(window, 0x10, None, None)  # WM_CLOSE
        wait(lambda: not titled("HANDSCHECK"))


def wait(f, seconds=8):
    end = time.monotonic() + seconds
    while not (v := f()) and time.monotonic() < end:
        time.sleep(0.1)
    return v


def main():
    win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
    status = tool("status")
    if status.returncode:
        sys.exit(status.stderr.strip())
    width, height = map(int, status.stdout.split("desktop ")[1].split(",")[0].split("x"))
    k = win("user32", "GetSystemMetrics", I32, I32)(0) / width
    print(f"desktop {width}x{height}, scale {k:.0%}")
    folder = Path(tempfile.gettempdir()) / f"hands-check-{os.getpid()}"
    folder.mkdir()  # not mkdtemp: that one would lock out the window, which has fewer rights
    events, others = folder / "events.txt", []
    events.touch()
    w = start_ordinary([sys.executable, "-I", os.path.abspath(__file__), "_window", str(events)])

    def log():
        return [json.loads(r) for r in events.read_text(encoding="utf-8").splitlines()]

    def new(n, kind):
        return [z[1:] for z in log()[n:] if z[0] == kind]

    def act(*a, fail_ok=False, **more):
        if foreground() != w.pid:
            sys.exit(f"{title(win('user32', 'GetForegroundWindow', P)())!r} took the focus, stopping so that other windows stay untouched")
        n, r = len(log()), tool(*a, **more)
        if r.returncode and not fail_ok:
            sys.exit(r.stderr)
        time.sleep(0.25)
        return n, r

    def near(a, b):
        return all(abs(p - int((q + 0.5) * k)) <= 1 for p, q in zip(a, b))

    try:
        if not (ready := wait(lambda: new(0, "ready"))):
            sys.exit("the test window did not open")
        # Windows may leave a new window without the keyboard. It is on top of everything, so clicking it is safe.
        middle = win("user32", "WindowFromPoint", P, ctypes.c_int64)(int(height / 2 * k) << 32 | int(width / 2 * k))
        pid = U32()
        win("user32", "GetWindowThreadProcessId", U32, P, P)(middle, ctypes.byref(pid))
        if pid.value != w.pid:
            sys.exit("another window covers the test window, stopping")
        # Clicking here would not work if a terminal of an administrator is active: Windows drops even pointer moves then.
        tool("click", width // 2, height // 2)
        if not wait(lambda: foreground() == w.pid, 2):
            print("click into the test window, then leave the mouse and keyboard alone", flush=True)
            if not wait(lambda: foreground() == w.pid, 60):
                sys.exit("nobody clicked into the test window")
            time.sleep(1.5)
        time.sleep(0.6)
        for x, y in ((300, 300), (width // 2, height // 2), (width - 100, height - 200), (100, height - 160), (width - 90, 200), (0, height - 1), (width - 1, 0)):
            n, _ = act("click", x, y)
            s = new(n, "press")
            report(f"click {x},{y}", len(s) == 1 and s[0][0] == 1 and near(s[0][2:], (x, y)), s)
        time.sleep(0.6)
        n, _ = act("click", 900, 500, "--double")
        report("double click", [q[1] for q in new(n, "press")] == [1, 2], new(n, "press"))
        n, _ = act("scroll", "down", 3, "--at", "900,500")
        report("wheel down", sum(q[0] for q in new(n, "wheel")) == -360, new(n, "wheel"))
        n, _ = act("scroll", "up", 2)
        report("wheel up", sum(q[0] for q in new(n, "wheel")) == 240, new(n, "wheel"))
        n, _ = act("drag", "400,450", "1100,600")
        s, u = new(n, "press"), new(n, "release")
        report("drag", bool(s and u) and near(s[0][2:], (400, 450)) and near(u[-1][1:], (1100, 600)), (s, u))
        act("click", 900, 500)
        for t in ("aďbťcňdóeĎfŤgŇhÓ iďjťkňlómĎnŤoŇpÓ " * 3, "Hello World 123 @#${}[]\\|~<>&*'\"%PATH%", "Příliš žluťoučký kůň úpěl ďábelské ódy",
                  "ŽLUŤOUČKÝ KŮŇ ĎŤŇ Ó", "Привет, 世界, ß€", "emoji 😀 end", "two\nlines\tand a tab"):
            act("key", "ctrl+a", "delete")
            _, r = act("type", t, fail_ok=True)
            s = wait(lambda: (new(0, "text") or [[None]])[-1][0] == t, 1) or new(0, "text")[-1:]
            report(f"text {t!r}", not r.returncode and s is True, (r.stderr, s))
        act("key", "ctrl+a", "delete")
        t = 'from stdin: "quotes" %PATH% & ěšč'
        act("type", "-", input=t + "\n")  # Python sends it as \r\n
        report("text from standard input", new(0, "text")[-1][0] == t, new(0, "text")[-1:])
        n, _ = act("key", "ctrl+s")
        report("ctrl+s", ["s", True] in new(n, "key"), new(n, "key"))
        act("key", "ctrl+a", "delete")
        act("key", "a", "A", "ř", "@", "shift+left", "delete")
        report("single keys", new(0, "text")[-1][0] == "aAř", new(0, "text")[-1:])
        n, _ = act("click", 900, 500, "--right")
        s = new(n, "press")
        report("right button", bool(s) and s[0][0] == 3, s)
        _, r = act("click", width, 10, fail_ok=True)
        report("a place outside the desktop is refused", "outside" in r.stderr, r.stderr)

        x, y = (int(v / k) for v in ready[0])
        _, r = act("look", folder / "all.png")
        pw, ph, colour = png(folder / "all.png")
        report("screenshot", (pw, ph) == (width, height) and colour(x, y) == COLOUR, (pw, ph, colour(x, y), r.stdout))
        act("look", folder / "crop.png", "--crop", f"{x - 20},{y - 10},40,20")
        pw, ph, colour = png(folder / "crop.png")
        report("crop in full resolution", abs(pw - 40 * k) <= 1 and abs(ph - 20 * k) <= 1 and colour(2, 2) == COLOUR, (pw, ph, colour(2, 2)))
        _, r = act("hover", 300, 300, "--then", "wait", "--then", "look", "-")
        report("three steps in one call", r.stdout.startswith("data:image/png;base64,") and len(r.stdout.splitlines()) == 1, r.stdout[:200])
        _, r = act("wait")
        report("wait for a still picture", "is still" in r.stdout, r.stdout)

        act("click", int(100 / k), int(40 / k))
        _, r = act("type", "secret", fail_ok=True)
        report("a password field refuses text", "for a password" in r.stderr and not new(0, "secret"), (r.stderr, new(0, "secret")))
        _, r = act("key", "x", fail_ok=True)
        report("a password field refuses single characters", "for a password" in r.stderr and not new(0, "secret"), r.stderr)
        act("click", 900, 500)

        if win("shell32", "IsUserAnAdmin", I32)():
            others.append(subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "_administrator"]))
            wait(lambda: win("user32", "FindWindowW", P, WSTR, WSTR)(None, "administrator check"))
            time.sleep(0.5)
            r = tool("click", int(250 / k), int(420 / k))
            report("a window of an administrator is refused", "runs as administrator" in r.stderr, r.stdout + r.stderr)
            others[-1].terminate()
            time.sleep(0.5)
        else:
            print("skip  a window of an administrator (needs an administrator's terminal)")

        chrome(folder, k)

        others.append(start_ordinary([sys.executable, "-I", os.path.abspath(__file__), "_credentials"]))
        dialog = wait(lambda: win("user32", "FindWindowW", P, WSTR, WSTR)("Credential Dialog Xaml Host", None))
        if not dialog:
            report("Windows Security dialog", False, "it did not open")
        else:
            time.sleep(1)
            n = len(log())
            r = tool("type", "x")
            report("a password dialog stops typing", "wants a password" in r.stderr and not new(n, "text"), r.stdout + r.stderr)
            r = tool("look", folder / "warning.png")
            report("a screenshot warns about the password", "WARNING" in r.stdout, r.stdout + r.stderr)
            win("user32", "PostMessageW", I32, P, U32, P, P)(dialog, 0x10, None, None)  # WM_CLOSE
            time.sleep(1)
            report("the dialog is gone", tool("status").returncode == 0 and not win("user32", "IsWindowVisible", I32, P)(dialog))
    finally:
        for p in (w, *others):
            if p.poll() is None:
                p.terminate()
        wait(lambda: shutil.rmtree(folder, True) or not folder.exists(), 5)
    print("failures:", bad)
    sys.exit(bool(bad))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    kinds = {"_window": window, "_administrator": administrator, "_credentials": credentials}
    kinds[sys.argv[1]](*sys.argv[2:]) if len(sys.argv) > 1 else main()
