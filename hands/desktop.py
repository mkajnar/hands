"""hands-desktop - control the REAL GNOME desktop through the system portal, with the user's consent.

  hands-desktop start                 ask for consent and connect
  hands-desktop look [FILE.png] [--crop X,Y,W,H]   screenshot; a crop has full resolution
  hands-desktop click X Y             (--double, --right)
  hands-desktop hover X Y
  hands-desktop scroll DIRECTION [N] [--at X,Y]
  hands-desktop drag X,Y X,Y
  hands-desktop type TEXT [--enter]
  hands-desktop key ctrl+s [...]
  hands-desktop status | stop

Coordinates are pixels of the full screenshot (logical points of the desktop).
While the system asks for a password, mouse and keyboard commands are refused; only the user enters it.
The connection ends after 30 idle minutes, or from the sharing icon in the top bar.
"""
import argparse, json, os, sys, time
from hands import ROOT, Error, this_system

system = this_system("desktop")
IDLE = 30 * 60


def handle(p, read):
    """One request from the socket: returns the answer and, after stop, the reason to finish."""
    try:
        m, args = json.loads(read())
        if m == "stop":
            return ["ok", "disconnected"], "stop"
        if m not in ("look", "click", "hover", "scroll", "drag", "type", "keys", "status"):
            raise Error("unknown command")
        if m not in ("look", "status"):
            p.refuse_on_password()
        v = getattr(p, m)(*args)
        if m == "look" and (h := p.password_prompt()):
            v += f"\nWARNING, the system wants a password: {h}"
        return ["ok", v], None
    except Exception as e:
        return ["error", str(e)], None


def daemon():
    p = system.Desktop()
    try:
        p.connect()
    except Exception as e:
        print("ERROR", e, flush=True)
        sys.exit(1)
    system.serve(lambda read: handle(p, read), IDLE)


def send(m, *args):
    d = system.ask(json.dumps([m, args]))
    if not d:
        raise Error("the connection to the desktop has ended")
    st, v = json.loads(d)
    if st != "ok":
        raise Error(v)
    return v


def start():
    try:
        return send("status")
    except Error:
        pass
    d = system.launch([sys.executable, "-I", str(ROOT / "bin/hands-desktop"), "_daemon"])
    while d.poll() is None:
        try:
            return send("status")
        except Error:
            pass
        time.sleep(0.2)
    raise Error("could not connect: " + system.LOG.read_text().strip()[-600:])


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
    if sys.argv[1:] == ["_daemon"]:
        return daemon()
    if sys.argv[1:] == ["_password"]:
        return print(json.dumps(system.password_prompt()))
    ap = argparse.ArgumentParser(prog="hands-desktop", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    for n in ("start", "stop", "status"):
        sp.add_parser(n)
    q = sp.add_parser("look"); q.add_argument("file", nargs="?", default=str(system.RT / "screenshot.png")); q.add_argument("--crop", type=numbers(4))
    q = sp.add_parser("click"); q.add_argument("x", type=int); q.add_argument("y", type=int)
    q.add_argument("--double", action="store_true"); q.add_argument("--right", action="store_true")
    q = sp.add_parser("hover"); q.add_argument("x", type=int); q.add_argument("y", type=int)
    q = sp.add_parser("scroll"); q.add_argument("direction", choices=["up", "down", "left", "right"]); q.add_argument("count", nargs="?", type=int, default=3); q.add_argument("--at", type=numbers(2))
    q = sp.add_parser("drag"); q.add_argument("a", type=numbers(2), metavar="FROM"); q.add_argument("b", type=numbers(2), metavar="TO")
    q = sp.add_parser("type"); q.add_argument("text"); q.add_argument("--enter", action="store_true")
    q = sp.add_parser("key"); q.add_argument("keys", nargs="+")
    a = ap.parse_args()
    try:
        v = {"start": start, "stop": lambda: send("stop"), "status": lambda: send("status"),
             "look": lambda: send("look", os.path.abspath(a.file), a.crop),
             "click": lambda: send("click", a.x, a.y, a.right, a.double),
             "hover": lambda: send("hover", a.x, a.y),
             "scroll": lambda: send("scroll", a.direction, a.count, a.at),
             "drag": lambda: send("drag", a.a, a.b),
             "type": lambda: send("type", a.text + ("\n" if a.enter else "")),
             "key": lambda: send("keys", a.keys)}[a.cmd]()
        print(v or "done")
    except Error as e:
        sys.exit(f"hands-desktop: {e}")
