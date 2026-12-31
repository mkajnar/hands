"""hands-desktop - control the REAL desktop, with the user's consent.

  hands-desktop start                 ask for consent and connect
  hands-desktop start --remote        (Windows) without the dialog, after the user has agreed in the conversation
  hands-desktop remote on | off       (Windows) allow --remote; only the user decides this
  hands-desktop look [FILE.png | -] [--crop X,Y,W,H]   screenshot; a crop has full resolution, - prints a data URI
  hands-desktop click X Y             (--double, --right)
  hands-desktop hover X Y
  hands-desktop scroll DIRECTION [N] [--at X,Y]
  hands-desktop drag X,Y X,Y
  hands-desktop type TEXT [--enter]   (on Windows - reads the text from standard input)
  hands-desktop key ctrl+s [...]
  hands-desktop wait                  wait until the picture is still
  hands-desktop status | stop
  hands-desktop settings              show the settings and their file; only the user edits it

Settings, read at every start:
  consent            "ask" (default) | "never": no question in the conversation, on Windows no dialog either
  idle_minutes       30 (default), 0 = the connection lasts until stop
  remember_consent   true (default) | false: GNOME asks at every start

Join steps with --then to run them in one call; the first failure stops the rest:
  hands-desktop click 640 400 --then type "Hello" --then look -

Coordinates are pixels of the full screenshot (logical points of the desktop).
While the system asks for a password, mouse and keyboard commands are refused; only the user enters it.
The connection ends when idle, or from the icon in the top bar (GNOME) or next to the clock (Windows).
"""
import argparse, json, os, sys, time
from hands import ROOT, Error, perform, picture, settings, show_settings, this_system, typed

system = this_system("desktop")

def handle(p, read):
    """One request from the socket: returns the answer and, after stop, the reason to finish."""
    try:
        m, args = json.loads(read())
        if m == "stop":
            return ["ok", "disconnected"], "stop"
        if m not in ("look", "click", "hover", "scroll", "drag", "type", "keys", "wait", "status"):
            raise Error("unknown command")
        if m not in ("look", "wait", "status"):
            p.rest()
            p.refuse_on_password()
        v = getattr(p, m)(*args)
        if m == "look" and (h := p.password_prompt()):
            v += f"\nWARNING, the system wants a password: {h}"
        return ["ok", v], None
    except Exception as e:
        return ["error", str(e)], None


def lock():
    """Held by a daemon from its start until the first request reaches it, so that only one asks for consent.
    Returns the open file, or None when another process holds it. The system releases it when the process ends."""
    system.RT.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = open(system.RT / "starting.lock", "a")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def starting():
    """Is some daemon still waiting for the answer?"""
    if f := lock():
        f.close()
    return not f


def daemon(*options):
    if not (starting_lock := lock()):
        print("ERROR another start is already waiting for consent", flush=True)
        sys.exit(1)
    p = system.Desktop()
    try:
        chosen = settings()
        p.connect(chosen, *options)
    except Exception as e:
        print("ERROR", e, flush=True)
        sys.exit(1)
    def serve_request(read):
        starting_lock.close()  # a request has arrived, so the connection can be found by its socket
        return handle(p, read)
    system.serve(serve_request, chosen["idle_minutes"] * 60 or None)


def send(m, *args):
    d = system.ask(json.dumps([m, args]))
    if not d:
        raise Error("the connection to the desktop has ended")
    st, v = json.loads(d)
    if st != "ok":
        raise Error(v)
    return v


def start(*options):
    try:
        return send("status")
    except Error:
        pass
    # A command can be killed while its daemon still waits for consent: the next start joins it, no second dialog.
    d = None if starting() else system.launch([sys.executable, "-I", str(ROOT / "bin/hands-desktop"), "_daemon", *options])
    while True:
        over = d.poll() is not None if d else not starting()
        try:
            return send("status")
        except Error:
            pass
        if over:
            if not (d and starting()):  # ours gave way to one that started at the same moment
                break
            d = None
        time.sleep(0.2)
    raise Error("could not connect: " + system.LOG.read_text(encoding="utf-8", errors="replace").strip()[-600:])


def look(a):
    if a.file != "-":
        return send("look", os.path.abspath(a.file), a.crop)
    file, *warning = send("look", str(system.RT / "screenshot.png"), a.crop).splitlines()
    return picture(file) if not warning else "\n".join(warning)  # a warning must not get lost behind the picture


def numbers(n):
    def f(t):
        try:
            v = [int(k) for k in t.split(",")]
        except ValueError:
            v = []
        if len(v) != n:
            raise argparse.ArgumentTypeError(f"expected {n} integers separated by commas")
        return v
    return f


def main():
    if sys.argv[1:2] == ["_daemon"]:
        return daemon(*sys.argv[2:])
    if sys.argv[1:] == ["_password"]:
        return print(json.dumps(system.password_prompt()))
    ap = argparse.ArgumentParser(prog="hands-desktop", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    q = sp.add_parser("start"); q.set_defaults(f=lambda a: start(*["remote"] * getattr(a, "remote", False)))
    if hasattr(system, "allow_remote"):  # GNOME asks by itself and remembers the answer
        q.add_argument("--remote", action="store_true", help="the user has just agreed in the conversation")
        q = sp.add_parser("remote"); q.add_argument("allowed", choices=["on", "off"]); q.set_defaults(f=lambda a: system.allow_remote(a.allowed == "on"))
    for n, f in [("stop", lambda: send("stop")), ("status", lambda: send("status"))]:
        sp.add_parser(n).set_defaults(f=lambda a, f=f: f())
    sp.add_parser("settings").set_defaults(f=lambda a: show_settings())
    q = sp.add_parser("look"); q.add_argument("file", nargs="?", default=str(system.RT / "screenshot.png")); q.add_argument("--crop", type=numbers(4)); q.set_defaults(f=look)
    q = sp.add_parser("wait"); q.add_argument("--timeout", type=float, default=3, metavar="SECONDS"); q.set_defaults(f=lambda a: send("wait", a.timeout))
    q = sp.add_parser("click"); q.add_argument("x", type=int); q.add_argument("y", type=int)
    q.add_argument("--double", action="store_true"); q.add_argument("--right", action="store_true"); q.set_defaults(f=lambda a: send("click", a.x, a.y, a.right, a.double))
    q = sp.add_parser("hover"); q.add_argument("x", type=int); q.add_argument("y", type=int); q.set_defaults(f=lambda a: send("hover", a.x, a.y))
    q = sp.add_parser("scroll"); q.add_argument("direction", choices=["up", "down", "left", "right"]); q.add_argument("count", nargs="?", type=int, default=3)
    q.add_argument("--at", type=numbers(2)); q.set_defaults(f=lambda a: send("scroll", a.direction, a.count, a.at))
    q = sp.add_parser("drag"); q.add_argument("a", type=numbers(2), metavar="FROM"); q.add_argument("b", type=numbers(2), metavar="TO"); q.set_defaults(f=lambda a: send("drag", a.a, a.b))
    q = sp.add_parser("type"); q.add_argument("text"); q.add_argument("--enter", action="store_true"); q.set_defaults(f=lambda a: send("type", typed(a) + ("\n" if a.enter else "")))
    q = sp.add_parser("key"); q.add_argument("keys", nargs="+"); q.set_defaults(f=lambda a: send("keys", a.keys))
    perform(ap, sys.argv[1:])
