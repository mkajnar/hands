"""The real Windows desktop: SendInput for control, GDI for the picture, UI Automation for the password guard.

hands/desktop.py uses: Desktop, password_prompt, launch, serve, ask, RT and LOG.
"""
import ctypes as C, json, os, sys, threading, time
from pathlib import Path
from hands import Error, png
from hands.windows.api import (I32, P, U16, U32, WSTR, Com, PipeServer, create, need, pipe_name, pipe_request, privilege,
                               process_file, start_ordinary, win)

RT = Path(os.environ["LOCALAPPDATA"]) / "hands" / "desktop"
LOG, REMOTE = RT / "log.txt", RT / "remote"
RT.mkdir(parents=True, exist_ok=True)
CONSENT = 100  # seconds; agents often give a command two minutes
MODS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "super": 0x5B}
KEYS = {"enter": 0x0D, "esc": 0x1B, "space": 0x20, "tab": 0x09, "backspace": 0x08, "delete": 0x2E, "up": 0x26,
        "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
        "insert": 0x2D, "print": 0x2C, "menu": 0x5D}
SIGNS = {"plus": "+", "minus": "-", "comma": ",", "period": ".", "slash": "/"}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5D}
WHEEL = {"up": (0x0800, 120), "down": (0x0800, -120), "left": (0x1000, -120), "right": (0x1000, 120)}
PACKET = 0.03  # seconds between characters that have no key
CZECH = win("kernel32", "GetUserDefaultUILanguage", U16)() & 0x3FF == 5
CONSENT_TEXT = ((
    "Hands: povolit ovládání této plochy?",
    "Agent chce vidět celou obrazovku a ovládat myš a klávesnici.",
    "Povolení platí jen teď. Skončí po 30 minutách nečinnosti nebo když u hodin klikneš na červenou ikonu Hands "
    "a zvolíš Ukončit.\n\nPokud snímky čte cloudový model, uvidí jeho poskytovatel všechno, co je na obrazovce. "
    "Hesla zadávej vždy jen ty.", "Povolit", "Odmítnout") if CZECH else (
    "Hands: allow control of this desktop?",
    "An agent wants to see the whole screen and to control the mouse and keyboard.",
    "This applies only now. It ends after 30 idle minutes, or when you click the red Hands icon next to the clock and "
    "choose End.\n\nIf a cloud model reads the screenshots, its provider will see everything on the screen. "
    "Only you should ever enter passwords.", "Allow", "Decline"))
ICON_TEXT = ("Hands: agent může ovládat tuto plochu", "Ukončit") if CZECH else ("Hands: an agent can control this desktop", "End")


# ---------- consent and the icon ----------
class Button(C.Structure):
    _layout_, _pack_ = "ms", 1
    _fields_ = [("id", I32), ("text", WSTR)]


class TaskDialog(C.Structure):
    _layout_, _pack_ = "ms", 1
    _fields_ = [("size", U32), ("parent", P), ("instance", P), ("flags", U32), ("common_buttons", U32), ("title", WSTR),
                ("icon", P), ("instruction", WSTR), ("content", WSTR), ("n_buttons", U32), ("buttons", P),
                ("default", I32), ("n_radio", U32), ("radio", P), ("default_radio", I32), ("texts", P * 4),
                ("footer_icon", P), ("footer", WSTR), ("callback", P), ("data", P), ("width", U32)]


def consent(idle_minutes):
    """Ask the user. Anything but a click on Allow means no; Enter, Space and Esc decline."""
    late = []

    @C.WINFUNCTYPE(I32, P, U32, P, P, P)
    def callback(window, message, w, l, data):
        if message == 0:  # created: on top, but without taking the keyboard from the user
            win("user32", "SetWindowPos", I32, P, P, I32, I32, I32, I32, U32)(window, P(-1), 0, 0, 0, 0, 0x13)
        if message == 4 and (w or 0) > CONSENT * 1000 and not late:  # timer
            late.append(1)
            win("user32", "PostMessageW", I32, P, U32, P, P)(window, 0x466, P(2), None)  # click Decline
        return 0
    title, instruction, content, allow, decline = CONSENT_TEXT
    old = "Skončí po 30 minutách nečinnosti nebo když" if CZECH else "It ends after 30 idle minutes, or when"
    new = ("Skončí po {} minutách nečinnosti nebo když" if CZECH else "It ends after {} idle minutes, or when").format(idle_minutes)
    content = content.replace(old, new if idle_minutes else ("Skončí, když" if CZECH else "It ends when"))
    buttons = (Button * 2)(Button(100, allow), Button(2, decline))
    d = TaskDialog(size=C.sizeof(TaskDialog), flags=0x808, title=title, icon=P(0xFFFF), instruction=instruction, content=content,
                   n_buttons=2, buttons=C.cast(buttons, P), default=2, callback=C.cast(callback, P))
    chosen = I32()
    hr = win("comctl32", "TaskDialogIndirect", I32, P, P, P, P)(C.byref(d), C.byref(chosen), None, None)
    if hr < 0:
        raise Error(f"the consent dialog could not be shown: 0x{hr & 0xffffffff:08x}")
    if chosen.value != 100:
        raise Error("no consent in time" if late else "the user declined the request")


def allow_remote(allowed):
    """The user is not always at the computer. With this file they can agree in the conversation with the agent instead."""
    REMOTE.touch() if allowed else REMOTE.unlink(missing_ok=True)
    return "consent in the conversation is " + ("allowed: start --remote" if allowed else "not allowed, start asks on the screen")


WNDPROC = C.WINFUNCTYPE(P, P, U32, P, P)


class WindowClass(C.Structure):
    _fields_ = [("size", U32), ("style", U32), ("procedure", WNDPROC), ("extra", I32 * 2), ("instance", P), ("icon", P),
                ("cursor", P), ("background", P), ("menu", WSTR), ("name", WSTR), ("small_icon", P)]


class NotifyIcon(C.Structure):
    _fields_ = [("size", U32), ("window", P), ("id", U32), ("flags", U32), ("message", U32), ("icon", P),
                ("tip", C.c_wchar * 128), ("state", U32 * 2), ("info", C.c_wchar * 256), ("version", U32),
                ("info_title", C.c_wchar * 64), ("info_flags", U32), ("guid", C.c_ubyte * 16), ("balloon", P)]


class Icon:
    """A red dot next to the clock, as long as an agent can control the desktop. Lives in a thread of its own."""
    shown = None

    def __init__(self):
        self.ready = threading.Event()
        threading.Thread(target=self.run, daemon=True).start()
        if not self.ready.wait(10) or not self.shown:
            raise Error("the icon next to the clock could not be shown")

    @staticmethod
    def notify(what, data):
        return win("shell32", "Shell_NotifyIconW", I32, U32, P)(what, C.byref(data))

    def run(self):
        n, dot = 32, bytearray()
        for y in range(n):
            for x in range(n):
                inside = (x - 15.5) ** 2 + (y - 15.5) ** 2 < 14 ** 2
                dot += bytes((40, 40, 220, 255) if inside else (0, 0, 0, 0))
        image = win("user32", "CreateIcon", P, P, I32, I32, C.c_ubyte, C.c_ubyte, P, P)(None, n, n, 1, 32, bytes(n * n // 8), bytes(dot))
        self.procedure = WNDPROC(self.receive)
        self.restarted = win("user32", "RegisterWindowMessageW", U32, WSTR)("TaskbarCreated")
        c = WindowClass(size=C.sizeof(WindowClass), procedure=self.procedure, name="HandsDesktopIcon")
        win("user32", "RegisterClassExW", U16, P)(C.byref(c))
        window = win("user32", "CreateWindowExW", P, U32, WSTR, WSTR, U32, I32, I32, I32, I32, P, P, P, P)(
            0, c.name, "Hands", 0, 0, 0, 0, 0, None, None, None, None)
        data = NotifyIcon(size=C.sizeof(NotifyIcon), window=window, id=1, flags=7, message=0x8001, icon=image, tip=ICON_TEXT[0])
        self.data = data
        if window and self.notify(0, data):
            Icon.shown = data
        self.ready.set()
        message = C.create_string_buffer(64)
        while win("user32", "GetMessageW", I32, P, P, U32, U32)(message, None, 0, 0) > 0:
            win("user32", "DispatchMessageW", P, P)(message)

    def receive(self, window, message, w, l):
        if message == self.restarted:
            self.notify(0, self.data)
        elif message == 0x8001 and (l or 0) & 0xFFFF in (0x0202, 0x0205):  # a button was released over the icon
            menu, p = win("user32", "CreatePopupMenu", P)(), Point()
            win("user32", "AppendMenuW", I32, P, U32, P, WSTR)(menu, 0, P(1), ICON_TEXT[1])
            win("user32", "GetCursorPos", I32, P)(C.byref(p))
            win("user32", "SetForegroundWindow", I32, P)(window)
            chosen = win("user32", "TrackPopupMenu", I32, P, U32, I32, I32, I32, P, P)(menu, 0x100, p.x, p.y, 0, window, None)
            win("user32", "DestroyMenu", I32, P)(menu)
            if chosen == 1:
                finish("the user ended the connection")
        return win("user32", "DefWindowProcW", P, P, U32, P, P)(window, message, w, l)


# ---------- windows and the password guard ----------
class Point(C.Structure):
    _fields_ = [("x", I32), ("y", I32)]


def window_title(window):
    text = C.create_unicode_buffer(256)
    win("user32", "GetWindowTextW", I32, P, P, I32)(window, text, 256)
    return text.value


def in_window(window):
    """Says where the input went, so that an agent notices at once when it was some other window."""
    window = window and (win("user32", "GetAncestor", P, P, U32)(window, 2) or window)
    return f"done in the window {window_title(window)!r}" if window else None


def window_process(window):
    pid = U32()
    win("user32", "GetWindowThreadProcessId", U32, P, P)(window, C.byref(pid))
    return pid.value


def on_user_desktop():
    """False while the lock screen or an administrator prompt has the keyboard: programs may not open that desktop."""
    h = win("user32", "OpenInputDesktop", P, U32, I32, U32)(0, 0, 1)
    if not h:
        return False
    name = C.create_unicode_buffer(256)
    win("user32", "GetUserObjectInformationW", I32, P, I32, P, U32, P)(h, 2, name, C.sizeof(name), None)
    win("user32", "CloseDesktop", I32, P)(h)
    return name.value == "Default"


def password_prompt():
    """Text of a system dialog that wants a password, or None."""
    if not on_user_desktop():
        return "the computer is locked or asks for administrator rights"
    found, name = [], C.create_unicode_buffer(256)

    @C.WINFUNCTYPE(I32, P, P)
    def look_at(window, _):
        if win("user32", "IsWindowVisible", I32, P)(window):
            hidden = U32()  # windows of sleeping Store applications count as visible, but are cloaked
            win("dwmapi", "DwmGetWindowAttribute", I32, P, U32, P, U32)(window, 14, C.byref(hidden), 4)
            win("user32", "GetClassNameW", I32, P, P, I32)(window, name, 256)
            if not hidden.value and (name.value == "Credential Dialog Xaml Host"
                                     or process_file(window_process(window)) in ("credentialuibroker.exe", "consent.exe")):
                found.append(window_title(window) or "no description")
        return 1
    need(win("user32", "EnumWindows", I32, P, P)(look_at, None), "EnumWindows")
    return " | ".join(dict.fromkeys(found)) or None


class Focus:
    """Asks UI Automation whether the focused field is marked as a password, in any application or web page."""

    def __init__(self):
        self.uia = create("e22ad333-b25f-460c-83d0-0581107395c9", "34723aff-0c9d-49d0-9896-7ab52df8cd8a")  # IUIAutomation2
        for slot in (61, 63):  # connection and transaction timeout: a hung application must not hang us
            self.uia.call(slot, (U32, 1000))

    def is_password(self):
        end = time.monotonic() + 1
        while True:
            try:
                with self.element() as e:
                    if e.get(21, I32) == 50033 and self.class_name(e).startswith("Chrome_WidgetWin_"):
                        # Chrome looks inside the page only after the first question; until then it names its whole window.
                        raise Error("not known yet")
                    return bool(e.get(35, I32))  # CurrentIsPassword
            except Error:
                if time.monotonic() > end:
                    raise Error("cannot find out whether the focused field is a password, so nothing more was typed")
                time.sleep(0.05)

    @staticmethod
    def class_name(e):
        text = e.get(30, P)
        try:
            return C.wstring_at(text) if text else ""
        finally:
            win("oleaut32", "SysFreeString", None, P)(text)

    def value(self):
        """Text of the focused field, or None when the application does not tell."""
        v = (C.c_uint64 * 3)()  # VARIANT: type in the first two bytes, the text pointer in the second third
        try:
            with self.element() as e:
                if e.call(10, (I32, 30045), (P, C.byref(v))) < 0 or v[0] & 0xFFFF != 8 or not v[1]:  # ValueValue, VT_BSTR
                    return None
                return C.wstring_at(v[1])
        except Error:
            return None
        finally:
            win("oleaut32", "VariantClear", I32, P)(C.byref(v))

    def element(self):
        if not (p := self.uia.get(8, P)):  # GetFocusedElement
            raise Error("nothing has the focus")
        return Com(p)


# ---------- input ----------
class MouseInput(C.Structure):
    _fields_ = [("dx", I32), ("dy", I32), ("data", U32), ("flags", U32), ("time", U32), ("extra", P)]


class KeyInput(C.Structure):
    _fields_ = [("key", U16), ("scan", U16), ("flags", U32), ("time", U32), ("extra", P)]


class Input(C.Structure):
    class Value(C.Union):
        _fields_ = [("mouse", MouseInput), ("key", KeyInput)]
    _fields_ = [("type", U32), ("v", Value)]


HELD = []  # what has to be released if the daemon ends in the middle of a drag or a shortcut


def send_input(*events):
    data = (Input * len(events))()
    for d, e in zip(data, events):
        d.type, d.v = (1, Input.Value(key=e)) if isinstance(e, KeyInput) else (0, Input.Value(mouse=e))
    if win("user32", "SendInput", U32, U32, P, I32)(len(data), data, C.sizeof(Input)) != len(data):
        raise Error("Windows did not accept the input")


def key(vk, up=False):
    scan = win("user32", "MapVirtualKeyW", U32, U32, U32)(vk, 0)
    return KeyInput(vk, scan, (vk in EXTENDED) | 2 * up)


def mouse_button(right, up=False):
    if win("user32", "GetSystemMetrics", I32, I32)(23):  # the user has swapped the buttons
        right = not right
    return MouseInput(flags=(8 if right else 2) << up)


class hold:
    """Press in the given order and always release in reverse."""

    def __init__(self, *pairs):
        self.pairs = pairs

    def __enter__(self):
        self.pressed = 0
        try:
            for down, up in self.pairs:
                HELD.append(up)
                self.pressed += 1
                send_input(down)
        except Error:
            self.__exit__()
            raise

    def __exit__(self, *_):
        for _ in range(self.pressed):
            up = HELD[-1]
            try:
                send_input(up)
            finally:
                HELD.pop()


def keyboard_layout():
    """The layout of the active window, or None when keys would not give the letters printed on them."""
    thread = win("user32", "GetWindowThreadProcessId", U32, P, P)(win("user32", "GetForegroundWindow", P)(), None)
    layout = win("user32", "GetKeyboardLayout", P, U32)(thread)
    caps_lock = win("user32", "GetKeyState", C.c_int16, I32)(0x14) & 1
    # With Chinese, Japanese and Korean the keys compose. ImmIsIME says yes for every layout on Windows 11.
    return None if caps_lock or (layout or 0) & 0x3FF in (0x04, 0x11, 0x12) else layout


def key_for(ch, layout):
    """(virtual key, state of Shift, Ctrl and Alt as bits 1, 2 and 4), or None when the layout has no single key for it."""
    code = win("user32", "VkKeyScanExW", C.c_int16, U16, P)(ord(ch), layout) if ord(ch) < 0x10000 else -1
    return None if code == -1 else (code & 0xFF, code >> 8)


MODIFIERS = {0: [], 1: [0x10], 6: [0xA2, 0xA5]}  # nothing, Shift, or AltGr, which is the left Ctrl with the right Alt


def gives(k, layout):
    """The character the key types. VkKeyScanEx also names keys that need Caps Lock, on a Czech keyboard for capital Ž."""
    state, out = (C.c_ubyte * 256)(), C.create_unicode_buffer(8)
    for bit, vk in ((1, 0x10), (2, 0x11), (4, 0x12)):
        state[vk] = 0x80 if k[1] & bit else 0
    scan = win("user32", "MapVirtualKeyExW", U32, U32, U32, P)(k[0], 0, layout)
    # 4: leave the state of the keyboard alone
    n = win("user32", "ToUnicodeEx", I32, U32, U32, P, P, I32, U32, P)(k[0], scan, state, out, 8, 4, layout)
    return out[:n] if n > 0 else ""  # nothing for a dead key


def is_hotkey(vk):
    """Ctrl+Alt with this key, which is the same as AltGr, already belongs to some application."""
    if win("user32", "RegisterHotKey", I32, P, I32, U32, U32)(None, 1, 3, vk):
        win("user32", "UnregisterHotKey", I32, P, I32)(None, 1)
        return False
    return True


def characters(text, layout=None, altgr=False):
    """Text -> one list of events per character. With a layout, characters that have a key are typed by that key; the
    others do not depend on the layout, but applications can take them late, see Desktop.send_character. Keys with AltGr
    are used only with `altgr`: on a Czech keyboard ] is Ctrl+Alt+G, which opens the search of Google Drive."""
    out = []
    for ch in text.replace("\r\n", "\n"):
        if ch in "\n\t":
            vk = KEYS["enter" if ch == "\n" else "tab"]
            out.append([key(vk), key(vk, True)])
        elif ord(ch) < 32 or ord(ch) == 127:
            raise Error(f"cannot type control character {ord(ch)}")
        elif (layout and (k := key_for(ch, layout)) and k[1] in MODIFIERS and gives(k, layout) == ch
              and (k[1] != 6 or altgr and not is_hotkey(k[0]))):
            shift = MODIFIERS[k[1]]
            out.append([*map(key, shift), key(k[0]), key(k[0], True), *(key(vk, True) for vk in shift)])
        else:
            units = memoryview(ch.encode("utf-16-le", "surrogatepass")).cast("H")
            out.append([KeyInput(0, u, flags) for u in units for flags in (4, 6)])
    return out


def shortcut(s, layout):
    """'ctrl+s' -> (virtual keys, is it a plain character). A character missing from the layout is returned as events."""
    *mods, k = s.split("+")
    if any(m.lower() not in MODS for m in mods) or not k:
        raise Error(f"unknown shortcut: {s}")
    held, name = [MODS[m.lower()] for m in mods], k.lower()
    if name in MODS or name in KEYS:
        return [*held, MODS.get(name) or KEYS[name]], False
    if name[0] == "f" and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return [*held, 0x6F + int(name[1:])], False
    k = SIGNS.get(name, k)
    if len(k) != 1:
        raise Error(f"unknown key: {k}")
    plain = not {m.lower() for m in mods} - {"shift"}
    if held and k.isascii() and k.isalnum():
        return [*held, ord(k.upper())], plain
    if not (found := key_for(k, layout)) or not held and found[1] & 6:  # AltGr could start a shortcut, see characters()
        if held:
            raise Error(f"the active keyboard layout has no key {k}")
        return characters(k)[0], True
    extra = [vk for bit, vk in ((1, 0x10), (2, 0x11), (4, 0x12)) if found[1] & bit and vk not in held]
    return [*held, *extra, found[0]], plain


# ---------- eyes ----------
class BitmapInfo(C.Structure):
    _fields_ = [("size", U32), ("w", I32), ("h", I32), ("planes", U16), ("bits", U16), ("rest", U32 * 7)]


class CursorInfo(C.Structure):
    _fields_ = [("size", U32), ("flags", U32), ("cursor", P), ("at", Point)]


class IconInfo(C.Structure):
    _fields_ = [("is_icon", I32), ("x", U32), ("y", U32), ("mask", P), ("colour", P)]


class Bitmap:
    """A picture in memory that GDI can draw into."""

    def __init__(self, w, h):
        self.w, self.h, self.bits = w, h, P()
        self.dc = need(win("gdi32", "CreateCompatibleDC", P, P)(None), "CreateCompatibleDC")
        info = BitmapInfo(40, w, -h, 1, 32)
        self.bitmap = need(win("gdi32", "CreateDIBSection", P, P, P, U32, P, P, U32)(
            self.dc, C.byref(info), 0, C.byref(self.bits), None, 0), "CreateDIBSection")
        self.old = win("gdi32", "SelectObject", P, P, P)(self.dc, self.bitmap)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        win("gdi32", "SelectObject", P, P, P)(self.dc, self.old)
        win("gdi32", "DeleteObject", I32, P)(self.bitmap)
        win("gdi32", "DeleteDC", I32, P)(self.dc)

    def pixels(self):
        win("gdi32", "GdiFlush", I32)()
        return C.string_at(self.bits, self.w * self.h * 4)

    def draw_pointer(self, left, top):
        """The screen is copied without the mouse pointer, so add it."""
        c, i = CursorInfo(C.sizeof(CursorInfo)), IconInfo()
        if not win("user32", "GetCursorInfo", I32, P)(C.byref(c)) or c.flags != 1:
            return
        if win("user32", "GetIconInfo", I32, P, P)(c.cursor, C.byref(i)):
            win("user32", "DrawIconEx", I32, P, I32, I32, P, I32, I32, U32, P, U32)(
                self.dc, c.at.x - i.x - left, c.at.y - i.y - top, c.cursor, 0, 0, 0, None, 3)
            for b in (i.mask, i.colour):
                if b:
                    win("gdi32", "DeleteObject", I32, P)(b)


class Desktop:
    ALTGR = False  # the applications of the user listen to shortcuts, some of them in ways that cannot be found out
    def __init__(self):
        sys.stdout = sys.stderr = open(LOG, "w", encoding="utf-8", buffering=1)
        # Real pixels everywhere; places are converted from logical points in one spot, pixel().
        win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
        self.last_input = self.last_packet = 0

    def connect(self, settings, remote=None):
        self.level = privilege(os.getpid())
        if not on_user_desktop():
            raise Error("the computer is locked, only the user can unlock it")
        self.only = win("kernel32", "CreateMutexW", P, P, I32, WSTR)(None, 0, "hands-desktop")  # until the process ends
        if C.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            raise Error("another start is already waiting for the user's consent")
        if remote and not REMOTE.exists() and settings["consent"] != "never":
            raise Error("consent in the conversation is not allowed. Only the user may allow it: hands-desktop remote on")
        if not remote and settings["consent"] != "never":
            consent(settings["idle_minutes"])
        self.focus = Focus()
        self.icon = Icon()

    # The size and scale can change at any time, so ask every time.
    @property
    def pixels(self):
        f = win("user32", "GetSystemMetrics", I32, I32)
        return f(0), f(1)

    @property
    def scale(self):
        x, y = U32(), U32()
        monitor = win("user32", "MonitorFromPoint", P, Point, U32)(Point(0, 0), 1)
        win("shcore", "GetDpiForMonitor", I32, P, I32, P, P)(monitor, 0, C.byref(x), C.byref(y))
        return (x.value or 96) / 96

    @property
    def size(self):
        k = self.scale
        return tuple(round(n / k) for n in self.pixels)

    def pixel(self, x, y):
        k, (w, h) = self.scale, self.pixels
        return min(w - 1, int((x + 0.5) * k)), min(h - 1, int((y + 0.5) * k))

    # --- eyes ---
    def capture(self, x, y, w, h, target=None, pointer=True):
        """Part of the screen in real pixels as BGRX, reduced to target = (width, height) if given."""
        screen = win("user32", "GetDC", P, P)(None)
        try:
            with Bitmap(w, h) as full:
                if not screen or not win("gdi32", "BitBlt", I32, P, I32, I32, I32, I32, P, I32, I32, U32)(
                        full.dc, 0, 0, w, h, screen, x, y, 0x00CC0020):
                    raise Error(f"Windows did not give a picture: {password_prompt() or 'unknown reason'}")
                if pointer:
                    full.draw_pointer(x, y)
                if target in (None, (w, h)):
                    return full.pixels()
                with Bitmap(*target) as small:
                    win("gdi32", "SetStretchBltMode", I32, P, I32)(small.dc, 4)  # HALFTONE averages the pixels
                    win("gdi32", "SetBrushOrgEx", I32, P, I32, I32, P)(small.dc, 0, 0, None)
                    need(win("gdi32", "StretchBlt", I32, P, I32, I32, I32, I32, P, I32, I32, I32, I32, U32)(
                        small.dc, 0, 0, *target, full.dc, 0, 0, w, h, 0x00CC0020), "StretchBlt")
                    return small.pixels()
        finally:
            win("user32", "ReleaseDC", I32, P, P)(None, screen)

    def look(self, file, crop=None):
        self.rest()
        (w, h), size, k = self.pixels, self.size, self.scale
        if crop:
            x, y, cw, ch = crop
            left, top = max(0, round(x * k)), max(0, round(y * k))
            w, h = min(w, round((x + cw) * k)) - left, min(h, round((y + ch) * k)) - top
            if w <= 0 or h <= 0:
                raise Error(f"the crop is outside the {size[0]}x{size[1]} desktop")
            data = self.capture(left, top, w, h)
        else:
            data = self.capture(0, 0, w, h, size)
            w, h = size
        Path(file).write_bytes(png(w, h, data))
        return file

    def wait(self, timeout):
        """Until the picture has not changed for 0.4 s."""
        now = since = time.monotonic()
        end, last = now + min(timeout, 60), None
        while now < end:
            if (picture := self.capture(0, 0, *self.pixels, pointer=False)) != last:
                last, since = picture, now
            elif now - since >= 0.4:
                return "the picture is still"
            time.sleep(0.02)
            now = time.monotonic()
        return "the picture keeps changing"

    def rest(self):
        """Input is not confirmed by anyone. Before the next command let its result, such as a new window, appear."""
        time.sleep(max(0, self.last_input + 0.25 - time.monotonic()))

    # --- hands ---
    def send(self, *events):
        send_input(*events)
        self.last_input = time.monotonic()

    def check(self, *points):
        w, h = self.size
        self.reachable(win("user32", "GetForegroundWindow", P)(), "is active and")  # then not even the pointer moves
        for x, y in points:
            if not (0 <= x < w and 0 <= y < h):
                raise Error(f"{x},{y} is outside the {w}x{h} desktop")
            self.reachable(win("user32", "WindowFromPoint", P, Point)(Point(*self.pixel(x, y))))

    def reachable(self, window, state=""):
        """Windows silently drops input for programs with higher rights, so find out beforehand."""
        if not window:
            return
        level = privilege(window_process(window))
        if level is None or level > self.level:
            title = window_title(win("user32", "GetAncestor", P, P, U32)(window, 2) or window)
            raise Error(f"the window {title!r} {state} runs as administrator, Windows does not allow controlling it".replace("  ", " ")
                        + (", the user has to click another window first" if state else "") + " (nothing was done)")

    def glide(self, x, y):
        """Send the pointer to a real pixel. Rounded up, so that Windows gets the same pixel back."""
        w, h = self.pixels
        self.send(MouseInput(*(((p << 16) + n - 1) // n for p, n in ((x, w), (y, h))), 0, 0x8001))

    def move(self, x, y):
        target, p = self.pixel(x, y), Point()
        for _ in range(5):
            self.glide(*target)
            time.sleep(0.01)
            if win("user32", "GetCursorPos", I32, P)(C.byref(p)) and (p.x, p.y) == target:
                return
        raise Error("the pointer did not stay in place, someone else is moving the mouse")

    def click(self, x, y, right=False, double=False):
        self.check((x, y))
        self.move(x, y)
        window = win("user32", "WindowFromPoint", P, Point)(Point(*self.pixel(x, y)))
        answer = in_window(window)  # before the click, which may close the window
        time.sleep(0.02)
        for _ in range(2 if double else 1):
            with hold((mouse_button(right), mouse_button(right, True))):
                time.sleep(0.015)
            time.sleep(0.015)
        self.last_input = time.monotonic()
        return answer

    def hover(self, x, y):
        self.check((x, y))
        self.move(x, y)

    def scroll(self, direction, count, at=None):
        if not 1 <= count <= 200:
            raise Error("the number of wheel clicks must be 1 to 200")
        if at:
            self.hover(*at)
            time.sleep(0.02)
        else:
            self.check()
            p = Point()
            win("user32", "GetCursorPos", I32, P)(C.byref(p))
            self.reachable(win("user32", "WindowFromPoint", P, Point)(p))
        flag, amount = WHEEL[direction]
        for _ in range(count):
            self.send(MouseInput(data=amount & 0xFFFFFFFF, flags=flag))
            time.sleep(0.01)

    def drag(self, a, b):
        self.check(a, b)
        self.move(*a)
        time.sleep(0.03)
        start, end = self.pixel(*a), self.pixel(*b)
        with hold((mouse_button(False), mouse_button(False, True))):
            time.sleep(0.05)
            n = max(10, min(60, max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 8))
            for i in range(1, n + 1):
                self.glide(*(s + (e - s) * i // n for s, e in zip(start, end)))
                time.sleep(0.005)
            time.sleep(0.2)
            self.move(*b)
        self.last_input = time.monotonic()

    def type(self, text):
        plan = characters(text, keyboard_layout(), self.ALTGR)
        answer = in_window(win("user32", "GetForegroundWindow", P)())
        for i, events in enumerate(plan):
            if i % 10 == 0:
                note = f"only {i} of {len(plan)} characters were typed" if i else "nothing was done"
                if i:
                    self.refuse_on_password(note)
                self.keyboard_guard(note)
            if i and i == len(plan) - 1 and text.endswith("\n"):
                self.check_typed(text[:-1])
            self.send_character(events)
            # A field that starts suggesting after the first character can swallow those that come meanwhile.
            time.sleep(0.002 if i else 0.2)
        return answer

    def send_character(self, events):
        """A character without a key: the application only learns that there is one and fetches it later. If the next one
        came before that, it would get that one twice, which is what Notepad did."""
        if events[0].key:
            return self.send(*events)
        for down, up in zip(events[::2], events[1::2]):
            time.sleep(max(0, self.last_packet + PACKET - time.monotonic()))
            self.send(down, up)
            self.last_packet = time.monotonic()

    def check_typed(self, text):
        """Before the final Enter. Fields that do not tell their text, or hide it, cannot be checked."""
        wanted, end = " ".join(text.split()), time.monotonic() + 0.6
        while (value := self.focus.value()) and wanted not in " ".join(value.split()):
            if time.monotonic() > end:
                raise Error(f"the field contains {value[:200]!r} instead of the typed text, so Enter was not pressed")
            time.sleep(0.05)

    def keys(self, shortcuts):
        window = win("user32", "GetForegroundWindow", P)()
        answer = in_window(window)
        thread = win("user32", "GetWindowThreadProcessId", U32, P, P)(window, None)
        layout = win("user32", "GetKeyboardLayout", P, U32)(thread)
        plan = [shortcut(s, layout) for s in shortcuts]
        for codes, plain in plan:
            self.keyboard_guard("nothing more was pressed", plain)
            if isinstance(codes[0], KeyInput):
                self.send_character(codes)
            else:
                with hold(*((key(vk), key(vk, True)) for vk in codes)):
                    time.sleep(0.005)
            self.last_input = time.monotonic()
            time.sleep(0.02)
        return answer

    # --- password guard ---
    def password_prompt(self):
        return password_prompt()

    def refuse_on_password(self, note="nothing was done"):
        if p := password_prompt():
            raise Error(f"STOP, the system wants a password: {p} ({note}; the user has to decide)")

    def keyboard_guard(self, note, characters=True):
        """Where will the keys go? Shortcuts such as Tab are allowed in a password field, characters are not."""
        self.reachable(win("user32", "GetForegroundWindow", P)())
        if characters and self.focus.is_password():
            raise Error(f"STOP, the focused field is for a password ({note}; only the user enters it)")

    def status(self):
        return "connected, desktop {}x{}, consent for this session only".format(*self.size)


def finish(reason):
    print("finished:", reason, flush=True)
    while HELD:
        try:
            send_input(HELD.pop())
        except Error:
            pass
    if Icon.shown:
        Icon.notify(2, Icon.shown)
    os._exit(0)


# ---------- between the command and the daemon ----------
def launch(command):
    """Start the daemon in the background; it writes to LOG by itself."""
    LOG.write_text("")
    return start_ordinary(command)


def serve(handle, idle):
    """Answer requests one by one; ends the process after stop or when idle."""
    pipe = PipeServer(pipe_name("hands-desktop"))
    while True:
        try:
            pipe.accept(idle)
        except TimeoutError:
            finish("idle")
        except OSError:  # the client is already gone
            pipe.hang_up()
            continue
        answer, reason = handle(pipe.readline)
        pipe.answer(json.dumps(answer) + "\n")
        pipe.hang_up()
        if reason:
            finish(reason)


def ask(request):
    """Send one request to the daemon and return its answer."""
    answer = pipe_request(pipe_name("hands-desktop"), request)
    if answer is None:
        raise Error("the desktop is not connected, use: hands-desktop start")
    return answer
