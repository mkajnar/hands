"""The separate screen on Windows. The session itself is in session.py, the mouse, keyboard and picture come from desktop.py.

hands/screen.py uses: load, start, stop, status, run, look, elements and connect. Commands return the text to print.
"""
import ctypes as C, json, os, shutil, subprocess, sys, threading, time, traceback, winreg
from pathlib import Path
from hands import H, W, Error, png
from hands.windows import session
from hands.windows.api import I32, P, U32, WSTR, Com, PipeServer, privilege, start_ordinary, win
from hands.windows.desktop import (KEYS, Desktop, Focus, Point, on_user_desktop, password_prompt, window_title)

RT, IDLE = session.RT, 30 * 60
PATIENCE = 100  # seconds of one start; agents often give a command two minutes
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe"}
SCROLLING = {"space", "tab", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}
SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}  # the desktop and the taskbar
ROLES = {50000: "button", 50001: "calendar", 50002: "check box", 50003: "combo box", 50004: "entry", 50005: "link", 50006: "image",
         50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar", 50011: "menu item", 50012: "progress bar",
         50013: "radio button", 50014: "scroll bar", 50015: "slider", 50016: "spin button", 50017: "status bar",
         50018: "page tab list", 50019: "page tab", 50020: "label", 50021: "tool bar", 50022: "tool tip", 50023: "tree",
         50024: "tree item", 50026: "panel", 50028: "table", 50029: "table row", 50030: "document web", 50031: "button",
         50032: "frame", 50033: "panel", 50036: "table", 50037: "title bar", 50038: "separator"}


# ---------- commands ----------
def ask(method, *args):
    value = session.request(method, *args)
    if value is None:
        raise Error("the screen is starting, use: hands start" if session.host_runs() else "the screen is not running, use: hands start")
    return value


def load():
    return None


def start():
    if os.environ.get("HANDS_SESSION"):
        raise Error("Windows allows only one separate screen, unset HANDS_SESSION")
    if (state := session.request("status")) is not None:
        return "already running, " + state.splitlines()[0]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
        if winreg.QueryValueEx(k, "EditionID")[0].startswith("Core"):
            raise Error("Windows Home cannot have a separate screen, use hands-desktop")
    if not session.enabled():
        raise Error("child sessions are turned off in Windows, the user has to allow them once: py install.py --screen")
    host = None
    if not session.host_runs():
        session.LOG.write_text("", encoding="utf-8")
        host = start_ordinary([sys.executable, "-I", session.__file__, "host"])
    end = time.monotonic() + PATIENCE
    while time.monotonic() < end:
        if (state := session.request("status")) is not None:
            return "running, " + state.splitlines()[0]
        if host and host.poll() is not None or not host and not session.host_runs():
            raise Error("could not start: " + session.LOG.read_text(encoding="utf-8", errors="replace").strip().removeprefix("ERROR ")[-600:])
        time.sleep(0.2)
    raise Error("still waiting for the user to enter the password in the window Hands or Windows Security; then use hands start again")


def stop():
    if not session.host_runs():
        return "nothing is running"
    session.STOP.touch()
    end = time.monotonic() + 25
    while session.host_runs():
        if time.monotonic() > end:
            raise Error("the session does not want to end: Task Manager, Users, sign out the second one")
        time.sleep(0.1)
    return "stopped"


def status():
    return ask("status")


def program(name):
    """Path of a program: from PATH, or as registered in Windows, which is how 'chrome' is found."""
    if found := shutil.which(name):
        return found
    exe = name if name.lower().endswith(".exe") else name + ".exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe) as k:
                return winreg.QueryValueEx(k, "")[0].strip('"')
        except OSError:
            pass
    raise Error(f"command not found: {name}")


def run(command):
    path = program(command[0])
    if os.path.basename(path).lower() in BROWSERS and not any(a.startswith("--user-data-dir") for a in command[1:]):
        raise Error("the browser would open on the user's desktop, because it is already running there. Give it a profile of its own: "
                    f'--user-data-dir={RT / "browser"}')
    return ask("run", [path, *command[1:]], os.getcwd())


def look(file):
    return Path(ask("look", os.path.abspath(file or RT / "screenshot.png")))


def elements(s):
    found = [dict(zip(("name", "text", "role", "x", "y", "w", "h", "enabled", "action", "parent"), e), gtk4=False) for e in ask("elements")]
    for e in found:
        e["parent"] = found[e["parent"]] if e["parent"] is not None else None
    return found


class connect:
    """Passes the calls to the daemon."""

    def __init__(self, s):
        pass

    def __getattr__(self, name):
        return lambda *args, **kw: ask(name, *args, *([kw] if kw else []))


# ---------- the daemon inside the session ----------
def variant_value(e, slot, prop):
    """Cached property as bool, int or text."""
    v = (C.c_uint64 * 3)()
    try:
        if e.call(slot, (I32, prop), (P, C.byref(v))) < 0:
            return None
        kind = v[0] & 0xFFFF
        if kind == 8:
            return C.wstring_at(v[1]) if v[1] else ""
        return bool(v[1] & 0xFFFF) if kind == 11 else v[1] & 0xFFFFFFFF if kind == 3 else None
    finally:
        win("oleaut32", "VariantClear", I32, P)(C.byref(v))


class Screen(Desktop):
    NAME, TYPE, ENABLED, PASSWORD, OFFSCREEN, VALUE = 30005, 30003, 30010, 30019, 30022, 30045
    ACTIONS = 30031, 30041, 30036, 30028  # Invoke, Toggle, SelectionItem and ExpandCollapse are available

    def __init__(self):
        win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
        self.last_input = self.last_packet = self.scrolled = 0
        self.level = privilege(os.getpid())
        self.focus, self.known, self.stuck = Focus(), set(), set()

    # --- waiting for the picture ---
    def shot(self):
        return self.capture(0, 0, W, H, pointer=False)

    def settle(self, quiet=0.05, first=0.15, longest=0.6, before=None):
        """Wait until the application has drawn its answer: up to `first` seconds for the first change since `before`, then
        until the picture has been still for `quiet` seconds. False if it was still changing after `longest`."""
        last, now = before or self.shot(), time.monotonic()
        end, still = now + longest, now + first
        while now < still:
            if now >= end:
                return False
            time.sleep(0.005)
            if (picture := self.shot()) != last:
                last, still = picture, time.monotonic() + quiet
            now = time.monotonic()
        return True

    def rest(self):
        """Nothing to wait for: every command ends with settle()."""

    # --- windows ---
    def windows(self):
        """Visible windows from bottom to top: (id, x, y, w, h, popup)."""
        out, name = [], C.create_unicode_buffer(256)

        @C.WINFUNCTYPE(I32, P, P)
        def look_at(window, _):
            hidden, r = U32(), (I32 * 4)()
            if win("user32", "IsWindowVisible", I32, P)(window) and not win("user32", "IsIconic", I32, P)(window):
                win("dwmapi", "DwmGetWindowAttribute", I32, P, U32, P, U32)(window, 14, C.byref(hidden), 4)
                win("user32", "GetClassNameW", I32, P, P, I32)(window, name, 256)
                win("user32", "GetWindowRect", I32, P, P)(window, r)
                w, h = r[2] - r[0], r[3] - r[1]
                style = win("user32", "GetWindowLongW", U32, P, I32)(window, -20)
                # Transparent windows let clicks through, so nobody can use them.
                if not hidden.value and name.value not in SHELL and w > 10 and h > 10 and not style & 0x20:
                    out.append((window, r[0], r[1], w, h, bool(style & 0x08000000 or style & 0x80)))
            return 1
        win("user32", "EnumWindows", I32, P, P)(look_at, None)
        return out[::-1]

    def ready_for_keys(self):
        """Text sent to the desktop or the taskbar would be lost: make sure that a window has the keyboard."""
        for _ in range(10):
            windows = self.windows()
            if not windows:
                raise Error("no window is open, the text would be lost")
            if win("user32", "GetForegroundWindow", P)() in [w[0] for w in windows]:
                return
            top = [w[0] for w in windows if not w[5]] or [windows[-1][0]]
            win("user32", "SetForegroundWindow", I32, P)(top[-1])
            time.sleep(0.1)
        raise Error("the window does not accept focus, the text would be lost")

    # --- commands ---
    def status(self):
        n = U32()
        win("kernel32", "ProcessIdToSessionId", I32, U32, P)(os.getpid(), C.byref(n))
        lines = [f"separate screen {W}x{H}, session {n.value}"]
        return "\n".join(lines + [f"window {window_title(w[0])!r}" for w in self.windows() if window_title(w[0])])

    def run(self, command, folder):
        before = {w[0] for w in self.windows()}
        with open(session.DAEMON_LOG, "ab") as log:
            p = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if any(w[0] not in before for w in self.windows()):
                # The first pause in drawing is not the end: a browser throws away what it gets before its first page.
                self.settle(quiet=0.4, first=0.4, longest=1.5)
                return f"launched, pid {p.pid}"
            if p.poll():
                raise Error(f"the application exited at once with code {p.returncode}, see {session.DAEMON_LOG}")
            time.sleep(0.02)
        # On Windows many programs only pass the work to another process and end.
        return "the command has finished, no new window" if p.poll() == 0 else f"launched, pid {p.pid}, no window yet"

    def look(self, file):
        Path(file).write_bytes(png(W, H, self.capture(0, 0, W, H)))
        return file

    def click(self, x, y, button=1, n=1):
        before = self.shot()
        super().click(x, y, button == 3, n == 2)
        self.settle(before=before)

    def hover(self, x, y):
        before = self.shot()
        super().hover(max(x - 3, 0), y)  # two moves, so the application gets an event even if the pointer is already there
        super().hover(x, y)
        self.settle(before=before)

    def wheel(self, x, y, direction, count):
        before = self.shot()
        super().scroll(direction, count, (x, y))
        self.settle(quiet=0.12, longest=2, before=before)  # smooth scrolling
        self.scrolled = time.monotonic()

    def drag(self, a, b):
        before = self.shot()
        super().drag(a, b)
        self.settle(before=before)
        self.scrolled = time.monotonic()

    def type(self, text):
        self.ready_for_keys()
        before = self.shot()
        super().type(text)
        self.settle(quiet=0.1, first=1, longest=2, before=before)

    def keys(self, shortcuts):
        self.ready_for_keys()
        before = self.shot()
        super().keys(shortcuts)
        self.settle(before=before)
        if any(k.lower().split("+")[-1] in SCROLLING for k in shortcuts):
            self.scrolled = time.monotonic()

    # --- elements ---
    def elements(self):
        """Visible elements of all windows as lists; the parent is an index. Each window is asked once for everything."""
        time.sleep(min(max(self.scrolled + 0.6 - time.monotonic(), 0), 0.6))  # browsers report new positions late
        windows = {w[0] for w in self.windows()}
        out = self.read_elements()
        if windows - self.known:  # a browser starts describing a page only when first asked, and needs a moment for it
            end, same = time.monotonic() + 3, 0
            while same < 3 and time.monotonic() < end:
                time.sleep(0.1)
                last, out = len(out), self.read_elements()
                same = same + 1 if len(out) == last else 0
        self.known = windows
        return out

    def read_elements(self):
        uia, out = self.focus.uia, []
        with Com(uia.get(20, P)) as whole, Com(uia.get(20, P)) as level:  # CreateCacheRequest
            for cache, scope in ((whole, 7), (level, 3)):  # the whole subtree; the element and its children
                for prop in (30001, self.NAME, self.TYPE, self.ENABLED, self.PASSWORD, self.OFFSCREEN, self.VALUE, *self.ACTIONS):
                    cache.call(3, (I32, prop))
                cache.call(7, (I32, scope))
            for window, *_ in reversed(self.windows()):
                # One element that does not answer spoils the whole subtree, for example the list of tabs in Notepad. Such a
                # window is read level by level, without what is inside that element.
                for cache in (level,) if window in self.stuck else (whole, level):
                    p = P()
                    if uia.call(10, (P, window), (P, cache.p), (P, C.byref(p))) >= 0 and p.value:  # ElementFromHandleBuildCache
                        with Com(p.value) as e:
                            self.walk(e, window, None, 0, out, level if cache is level else None)
                        break
                    self.stuck.add(window)
        return out

    def walk(self, e, window, parent, depth, out, level=None):
        if depth > 60 or len(out) > 5000:
            return
        kind, off = variant_value(e, 12, self.TYPE), variant_value(e, 12, self.OFFSCREEN)
        r = (I32 * 4)()
        e.call(75, (P, C.byref(r)))  # CachedBoundingRectangle
        x, y, w, h = r[0], r[1], r[2] - r[0], r[3] - r[1]
        # A window in front would get the click instead.
        c = Point(x + w // 2, y + h // 2)
        if w > 0 and h > 0 and 0 <= c.x < W and 0 <= c.y < H:
            top = win("user32", "WindowFromPoint", P, Point)(c)
            if off or top and win("user32", "GetAncestor", P, P, U32)(top, 2) != window:
                w = h = 0
        name = " ".join((variant_value(e, 12, self.NAME) or "").replace("\ufffc", "").split())
        secret = variant_value(e, 12, self.PASSWORD)
        text = "" if secret else (variant_value(e, 12, self.VALUE) or "")[:300].strip()
        out.append((name, text, ROLES.get(kind, "unknown"), x, y, w, h, bool(variant_value(e, 12, self.ENABLED)),
                    any(variant_value(e, 12, a) for a in self.ACTIONS), parent))
        me, children = len(out) - 1, P()
        if e.call(19, (P, C.byref(children))) < 0 or not children.value:  # GetCachedChildren
            return
        with Com(children.value) as list_:
            for i in range(min(list_.get(3, I32), 500)):
                p = P()
                if list_.call(4, (I32, i), (P, C.byref(p))) < 0 or not p.value:
                    continue
                with Com(p.value) as child:
                    more, place = P(), (window, *out[me][2:7], i)  # asking the silent element takes a second, so ask once
                    if level and place not in self.stuck:
                        if child.call(9, (P, level.p), (P, C.byref(more))) < 0:  # BuildUpdatedCache
                            self.stuck.add(place)
                    if more.value:
                        with Com(more.value) as child_with_children:
                            self.walk(child_with_children, window, me, depth + 1, out, level)
                    else:
                        self.walk(child, window, me, depth + 1, out, level)


COMMANDS = {"status", "run", "look", "click", "hover", "wheel", "drag", "type", "keys", "settle", "windows", "elements"}
WATCHING = {"status", "run", "look", "settle", "windows", "elements"}


def handle(screen, read):
    try:
        method, args = json.loads(read())
        if method not in COMMANDS:
            raise Error("unknown command")
        named = args.pop() if args and isinstance(args[-1], dict) else {}
        if method not in WATCHING:
            screen.refuse_on_password()
        return ["ok", getattr(screen, method)(*args, **named) or ""]
    except Error as e:
        return ["error", str(e)]
    except Exception as e:
        traceback.print_exc()
        return ["error", f"{type(e).__name__}: {e}"]


def helper():
    """Tell the host where the mouse is, and close an error message: Windows starts its Resume feature in every session,
    but it can run only once, so the second one complains."""
    title = os.environ["SystemRoot"] + "\\SystemApps\\MicrosoftWindows.Client.CBS_cw5n1h2txyewy\\CrossDeviceResume.exe"
    at, place = Point(), session.pointer_file()
    while True:
        if win("user32", "GetCursorPos", I32, P)(C.byref(at)):
            place[:] = bytes(at)
        if window := win("user32", "FindWindowW", P, WSTR, WSTR)("#32770", title):
            win("user32", "PostMessageW", I32, P, U32, P, P)(window, 0x10, None, None)  # WM_CLOSE
        time.sleep(0.02)


def daemon():
    sys.stdout = sys.stderr = open(session.DAEMON_LOG, "w", encoding="utf-8", buffering=1)
    try:
        # Right after signing in the desktop is not there yet and Windows refuses both input and pictures.
        end = time.monotonic() + 60
        while not (on_user_desktop() and win("user32", "GetShellWindow", P)()):
            if time.monotonic() > end:
                raise Error("the desktop of the session did not appear")
            time.sleep(0.1)
        threading.Thread(target=helper, daemon=True).start()
        screen = Screen()
        size = win("user32", "GetSystemMetrics", I32, I32)
        if (size(0), size(1)) != (W, H):
            raise Error(f"the session has {size(0)}x{size(1)} pixels instead of {W}x{H}")
        screen.settle(quiet=0.5, first=0.5, longest=5)
        pipe = PipeServer(session.pipe())
        while True:
            try:
                pipe.accept(IDLE)
            except TimeoutError:
                session.STOP.touch()  # the host signs the session out
                return print("finished: idle")
            except OSError:  # the client is already gone
                pipe.hang_up()
                continue
            pipe.answer(json.dumps(handle(screen, pipe.readline)) + "\n")
            pipe.hang_up()
    except Exception:
        traceback.print_exc()
