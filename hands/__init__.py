"""Shared by both commands: hands/screen.py and hands/desktop.py.

Everything that talks to the operating system lives in a package of its own, hands/ubuntu or hands/windows.
"""
import importlib, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = (2560, 1440) if sys.platform == "win32" else (1280, 800)  # the separate screen


class Error(Exception):
    pass

SETTINGS = Path.home() / ".config/hands/settings.json"
DEFAULTS = {"consent": "ask", "idle_minutes": 30, "remember_consent": True}


def settings():
    """The user's choices. Anything unreadable or unknown is an error, never a silently looser setting."""
    import json
    try:
        chosen = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        chosen = {}
    except (OSError, ValueError) as e:
        raise Error(f"{SETTINGS}: {e}")
    if not isinstance(chosen, dict) or chosen.keys() - DEFAULTS.keys():
        raise Error(f"{SETTINGS}: the only settings are {', '.join(DEFAULTS)}")
    s = {**DEFAULTS, **chosen}
    for key, ok, values in [("consent", s["consent"] in ("ask", "never"), '"ask" or "never"'),
                            ("idle_minutes", type(s["idle_minutes"]) is int and s["idle_minutes"] >= 0, "a whole number, 0 = no limit"),
                            ("remember_consent", type(s["remember_consent"]) is bool, "true or false")]:
        if not ok:
            raise Error(f"{SETTINGS}: {key} must be {values}")
    return s


def show_settings():
    """Creates the file with the defaults, so that the user has something to edit, and says what applies."""
    import json
    s = settings()
    if not SETTINGS.exists():
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    return "\n".join([str(SETTINGS), *(f"{k}: {json.dumps(v)}" for k, v in s.items())])


def this_system(module):
    """The half of a command that belongs to this operating system."""
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):  # the system code page cannot write every window title
            stream.reconfigure(encoding="utf-8", errors="replace")
        return importlib.import_module("hands.windows." + module)
    if sys.platform != "linux":
        sys.exit("hands: this operating system is not supported yet")
    return importlib.import_module("hands.ubuntu." + module)


def png(w, h, bgrx):
    """Pixels as the screen stores them -> a PNG file. Importing an image library would take longer than the rest of look."""
    import struct, zlib
    rgb = bytearray(3 * w * h)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
    rows = b"".join(b"\0" + rgb[i:i + 3 * w] for i in range(0, len(rgb), 3 * w))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def picture(file):
    """The answer to 'look -': an agent whose shell understands data URIs sees the picture without opening a file."""
    import base64
    return "data:image/png;base64," + base64.b64encode(Path(file).read_bytes()).decode()


def typed(a):
    """The text for the type command."""
    t = a.text
    if t == "-" and sys.platform == "win32":  # quotes and percent signs do not survive every Windows shell
        t = sys.stdin.buffer.read().decode("utf-8-sig").replace("\r\n", "\n").removesuffix("\n")
    return t


def perform(ap, argv):
    """Run one command, or several joined with --then. All are parsed before the first one runs; a failure stops the rest."""
    parts = [[]]
    for word in argv:
        parts.append([]) if word == "--then" else parts[-1].append(word)
    steps = [ap.parse_args(part) for part in parts]
    if any(a.cmd == "look" and a.file == "-" for a in steps[:-1]):
        ap.error("look - has to be the last step")
    done = []
    for n, a in enumerate(steps, 1):
        try:
            done.append(a.f(a) or "done")
        except Exception as e:
            if len(steps) > 1:
                print(*done, f"step {n} of {len(steps)} ({a.cmd}) failed, the rest was skipped", sep="\n", flush=True)
            if isinstance(e, Error):
                sys.exit(f"{ap.prog}: {e}")
            raise
    # A picture is recognised only when it is the whole output.
    print(done[-1] if done[-1].startswith("data:") else "\n".join(done))
