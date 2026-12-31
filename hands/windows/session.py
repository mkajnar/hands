"""The separate screen on Windows: a child session, a second sign-in of the same user with its own mouse and keyboard.

Two processes, both with ordinary rights. The host stays on the user's desktop, holds the window with the session, signs
it in and cleans it up. The daemon runs inside the session and carries out commands; hands/windows/screen.py talks to it.

  session.py enable | disable   allow child sessions in Windows, once, as administrator
"""
import ctypes as C, json, math, mmap, os, struct, subprocess, sys, threading, time, traceback, uuid
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hands import H, W, Error  # noqa: E402
from hands.windows.api import I32, P, U16, U32, WSTR, Com, create, need, pipe_request, user_sid, win  # noqa: E402

RT = Path(os.environ["LOCALAPPDATA"]) / "hands" / "screen"
RT.mkdir(parents=True, exist_ok=True)
LOG, DAEMON_LOG, STOP, POINTER = RT / "host.txt", RT / "daemon.txt", RT / "stop", RT / "pointer"
MUTEX, TASK = "hands-screen-host", "Hands screen"
RDP_CONTROL = "{A0C63C30-F08D-4AB4-907C-34905D770C7D}"  # MsRdpClient10NotSafeForScripting, part of Windows
SIGN_IN = 300  # seconds for the user to enter the password


def pipe():
    return "\\\\.\\pipe\\hands-screen-" + user_sid()  # pipes are common to all sessions, unlike mutexes


def request(method, *args):
    """Ask the daemon; None when it does not run."""
    answer = pipe_request(pipe(), json.dumps([method, args]))
    if answer is None:
        return None
    if not answer:
        raise Error("the screen has ended, see " + str(DAEMON_LOG))
    status, value = json.loads(answer)
    if status != "ok":
        raise Error(value)
    return value


def host_runs():
    h = win("kernel32", "OpenMutexW", P, U32, I32, WSTR)(0x00100000, 0, MUTEX)
    if h:
        win("kernel32", "CloseHandle", I32, P)(h)
    return bool(h)


def enabled():
    on = I32()
    win("wtsapi32", "WTSIsChildSessionsEnabled", I32, P)(C.byref(on))
    return bool(on.value)


def child_session():
    """Number of the living child session or None. After signing out Windows still returns the old one, so ask twice."""
    n, data, size = U32(), P(), U32()
    if not win("wtsapi32", "WTSGetChildSessionId", I32, P)(C.byref(n)) or n.value == 0xFFFFFFFF:
        return None
    if not win("wtsapi32", "WTSQuerySessionInformationW", I32, P, U32, I32, P, P)(None, n.value, 8, C.byref(data), C.byref(size)):
        return None
    win("wtsapi32", "WTSFreeMemory", None, P)(data)
    return n.value


def startup_programs(session, skip):
    """Tell Explorer of one session that it has already run the programs that start on sign-in, or take that back.

    They already run on the user's desktop; a second copy only opens windows and asks for things. Explorer keeps these
    marks for each session apart, in keys that disappear with a restart, so the user's own sign-in is not affected."""
    for name in ("StartupHasBeenRun", "RunStuffHasBeenRun"):
        path = f"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\SessionInfo\\{session}\\{name}"
        if skip:
            key = P()
            error = win("advapi32", "RegCreateKeyExW", I32, P, WSTR, U32, P, U32, U32, P, P, P)(
                P(0x80000001), path, 0, None, 1, 0x20006, None, C.byref(key), None)  # HKCU, REG_OPTION_VOLATILE, KEY_WRITE
            if error:
                print(f"programs that start on sign-in will run in the session: error {error}")
            else:
                win("advapi32", "RegCloseKey", I32, P)(key)
        else:
            win("advapi32", "RegDeleteKeyW", I32, P, WSTR)(P(0x80000001), path)


# ---------- COM objects that are controlled by names ----------
class Variant(C.Structure):
    class Value(C.Union):
        _fields_ = [("i4", I32), ("ui4", U32), ("i2", C.c_int16), ("ptr", P), ("size", P * 2)]
    _fields_ = [("vt", U16), ("reserved", U16 * 3), ("v", Value)]


class DispParams(C.Structure):
    _fields_ = [("args", C.POINTER(Variant)), ("named", C.POINTER(I32)), ("n_args", U32), ("n_named", U32)]


class ExcepInfo(C.Structure):
    _fields_ = [("code", U16), ("reserved", U16), ("source", P), ("description", P), ("help", P),
                ("context", U32), ("reserved2", P), ("fill", P), ("scode", I32)]


class Unsigned(int):
    """A number that has to be passed as VT_UI4."""


NO_USER = object()  # an empty BSTR
IDISPATCH = "00020400-0000-0000-c000-000000000046"


def guid(text):
    return (C.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


def bstr(text):
    return win("oleaut32", "SysAllocString", P, WSTR)(text)


def variant(x):
    v = Variant()
    if x is NO_USER:
        v.vt = 8
    elif isinstance(x, bool):
        v.vt, v.v.i2 = 11, -x
    elif isinstance(x, Unsigned):
        v.vt, v.v.ui4 = 19, x
    elif isinstance(x, int):
        v.vt, v.v.i4 = 3, x
    elif isinstance(x, str):
        v.vt, v.v.ptr = 8, bstr(x)
    elif isinstance(x, Com):
        x.call(1)  # AddRef, because VariantClear releases one reference
        v.vt, v.v.ptr = 9, x.p
    return v


class Dispatch(Com):
    """Methods and properties by name. Releases nothing: the host needs its few objects until it ends."""

    def _invoke(self, name, kind, args):
        ident, none = I32(), guid(str(uuid.UUID(int=0)))
        hr = self.call(5, (P, none), (P, (WSTR * 1)(name)), (U32, 1), (U32, 0), (P, C.byref(ident)))
        if hr < 0:
            raise Error(f"{name}: error 0x{hr & 0xffffffff:08x}")
        values = (Variant * max(len(args), 1))(*map(variant, reversed(args)))
        params = DispParams(values, None, len(args), 0)
        if kind == 4:
            params.named, params.n_named = C.pointer(I32(-3)), 1  # DISPID_PROPERTYPUT
        out, info = Variant(), ExcepInfo()
        hr = self.call(6, (I32, ident.value), (P, none), (U32, 0), (U16, kind), (P, C.byref(params)), (P, C.byref(out)),
                       (P, C.byref(info)), (P, None))
        for v in values:
            win("oleaut32", "VariantClear", I32, P)(C.byref(v))
        if hr < 0:
            text = C.wstring_at(info.description).strip() if info.description else ""
            raise Error(f"{name}: error 0x{(info.scode or hr) & 0xffffffff:08x} {text}")
        if out.vt == 8:
            return C.wstring_at(out.v.ptr) if out.v.ptr else ""
        if out.vt in (9, 13):
            return Dispatch(out.v.ptr) if out.v.ptr else None
        return {2: out.v.i2, 3: out.v.i4, 22: out.v.i4, 19: out.v.ui4, 23: out.v.ui4, 11: bool(out.v.i2)}.get(out.vt)

    def do(self, name, *args):
        return self._invoke(name, 1, args)

    def read(self, name, *args):
        return self._invoke(name, 2, args)

    def put(self, name, value):
        self._invoke(name, 4, [value])


# ---------- the host ----------
def register_task():
    """The only way without administrator rights to start a program in another session: a scheduled task."""
    service = Dispatch(create("0f87369f-a4e5-4cfc-bd3e-73e6154572dd", IDISPATCH).p)
    service.do("Connect")
    folder = service.do("GetFolder", "\\")
    task = service.do("NewTask", 0)
    task.read("Principal").put("RunLevel", 0)
    settings = task.read("Settings")
    settings.put("DisallowStartIfOnBatteries", False)
    settings.put("StopIfGoingOnBatteries", False)
    settings.put("ExecutionTimeLimit", "PT0S")
    settings.put("Priority", 4)  # tasks run with a lower priority by default, and so would every application
    python = Path(sys.executable)
    quiet = python.with_name("pythonw.exe")
    action = task.read("Actions").do("Create", 0)
    action.put("Path", str(quiet if quiet.exists() else python))
    action.put("Arguments", subprocess.list2cmdline(["-I", os.path.abspath(__file__), "daemon"]))
    user = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
    return folder, folder.do("RegisterTaskDefinition", TASK, task, 6, user, None, 3, None)


def open_session(root):
    """Put the Remote Desktop control into the window and connect it to a child session of this computer."""
    win("atl", "AtlAxWinInit", I32)()
    window = need(win("user32", "CreateWindowExW", P, U32, WSTR, WSTR, U32, I32, I32, I32, I32, P, P, P, P)(
        0, "AtlAxWin", RDP_CONTROL, 0x56000000, 0, 0, W, H, root.winfo_id(), None, None, None), "AtlAxWin")
    out = P()
    if (hr := win("atl", "AtlAxGetControl", I32, P, P)(window, C.byref(out))) < 0:
        raise Error(f"AtlAxGetControl: error 0x{hr & 0xffffffff:08x}")

    def query(iid):
        p = P()
        if (hr := Com(out.value).call(0, (P, guid(iid)), (P, C.byref(p)))) < 0:
            raise Error(f"the Remote Desktop control is too old: error 0x{hr & 0xffffffff:08x}")
        return Dispatch(p.value)
    control = query(IDISPATCH)
    for name, value in (("Server", "localhost"), ("DesktopWidth", W), ("DesktopHeight", H), ("ColorDepth", 32)):
        control.put(name, value)
    advanced = control.read("AdvancedSettings9")
    advanced.put("EnableCredSspSupport", True)
    advanced.put("SmartSizing", True)
    for name in ("RedirectClipboard", "RedirectDrives", "RedirectPrinters"):
        advanced.put(name, False)
    control.read("SecuredSettings2").put("AudioRedirectionMode", 2)
    extended = query("302d8188-0052-4807-806a-362b628f9ac5")  # IMsRdpExtendedSettings
    for name, value in (("DesktopScaleFactor", Unsigned(100)), ("DeviceScaleFactor", Unsigned(100)), ("ConnectToChildSession", True)):
        v = variant(value)
        if (hr := extended.call(3, (P, bstr(name)), (P, C.byref(v)))) < 0:
            raise Error(f"{name}: error 0x{hr & 0xffffffff:08x}")
    control.do("Connect")
    return control, window


def pointer_file():
    """Place of the mouse in the session, two numbers: the daemon writes it many times a second and the host reads it."""
    if not POINTER.exists():
        POINTER.write_bytes(bytes(8))
    with open(POINTER, "r+b") as f:
        return mmap.mmap(f.fileno(), 8)


class Arrow:
    """Shows the user where the mouse of the agent is and how it moves: Remote Desktop draws only the user's own pointer.

    It is a small window above the window with the session, so the agent does not see it and clicks go through it."""
    SHAPE = 0, 0, 0, 16, 4, 13, 6.5, 19, 9, 18, 6.5, 12, 11, 12

    def __init__(self, root):
        import tkinter
        self.root, self.place, self.at, self.drawn, self.last = root, pointer_file(), None, None, time.monotonic()
        k = win("user32", "GetDpiForWindow", U32, P)(root.winfo_id()) / 96
        self.window = tkinter.Toplevel(root, bg="#010203")
        self.window.overrideredirect(True)
        self.window.title("")
        self.window.attributes("-transparentcolor", "#010203")
        canvas = tkinter.Canvas(self.window, width=14 * k, height=22 * k, bg="#010203", highlightthickness=0)
        canvas.create_polygon(*(1 + n * k for n in self.SHAPE), fill="#ff6a00", outline="white", width=max(1, round(k)))
        canvas.pack()
        self.window.update()
        self.id, owner = (win("user32", "GetAncestor", P, P, U32)(w.winfo_id(), 2) for w in (self.window, root))
        # GWLP_HWNDPARENT: above the window with the session, but not above others, and minimised with it. Tk cannot do that.
        win("user32", "SetWindowLongPtrW", P, P, I32, P)(self.id, -8, owner)
        style = win("user32", "GetWindowLongW", U32, P, I32)(self.id, -20)
        # WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW and WS_EX_TRANSPARENT
        win("user32", "SetWindowLongW", U32, P, I32, U32)(self.id, -20, style | 0x08000000 | 0x80 | 0x20)

    def follow(self):
        """One step towards the mouse. The mouse jumps, the arrow glides, so the user can see where it went."""
        target, now = struct.unpack("ii", self.place[:]), time.monotonic()
        part = 1 - math.exp((self.last - now) / 0.08)
        self.at = [a + (b - a) * part for a, b in zip(self.at or target, target)]
        self.last = now
        place = (self.root.winfo_rootx() + round(self.at[0] * self.root.winfo_width() / W) - 1,
                 self.root.winfo_rooty() + round(self.at[1] * self.root.winfo_height() / H) - 1)
        if place != self.drawn:
            self.drawn = place
            # SWP_NOSIZE, SWP_NOZORDER and SWP_NOACTIVATE
            win("user32", "SetWindowPos", I32, P, P, I32, I32, I32, I32, U32)(self.id, None, *place, 0, 0, 0x15)


def clean_up():
    """Sign the session out and remove the task. No child session was running before us, so this one is ours."""
    if (session := child_session()) is not None:
        win("wtsapi32", "WTSLogoffSession", I32, P, U32, I32)(None, session, 0)
    subprocess.run(["schtasks", "/delete", "/tn", TASK, "/f"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, creationflags=0x08000000)


def watch(state):
    """What must not wait for the main thread, which is stuck in the dialog while Windows asks for the password."""
    begun = time.monotonic()
    while True:
        time.sleep(0.2)
        if not state["session"] and (session := child_session()):
            startup_programs(session, skip=True)  # Explorer starts there a few seconds later
            state["session"] = session
        late = not state["ready"] and time.monotonic() > begun + SIGN_IN
        if late or STOP.exists():
            time.sleep(3 if state["ready"] else 1)
            print("ERROR", f"nobody signed in within {SIGN_IN} s" if late else "stopped before the user signed in")
            clean_up()
            STOP.unlink(missing_ok=True)
            os._exit(0)


def host():
    sys.stdout = sys.stderr = open(LOG, "w", encoding="utf-8", buffering=1)
    mutex = win("kernel32", "CreateMutexW", P, P, I32, WSTR)(None, 0, MUTEX)
    if not mutex or C.get_last_error() == 183:
        return print("ERROR another start is already in progress")
    STOP.unlink(missing_ok=True)
    if child_session():
        return print("ERROR another child session is running, for example picture-in-picture of Power Automate; leaving it alone")
    import tkinter
    win("user32", "SetProcessDpiAwarenessContext", I32, P)(P(-4))
    win("ole32", "OleInitialize", I32, P)(None)
    root, closed, state = tkinter.Tk(), [], {"ready": False, "session": None}
    threading.Thread(target=watch, args=(state,), daemon=True).start()
    root.title("Hands")
    # The session keeps its size; the control shrinks the picture (SmartSizing) when the user's monitor is smaller.
    part = min(1, 0.8 * root.winfo_screenwidth() / W, 0.8 * root.winfo_screenheight() / H)
    root.geometry(f"{int(W * part)}x{int(H * part)}+60+60")
    root.aspect(W, H, W, H)
    root.protocol("WM_DELETE_WINDOW", lambda: closed.append("the user closed the window"))
    root.update()
    session = arrow = None
    try:
        _, task = register_task()
        control, inside = open_session(root)
        move = win("user32", "MoveWindow", I32, P, I32, I32, I32, I32, I32)
        root.bind("<Configure>", lambda e: e.widget is root and move(inside, 0, 0, e.width, e.height, 1))
        move(inside, 0, 0, root.winfo_width(), root.winfo_height(), 1)
        begun, next_try, next_run, started, ready, last = time.monotonic(), 0, 0, 0, False, ""
        while not closed:
            for _ in range(20):
                root.update()
                if arrow:
                    arrow.follow()
                time.sleep(0.005)
            now, connected = time.monotonic(), control.read("Connected")
            session = session or child_session()
            if STOP.exists():
                closed.append("stop")
            elif connected == 0 and now - begun > 3:
                closed.append("the session has ended" if ready else "the sign-in window was closed")
            elif not ready and connected == 1 and session and now > next_try:
                try:
                    if request("status"):
                        ready, arrow = True, Arrow(root)
                        state["ready"] = True
                        root.iconify()  # the user can open it from the taskbar and watch
                        print("ready")
                        continue
                    started = started or now
                    if now - started > 120:
                        closed.append(f"the program inside the session did not answer: {last}")
                    elif now > next_run:
                        # While the user is being signed in, the scheduler refuses, or accepts and then runs nothing.
                        # A second copy is no problem: the scheduler ignores it while the first one runs.
                        next_run = now + 3
                        task.do("RunEx", None, 4, session, NO_USER)  # TASK_RUN_USE_SESSION_ID
                        last = f"task state {task.read('State')}, result {task.read('LastTaskResult')}"
                        print(f"{now - begun:.1f} s: started in session {session}, {last}")
                    next_try = now + 0.3
                except Error as e:
                    last, next_try = str(e), now + 0.3
                    print(f"{now - begun:.1f} s: {e}")
        print("ERROR" if not ready else "finished:", closed[0])
    except Exception as e:
        print("ERROR", e if isinstance(e, Error) else traceback.format_exc())
    finally:
        clean_up()
        end = time.monotonic() + 15
        while child_session() and time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        if state["session"]:
            startup_programs(state["session"], skip=False)
        STOP.unlink(missing_ok=True)
        sys.stdout.flush()
        os._exit(0)  # without tidying up: the Remote Desktop control could crash while doing so


def allow(on):
    if not win("shell32", "IsUserAnAdmin", I32)():
        args = subprocess.list2cmdline(["-I", os.path.abspath(__file__), "enable" if on else "disable"])
        r = win("shell32", "ShellExecuteW", P, P, WSTR, WSTR, WSTR, WSTR, I32)(None, "runas", sys.executable, args, None, 1)
        if (r or 0) <= 32:
            raise Error("child sessions were not changed, it needs an administrator")
        return
    need(win("wtsapi32", "WTSEnableChildSessions", I32, I32)(on), "WTSEnableChildSessions")


if __name__ == "__main__":
    what = sys.argv[1:]
    if what == ["host"]:
        host()
    elif what == ["daemon"]:
        from hands.windows.screen import daemon
        daemon()
    elif what in (["enable"], ["disable"]):
        try:
            allow(what == ["enable"])
        except Error as error:
            sys.exit(str(error))
    else:
        sys.exit(__doc__)
