"""The virtual screen on Ubuntu: Xvfb, XTest for the mouse and keyboard, DAMAGE for waiting, AT-SPI for elements.

hands/screen.py uses: load, start, stop, status, run, look, elements and connect. Commands return the text to print.
"""
import ctypes as C, functools, json, os, select, shutil, signal, subprocess, time, warnings
from pathlib import Path
from hands import H, W, Error, png

RT = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "hands"
if _s := os.environ.get("HANDS_SESSION"):  # several independent screens side by side
    RT = RT.with_name("hands-session-" + "".join(c for c in _s if c.isalnum() or c in "-_"))
STATE = RT / "state.json"
DIRECTIONS = {"up": 4, "down": 5, "left": 6, "right": 7}  # X11 button numbers
SCROLLED = RT / "scrolled"  # its time says when the content last moved
CZECH = "áčďéěíňóřšťúůýž"  # missing from the default layout


class Attributes(C.Structure):  # XWindowAttributes
    _fields_ = [(n, C.c_int) for n in ("x", "y", "w", "h", "border", "depth")] + [
        ("visual", C.c_void_p), ("root", C.c_ulong)] + [(n, C.c_int) for n in ("cls", "bg", "wg", "bs")] + [
        ("planes", C.c_ulong), ("pixel", C.c_ulong), ("su", C.c_int), ("cmap", C.c_ulong), ("mi", C.c_int),
        ("map_state", C.c_int), ("m1", C.c_long), ("m2", C.c_long), ("m3", C.c_long),
        ("override", C.c_int), ("screen", C.c_void_p)]


class Image(C.Structure):  # the beginning of XImage
    _fields_ = [(n, C.c_int) for n in ("w", "h", "offset", "format")] + [("data", C.c_void_p)] + [
        (n, C.c_int) for n in ("byte_order", "unit", "bit_order", "pad", "depth", "stride")]


# connect() changes XAUTHORITY of this process; view() needs what the user had.
USER_ENVIRONMENT = dict(os.environ)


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
    if not select.select([fd], [], [], 10)[0]:
        raise Error(f"{what} is not responding, see {RT}/log.txt")
    r = os.read(fd, 4096).decode().strip()
    if not r:
        raise Error(f"{what} did not start, see {RT}/log.txt")
    return r


def start():
    if STATE.exists():
        try:
            return "already running on " + load()["display"]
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
        # Czech letters get keys before any application starts, so typing them needs no waiting.
        s["spare"] = connect(s).prepare(CZECH)
        save(s)
    except BaseException:
        terminate(processes)
        raise
    return "running on " + display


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
        return "nothing is running"
    terminate(json.loads(STATE.read_text())["processes"])
    shutil.rmtree(RT, ignore_errors=True)
    return "stopped"


def status():
    s = load()
    return "\n".join(["display " + s["display"], *(f"{'running' if alive(p) else 'exited '} {p['pid']} {p['cmd']}"
                                                   for p in s["processes"])])


def run(command):
    s = load()
    if not shutil.which(command[0]):
        raise Error(f"command not found: {command[0]}")
    x = connect(s)
    before = {w[0] for w in x.windows()}
    p, record = spawn(command, environment(s), RT / "log.txt")
    s["processes"].append(record)
    save(s)
    end = time.monotonic() + 5
    while p.poll() is None:
        if any(w[0] not in before for w in x.windows()):
            # The first pause in drawing is not the end: a browser throws away what it gets before its first page.
            x.settle(quiet=0.4, first=0.4, longest=1.5)
            return f"launched, pid {p.pid}"
        if time.monotonic() > end:
            return f"launched, pid {p.pid}, no window yet"
        time.sleep(0.02)
    if p.returncode:
        raise Error(f"the application exited at once with code {p.returncode}, see {RT}/log.txt")
    return "the command has finished"


def view():
    """A window on the user's desktop that shows the virtual screen live. It only shows: no input goes through it."""
    s = load()
    if any(p["cmd"] == "ffplay" and alive(p) for p in s["processes"]):
        return "the view is already open"
    if not shutil.which("ffplay"):
        raise Error("ffplay is missing: sudo apt install ffmpeg")
    env = dict(USER_ENVIRONMENT)
    if env.get("WAYLAND_DISPLAY"):  # the window needs no X server, XAUTHORITY serves only the grabbing
        env.update(SDL_VIDEODRIVER="wayland", XAUTHORITY=s["xauth"])
    elif env.get("DISPLAY"):  # the window and the grabbing need a cookie each, so put both in one file
        both = RT / "view.xauth"
        both.touch(0o600)
        real = env.get("XAUTHORITY", str(Path.home() / ".Xauthority"))
        for source, name in ((real, env["DISPLAY"]), (s["xauth"], s["display"])):
            entry = subprocess.run(["xauth", "-f", source, "nextract", "-", name], capture_output=True, check=True).stdout
            subprocess.run(["xauth", "-q", "-f", str(both), "nmerge", "-"], input=entry, check=True)
        env["XAUTHORITY"] = str(both)
    else:
        raise Error("there is no desktop to show the view on")
    title = "Hands: virtual screen " + os.environ.get("HANDS_SESSION", "")
    p, record = spawn(["ffplay", "-loglevel", "error", "-an", "-window_title", title.strip(), "-x", str(W * 3 // 4),
                       "-y", str(H * 3 // 4), "-f", "x11grab", "-framerate", "15", "-video_size", f"{W}x{H}",
                       "-i", s["display"]], env, RT / "log.txt")
    try:
        p.wait(1)
        raise Error(f"the view did not open, see {RT}/log.txt")
    except subprocess.TimeoutExpired:
        pass
    s["processes"].append(record)  # stop closes it with the rest
    save(s)
    return "the view is open on your desktop"


# ---------- mouse and keyboard ----------
def connect(s):
    """One connection per command line, however many steps it has."""
    x = _connect(s["display"], s["xauth"], s["processes"][0]["start"], tuple(s.get("spare", ())))
    x.changed()  # what changed before this step is not an answer to it
    return x


@functools.lru_cache(1)
def _connect(display, xauth, server, spare):
    return Input(display, xauth, spare)


# By default Xlib ends the process on any error, for example when a window closes just as we ask about it.
# Every call that can fail returns its own failure instead.
ignore_errors = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda display, error: 0)


class Input:
    def __init__(self, display, xauth, spare=()):
        os.environ["XAUTHORITY"] = xauth
        self.x, self.t, self.dmg = C.CDLL("libX11.so.6"), C.CDLL("libXtst.so.6"), C.CDLL("libXdamage.so.1")
        x, t, g, p, ul, i, u = self.x, self.t, self.dmg, C.c_void_p, C.c_ulong, C.c_int, C.c_uint
        for lib, name, res, args in [
            (x, "XOpenDisplay", p, [C.c_char_p]), (x, "XSync", i, [p, i]),
            (x, "XConnectionNumber", i, [p]), (x, "XPending", i, [p]), (x, "XNextEvent", i, [p, p]),
            (x, "XkbKeycodeToKeysym", ul, [p, C.c_ubyte, i, i]), (x, "XStringToKeysym", ul, [C.c_char_p]),
            (x, "XDisplayKeycodes", i, [p, C.POINTER(i), C.POINTER(i)]),
            (x, "XDefaultRootWindow", ul, [p]), (x, "XFree", i, [p]),
            (x, "XGetImage", C.POINTER(Image), [p, ul, i, i, u, u, ul, i]),
            (x, "XQueryTree", i, [p, ul, C.POINTER(ul), C.POINTER(ul), C.POINTER(C.POINTER(ul)), C.POINTER(u)]),
            (x, "XGetWindowAttributes", i, [p, ul, C.POINTER(Attributes)]), (x, "XRaiseWindow", i, [p, ul]),
            (x, "XGetInputFocus", i, [p, C.POINTER(ul), C.POINTER(i)]), (x, "XSetInputFocus", i, [p, ul, i, ul]),
            (x, "XChangeKeyboardMapping", i, [p, i, i, C.POINTER(ul), i]),
            (g, "XDamageQueryExtension", i, [p, C.POINTER(i), C.POINTER(i)]),
            (g, "XDamageCreate", ul, [p, ul, i]), (g, "XDamageSubtract", None, [p, ul, ul, ul]),
            (t, "XTestFakeKeyEvent", i, [p, u, i, ul]), (t, "XTestFakeButtonEvent", i, [p, u, i, ul]),
            (t, "XTestFakeMotionEvent", i, [p, i, i, i, ul])]:
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args
        x.XSetErrorHandler(ignore_errors)
        self.d = x.XOpenDisplay(display.encode())
        if not self.d:
            raise Error("cannot connect to the virtual screen")
        a, b = i(), i()
        self.root = x.XDefaultRootWindow(self.d)
        if not g.XDamageQueryExtension(self.d, a, b):
            raise Error("the virtual screen cannot report changes (no DAMAGE extension)")
        self.damage = g.XDamageCreate(self.d, self.root, 3)  # 3: one event, then silence until XDamageSubtract
        x.XDisplayKeycodes(self.d, a, b)
        self.map, self.spare = {}, list(spare)  # spare: keys whose letters may be replaced
        for kc in range(a.value, b.value + 1):
            syms = [x.XkbKeycodeToKeysym(self.d, kc, 0, l) for l in (0, 1)]
            if not any(syms) and not spare:
                self.spare.append(kc)
            for l, k in enumerate(syms):
                if k:
                    self.map.setdefault(k, (kc, l))

    def sync(self, wait=0.0):
        self.x.XSync(self.d, 0)
        time.sleep(wait)

    def changed(self, wait=0.0):
        """Whether the picture has changed since the last call, or does so within `wait` seconds."""
        if not self.x.XPending(self.d):
            select.select([self.x.XConnectionNumber(self.d)], [], [], wait)
        n = self.x.XPending(self.d)
        for _ in range(n):
            self.x.XNextEvent(self.d, (C.c_long * 24)())
        if n:
            self.dmg.XDamageSubtract(self.d, self.damage, 0, 0)
        return n > 0

    def settle(self, quiet=0.05, first=0.15, longest=0.6):
        """Wait until the application has drawn its answer: up to `first` seconds for the first change of the picture,
        then until it has been still for `quiet` seconds. False if it was still changing after `longest`."""
        now = time.monotonic()
        end, still = now + longest, now + first
        while now < still:
            if now >= end:
                return False
            if self.changed(min(still, end) - now):
                still = time.monotonic() + quiet
            now = time.monotonic()
        return True

    def picture(self):
        img = self.x.XGetImage(self.d, self.root, 0, 0, W, H, 0xFFFFFFFF, 2)
        if not img:
            raise Error("cannot read the virtual screen")
        data = C.string_at(img.contents.data, img.contents.stride * H)  # 4 bytes per pixel at depth 24
        self.x.XFree(img.contents.data)
        self.x.XFree(img)
        return data

    def windows(self):
        """Visible windows from bottom to top: (id, x, y, w, h, popup)."""
        r, parent, children, n = C.c_ulong(), C.c_ulong(), C.POINTER(C.c_ulong)(), C.c_uint()
        self.x.XQueryTree(self.d, self.root, r, parent, children, n)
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
        for _ in range(5):
            self.x.XGetInputFocus(self.d, f, rev)
            if f.value > 1:
                return
            windows = [o for o in self.windows() if not o[5]]
            if not windows:
                raise Error("no window is open, the text would be lost")
            self.x.XSetInputFocus(self.d, windows[-1][0], 1, 0)
            self.sync(0.15)
            self.settle(quiet=0.15, first=0.3, longest=1.5)  # until the application is ready, it throws keys away
        raise Error("the window does not accept focus, the text would be lost")

    def move(self, x, y):
        self.t.XTestFakeMotionEvent(self.d, -1, x, y, 0)
        self.sync(0.005)

    def button(self, number, down):
        self.t.XTestFakeButtonEvent(self.d, number, down, 0)
        self.sync(0.01)

    def click(self, x, y, button=1, n=1):
        self.move(x, y)
        self.sync(0.015)  # let the application notice what is under the pointer
        for _ in range(n):
            self.button(button, 1)
            self.button(button, 0)
        self.settle()

    def hover(self, x, y):
        self.move(max(x - 3, 0), y)  # two moves, so the application gets an event even if the pointer is already there
        self.move(x, y)
        self.settle()

    def wheel(self, x, y, direction, count):
        self.move(x, y)
        self.sync(0.015)
        for _ in range(count):
            self.button(DIRECTIONS[direction], 1)
            self.button(DIRECTIONS[direction], 0)
        self.settle(quiet=0.12, longest=2)  # smooth scrolling
        SCROLLED.touch()

    def drag(self, a, b):
        self.move(*a)
        self.sync(0.02)
        self.button(1, 1)
        try:
            self.sync(0.05)
            # Move smoothly: applications start a drag only past a threshold and rely on the events in between.
            steps = max(10, min(60, max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 8))
            for i in range(1, steps + 1):
                self.move(*(round(p + (q - p) * i / steps) for p, q in zip(a, b)))
            self.settle()  # the target reacts before the drop
        finally:
            self.button(1, 0)
        self.settle()
        SCROLLED.touch()

    def _key(self, kc, down):
        self.t.XTestFakeKeyEvent(self.d, kc, down, 0)
        self.x.XSync(self.d, 0)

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

    def _remap(self, kc, *pair):
        for k in [k for k, v in self.map.items() if v[0] == kc]:
            del self.map[k]
        self.x.XChangeKeyboardMapping(self.d, kc, 2, (C.c_ulong * 2)(*pair), 1)
        self.map.update({k: (kc, l) for l, k in reversed([*enumerate(pair)])})

    def prepare(self, letters):
        """Give letters missing from the layout their own keys, capitals with Shift. Returns the keys that may be replaced."""
        for c, kc in zip(letters, self.spare):
            self._remap(kc, keysym(c), keysym(c.upper()))
        self.sync()
        return self.spare

    def type(self, text):
        self.focus()
        syms = [self._sym({"\n": "Return", "\t": "Tab"}[c]) if c in "\n\t" else keysym(c) for c in text]
        i = 0
        while i < len(syms):
            # Take the longest run whose extra letters all fit on the spare keys at once.
            extra, j = {}, i
            while j < len(syms):
                k = syms[j]
                if k not in self.map or self.map[k][0] in self.spare:
                    if k not in extra and len(extra) == len(self.spare):
                        break
                    extra[k] = self.map.get(k)
                j += 1
            new = [k for k, key in extra.items() if not key]
            if new:
                # An application looks a key up when it gets to it: let it finish the old ones first, then learn the new.
                self.sync(0.3)
                used = {key[0] for key in extra.values() if key}
                for k, kc in zip(new, [kc for kc in self.spare if kc not in used]):
                    self._remap(kc, k, k)
                self.sync(0.3)
            for k in syms[i:j]:
                self.press(k)
                # No application has lost a key even without this, but LibreOffice then drew nothing for over a second.
                time.sleep(0.002)
            i = j
        self.settle(quiet=0.1, first=1, longest=2)

    KEYS = {"enter": "Return", "esc": "Escape", "space": "space", "tab": "Tab", "backspace": "BackSpace",
            "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home",
            "end": "End", "pageup": "Prior", "pagedown": "Next", "plus": "plus"}
    SCROLLING = {"space", "tab", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}
    MODS = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}

    def keys(self, shortcuts):
        for k in shortcuts:
            self.shortcut(k)
            self.sync(0.012)
        self.settle()
        if any(k.lower().split("+")[-1] in self.SCROLLING for k in shortcuts):
            SCROLLED.touch()

    def shortcut(self, text):
        *mods, key = text.split("+")
        bad = [m for m in mods if m.lower() not in self.MODS]
        name = self.KEYS.get(key.lower(), key)
        if key[:1] == "f" and key[1:].isdigit():
            name = key.upper()
        sym = keysym(key) if len(key) == 1 else self._sym(name)
        if bad or sym not in self.map:
            raise Error(f"unknown key: {text}")
        self.focus()
        self.press(sym, [self._sym(self.MODS[m.lower()]) for m in mods])


def keysym(c):
    o = ord(c)
    if o < 32 or o == 127:
        raise Error(f"cannot type control character {o}")
    return o if o < 0x100 else 0x1000000 + o


# ---------- eyes ----------
def look(file):
    s = load()
    target = Path(file or RT / "screenshot.png").absolute()
    target.write_bytes(png(W, H, connect(s).picture()))
    return target


class Element(dict):
    """What the application said about one element. The rest is asked for only when somebody wants to know it."""

    def __missing__(self, key):
        try:
            value = self.ask[key]()
        except self.gone:  # the element has disappeared meanwhile
            value = {"x": 0, "y": 0, "w": 0, "h": 0, "action": None}.get(key, "")
        self.update(value if type(value) is dict else {key: value})
        return self[key]


def elements(s):
    """Visible elements of all applications on the virtual screen, through AT-SPI."""
    os.environ.update(environment(s))
    warnings.simplefilter("ignore", DeprecationWarning)
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib
    Atspi.init()
    Atspi.set_timeout(1500, 3000)
    S, CT, out, windows = Atspi.StateType, Atspi.CoordType, [], connect(s).windows()
    if SCROLLED.exists():  # browsers report new positions up to half a second after the picture
        time.sleep(min(max(SCROLLED.stat().st_mtime + 0.6 - time.time(), 0), 0.6))

    def action(o):
        if o.get_action_iface():
            for i in range(Atspi.Action.get_n_actions(o)):
                if Atspi.Action.get_action_name(o, i) in ("click", "press", "activate"):
                    return lambda: Atspi.Action.do_action(o, i)

    def text(o, role):
        if not o.get_text_iface() or role == "password text":
            return ""
        n = Atspi.Text.get_character_count(o)
        return Atspi.Text.get_text(o, 0, min(300, n)).replace("\ufffc", "").strip() if n else ""

    def place(o, gtk4):
        b = o.get_extents(CT.WINDOW if gtk4 else CT.SCREEN)
        return dict(x=b.x, y=b.y, w=b.width, h=b.height)

    def walk(o, app, gtk4, offset, parent, depth):
        if o is None or depth > 60 or len(out) > 5000:
            return
        try:
            if depth > 0:
                st = o.get_state_set()
                if not st.contains(S.SHOWING) and o.get_role_name() not in ("frame", "window", "dialog"):
                    return
                e = Element(app=app, name=(o.get_name() or "").replace("\ufffc", "").strip(),
                            enabled=st.contains(S.SENSITIVE), gtk4=gtk4, parent=parent)
                e.gone, e.ask = GLib.Error, {"role": o.get_role_name, "action": lambda: action(o),
                                             "text": lambda: text(o, e["role"])}
                if gtk4:
                    # GTK4 only knows positions relative to the window (and slightly off); match the window by size.
                    b = place(o, gtk4)
                    for _, x, y, w, h, popup in reversed(windows):
                        if (w, h) == (b["w"], b["h"]) and (popup or e["role"] in ("frame", "window", "dialog")):
                            offset = (x - b["x"], y - b["y"])
                            break
                    e.update(b, x=b["x"] + offset[0], y=b["y"] + offset[1])
                else:
                    e.ask.update(dict.fromkeys("xywh", lambda: place(o, gtk4)))
                out.append(e)
                parent = e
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
