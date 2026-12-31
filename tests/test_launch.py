"""An application that shows its window long before it is ready, as browsers do. It writes down itself what it received."""
import sys, unittest
from common import WINDOWS, OnScreen

APP = """
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
window, label, entry = Gtk.Window(), Gtk.Label(label="starting"), Gtk.Entry()
window.set_default_size(800, 500)
window.add(label)

def ready():
    window.remove(label)
    window.add(entry)
    entry.show()
    entry.grab_focus()

for i in (1, 2, 3):  # it draws, but with pauses
    GLib.timeout_add(200 * i, label.set_text, "starting" + "." * i)
GLib.timeout_add(800, ready)
entry.connect("activate", lambda e: open(sys.argv[1], "w").write(e.get_text()))
window.show_all()
Gtk.main()
"""
if WINDOWS:
    APP = """
import sys, tkinter
window = tkinter.Tk()
window.geometry("800x500+100+50")
label = tkinter.Label(window, text="starting")
label.pack()
entry = tkinter.Entry(window)

def ready():
    label.destroy()
    entry.pack()
    entry.focus_force()

def done(e):
    open(sys.argv[1], "w", encoding="utf-8").write(entry.get())
    window.destroy()

for i in (1, 2, 3):
    window.after(200 * i, lambda i=i: label.config(text="starting" + "." * i))
window.after(800, ready)
entry.bind("<Return>", done)
window.mainloop()
"""


class Launch(OnScreen):
    session = "test-launch"

    def test_typing_right_after_launch(self):
        received = self.tmp / "received"
        self.hands("run", sys.executable if WINDOWS else "python3", "-c", APP, received, "--then", "type", "příliš brzy?", "--enter")
        self.wait(received.exists, "the text", 5)
        self.assertEqual(received.read_text(encoding="utf-8"), "příliš brzy?")


if __name__ == "__main__":
    unittest.main()
