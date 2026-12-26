#!/usr/bin/python3 -I
"""Full-screen test window: prints the events that really reached it. Closes by itself."""
import json, sys, gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk


def log(*a):
    print(json.dumps(a, ensure_ascii=False), flush=True)


def start(app):
    w = Gtk.ApplicationWindow(application=app, title="hands-desktop check")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    v.append(Gtk.Label(label="hands-desktop is being tested, please do not move the mouse. This window closes by itself.",
                       margin_top=40, margin_bottom=20))
    t = Gtk.TextView(vexpand=True, left_margin=60)
    v.append(t)
    w.set_child(v)
    t.get_buffer().connect("changed", lambda b: log("text", b.get_property("text")))
    w.connect("notify::is-active", lambda *_: log("active", w.is_active()))
    phase = Gtk.PropagationPhase.CAPTURE
    for button in (1, 3):
        g = Gtk.GestureClick(button=button, propagation_phase=phase)
        g.connect("pressed", lambda g, n, x, y, b=button: log("press", b, n, round(x), round(y)))
        w.add_controller(g)
    d = Gtk.GestureDrag(propagation_phase=phase)

    def released(g, dx, dy):
        _, x, y = g.get_start_point()
        log("release", 1, round(x + dx), round(y + dy))
    d.connect("drag-end", released)
    w.add_controller(d)
    s = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES, propagation_phase=phase)
    s.connect("scroll", lambda c, dx, dy: log("wheel", dx, dy))
    w.add_controller(s)
    k = Gtk.EventControllerKey(propagation_phase=phase)
    k.connect("key-pressed", lambda c, kv, kc, st: log("key", Gdk.keyval_name(kv), bool(st & Gdk.ModifierType.CONTROL_MASK)))
    w.add_controller(k)
    w.fullscreen()
    w.present()
    t.grab_focus()
    GLib.timeout_add_seconds(int(sys.argv[1]) if len(sys.argv) > 1 else 40, app.quit)


app = Gtk.Application(application_id="org.example.HandsCheck", flags=0)
app.connect("activate", start)
app.run([])
