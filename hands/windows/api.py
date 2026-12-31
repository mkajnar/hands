"""Calling Windows through ctypes: functions, COM objects, processes and the named pipe. No packages needed."""
import ctypes as C, functools, msvcrt, os, subprocess, uuid
from hands import Error

P, I32, U32, U16, WSTR = C.c_void_p, C.c_int32, C.c_uint32, C.c_uint16, C.c_wchar_p


@functools.lru_cache(None)
def win(library, name, result, *args):
    f = getattr(C.WinDLL(library, use_last_error=True), name)
    f.restype, f.argtypes = result, args
    return f


def need(result, what):
    """Most functions return zero on failure and leave the reason aside."""
    if not result:
        code = C.get_last_error()
        raise Error(f"{what} failed: {C.FormatError(code).strip()} ({code})")
    return result


def close(handle):
    win("kernel32", "CloseHandle", I32, P)(handle)


# ---------- COM ----------
class Com:
    """A pointer to a COM object; methods are called by their position in the interface. Use it with 'with'."""

    def __init__(self, pointer):
        self.p = pointer

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.call(2)  # Release

    def call(self, slot, *args):
        """args are (type, value) pairs; returns HRESULT."""
        table = C.cast(self.p, C.POINTER(C.POINTER(P)))[0]
        return C.WINFUNCTYPE(I32, P, *(t for t, _ in args))(table[slot])(self.p, *(v for _, v in args))

    def get(self, slot, kind):
        out = kind()
        if (hr := self.call(slot, (P, C.byref(out)))) < 0:
            raise Error(f"COM error 0x{hr & 0xffffffff:08x}")
        return out.value


def create(clsid, iid):
    ids = [(C.c_ubyte * 16)(*uuid.UUID(t).bytes_le) for t in (clsid, iid)]
    win("ole32", "CoInitializeEx", I32, P, U32)(None, 0)
    out = P()
    hr = win("ole32", "CoCreateInstance", I32, P, P, U32, P, P)(ids[0], None, 1, ids[1], C.byref(out))
    if hr < 0:
        raise Error(f"CoCreateInstance failed: 0x{hr & 0xffffffff:08x}")
    return Com(out.value)


# ---------- processes ----------
def token_information(token, kind):
    size = U32()
    f = win("advapi32", "GetTokenInformation", I32, P, I32, P, U32, P)
    f(token, kind, None, 0, C.byref(size))
    data = C.create_string_buffer(size.value)
    need(f(token, kind, data, size, C.byref(size)), "GetTokenInformation")
    return data


def open_token(pid, access=8):
    """The token of a process, or None when Windows refuses."""
    process = win("kernel32", "OpenProcess", P, U32, I32, U32)(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    token = P()
    ok = win("advapi32", "OpenProcessToken", I32, P, U32, P)(process, access, C.byref(token))
    close(process)
    return token.value if ok else None


def privilege(pid):
    """Integrity level: 0x2000 an ordinary program, 0x3000 one running as administrator. None when it is a secret."""
    if not (token := open_token(pid)):
        return None
    try:
        data = token_information(token, 25)  # TokenIntegrityLevel; keep it, the pointer leads into it
        sid = P.from_buffer(data).value
        last = win("advapi32", "GetSidSubAuthorityCount", C.POINTER(C.c_ubyte), P)(sid)[0] - 1
        return win("advapi32", "GetSidSubAuthority", C.POINTER(U32), P, U32)(sid, last)[0]
    finally:
        close(token)


def user_sid():
    token = need(open_token(os.getpid()), "OpenProcessToken")
    try:
        text, data = P(), token_information(token, 1)  # TokenUser
        need(win("advapi32", "ConvertSidToStringSidW", I32, P, P)(P.from_buffer(data).value, C.byref(text)), "ConvertSidToStringSid")
        try:
            return C.wstring_at(text.value)
        finally:
            win("kernel32", "LocalFree", P, P)(text)
    finally:
        close(token)


def process_file(pid):
    """Name of the program's file in lower case, empty when Windows refuses."""
    process = win("kernel32", "OpenProcess", P, U32, I32, U32)(0x1000, 0, pid)
    if not process:
        return ""
    name, size = C.create_unicode_buffer(1024), U32(1024)
    win("kernel32", "QueryFullProcessImageNameW", I32, P, U32, P, P)(process, 0, name, C.byref(size))
    close(process)
    return os.path.basename(name.value).lower()


class StartupInfo(C.Structure):
    _fields_ = [("size", U32), ("reserved", P), ("desktop", WSTR), ("title", WSTR), ("numbers", U32 * 8),
                ("show", U16), ("reserved2_size", U16), ("reserved2", P), ("handles", P * 3)]


class ProcessInformation(C.Structure):
    _fields_ = [("process", P), ("thread", P), ("pid", U32), ("tid", U32)]


class Process:
    """The part of subprocess.Popen that is needed for a process started with another token."""

    def __init__(self, handle, pid):
        self.handle, self.pid = handle, pid

    def poll(self):
        code = U32()
        need(win("kernel32", "GetExitCodeProcess", I32, P, P)(self.handle, C.byref(code)), "GetExitCodeProcess")
        return None if code.value == 259 else code.value  # STILL_ACTIVE

    def terminate(self):
        win("kernel32", "TerminateProcess", I32, P, U32)(self.handle, 1)


def start_ordinary(command):
    """Start a windowless program that never runs as administrator, even when we do: it borrows the token of the
    taskbar's process, which is how Windows starts everything the user opens."""
    if privilege(os.getpid()) < 0x3000:
        quiet = 0x08000200  # CREATE_NO_WINDOW, CREATE_NEW_PROCESS_GROUP
        nothing = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
        try:  # an agent's shell may end everything it has started; try to leave its job
            return subprocess.Popen(command, creationflags=quiet | 0x01000000, **nothing)
        except PermissionError:
            return subprocess.Popen(command, creationflags=quiet, **nothing)
    pid = U32()
    win("user32", "GetWindowThreadProcessId", U32, P, P)(win("user32", "GetShellWindow", P)(), C.byref(pid))
    token = pid.value and open_token(pid.value, 0xB)  # duplicate, query, assign primary
    if not token:
        raise Error("cannot give up administrator rights, run it from an ordinary terminal")
    own, info = P(), ProcessInformation()
    startup = StartupInfo(size=C.sizeof(StartupInfo), desktop="winsta0\\default")
    try:
        need(win("advapi32", "DuplicateTokenEx", I32, P, U32, P, I32, I32, P)(token, 0x018B, None, 2, 1, C.byref(own)), "DuplicateTokenEx")
        need(win("advapi32", "CreateProcessWithTokenW", I32, P, U32, WSTR, P, U32, P, WSTR, P, P)(
            own, 0, command[0], C.create_unicode_buffer(subprocess.list2cmdline(command)), 0x08000000, None,
            os.path.dirname(command[0]), C.byref(startup), C.byref(info)), "CreateProcessWithToken")
    finally:
        close(token)
        if own:
            close(own)
    close(info.thread)
    return Process(info.process, info.pid)


# ---------- the pipe between a command and the daemon ----------
class SecurityAttributes(C.Structure):
    _fields_ = [("size", U32), ("descriptor", P), ("inherit", I32)]


class Overlapped(C.Structure):
    _fields_ = [("internal", P * 2), ("offset", U32 * 2), ("event", P)]


def pipe_name(purpose):
    session = U32()
    win("kernel32", "ProcessIdToSessionId", I32, U32, P)(os.getpid(), C.byref(session))
    return rf"\\.\pipe\{purpose}-{user_sid()}-{session.value}"


class PipeServer:
    """Serves one client at a time. Only this user may connect, and only from this computer."""

    def __init__(self, name):
        security = SecurityAttributes(C.sizeof(SecurityAttributes))
        need(win("advapi32", "ConvertStringSecurityDescriptorToSecurityDescriptorW", I32, WSTR, U32, P, P)(
            f"D:P(A;;GA;;;{user_sid()})", 1, C.byref(security, SecurityAttributes.descriptor.offset), None), "security descriptor")
        h = win("kernel32", "CreateNamedPipeW", P, WSTR, U32, U32, U32, U32, U32, U32, P)(
            name, 0x40080003, 8, 1, 65536, 65536, 0, C.byref(security))  # overlapped, first instance; no remote clients
        win("kernel32", "LocalFree", P, P)(security.descriptor)
        self.h = need(h != P(-1).value and h, "CreateNamedPipe")
        self.event = need(win("kernel32", "CreateEventW", P, P, I32, I32, WSTR)(None, 1, 0, None), "CreateEvent")

    def _run(self, seconds, name, *args):
        """Start an operation and wait for it. Returns the number of bytes; TimeoutError or OSError otherwise."""
        o, n = Overlapped(event=self.event), U32()
        if not win("kernel32", name, I32, P, *(t for t, _ in args), P)(self.h, *(v for _, v in args), C.byref(o)):
            code = C.get_last_error()
            if code == 535:  # ERROR_PIPE_CONNECTED: the client was faster
                return 0
            if code != 997:  # ERROR_IO_PENDING
                raise OSError(code, name)
        late = win("kernel32", "WaitForSingleObject", U32, P, U32)(self.event, 0xFFFFFFFF if seconds is None else int(seconds * 1000)) == 258
        if late:
            win("kernel32", "CancelIoEx", I32, P, P)(self.h, C.byref(o))
        ok = win("kernel32", "GetOverlappedResult", I32, P, P, P, I32)(self.h, C.byref(o), C.byref(n), 1)
        if not ok:
            raise TimeoutError(name) if late else OSError(C.get_last_error(), name)
        return n.value

    def accept(self, seconds):
        self._run(seconds, "ConnectNamedPipe")

    def readline(self, seconds=10):
        data, part = b"", C.create_string_buffer(65536)
        while not data.endswith(b"\n"):
            n = self._run(seconds, "ReadFile", (P, part), (U32, len(part)), (P, None))
            data += part.raw[:n]
        return data.decode()

    def answer(self, text, seconds=10):
        """Send the answer and let the client hang up first, otherwise unread data would be lost."""
        data = text.encode()
        try:
            self._run(seconds, "WriteFile", (P, data), (U32, len(data)), (P, None))
            self._run(seconds, "ReadFile", (P, C.create_string_buffer(1)), (U32, 1), (P, None))
        except OSError:
            pass

    def hang_up(self):
        win("kernel32", "DisconnectNamedPipe", I32, P)(self.h)


def pipe_request(name, line):
    """Send one line and return the answer; None when nobody listens, empty when the server has ended."""
    while True:
        # Read and write, open existing; the server may learn who we are but not act for us.
        h = win("kernel32", "CreateFileW", P, WSTR, U32, U32, P, U32, U32, P)(name, 0xC0000000, 0, None, 3, 0x00110000, None)
        if h != P(-1).value:
            break
        if (code := C.get_last_error()) == 2:
            return None
        if code != 231 or not win("kernel32", "WaitNamedPipeW", I32, WSTR, U32)(name, 70000):  # ERROR_PIPE_BUSY
            if C.get_last_error() == 2:
                return None
            raise Error(f"cannot talk to the daemon: {C.FormatError(code).strip()}")
    with open(msvcrt.open_osfhandle(h, os.O_BINARY), "r+b", buffering=0) as pipe:
        answer = b""
        try:
            pipe.write(line.encode() + b"\n")
            while not answer.endswith(b"\n") and (part := pipe.read(65536)):
                answer += part
        except OSError:
            pass
    return answer.decode()
