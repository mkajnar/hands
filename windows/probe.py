"""Zkušební program ke kroku 0 z docs/NAVRH-WINDOWS.md: jde na Windows 11 postavit příkaz hands?

  py probe.py povolit   jednou povolí podřízené relace (Windows si řeknou o práva správce)
  py probe.py           otevře podřízenou relaci, vyzkouší ji, zavře a vypíše výsledek
  py probe.py --zamek   navíc počítač na chvíli zamkne; po zkoušce se sám odemkni
  py probe.py zakazat   podřízené relace zase zakáže

Stačí Python se standardní knihovnou. Během zkoušky nehýbej myší a nic nekopíruj.
Když Windows v otevřeném okně chtějí heslo, zadej ho tam. Program ho nevidí.
Nic nikam neposílá. Výsledky a snímky podřízené relace uloží do dočasné složky, kterou vypíše.
"""
import ctypes as C, functools, json, os, subprocess, sys, tempfile, time, traceback, uuid, zlib
from pathlib import Path

W, H = 1280, 800
RDP_CONTROL = "{A0C63C30-F08D-4AB4-907C-34905D770C7D}"  # MsRdpClient10NotSafeForScripting, součást Windows
TASK = "Hands probe"
TEXT = "Příliš žluťoučký kůň úpěl ďábelské ódy @#$%&\"'"
COLOURS = ["#c02040", "#20a060", "#2050c0", "#c0a020", "#8030b0", "#209090"]  # každé kolo jiná, pozná se starý snímek
P, I32, U32, U16, WSTR = C.c_void_p, C.c_int32, C.c_uint32, C.c_uint16, C.c_wchar_p


class Error(Exception):
    pass


@functools.lru_cache(None)
def win(library, name, result, *args):
    f = getattr(C.WinDLL(library, use_last_error=True), name)
    f.restype, f.argtypes = result, args
    return f


# ---------- COM ----------
class Variant(C.Structure):
    class Value(C.Union):
        _fields_ = [("i4", I32), ("ui4", U32), ("i2", C.c_int16), ("ptr", P), ("size", P * 2)]
    _fields_ = [("vt", U16), ("reserved", U16 * 3), ("v", Value)]


class DispParams(C.Structure):
    _fields_ = [("args", C.POINTER(Variant)), ("named", C.POINTER(I32)), ("n_args", U32), ("n_named", U32)]


class ExcepInfo(C.Structure):
    _fields_ = [("code", U16), ("reserved", U16), ("source", P), ("description", P), ("help", P),
                ("context", U32), ("reserved2", P), ("fill", P), ("scode", I32)]


class Uint(int):
    """Číslo, které se má předat jako VT_UI4."""


NO_USER = object()  # prázdný BSTR


def guid(text):
    return (C.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


def check(hr, what, detail=""):
    if hr < 0:
        raise Error(f"{what}: chyba 0x{hr & 0xffffffff:08x} {detail or C.FormatError(hr).strip()}")


def bstr(text):
    return win("oleaut32", "SysAllocString", P, WSTR)(text)


def to_variant(x):
    v = Variant()
    if x is NO_USER:
        v.vt = 8
    elif isinstance(x, bool):
        v.vt, v.v.i2 = 11, -x
    elif isinstance(x, Uint):
        v.vt, v.v.ui4 = 19, x
    elif isinstance(x, int):
        v.vt, v.v.i4 = 3, x
    elif isinstance(x, str):
        v.vt, v.v.ptr = 8, bstr(x)
    elif isinstance(x, Com):
        x.method(1)()  # AddRef: VariantClear po volání zase jeden odkaz uvolní
        v.vt, v.v.ptr = 9, x.p
    elif x is not None:
        raise TypeError(x)
    return v


def from_variant(v):
    if v.vt in (0, 1):
        return None
    if v.vt == 2:
        return v.v.i2
    if v.vt in (3, 22):
        return v.v.i4
    if v.vt in (19, 23):
        return v.v.ui4
    if v.vt == 11:
        return bool(v.v.i2)
    if v.vt == 8:
        return C.wstring_at(v.v.ptr) if v.v.ptr else ""
    if v.vt in (9, 13):
        return Com(v.v.ptr) if v.v.ptr else None
    raise Error(f"neznámý typ hodnoty z COM: {v.vt}")


class Com:
    """Ukazatel na objekt COM. Nic neuvolňuje, program po zkoušce stejně končí."""

    def __init__(self, pointer):
        self.p = pointer

    def method(self, slot, *types):
        table = C.cast(self.p, C.POINTER(C.POINTER(P)))[0]
        return functools.partial(C.WINFUNCTYPE(I32, P, *types)(table[slot]), self.p)

    def query(self, iid):
        out = P()
        check(self.method(0, P, P)(guid(iid), C.byref(out)), "QueryInterface")
        return Com(out.value)

    # IDispatch: metody a vlastnosti podle jména
    def _invoke(self, name, kind, args):
        ident, none = I32(), guid(str(uuid.UUID(int=0)))
        check(self.method(5, P, P, U32, U32, P)(none, (WSTR * 1)(name), 1, 0, C.byref(ident)), name)
        values = (Variant * max(len(args), 1))(*map(to_variant, reversed(args)))
        params = DispParams(values, None, len(args), 0)
        if kind == 4:
            params.named, params.n_named = C.pointer(I32(-3)), 1  # DISPID_PROPERTYPUT
        result, info = Variant(), ExcepInfo()
        hr = self.method(6, I32, P, U32, U16, P, P, P, P)(
            ident.value, none, 0, kind, C.byref(params), C.byref(result), C.byref(info), None)
        for v in values:
            win("oleaut32", "VariantClear", I32, P)(C.byref(v))
        detail = ""
        if hr & 0xffffffff == 0x80020009:  # chybu popisuje objekt sám
            hr, detail = info.scode or hr, C.wstring_at(info.description).strip() if info.description else ""
        check(hr, name, detail)
        return from_variant(result)

    def call(self, name, *args):
        return self._invoke(name, 1, args)

    def get(self, name, *args):
        return self._invoke(name, 2, args)

    def put(self, name, value):
        self._invoke(name, 4, [value])


def create(clsid, iid):
    out = P()
    check(win("ole32", "CoCreateInstance", I32, P, P, U32, P, P)(guid(clsid), None, 5, guid(iid), C.byref(out)), "CoCreateInstance")
    return Com(out.value)


IDISPATCH = "00020400-0000-0000-c000-000000000046"


# ---------- Windows ----------
def prepare():
    """Skutečné pixely místo přepočtených a COM pro okna. Musí proběhnout před prvním oknem."""
    win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))  # Per-Monitor V2
    check(win("ole32", "OleInitialize", I32, P)(None), "OleInitialize")


def registry(path, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def child_session():
    """Číslo živé podřízené relace, nebo None. Windows po odhlášení vracejí i staré číslo, proto druhý dotaz."""
    n = U32()
    if not win("wtsapi32", "WTSGetChildSessionId", I32, P)(C.byref(n)) or n.value == 0xffffffff:
        return None
    data, size = P(), U32()
    if not win("wtsapi32", "WTSQuerySessionInformationW", I32, P, U32, I32, P, P)(
            None, n.value, 8, C.byref(data), C.byref(size)):  # WTSConnectState
        return None
    win("wtsapi32", "WTSFreeMemory", None, P)(data)
    return n.value


def own_session():
    n = U32()
    win("kernel32", "ProcessIdToSessionId", I32, U32, P)(os.getpid(), C.byref(n))
    return n.value


def input_desktop():
    """Jméno plochy, která teď dostává vstup. None znamená, že ji program nesmí otevřít (UAC, zámek)."""
    h = win("user32", "OpenInputDesktop", P, U32, I32, U32)(0, 0, 1)
    if not h:
        return None
    name, size = C.create_unicode_buffer(256), U32()
    win("user32", "GetUserObjectInformationW", I32, P, I32, P, U32, P)(h, 2, name, C.sizeof(name), C.byref(size))
    win("user32", "CloseDesktop", I32, P)(h)
    return name.value


class Point(C.Structure):
    _fields_ = [("x", I32), ("y", I32)]


def user_state():
    """To, co agent uživateli nesmí změnit."""
    p = Point()
    win("user32", "GetCursorPos", I32, P)(C.byref(p))
    return {"myš": [p.x, p.y], "aktivní okno": win("user32", "GetForegroundWindow", P)(),
            "schránka": win("user32", "GetClipboardSequenceNumber", U32)()}


# ---------- vstup a snímek ----------
class MouseInput(C.Structure):
    _fields_ = [("dx", I32), ("dy", I32), ("data", U32), ("flags", U32), ("time", U32), ("extra", P)]


class KeyInput(C.Structure):
    _fields_ = [("key", U16), ("scan", U16), ("flags", U32), ("time", U32), ("extra", P)]


class Input(C.Structure):
    class Value(C.Union):
        _fields_ = [("mouse", MouseInput), ("key", KeyInput)]
    _fields_ = [("type", U32), ("v", Value)]


def send(*events):
    data = (Input * len(events))()
    for d, e in zip(data, events):
        if isinstance(e, MouseInput):
            d.v.mouse = e
        else:
            d.type, d.v.key = 1, e
    n = win("user32", "SendInput", U32, U32, P, I32)(len(data), data, C.sizeof(Input))
    if n != len(data):
        raise Error(f"SendInput přijal {n} z {len(data)} událostí")


def screen():
    f = win("user32", "GetSystemMetrics", I32, I32)
    return f(0), f(1)


def absolute(pixel, size):
    """Pixel -> 0..65535. Zaokrouhluje nahoru, aby Windows po přepočtu zpátky trefily tentýž pixel."""
    return ((pixel << 16) + size - 1) // size


def click(x, y):
    w, h = screen()
    send(MouseInput(absolute(x, w), absolute(y, h), 0, 0x8001))
    time.sleep(0.06)
    send(MouseInput(flags=2))
    time.sleep(0.04)
    send(MouseInput(flags=4))


def type_text(text):
    units = memoryview(text.encode("utf-16-le")).cast("H")
    for u in units:
        send(KeyInput(scan=u, flags=4), KeyInput(scan=u, flags=6))
        time.sleep(0.005)


class BitmapInfo(C.Structure):
    _fields_ = [("size", U32), ("w", I32), ("h", I32), ("planes", U16), ("bits", U16), ("compression", U32),
                ("bytes", U32), ("ppm_x", I32), ("ppm_y", I32), ("used", U32), ("important", U32), ("colours", U32)]


def capture():
    """Celá obrazovka této relace: (šířka, výška, bajty BGRX)."""
    w, h = screen()
    source = win("user32", "GetDC", P, P)(None)
    target = win("gdi32", "CreateCompatibleDC", P, P)(source)
    info, bits = BitmapInfo(40, w, -h, 1, 32), P()
    bitmap = win("gdi32", "CreateDIBSection", P, P, P, U32, P, P, U32)(source, C.byref(info), 0, C.byref(bits), None, 0)
    if not bitmap:
        raise Error("CreateDIBSection selhalo")
    win("gdi32", "SelectObject", P, P, P)(target, bitmap)
    ok = win("gdi32", "BitBlt", I32, P, I32, I32, I32, I32, P, I32, I32, U32)(target, 0, 0, w, h, source, 0, 0, 0x40cc0020)
    error = C.get_last_error()
    win("gdi32", "GdiFlush", I32)()
    data = C.string_at(bits, w * h * 4)
    win("gdi32", "DeleteDC", I32, P)(target)
    win("gdi32", "DeleteObject", I32, P)(bitmap)
    win("user32", "ReleaseDC", I32, P, P)(None, source)
    if not ok:
        raise Error(f"BitBlt selhalo, chyba {error}")
    return w, h, data


def png(w, h, bgrx):
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
    rows = b"".join(b"\0" + rgb[i:i + w * 3] for i in range(0, len(rgb), w * 3))

    def chunk(kind, data):
        return len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
    head = w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def taskbar_class():
    """UI Automation: třída hlavního panelu. Panel patří jinému procesu, takže je to poctivá zkouška."""
    window = win("user32", "FindWindowW", P, WSTR, WSTR)("Shell_TrayWnd", None)
    if not window:
        raise Error("hlavní panel neběží")
    uia = create("ff48dba4-60ef-4201-aa87-54103eef594e", "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
    element, name = P(), P()
    check(uia.method(6, P, P)(window, C.byref(element)), "ElementFromHandle")
    check(Com(element.value).method(30, P)(C.byref(name)), "CurrentClassName")
    return C.wstring_at(name.value) if name.value else ""


# ---------- soubory mezi relacemi ----------
def write(path, data):
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(part, path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pump(root, seconds):
    end = time.monotonic() + seconds
    while True:
        root.update()
        if time.monotonic() >= end:
            return
        time.sleep(0.005)


# ---------- uvnitř podřízené relace ----------
def child(folder, main_session):
    if own_session() == main_session:
        raise Error("program se spustil na skutečné ploše místo v podřízené relaci, nic nezkouším")
    import tkinter
    ready = folder / "pripraven.json"
    if ready.exists():
        return
    prepare()
    root = tkinter.Tk()
    root.title("Hands probe")
    root.geometry("700x420+200+120")
    root.attributes("-topmost", True)
    clicks = []
    button = tkinter.Button(root, text="Tlačítko", font=("Segoe UI", 16))
    button.bind("<ButtonPress-1>", lambda e: clicks.append((e.x_root, e.y_root)))
    button.pack(pady=20)
    entry = tkinter.Entry(root, font=("Segoe UI", 14), width=50)
    entry.pack(pady=10)
    patch = tkinter.Frame(root, width=300, height=160)
    patch.pack(pady=20)
    pump(root, 1)

    def centre(w):
        return w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2

    def test_mouse(n):
        clicks.clear()
        point = centre(button)
        click(*point)
        pump(root, 0.5)
        if len(clicks) != 1 or max(abs(a - b) for a, b in zip(clicks[0], point)) > 1:
            raise Error(f"kliknutí na {point}, okno dostalo {clicks}")

    def test_keyboard(n):
        entry.delete(0, "end")
        click(*centre(entry))
        pump(root, 0.3)
        type_text(TEXT)
        pump(root, 0.7)
        if entry.get() != TEXT:
            raise Error(f"do okna došlo {entry.get()!r}")

    def test_picture(n):
        colour = COLOURS[n % len(COLOURS)]
        patch.configure(bg=colour)
        pump(root, 0.7)
        w, h, data = capture()
        (folder / f"snimek-{n}.png").write_bytes(png(w, h, data))
        x, y = centre(patch)
        i = (y * w + x) * 4
        seen = "#%02x%02x%02x" % (data[i + 2], data[i + 1], data[i])
        if any(abs(int(seen[k:k + 2], 16) - int(colour[k:k + 2], 16)) > 8 for k in (1, 3, 5)):
            raise Error(f"na snímku je {seen} místo {colour}")

    def test_elements(n):
        if (name := taskbar_class()) != "Shell_TrayWnd":
            raise Error(f"neočekávaná třída {name!r}")

    def test_clipboard(n):
        root.clipboard_clear()
        root.clipboard_append(f"hands probe {n}")
        pump(root, 0.3)

    w, h = screen()
    write(ready, {"relace": own_session(), "obrazovka": f"{w}x{h}", "python": sys.version.split()[0]})
    end, n = time.monotonic() + 600, 0
    while time.monotonic() < end and not (folder / "konec").exists():
        if (folder / f"zadani-{n}.json").exists():
            result = {}
            for name, test in (("myš", test_mouse), ("klávesnice", test_keyboard), ("snímek", test_picture),
                               ("prvky", test_elements), ("schránka", test_clipboard)):
                try:
                    test(n)
                    result[name] = "ok"
                except Exception as e:
                    result[name] = f"{type(e).__name__}: {e}"
            write(folder / f"vysledek-{n}.json", result)
            n += 1
        pump(root, 0.1)
    root.destroy()


# ---------- hlavní relace ----------
def register_task(folder):
    """Úloha, kterou Plánovač spustí v podřízené relaci. Běží s právy uživatele."""
    service = create("0f87369f-a4e5-4cfc-bd3e-73e6154572dd", IDISPATCH)
    service.call("Connect")
    root = service.call("GetFolder", "\\")
    task = service.call("NewTask", 0)
    task.get("Principal").put("RunLevel", 0)
    settings = task.get("Settings")
    settings.put("DisallowStartIfOnBatteries", False)
    settings.put("StopIfGoingOnBatteries", False)
    settings.put("ExecutionTimeLimit", "PT15M")
    python = Path(sys.executable)
    quiet = python.with_name("pythonw.exe")
    action = task.get("Actions").call("Create", 0)
    action.put("Path", str(quiet if quiet.exists() else python))
    action.put("Arguments", subprocess.list2cmdline(["-I", os.path.abspath(__file__), "_child", str(folder), str(own_session())]))
    user = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
    return root, root.call("RegisterTaskDefinition", TASK, task, 6, user, None, 3, None)


def open_screen(root):
    """Vloží do okna ovládací prvek Vzdálené plochy a připojí ho k podřízené relaci tohoto počítače."""
    win("atl", "AtlAxWinInit", I32)()
    window = win("user32", "CreateWindowExW", P, U32, WSTR, WSTR, U32, I32, I32, I32, I32, P, P, P, P)(
        0, "AtlAxWin", RDP_CONTROL, 0x56000000, 0, 0, W, H, root.winfo_id(), None, None, None)
    if not window:
        raise Error(f"okno AtlAxWin nevzniklo, chyba {C.get_last_error()}")
    out = P()
    check(win("atl", "AtlAxGetControl", I32, P, P)(window, C.byref(out)), "AtlAxGetControl")
    control = Com(out.value).query(IDISPATCH)
    control.put("Server", "localhost")
    control.put("DesktopWidth", W)
    control.put("DesktopHeight", H)
    control.put("ColorDepth", 32)
    advanced = control.get("AdvancedSettings9")
    advanced.put("EnableCredSspSupport", True)
    advanced.put("SmartSizing", True)
    for name in ("RedirectClipboard", "RedirectDrives", "RedirectPrinters"):
        advanced.put(name, False)
    control.get("SecuredSettings2").put("AudioRedirectionMode", 2)
    extended = control.query("302d8188-0052-4807-806a-362b628f9ac5")  # IMsRdpExtendedSettings
    for name, value in (("DesktopScaleFactor", Uint(100)), ("DeviceScaleFactor", Uint(100)), ("ConnectToChildSession", True)):
        v = to_variant(value)
        check(extended.method(3, P, P)(bstr(name), C.byref(v)), name)
    control.call("Connect")
    return control


def child_error(folder):
    f = folder / "chyba.txt"
    if f.exists():
        raise Error("program v podřízené relaci spadl:\n" + f.read_text(encoding="utf-8"))


def wait_for_child(root, control, task, folder, closed):
    ready, start, hint = folder / "pripraven.json", time.monotonic(), False
    connected, next_try, last = False, 0, "relace nevznikla"
    while not ready.exists():
        pump(root, 0.2)
        child_error(folder)
        if closed:
            raise Error("okno bylo zavřené")
        now, state, session = time.monotonic(), control.get("Connected"), child_session()
        if state == 0 and now - start > 5:
            raise Error(f"spojení s podřízenou relací skončilo, důvod {control.get('ExtendedDisconnectReason')}")
        if now - start > 300:
            raise Error(f"podřízená relace není ani po 5 minutách připravená: {last}")
        if not hint and now - start > 15:
            hint = True
            print("Čekám na přihlášení, nejdéle 5 minut. Pokud Windows chtějí heslo, zadej ho prosím do jejich okna.\n"
                  "Patří tam heslo k účtu, ne PIN. Když se okno zeptá znovu, heslo nesedělo.", flush=True)
        if state == 1 and session:
            if not connected:
                connected = True
                print(f"  relace {session} je připojená po {now - start:.0f} s")
            if now > next_try:
                try:
                    task.call("RunEx", None, 4, session, NO_USER)  # TASK_RUN_USE_SESSION_ID
                    last, next_try = "úloha se spustila, ale program v relaci se neozval", now + 20
                except Error as e:  # dokud neskončí přihlášení, Plánovač úlohu odmítá
                    last, next_try = str(e), now + 2
    return read(ready)


def round_trip(root, folder, n):
    """Jedno kolo zkoušky. Vrátí výsledky z podřízené relace a to, co se změnilo uživateli."""
    before = user_state()
    write(folder / f"zadani-{n}.json", {})
    answer, end = folder / f"vysledek-{n}.json", time.monotonic() + 25
    while not answer.exists() and time.monotonic() < end:
        pump(root, 0.1)
        child_error(folder)
    result = read(answer) if answer.exists() else {"odpověď": "podřízená relace neodpověděla do 25 s"}
    after = user_state()
    changed = [k for k in before if before[k] != after[k]]
    result["uživatel nerušen"] = "ok" if not changed else "změnilo se: " + ", ".join(changed)
    return result


def show(name, result):
    print(f"\n{name}")
    for k, v in result.items():
        print(f"  {'ok  ' if v == 'ok' else 'NE  '} {k}{'' if v == 'ok' else ': ' + v}")


def main_test(lock):
    import tkinter
    edition = registry(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID") or "?"
    enabled = I32()
    win("wtsapi32", "WTSIsChildSessionsEnabled", I32, P)(C.byref(enabled))
    deny = registry(r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections")
    hello = registry(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\PasswordLess\Device", "DevicePasswordLessBuildVersion")
    system = {"sestavení": registry(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuild"), "edice": edition,
              "podřízené relace povolené": bool(enabled.value), "Vzdálená plocha zapnutá": deny == 0,
              "přihlášení jen přes Windows Hello": hello == 2, "python": sys.version.split()[0]}
    for k, v in system.items():
        print(f"{k}: {('ne', 'ano')[v] if isinstance(v, bool) else v}")
    if edition.startswith("Core"):
        raise Error("Windows Home podřízené relace nepodporují")
    if not enabled.value:
        raise Error("podřízené relace nejsou povolené, spusť nejdřív: py probe.py povolit")
    if deny != 0:
        print("Vzdálená plocha je vypnutá. Spojení se i tak navázalo, dokončené přihlášení bez ní ale ověřené není.")
    if child_session():
        raise Error("už běží jiná podřízená relace (například obraz v obraze z Power Automate), nechávám ji být")
    prepare()
    folder = Path(tempfile.mkdtemp(prefix="hands-probe-"))
    print("výsledky:", folder, "\n")
    root = tkinter.Tk()
    root.title("Hands probe")
    root.geometry(f"{W}x{H}+60+60")
    closed = []
    root.protocol("WM_DELETE_WINDOW", lambda: closed.append(1))
    root.update()
    results, tasks, session, guard = {}, None, None, None
    try:
        tasks, task = register_task(folder)
        print("Připojuji podřízenou relaci.")
        control = open_screen(root)
        info = wait_for_child(root, control, task, folder, closed)
        session = child_session()
        print(f"  program v ní běží: relace {info['relace']} (hlavní je {own_session()}), obrazovka {info['obrazovka']}")
        print("Zkouším. Nehýbej prosím myší a nic nekopíruj.")
        phases = [("okno je vidět", lambda: None),
                  ("okno je mimo obrazovku", lambda: root.geometry(f"+{-W - 400}+60")),
                  ("okno je minimalizované", root.iconify),
                  ("okno je zase vidět", lambda: (root.deiconify(), root.geometry("+60+60")))]
        if lock:
            phases.append(("počítač je zamčený", lambda: win("user32", "LockWorkStation", I32)()))
        for n, (name, setup) in enumerate(phases):
            if closed:
                raise Error("okno bylo zavřené")
            setup()
            pump(root, 3)
            if name == "počítač je zamčený":
                guard = input_desktop()
            results[name] = round_trip(root, folder, n)
            show(name, results[name])
        if lock:
            print(f"\nPlocha se vstupem při zámku: {guard or 'nejde otevřít'} (návrh čeká, že nejde otevřít)")
    finally:
        write(folder / "vysledek.json", {"systém": system, "kola": results, "plocha při zámku": guard})
        (folder / "konec").touch()
        # Na začátku žádná podřízená relace neběžela, takže tahle je naše.
        if session := session or child_session():
            win("wtsapi32", "WTSLogoffSession", I32, P, U32, I32)(None, session, 0)
        if tasks:
            tasks.call("DeleteTask", TASK, 0)
        end = time.monotonic() + 15
        while child_session() and time.monotonic() < end:
            pump(root, 0.2)
        print("\nPodřízená relace", "se ještě nezavřela: Správce úloh, Uživatelé, Odhlásit" if child_session() else "je zavřená.")
    good = [k for k, v in results.items() if all(x == "ok" for x in v.values())]
    print("VŠECHNO PROŠLO" if len(good) == len(results) else f"Bez chyby prošlo: {', '.join(good) or 'nic'}")
    return 0 if len(good) == len(results) else 1


def switch(enable):
    if not win("shell32", "IsUserAnAdmin", I32)():
        args = subprocess.list2cmdline(["-I", os.path.abspath(__file__), "povolit" if enable else "zakazat"])
        r = win("shell32", "ShellExecuteW", P, P, WSTR, WSTR, WSTR, WSTR, I32)(None, "runas", sys.executable, args, None, 1)
        if (r or 0) <= 32:
            raise Error("bez práv správce to nejde")
        return print("Pokračuje se v novém okně.")
    ok = win("wtsapi32", "WTSEnableChildSessions", I32, I32)(enable)
    error = C.get_last_error()
    print(("Podřízené relace jsou " + ("povolené." if enable else "zakázané.")) if ok else f"Nepovedlo se, chyba {error}.")
    input("Zavři stisknutím Enter.")


def main():
    if sys.platform != "win32":
        sys.exit("Tento program je pro Windows 11.")
    a = sys.argv[1:]
    if a[:1] == ["_child"] and len(a) == 3:
        try:
            return child(Path(a[1]), int(a[2]))
        except BaseException:
            Path(a[1], "chyba.txt").write_text(traceback.format_exc(), encoding="utf-8")
            raise
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if a in ([], ["--zamek"]):
            code = main_test(bool(a))
        elif a in (["povolit"], ["zakazat"]):
            code = switch(a == ["povolit"])
        else:
            sys.exit(__doc__)
    except Error as e:
        print("\nNEJDE TO:", e)
        code = 1
    sys.stdout.flush()
    os._exit(code or 0)  # bez úklidu: ovládací prvek Vzdálené plochy by při něm mohl spadnout


if __name__ == "__main__":
    main()
