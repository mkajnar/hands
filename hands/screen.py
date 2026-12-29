"""hands - control applications on a separate virtual screen.

  hands start                     start the virtual screen
  hands run COMMAND [ARG...]      launch an application on it
  hands look [FILE.png]           save a screenshot and print its path
  hands find [TEXT] [--all]       list elements by name (centre x,y; ~ means approximate)
  hands click NAME | X Y          click (--double, --right, --role ROLE)
  hands scroll DIRECTION [N]      mouse wheel: up, down, left, right (--at PLACE)
  hands hover PLACE               only move the pointer
  hands drag FROM TO              drag with the mouse; PLACE is an element name or x,y
  hands type TEXT [--enter]       type text into the focused field
  hands key ctrl+s [...]          press a key or a shortcut
  hands status | hands stop       show state, clean up

Set HANDS_SESSION=name to open another, independent screen.
Never touches the real desktop. Applications can still see your files and network: this is not a sandbox.
"""
import argparse, sys, time
from hands import H, W, Error, this_system

system = this_system("screen")


# ---------- eyes ----------
CLICKABLE = {"button", "push button", "toggle button", "menu item", "check menu item", "radio menu item", "check box",
             "radio button", "link", "list item", "page tab", "switch", "combo box", "entry", "text"}


def ancestors(p):
    while p["parent"]:
        p = p["parent"]
        yield p


def click_target(p):
    """A label inside a button or a menu item means a click on that button or item."""
    for q in [p, *ancestors(p)][:4]:
        if q["action"] or q["role"] in CLICKABLE:
            return q
    return p


def centre(p):
    x, y = p["x"] + p["w"] // 2, p["y"] + p["h"] // 2
    return (x, y) if p["w"] > 0 and p["h"] > 0 and 0 <= x < W and 0 <= y < H else None


def describe(p):
    c = centre(p)
    t = p["name"] or p["text"]
    extra = f"  text={p['text']!r}" if p["text"] and p["text"] != t else ""
    return (f"{('~' if p['gtk4'] else '') + '%d,%d' % c if c else 'offscreen':>9}  {p['role']:<14} {t!r}{extra}"
            f"{'' if p['enabled'] else '  (disabled)'}")


def c_find(a):
    q = (a.text or "").casefold()
    found = [p for p in system.elements(system.load()) if q in p["name"].casefold() or q in p["text"].casefold()]
    if not a.all:
        found = [p for p in found if p["name"] or p["text"]]
    for p in found:
        print(describe(p))
    if not found:
        raise Error("nothing like that is visible")


def find_target(s, name, role=None):
    """Exactly one element by name; when there are more, it does not guess."""
    q = name.casefold()
    cand = [p for p in system.elements(s) if centre(p) and p["enabled"] and (not role or p["role"] == role)]
    match = [p for p in cand if p["name"].casefold() == q] or [p for p in cand if q in p["name"].casefold()]
    # A real control wins over a label with the same words elsewhere.
    match = [p for p in match if p["action"] or p["role"] in CLICKABLE] or match
    # Nested matches (a button and its label) are one place: keep the deepest clickable one.
    targets = []
    for p in map(click_target, match):
        if not any(p is c for c in targets):
            targets.append(p)
    targets = [c for c in targets if not any(c is q for d in targets for q in ancestors(d))]
    if not targets:
        raise Error(f"cannot find {name!r}, try: hands find")
    if len(targets) > 1:
        raise Error("several matches, choose by coordinates:\n" + "\n".join(map(describe, targets)))
    if not centre(targets[0]):
        raise Error("the element is off the screen: " + describe(targets[0]).strip())
    return targets[0]


def exact_centre(p):
    """GTK4 reports positions that can be tens of pixels off, so the mouse could hit something else."""
    if p["gtk4"]:
        raise Error("this application (GTK4) does not know exact positions, use coordinates from: hands look")
    return centre(p)


def place(s, text):
    """'x,y' or an element name -> coordinates."""
    c = text.split(",")
    if len(c) == 2 and all(k.strip().isdigit() for k in c):
        x, y = map(int, c)
        if not (x < W and y < H):
            raise Error(f"coordinates {text} are outside the {W}x{H} screen")
        return x, y
    return exact_centre(find_target(s, text))


# ---------- hands ----------
def c_click(a):
    s = system.load()
    if len(a.target) == 2 and all(c.isdigit() for c in a.target):
        a.target = [",".join(a.target)]
    target = " ".join(a.target)
    if target.replace(",", "").isdigit() and target.count(",") == 1 and len(target) > 2:
        (x, y), what = place(s, target), target
    else:
        p = find_target(s, target, a.role)
        what = describe(p).strip()
        if p["gtk4"] and p["action"] and not (a.right or a.double):
            if not p["action"]():
                raise Error("the application refused the action: " + what)
            time.sleep(0.4)  # a GTK button acts after 250 ms; the next command must not overtake it
            print("clicked (by action):", what)
            return
        x, y = exact_centre(p)
    system.Input(s).click(x, y, 3 if a.right else 1, 2 if a.double else 1)
    print("clicked:", what)


def c_scroll(a):
    s = system.load()
    if not 1 <= a.count <= 200:
        raise Error("the number of wheel clicks must be 1 to 200")
    point = place(s, a.at) if a.at else None
    x = system.Input(s)
    if not point:
        windows = x.windows()
        if not windows:
            raise Error("no window is open")
        _, ox, oy, w, h, _ = windows[-1]
        point = min(max(ox + w // 2, 0), W - 1), min(max(oy + h // 2, 0), H - 1)
    x.wheel(*point, a.direction, a.count)
    system.settle(s)
    print(f"scrolled {a.direction} by {a.count} at {point[0]},{point[1]}")


def c_hover(a):
    s = system.load()
    x, y = place(s, a.place)
    m = system.Input(s)
    m.move(max(x - 3, 0), y)  # two moves, so the application gets an event even if the pointer is already there
    m.move(x, y)
    m.sync(0.1)
    print(f"pointer at {x},{y}")


def c_drag(a):
    s = system.load()
    src, dst = place(s, a.source), place(s, a.target)
    system.Input(s).drag(src, dst)
    print("dragged %d,%d -> %d,%d" % (src + dst))


def c_type(a):
    system.Input(system.load()).type(a.text + ("\n" if a.enter else ""))
    print("characters typed:", len(a.text))


def c_key(a):
    x = system.Input(system.load())
    for k in a.keys:
        x.shortcut(k)
    print("pressed:", " ".join(a.keys))


def main():
    ap = argparse.ArgumentParser(prog="hands", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    for n, f in [("start", system.start), ("stop", system.stop), ("status", system.status)]:
        sp.add_parser(n).set_defaults(f=lambda a, f=f: f())
    p = sp.add_parser("run"); p.add_argument("command", nargs=argparse.REMAINDER); p.set_defaults(f=lambda a: system.run(a.command))
    p = sp.add_parser("look"); p.add_argument("file", nargs="?"); p.set_defaults(f=lambda a: system.look(a.file))
    p = sp.add_parser("find"); p.add_argument("text", nargs="?"); p.add_argument("--all", action="store_true"); p.set_defaults(f=c_find)
    p = sp.add_parser("click"); p.add_argument("target", nargs="+"); p.add_argument("--role")
    p.add_argument("--double", action="store_true"); p.add_argument("--right", action="store_true"); p.set_defaults(f=c_click)
    p = sp.add_parser("scroll"); p.add_argument("direction", choices=["up", "down", "left", "right"]); p.add_argument("count", nargs="?", type=int, default=3)
    p.add_argument("--at", metavar="PLACE"); p.set_defaults(f=c_scroll)
    p = sp.add_parser("hover"); p.add_argument("place"); p.set_defaults(f=c_hover)
    p = sp.add_parser("drag"); p.add_argument("source"); p.add_argument("target"); p.set_defaults(f=c_drag)
    p = sp.add_parser("type"); p.add_argument("text"); p.add_argument("--enter", action="store_true"); p.set_defaults(f=c_type)
    p = sp.add_parser("key"); p.add_argument("keys", nargs="+"); p.set_defaults(f=c_key)
    a = ap.parse_args()
    if a.cmd == "run" and not a.command:
        ap.error("missing command")
    try:
        a.f(a)
    except Error as e:
        sys.exit(f"hands: {e}")
