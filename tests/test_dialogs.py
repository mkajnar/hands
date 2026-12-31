"""Dialogs on the separate screen of Windows: the agent has to hear about them, and the keys have to go into them."""
import sys, time, unittest
from common import WINDOWS, OnScreen

APPLICATION = '''
import ctypes, sys, time, tkinter
from tkinter import filedialog, simpledialog
root = tkinter.Tk()
root.title("Dialog test")
root.geometry("500x300+200+200")
said = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
box = lambda text, kind: ctypes.windll.user32.MessageBoxW(int(root.frame(), 16), text, "Question", kind)
def ask(kind):
    if kind == "question":
        said.write(f"question {box('Delete the file?', 4)}\\n")  # 6 is Yes, 7 is No
    elif kind == "two":
        said.write(f"first {box('First', 0)}\\n")
        said.write(f"second {box('Second', 1)}\\n")
    elif kind == "own":
        said.write(f"own {simpledialog.askstring('Name', 'What is your name?', parent=root)}\\n")
    elif kind == "save":
        said.write(f"save {filedialog.asksaveasfilename(parent=root, initialdir=sys.argv[2])}\\n")
root.bind("<F2>", lambda e: ask("question"))
root.bind("<F3>", lambda e: ask("two"))
root.bind("<F5>", lambda e: ask("own"))
root.bind("<F6>", lambda e: ask("save"))
root.bind("<F7>", lambda e: root.after(1500, ask, "question"))
root.bind("<F8>", lambda e: time.sleep(9))
root.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
menu = tkinter.Menu(root, tearoff=False)
menu.add_command(label="Only a menu")
root.bind("<Key>", lambda e: said.write(f"key {e.keysym}\\n"))
root.mainloop()
'''


@unittest.skipUnless(WINDOWS, "dialogs are recognised only on Windows")
class Dialogs(OnScreen):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        program = cls.tmp / "dialogs.py"
        program.write_text(APPLICATION, encoding="utf-8")
        cls.said = cls.tmp / "said.txt"
        cls.said.touch()
        cls.hands("run", sys.executable.replace("python.exe", "pythonw.exe"), program, cls.said, cls.tmp)
        cls.addClassCleanup(cls.hands, "key", "alt+f4")

    def setUp(self):
        self.said.write_text("", encoding="utf-8")

    def heard(self, text):
        self.wait(lambda: text in self.said.read_text(encoding="utf-8").splitlines(), text, 5)

    def test_question_is_announced_and_answered_by_name(self):
        out = self.hands("key", "f2")
        self.assertIn("dialog 'Question': Delete the file?", out)
        self.assertRegex(out, r"buttons: \w+, \w+")
        self.assertIn("dialog 'Question'", self.hands("status"))
        no = out.split("buttons: ")[1].split(", ")[1].strip()  # the names are in the language of Windows
        self.assertNotIn("dialog", self.hands("click", no))
        self.heard("question 7")

    def test_one_dialog_after_another(self):
        self.assertIn("First", self.hands("key", "f3"))
        self.assertIn("Second", self.hands("key", "enter"))
        self.assertNotIn("dialog", self.hands("key", "esc"))
        self.heard("first 1")
        self.heard("second 2")

    def test_dialog_that_comes_later_gets_the_keys(self):
        self.assertNotIn("dialog", self.hands("key", "f7"))
        self.wait(lambda: "dialog 'Question'" in self.hands("status"), "the dialog", 5)
        before = self.said.read_text(encoding="utf-8").count("key")
        self.hands("key", "esc", "enter")  # a question with Yes and No ignores Escape; Enter is Yes
        self.heard("question 6")
        self.assertEqual(self.said.read_text(encoding="utf-8").count("key"), before, "the window under the dialog got a key")

    def test_unexpected_dialog_is_not_confirmed(self):
        self.hands("key", "f7")
        time.sleep(2)
        self.assertIn("nothing was typed", refused := self.hands("key", "enter", ok=False))
        self.assertIn("Delete the file?", refused)
        self.hands("key", "enter")  # now the agent knows
        self.heard("question 6")

    def test_dialog_made_by_the_application(self):
        self.assertIn("dialog 'Name'", self.hands("key", "f5"))
        self.assertNotIn("dialog", self.hands("type", "Žofie", "--enter"))
        self.heard("own Žofie")

    def test_menu_is_not_a_dialog(self):
        self.assertNotIn("dialog", self.hands("click", "400,400", "--right"))
        self.assertNotIn("dialog", self.hands("key", "esc"))

    def test_frozen_application(self):
        self.hands("key", "f8")
        self.wait(lambda: "is not responding" in self.hands("status"), "Windows to notice", 9)  # it takes 5 s
        for command in (("key", "a"), ("type", "a"), ("click", "400,400")):
            self.assertIn("nothing was sent", self.hands(*command, ok=False))
        self.wait(lambda: "is not responding" not in self.hands("status"), "the application to recover", 9)
        self.hands("key", "b")
        self.heard("key b")
        self.assertNotIn("key a", self.said.read_text(encoding="utf-8"))

    def test_saving_a_file(self):
        self.hands("key", "f6")
        out = self.wait(lambda: s if "buttons" in (s := self.hands("status")) else "", "the dialog", 8)
        self.assertNotIn("said", out, "the names of the user's files do not belong in the output")
        self.hands("type", str(self.tmp / "příloha.txt"), "--enter")
        self.heard(f"save {(self.tmp / 'příloha.txt').as_posix()}")


PAGE = """<!doctype html><meta charset=utf-8><title>start</title>
<button onclick="setTimeout(() => { alert('Hello from the page'); document.title = 'alerted' }, 50)">Alert</button>
<button onclick="setTimeout(() => { document.title = 'confirmed ' + confirm('Really?') }, 50)">Confirm</button>
<button onclick="setTimeout(() => { document.title = 'prompted ' + prompt('Your name') }, 50)">Prompt</button>
<label>Upload <input type=file onchange="document.title = 'file ' + this.files[0].name"></label>"""


@unittest.skipUnless(WINDOWS, "dialogs are recognised only on Windows")
class WebDialogs(OnScreen):
    def announced(self, text):
        self.wait(lambda: text in self.hands("status"), text, 5)

    def test_dialogs_of_a_page(self):
        page, d = self.tmp / "page.html", self.tmp / "profile"
        page.write_text(PAGE, encoding="utf-8")
        self.hands("run", "chrome", f"--user-data-dir={d}", "--no-first-run", "--no-default-browser-check", "--disable-sync",
                   "--force-renderer-accessibility", "--window-size=1200,800", page.as_uri())
        self.addCleanup(self.hands, "key", "alt+f4")
        self.wait(lambda: self.places("Confirm"), "the page", 15)
        for button, answer, title in (("Alert", ["enter"], "alerted"), ("Confirm", ["esc"], "confirmed false"),
                                      ("Confirm", ["enter"], "confirmed true")):
            self.hands("click", button)
            self.announced({"Alert": "Hello from the page", "Confirm": "Really?"}[button])
            self.hands("key", *answer)
            self.wait(lambda: title in self.hands("status"), title, 5)
        self.hands("click", "Prompt")
        self.announced("Your name")
        self.assertNotIn("dialog", self.hands("type", "Žofie", "--enter"))
        self.wait(lambda: "prompted Žofie" in self.hands("status"), "the answer", 5)


if __name__ == "__main__":
    unittest.main()
