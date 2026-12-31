"""The real GNOME desktop: xdg-desktop-portal for control, PipeWire for the picture, AT-SPI for the password guard.

hands/desktop.py uses: Desktop, password_prompt, launch, serve, ask, RT and LOG.
"""
import ctypes, json, os, socket, subprocess, sys, threading, time
from pathlib import Path
from hands import ROOT, Error

RT = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "hands-desktop"
SOCK, LOG = RT / "sock", RT / "log.txt"
TOKEN = Path.home() / ".local/state/hands/desktop.token"
DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (1, -1), "right": (1, 1)}
KEYS = {"enter": "Return", "esc": "Escape", "space": "space", "tab": "Tab", "backspace": "BackSpace",
        "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home",
        "end": "End", "pageup": "Prior", "pagedown": "Next"}
MODS = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}
DEAD = {"\u030c": "dead_caron", "\u0301": "dead_acute", "\u030a": "dead_abovering", "\u0308": "dead_diaeresis",
        "\u0302": "dead_circumflex", "\u0300": "dead_grave", "\u0303": "dead_tilde", "\u0327": "dead_cedilla",
        "\u0328": "dead_ogonek", "\u030b": "dead_doubleacute", "\u0306": "dead_breve", "\u0307": "dead_abovedot"}


def keysym(name):
    lib = ctypes.CDLL("libxkbcommon.so.0")
    if len(name) == 1:
        o = ord(name)
        if o < 32 or o == 127:
            raise Error(f"cannot type control character {o}")
        lib.xkb_utf32_to_keysym.argtypes, lib.xkb_utf32_to_keysym.restype = [ctypes.c_uint32], ctypes.c_uint32
        return lib.xkb_utf32_to_keysym(o)
    lib.xkb_keysym_from_name.argtypes, lib.xkb_keysym_from_name.restype = [ctypes.c_char_p, ctypes.c_int], ctypes.c_uint32
    k = lib.xkb_keysym_from_name(name.encode(), 1)
    if not k:
        raise Error(f"unknown key: {name}")
    return k


def layout():
    """keysym -> (key code, [modifiers]) for the keyboard layout that is active now."""
    import ast

    def read(k):
        o = subprocess.run(["gsettings", "get", "org.gnome.desktop.input-sources", k], capture_output=True, text=True)
        return ast.literal_eval(o.stdout.strip().removeprefix("@a(ss) ").removeprefix("@as "))
    xkb = [n for kind, n in read("mru-sources") or read("sources") if kind == "xkb"]
    name, _, variant = (xkb[0] if xkb else "us").partition("+")
    c, lib = ctypes, ctypes.CDLL("libxkbcommon.so.0")
    p, u32 = c.c_void_p, c.c_uint32

    class Names(c.Structure):
        _fields_ = [(n, c.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]
    for n, res, args in [("xkb_context_new", p, [c.c_int]), ("xkb_keymap_new_from_names", p, [p, p, c.c_int]),
                         ("xkb_keymap_min_keycode", u32, [p]), ("xkb_keymap_max_keycode", u32, [p]),
                         ("xkb_keymap_num_levels_for_key", u32, [p, u32, u32]),
                         ("xkb_keymap_mod_get_index", u32, [p, c.c_char_p]),
                         ("xkb_keymap_key_get_syms_by_level", c.c_int, [p, u32, u32, u32, c.POINTER(c.POINTER(u32))]),
                         ("xkb_keymap_key_get_mods_for_level", c.c_size_t, [p, u32, u32, u32, c.POINTER(u32), c.c_size_t])]:
        g = getattr(lib, n)
        g.restype, g.argtypes = res, args
    names = Names(b"evdev", b"pc105", name.encode(), variant.encode(), ",".join(read("xkb-options")).encode())
    km = lib.xkb_keymap_new_from_names(lib.xkb_context_new(0), c.byref(names), 0)
    if not km:
        raise Error(f"cannot load keyboard layout {name}")
    sh, l3 = (1 << lib.xkb_keymap_mod_get_index(km, m) for m in (b"Shift", b"Mod5"))
    keys = {0: [], sh: [42], l3: [100], sh | l3: [42, 100]}  # evdev: left Shift, right Alt
    out, syms, masks = {}, c.POINTER(u32)(), (u32 * 16)()
    for kc in range(lib.xkb_keymap_min_keycode(km), min(lib.xkb_keymap_max_keycode(km), 255) + 1):
        for level in range(lib.xkb_keymap_num_levels_for_key(km, kc, 0)):
            if lib.xkb_keymap_key_get_syms_by_level(km, kc, 0, level, c.byref(syms)) != 1:
                continue
            for m in masks[:lib.xkb_keymap_key_get_mods_for_level(km, kc, 0, level, masks, 16)]:
                if m in keys and (syms[0] not in out or len(keys[m]) < len(out[syms[0]][1])):
                    out[syms[0]] = (kc - 8, keys[m])
    return out


def plan_text(text):
    """Text -> one list of (key code, modifiers) per character. Refuses the whole text if any character is missing."""
    import unicodedata
    known, plan, missing = layout(), [], []
    for ch in text:
        s = [keysym({"\n": "Return", "\t": "Tab"}.get(ch, ch))]
        if s[0] not in known:  # compose accents from a dead key and a letter
            base, *marks = unicodedata.normalize("NFD", ch)
            s = [keysym(DEAD[q]) for q in marks if q in DEAD] + [keysym(base)] if len(marks) == 1 else []
            if len(s) != 2 or any(q not in known for q in s):
                missing.append(ch)
                continue
        plan.append([known[q] for q in s])
    if missing:
        raise Error("cannot be typed on the active keyboard layout: " + " ".join(dict.fromkeys(missing)) + " (nothing was typed)")
    return plan


def password_prompt():
    """Text of a system dialog that wants a password, or None. Walks only the visible parts of GNOME Shell."""
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib
    Atspi.init()
    Atspi.set_timeout(1000, 2000)
    d = Atspi.get_desktop(0)
    shell = [a for a in (d.get_child_at_index(i) for i in range(d.get_child_count())) if a and a.get_name() == "gnome-shell"]
    if not shell:
        raise Error("cannot see into GNOME Shell, so a password dialog cannot be ruled out")
    stack, field, texts = [(shell[0], 0, False)], False, []
    while stack:
        o, depth, inside = stack.pop()
        try:
            if depth > 1 and not o.get_state_set().contains(Atspi.StateType.SHOWING):
                continue
            role = o.get_role_name()
            inside = inside or role == "dialog"
            field |= inside and role == "password text"
            if inside and role == "label" and o.get_name():
                texts.append(o.get_name())
            if depth < 16:
                stack += [(q, depth + 1, inside) for q in (o.get_child_at_index(k) for k in range(min(o.get_child_count(), 60))) if q]
        except GLib.Error:
            pass  # the element has disappeared meanwhile
    return " | ".join(reversed(texts)) or "no description" if field else None


class PasswordField:
    """Asks GNOME Shell a single question: is any password field visible? It searches its own tree, which takes
    milliseconds; password_prompt() asks about every element separately and takes up to a second."""
    A11Y = "org.a11y.atspi."
    # Match rule: state SHOWING (bit 25) and role PASSWORD_TEXT (bit 40); nothing about attributes and interfaces.
    RULE = ([1 << 25, 0], 1, {}, 1, [0, 1 << 8, 0, 0], 2, [], 1, False)

    def __init__(self, Gio, GLib, session_bus):
        self.V, self.bus = GLib.Variant, session_bus
        address = session_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress", None, None, 0, 2000, None)
        F = Gio.DBusConnectionFlags
        self.bus = Gio.DBusConnection.new_for_address_sync(
            address.unpack()[0], F.AUTHENTICATION_CLIENT | F.MESSAGE_BUS_CONNECTION, None, None)
        root = "/org/a11y/atspi/accessible/root"
        for name, path in self.ask(self.A11Y + "Registry", root, self.A11Y + "Accessible", "GetChildren"):
            try:
                if self.ask(name, path, "org.freedesktop.DBus.Properties", "Get",
                            self.V("(ss)", (self.A11Y + "Accessible", "Name"))) == "gnome-shell":
                    self.shell = name, path
                    return
            except GLib.Error:
                pass  # some other application does not answer
        raise Error("cannot see into GNOME Shell")

    def ask(self, name, path, interface, method, args=None):
        return self.bus.call_sync(name, path, interface, method, args, None, 0, 1000, None).unpack()[0]

    def visible(self):
        return bool(self.ask(*self.shell, self.A11Y + "Collection", "GetMatches",
                             self.V("((aiia{ss}iaiiasib)uib)", (self.RULE, 1, 1, True))))


class Desktop:
    DEST, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
    RD, SC = "org.freedesktop.portal.RemoteDesktop", "org.freedesktop.portal.ScreenCast"

    def __init__(self):
        import gi
        gi.require_version("Gst", "1.0")
        gi.require_version("GstApp", "1.0")
        from gi.repository import Gio, GLib, Gst, GstApp  # noqa: F401
        self.Gio, self.GLib, self.Gst = Gio, GLib, Gst
        Gst.init(None)
        self.bus, self.n = Gio.bus_get_sync(Gio.BusType.SESSION), 0
        self.last_input, self.field = 0, None
        threading.Thread(target=GLib.MainLoop().run, daemon=True).start()

    def call(self, interface, method, sig, *args):
        return self.bus.call_sync(self.DEST, self.PATH, interface, method, self.GLib.Variant(sig, args),
                                  None, 0, 15000, None)

    def request(self, interface, method, sig, args, options, wait=20):
        """The portal answers with a Response signal on a path known in advance."""
        self.n += 1
        V, tok = self.GLib.Variant, f"hands{os.getpid()}_{self.n}"
        path = f"{self.PATH}/request/{self.bus.get_unique_name()[1:].replace('.', '_')}/{tok}"
        done, answer = threading.Event(), []
        sid = self.bus.signal_subscribe(self.DEST, "org.freedesktop.portal.Request", "Response", path, None, 0,
                                        lambda *a: (answer.append(a[5].unpack()), done.set()))
        try:
            self.call(interface, method, sig, *args, {**options, "handle_token": V("s", tok)})
            if not done.wait(wait):
                raise Error(f"{method}: no consent in time")
        finally:
            self.bus.signal_unsubscribe(sid)
        code, data = answer[0]
        if code:
            raise Error("the user declined the request" if code == 1 else f"{method}: the portal ended the request ({code})")
        return data

    def connect(self, settings):
        V = self.GLib.Variant
        self.session = self.request(self.RD, "CreateSession", "(a{sv})", [],
                                    {"session_handle_token": V("s", f"hands{os.getpid()}")})["session_handle"]
        self.bus.signal_subscribe(self.DEST, "org.freedesktop.portal.Session", "Closed", self.session, None, 0,
                                  lambda *a: finish("the system or the user closed the session"))
        remember = settings["remember_consent"]
        if not remember:
            TOKEN.unlink(missing_ok=True)
        options = {"types": V("u", 3), "persist_mode": V("u", 2 if remember else 0)}
        if TOKEN.exists():
            options["restore_token"] = V("s", TOKEN.read_text())
        self.request(self.RD, "SelectDevices", "(oa{sv})", [self.session], options)
        self.request(self.SC, "SelectSources", "(oa{sv})", [self.session],
                     {"types": V("u", 1), "multiple": V("b", False), "cursor_mode": V("u", 2)})
        d = self.request(self.RD, "Start", "(osa{sv})", [self.session, ""], {}, 175)
        if remember and (t := d.get("restore_token")):
            TOKEN.parent.mkdir(parents=True, exist_ok=True)
            TOKEN.touch(0o600)
            TOKEN.chmod(0o600)
            TOKEN.write_text(t)
        if not d.get("streams"):
            raise Error("no screen was selected")
        if d.get("devices", 0) & 3 != 3:
            raise Error("mouse and keyboard control was not allowed")
        self.node, props = d["streams"][0]
        self.w, self.h = props["size"]
        self.saved = remember and bool(d.get("restore_token"))
        self.open_stream()

    # --- eyes ---
    def open_stream(self):
        """A permanent stream: screenshots are instant and its width reveals the desktop scale."""
        r, fdl = self.bus.call_with_unix_fd_list_sync(
            self.DEST, self.PATH, self.SC, "OpenPipeWireRemote", self.GLib.Variant("(oa{sv})", (self.session, {})),
            None, 0, 15000, None, None)
        self.fd = fdl.get(r.unpack()[0])
        self.pipe = self.Gst.parse_launch(
            f"pipewiresrc fd={self.fd} path={self.node} ! video/x-raw,max-framerate=10/1 ! "
            "appsink name=s sync=false max-buffers=1 drop=true enable-last-sample=true")
        self.pipe.set_state(self.Gst.State.PLAYING)
        sample = self.pipe.get_by_name("s").try_pull_sample(10 * self.Gst.SECOND)
        if not sample:
            raise Error("no picture of the desktop arrived")
        # The portal reports the size in logical points, but GNOME reads pointer positions as stream pixels.
        self.scale = sample.get_caps().get_structure(0).get_value("width") / self.w

    def check_stream(self):
        if self.pipe.get_bus().pop_filtered(self.Gst.MessageType.ERROR | self.Gst.MessageType.EOS) \
                or self.pipe.get_state(0)[1] != self.Gst.State.PLAYING:
            finish("the picture stream was interrupted")

    def look(self, file, crop=None):
        from PIL import Image
        import gi
        gi.require_version("GstVideo", "1.0")
        from gi.repository import GstVideo
        self.check_stream()
        self.rest()
        sample, formats = self.sample(), {"BGRx": "BGRX", "BGRA": "BGRX", "RGBx": "RGBX", "RGBA": "RGBX", "RGB": "RGB"}
        if sample.get_caps().get_structure(0).get_value("format") not in formats:
            sample = GstVideo.video_convert_sample(sample, self.Gst.Caps.from_string("video/x-raw,format=RGB"), 5 * self.Gst.SECOND)
        c, b = sample.get_caps().get_structure(0), sample.get_buffer()
        w, h, meta = c.get_value("width"), c.get_value("height"), GstVideo.buffer_get_video_meta(b)
        data = b.extract_dup(0, b.get_size())
        img = Image.frombuffer("RGB", (w, h), data, "raw", formats[c.get_value("format")],
                               meta.stride[0] if meta else len(data) // h, 1)
        if crop:
            x, y, cw, ch = crop
            if cw <= 0 or ch <= 0 or x < 0 or y < 0 or x + cw > self.w or y + ch > self.h:
                raise Error(f"the crop is outside the {self.w}x{self.h} desktop")
            k = w / self.w
            img = img.crop([round(n * k) for n in (x, y, x + cw, y + ch)])
        elif (w, h) != (self.w, self.h):
            img = img.resize((self.w, self.h), Image.LANCZOS)
        img.save(file, compress_level=1)
        return file

    def sample(self):
        return self.pipe.get_by_name("s").get_property("last-sample")

    def wait(self, timeout):
        """Until no new picture has come for 0.4 s: GNOME sends one only when something changes."""
        self.check_stream()
        now = since = time.monotonic()
        end, last = now + min(timeout, 60), None
        while now < end:
            if (frame := self.sample().get_buffer().pts) != last:
                last, since = frame, now
            elif now - since >= 0.4:
                return "the picture is still"
            time.sleep(0.02)
            now = time.monotonic()
        return "the picture keeps changing"

    def rest(self):
        """Input is not confirmed by anyone. Before the next command let its result, such as a new window, appear."""
        time.sleep(max(0, self.last_input + 0.25 - time.monotonic()))

    # --- hands ---
    def event(self, method, sig, *args):
        self.call(self.RD, method, f"(oa{{sv}}{sig})", self.session, {}, *args)
        self.last_input = time.monotonic()

    def check(self, *points):
        for x, y in points:
            if not (0 <= x < self.w and 0 <= y < self.h):
                raise Error(f"{x},{y} is outside the {self.w}x{self.h} desktop")

    def move(self, x, y):
        self.check_stream()
        # The portal rejects numbers above the logical size, so the rest of the way has to be relative.
        ax, ay = min(x, (self.w - 1) / self.scale), min(y, (self.h - 1) / self.scale)
        self.event("NotifyPointerMotionAbsolute", "udd", self.node, ax * self.scale, ay * self.scale)
        time.sleep(0.005)
        if (ax, ay) != (x, y):
            self.nudge(x - ax, y - ay)

    def nudge(self, dx, dy):
        self.event("NotifyPointerMotion", "dd", float(dx), float(dy))
        time.sleep(0.005)

    def button(self, code, down):
        self.event("NotifyPointerButton", "iu", code, down)
        time.sleep(0.015)

    def click(self, x, y, right=False, double=False):
        self.check((x, y))
        self.move(x, y)
        time.sleep(0.02)
        code = 273 if right else 272
        for _ in range(2 if double else 1):
            try:
                self.button(code, 1)
            finally:
                self.button(code, 0)

    def hover(self, x, y):
        self.check((x, y))
        self.move(x, y)

    def scroll(self, direction, count, at=None):
        if not 1 <= count <= 200:
            raise Error("the number of wheel clicks must be 1 to 200")
        if at:
            self.hover(*at)
            time.sleep(0.02)
        axis, sign = DIRECTIONS[direction]
        for _ in range(count):
            self.event("NotifyPointerAxisDiscrete", "ui", axis, sign)
            time.sleep(0.01)

    def drag(self, a, b):
        self.check(a, b)
        self.move(*a)
        time.sleep(0.03)
        try:
            self.button(272, 1)
            time.sleep(0.05)
            n = max(10, min(60, max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 8))
            for _ in range(n):
                self.nudge((b[0] - a[0]) / n, (b[1] - a[1]) / n)
            time.sleep(0.2)
        finally:
            self.button(272, 0)

    def hold(self, method, codes):
        """Press the codes in order and always release them in reverse."""
        held = []
        try:
            for c in codes:
                held.append(c)
                self.event(method, "iu", c, 1)
        finally:
            for c in reversed(held):
                self.event(method, "iu", c, 0)

    def type(self, text):
        plan = plan_text(text)
        for i, char in enumerate(plan):
            if i and i % (10 if self.field else 40) == 0:
                self.refuse_on_password(f"only {i} of {len(plan)} characters were typed")
            if i and len(char) > 1 == len(plan[i - 1]):
                # GNOME delivers composed characters by a shorter way than plain ones: at 10 ms they still overtook them.
                time.sleep(0.05)
            for code, mods in char:
                self.hold("NotifyKeyboardKeycode", [*mods, code])

    def keys(self, shortcuts):
        plan = []
        for s in shortcuts:
            *mods, k = s.split("+")
            if any(m.lower() not in MODS for m in mods) or not k:
                raise Error(f"unknown shortcut: {s}")
            if k.lower() in MODS:
                k = MODS[k.lower()]
            elif k[0] in "fF" and k[1:].isdigit():
                k = k.upper()
            plan.append([*(keysym(MODS[m.lower()]) for m in mods), keysym(KEYS.get(k.lower(), k))])
        for codes in plan:
            self.hold("NotifyKeyboardKeysym", codes)
            time.sleep(0.02)

    # --- password guard ---
    def password_prompt(self):
        """None only when GNOME Shell says there is no password field. A yes or a failure means the thorough check."""
        try:
            self.field = self.field or PasswordField(self.Gio, self.GLib, self.bus)
            if not self.field.visible():
                return None
        except (Error, self.GLib.Error):
            self.field = None
        # A separate process, because libatspi must not share this process's main loop thread.
        o = subprocess.run([sys.executable, "-I", "-W", "ignore", str(ROOT / "bin/hands-desktop"), "_password"],
                           capture_output=True, text=True, timeout=10)
        if o.returncode:
            raise Error("the password dialog check failed: " + o.stderr.strip()[-300:])
        return json.loads(o.stdout)

    def refuse_on_password(self, note="nothing was done"):
        if p := self.password_prompt():
            raise Error(f"STOP, the system wants a password: {p} ({note}; the user has to decide)")

    def status(self):
        return f"connected, desktop {self.w}x{self.h}, consent {'saved' if self.saved else 'for this session only'}"


bound = None  # inode of the socket this daemon listens on


def finish(reason):
    print("finished:", reason, flush=True)
    try:  # a newer daemon may have put its own socket there, that one stays
        if SOCK.stat().st_ino == bound:
            SOCK.unlink()
    except OSError:
        pass
    os._exit(0)


# ---------- between the command and the daemon ----------
def launch(command):
    """Start the daemon in the background; its output goes to LOG."""
    RT.mkdir(mode=0o700, parents=True, exist_ok=True)
    SOCK.unlink(missing_ok=True)
    with open(LOG, "w") as f:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)


def serve(handle, idle):
    """Answer requests one by one; ends the process after stop or when idle."""
    global bound
    SOCK.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX)
    os.umask(0o177)
    srv.bind(str(SOCK))
    bound = SOCK.stat().st_ino
    os.umask(0o077)
    srv.listen()
    srv.settimeout(idle)
    while True:
        try:
            c, _ = srv.accept()
        except TimeoutError:
            finish("idle")
        with c:
            c.settimeout(10)
            answer, reason = handle(lambda: c.makefile().readline())
            try:
                c.sendall(json.dumps(answer).encode())
            except OSError:
                pass
            if reason:
                finish(reason)


def ask(request):
    """Send one request to the daemon and return its answer."""
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(str(SOCK))
    except OSError:
        raise Error("the desktop is not connected, use: hands-desktop start")
    with s:
        s.sendall(request.encode() + b"\n")
        return s.makefile().read()
