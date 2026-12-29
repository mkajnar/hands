"""The virtual screen on Ubuntu: Xvfb, XTest for the mouse and keyboard, AT-SPI for elements.

hands/screen.py uses: load, start, stop, status, run, look, elements, settle and Input.
"""
import ctypes as C, json, os, shutil, signal, subprocess, time, warnings
from pathlib import Path
from hands import H, W, Error

RT = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "hands"
if _s := os.environ.get("HANDS_SESSION"):  # several independent screens side by side
    RT = RT.with_name("hands-session-" + "".join(c for c in _s if c.isalnum() or c in "-_"))
STATE = RT / "state.json"
DIRECTIONS = {"up": 4, "down": 5, "left": 6, "right": 7}  # X11 button numbers


class Attributes(C.Structure):  # XWindowAttributes
    _fields_ = [(n, C.c_int) for n in ("x", "y", "w", "h", "border", "depth")] + [
        ("visual", C.c_void_p), ("root", C.c_ulong)] + [(n, C.c_int) for n in ("cls", "bg", "wg", "bs")] + [
        ("planes", C.c_ulong), ("pixel", C.c_ulong), ("su", C.c_int), ("cmap", C.c_ulong), ("mi", C.c_int),
        ("map_state", C.c_int), ("m1", C.c_long), ("m2", C.c_long), ("m3", C.c_long),
        ("override", C.c_int), ("screen", C.c_void_p)]


# ---------- session ----------
def start_time(pid):
    """Process start time. Together with the PID it is an identity, so we never kill a stranger."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] == "Z" else fields[19]
    except OSError:
        return None


def alive(p):
    return start_time(p["pid"]) == p["start"]


def load():
    try:
        s = json.loads(STATE.read_text())
    except FileNotFoundError:
        raise Error("the screen is not running, use: hands start")
    if not all(alive(p) for p in s["processes"][:2]):
        raise Error("the screen has crashed, use: hands stop && hands start")
    return s


def save(s):
    STATE.write_text(json.dumps(s, indent=1))


def environment(s):
    e = {k: v for k, v in os.environ.items()
         if k not in ("WAYLAND_DISPLAY", "AT_SPI_BUS_ADDRESS", "DESKTOP_STARTUP_ID", "XDG_ACTIVATION_TOKEN")}
    e.update(DISPLAY=s["display"], XAUTHORITY=s["xauth"], DBUS_SESSION_BUS_ADDRESS=s["dbus"],
             XDG_RUNTIME_DIR=str(RT / "run"), XDG_SESSION_TYPE="x11", GDK_BACKEND="x11",
             QT_QPA_PLATFORM="xcb", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1", GTK_A11Y="atspi",
             GDK_DEBUG="no-portals", GTK_USE_PORTAL="0", ADW_DISABLE_PORTAL="1", GIO_USE_VFS="local",
             XMODIFIERS="@im=none", GTK_IM_MODULE="simple", QT_IM_MODULE="simple",
             GSK_RENDERER="cairo", LIBGL_ALWAYS_SOFTWARE="1")
    return e


def spawn(cmd, env, log, **kw):
    with open(log, "ab") as f:
        p = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=kw.pop("stdout", f),
                             stderr=f, start_new_session=True, **kw)
    return p, {"pid": p.pid, "start": start_time(p.pid), "cmd": cmd[0]}


def read_line(fd, what):
    import select
    if not select.select([fd], [], [], 10)[0]:
        raise Error(f"{what} is not responding, see {RT}/log.txt")
    r = os.read(fd, 4096).decode().strip()
    if not r:
        raise Error(f"{what} did not start, see {RT}/log.txt")
    return r


def start():
    if STATE.exists():
        try:
            print("already running on", load()["display"])
            return
        except Error:
            stop()
    (RT / "run").mkdir(parents=True, exist_ok=True)
    RT.chmod(0o700), (RT / "run").chmod(0o700)
    log, xa = RT / "log.txt", RT / "xauth"
    log.write_bytes(b"")
    xa.write_bytes(b"")
    xa.chmod(0o600)
    cookie = os.urandom(16).hex()
    # The server accepts every cookie in the file, whatever display number it is listed under.
    subprocess.run(["xauth", "-q", "-f", str(xa), "add", ":0", ".", cookie], check=True)
    processes = []
    try:
        r, w = os.pipe()
        _, p = spawn(["Xvfb", "-displayfd", str(w), "-screen", "0", f"{W}x{H}x24", "-nolisten", "tcp",
                      "-noreset", "-auth", str(xa)], dict(os.environ), log, pass_fds=(w,))
        os.close(w)
        processes.append(p)
        display = ":" + read_line(r, "Xvfb")
        subprocess.run(["xauth", "-q", "-f", str(xa), "add", display, ".", cookie], check=True)
        s = {"display": display, "xauth": str(xa), "dbus": "", "processes": processes}
        env = environment(s)
        env.pop("DBUS_SESSION_BUS_ADDRESS")
        d, p = spawn(["dbus-daemon", "--session", "--nofork", "--print-address"], env, log,
                     stdout=subprocess.PIPE)
        processes.append(p)
        s["dbus"] = read_line(d.stdout.fileno(), "dbus-daemon")
        save(s)
    except BaseException:
        terminate(processes)
        raise
    print("running on", display)


def terminate(processes):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        living = [p for p in processes if alive(p)]
        for p in reversed(living):
            try:
                os.killpg(p["pid"], sig)
            except ProcessLookupError:
                pass
        end = time.time() + 3
        while time.time() < end and any(alive(p) for p in living):
            time.sleep(0.05)


def stop():
    if not STATE.exists():
        print("nothing is running")
        return
    terminate(json.loads(STATE.read_text())["processes"])
    shutil.rmtree(RT, ignore_errors=True)
    print("stopped")


def status():
    s = load()
    print("display", s["display"])
    for p in s["processes"]:
        print("running" if alive(p) else "exited ", p["pid"], p["cmd"])


def run(command):
    s = load()
    if not shutil.which(command[0]):
        raise Error(f"command not found: {command[0]}")
    p, record = spawn(command, environment(s), RT / "log.txt")
    s["processes"].append(record)
    save(s)
    try:
        code = p.wait(1.5)
    except subprocess.TimeoutExpired:
        print("launched, pid", p.pid)
        return
    if code:
        raise Error(f"the application exited at once with code {code}, see {RT}/log.txt")
    print("the command has finished")


# ---------- mouse and keyboard ----------
class Input:
    def __init__(self, s):
        os.environ["XAUTHORITY"] = s["xauth"]
        self.x, self.t = C.CDLL("libX11.so.6"), C.CDLL("libXtst.so.6")
        x, t, p, ul, i, u = self.x, self.t, C.c_void_p, C.c_ulong, C.c_int, C.c_uint
        for lib, name, res, args in [
            (x, "XOpenDisplay", p, [C.c_char_p]), (x, "XSync", i, [p, i]), (x, "XCloseDisplay", i, [p]),
            (x, "XkbKeycodeToKeysym", ul, [p, C.c_ubyte, i, i]), (x, "XStringToKeysym", ul, [C.c_char_p]),
            (x, "XDisplayKeycodes", i, [p, C.POINTER(i), C.POINTER(i)]),
            (x, "XDefaultRootWindow", ul, [p]), (x, "XFree", i, [p]),
            (x, "XQueryTree", i, [p, ul, C.POINTER(ul), C.POINTER(ul), C.POINTER(C.POINTER(ul)), C.POINTER(u)]),
            (x, "XGetWindowAttributes", i, [p, ul, C.POINTER(Attributes)]), (x, "XRaiseWindow", i, [p, ul]),
            (x, "XGetInputFocus", i, [p, C.POINTER(ul), C.POINTER(i)]), (x, "XSetInputFocus", i, [p, ul, i, ul]),
            (x, "XChangeKeyboardMapping", i, [p, i, i, C.POINTER(ul), i]),
            (t, "XTestFakeKeyEvent", i, [p, u, i, ul]), (t, "XTestFakeButtonEvent", i, [p, u, i, ul]),
            (t, "XTestFakeMotionEvent", i, [p, i, i, i, ul])]:
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args
        self.d = x.XOpenDisplay(s["display"].encode())
        if not self.d:
            raise Error("cannot connect to the virtual screen")
        a, b = i(), i()
        x.XDisplayKeycodes(self.d, a, b)
        self.map, self.spare = {}, []
        for kc in range(a.value, b.value + 1):
            syms = [x.XkbKeycodeToKeysym(self.d, kc, 0, l) for l in (0, 1)]
            if not any(syms):
                self.spare.append(kc)
            for l, k in enumerate(syms):
                if k:
                    self.map.setdefault(k, (kc, l))

    def sync(self, wait=0.012):
        self.x.XSync(self.d, 0)
        time.sleep(wait)

    def windows(self):
        """Visible windows from bottom to top: (id, x, y, w, h, popup)."""
        r, parent, children, n = C.c_ulong(), C.c_ulong(), C.POINTER(C.c_ulong)(), C.c_uint()
        self.x.XQueryTree(self.d, self.x.XDefaultRootWindow(self.d), r, parent, children, n)
        ids = [children[i] for i in range(n.value)]
        if ids:
            self.x.XFree(children)
        out = []
        for w in ids:
            a = Attributes()
            if self.x.XGetWindowAttributes(self.d, w, a) and a.map_state == 2 and a.w > 10 and a.h > 10:
                out.append((w, a.x, a.y, a.w, a.h, bool(a.override)))
        return out

    def focus(self):
        """There is no window manager here: if nothing has focus, give it to the top window."""
        f, rev = C.c_ulong(), C.c_int()
        self.x.XGetInputFocus(self.d, f, rev)
        if f.value > 1:
            return
        windows = [o for o in self.windows() if not o[5]]
        if not windows:
            raise Error("no window is open, the text would be lost")
        self.x.XSetInputFocus(self.d, windows[-1][0], 1, 0)
        self.sync(0.15)

    def click(self, x, y, button=1, n=1):
        self.t.XTestFakeMotionEvent(self.d, -1, x, y, 0)
        self.sync(0.06)
        for _ in range(n):
            for down in (1, 0):
                self.t.XTestFakeButtonEvent(self.d, button, down, 0)
                self.sync(0.04)

    def move(self, x, y):
        self.t.XTestFakeMotionEvent(self.d, -1, x, y, 0)
        self.sync()

    def wheel(self, x, y, direction, count):
        button = DIRECTIONS[direction]
        self.move(x, y)
        self.sync(0.1)
        for _ in range(count):
            self.t.XTestFakeButtonEvent(self.d, button, 1, 0)
            self.t.XTestFakeButtonEvent(self.d, button, 0, 0)
            self.sync(0.03)

    def drag(self, a, b):
        self.move(*a)
        self.sync(0.1)
        self.t.XTestFakeButtonEvent(self.d, 1, 1, 0)
        try:
            self.sync(0.15)
            # Move smoothly: applications start a drag only past a threshold and rely on the events in between.
            steps = max(10, min(60, max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 8))
            for i in range(1, steps + 1):
                self.move(*(round(p + (q - p) * i / steps) for p, q in zip(a, b)))
            self.sync(0.2)
        finally:
            self.t.XTestFakeButtonEvent(self.d, 1, 0, 0)
            self.sync(0.1)

    def _key(self, kc, down):
        self.t.XTestFakeKeyEvent(self.d, kc, down, 0)
        self.sync()

    def _sym(self, name):
        return self.x.XStringToKeysym(name.encode())

    def press(self, sym, mods=()):
        kc, level = self.map[sym]
        shift = self.map[self._sym("Shift_L")][0]
        held = [self.map[m][0] for m in mods]
        if level and shift not in held:
            held.append(shift)
        for k in held:
            self._key(k, 1)
        self._key(kc, 1)
        self._key(kc, 0)
        for k in reversed(held):
            self._key(k, 0)

    def _remap(self, kc, sym):
        self.x.XChangeKeyboardMapping(self.d, kc, 2, (C.c_ulong * 2)(sym, sym), 1)

    def type(self, text):
        self.focus()

        def sym(c):
            if c in "\n\t":
                return self._sym("Return" if c == "\n" else "Tab")
            o = ord(c)
            if o < 32 or o == 127:
                raise Error(f"cannot type control character {o}")
            return o if o < 0x100 else 0x1000000 + o
        syms = [sym(c) for c in text]
        i = 0
        while i < len(syms):
            # Take the longest run whose missing characters fit on the spare keys.
            new, j = [], i
            while j < len(syms):
                if syms[j] not in self.map and syms[j] not in new:
                    if len(new) == len(self.spare):
                        break
                    new.append(syms[j])
                j += 1
            borrowed = dict(zip(new, self.spare))
            try:
                for k, kc in borrowed.items():
                    self._remap(kc, k)
                    self.map[k] = (kc, 0)
                if borrowed:
                    self.sync(0.3)
                for k in syms[i:j]:
                    self.press(k)
            finally:
                if borrowed:
                    self.sync(0.3)
                    for k, kc in borrowed.items():
                        self._remap(kc, 0)
                        del self.map[k]
                    self.sync(0.1)
            i = j

    KEYS = {"enter": "Return", "esc": "Escape", "space": "space", "tab": "Tab", "backspace": "BackSpace",
            "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home",
            "end": "End", "pageup": "Prior", "pagedown": "Next", "plus": "plus"}
    MODS = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}

    def shortcut(self, text):
        *mods, key = text.split("+")
        bad = [m for m in mods if m.lower() not in self.MODS]
        name = self.KEYS.get(key.lower(), key)
        if key[:1] == "f" and key[1:].isdigit():
            name = key.upper()
        sym = ord(key) if len(key) == 1 else self._sym(name)
        if bad or sym not in self.map:
            raise Error(f"unknown key: {text}")
        self.focus()
        self.press(sym, [self._sym(self.MODS[m.lower()]) for m in mods])


# ---------- eyes ----------
def look(file):
    s = load()
    os.environ["XAUTHORITY"] = s["xauth"]
    from PIL import ImageGrab
    target = Path(file or RT / "screenshot.png").absolute()
    ImageGrab.grab(xdisplay=s["display"]).save(target)
    print(target)


def elements(s):
    """Visible elements of all applications on the virtual screen, through AT-SPI."""
    os.environ.update(environment(s))
    warnings.simplefilter("ignore", DeprecationWarning)
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib
    Atspi.init()
    Atspi.set_timeout(1500, 3000)
    S, CT, out, windows = Atspi.StateType, Atspi.CoordType, [], Input(s).windows()

    def action(o):
        if o.get_action_iface():
            for i in range(Atspi.Action.get_n_actions(o)):
                if Atspi.Action.get_action_name(o, i) in ("click", "press", "activate"):
                    return lambda: Atspi.Action.do_action(o, i)

    def walk(o, app, gtk4, offset, parent, depth):
        if o is None or depth > 60 or len(out) > 5000:
            return
        try:
            st, role = o.get_state_set(), o.get_role_name()
            if depth > 0:
                if not st.contains(S.SHOWING) and role not in ("frame", "window", "dialog"):
                    return
                b = o.get_extents(CT.WINDOW if gtk4 else CT.SCREEN)
                if gtk4:
                    # GTK4 only knows positions relative to the window (and slightly off); match the window by size.
                    for _, x, y, w, h, popup in reversed(windows):
                        if (w, h) == (b.width, b.height) and (popup or role in ("frame", "window", "dialog")):
                            offset = (x - b.x, y - b.y)
                            break
                text = ""
                if o.get_text_iface() and role != "password text":
                    text = Atspi.Text.get_text(o, 0, min(300, Atspi.Text.get_character_count(o)))
                out.append(dict(app=app, role=role, name=(o.get_name() or "").replace("\ufffc", "").strip(),
                                text=text.replace("\ufffc", "").strip(),
                                x=b.x + offset[0], y=b.y + offset[1], w=b.width, h=b.height,
                                enabled=st.contains(S.SENSITIVE), action=action(o), gtk4=gtk4, parent=parent))
                parent = out[-1]
            children = [o.get_child_at_index(i) for i in range(min(o.get_child_count(), 500))]
        except GLib.Error:
            return
        for c in children:
            walk(c, app, gtk4, offset, parent, depth + 1)

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        o = desktop.get_child_at_index(i)
        name = (o.get_name() or "?") if o is not None else ""
        if o is None or name.startswith("xdg-desktop-portal"):
            continue
        gtk4 = o.get_toolkit_name() == "GTK" and (o.get_toolkit_version() or "").startswith("4")
        walk(o, name, gtk4, (0, 0), None, 0)
    return out


def settle(s):
    """Wait for smooth scrolling to end. Browsers also report new element positions with a delay."""
    from PIL import ImageGrab
    os.environ["XAUTHORITY"] = s["xauth"]
    end, last, still = time.time() + 2, None, 0
    while time.time() < end and still < 3:
        now = ImageGrab.grab(xdisplay=s["display"]).tobytes()
        still = still + 1 if now == last else 0
        last = now
        time.sleep(0.06)
    time.sleep(0.6)
