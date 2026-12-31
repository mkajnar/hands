"""A difficult page in Chrome. The truth comes from a server the page reports its state to, not from the tool itself."""
import http.server, json, os, re, threading, time, unittest
from pathlib import Path
from common import WINDOWS, OnScreen

PAGE = (Path(__file__).parent / "page.html").read_bytes()
states, lock = {}, threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path.startswith("/?")
        self.send_response(200 if ok else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE if ok else b"")

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with lock:  # reports sent right after each other can overtake one another
            if d["order"] > states.get(d["test"], {}).get("order", 0):
                states[d["test"]] = d
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


class Chrome(OnScreen):
    session = "test-chrome"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        cls.addClassCleanup(srv.server_close)
        cls.addClassCleanup(srv.shutdown)
        cls.url = f"http://127.0.0.1:{srv.server_port}/?t="
        d, env = cls.home("chrome")
        cls.hands("run", *env, "chrome" if WINDOWS else "google-chrome", f"--user-data-dir={d}/profile", "--no-first-run",
                 "--no-default-browser-check", "--disable-sync", "--password-store=basic", "--disable-features=Translate",
                 "--force-renderer-accessibility", "--window-position=0,0", "--window-size=1280,752" if WINDOWS else "--window-size=1280,800", cls.url + "start")
        if WINDOWS:
            cls.addClassCleanup(cls.hands, "key", "alt+f4")
        cls.wait(lambda: states.get("start"), "Chrome to start", 25)

    def setUp(self):
        self.t = self._testMethodName
        states.pop(self.t, None)
        self.hands("key", "ctrl+l")
        self.hands("type", f"{self.url}{self.t}{getattr(self, 'extra', '')}", "--enter")
        self.wait(lambda: self.s.get("loaded"), "page to load")
        self.wait(lambda: self.places("Test page from hell"), "element tree")

    @property
    def s(self):
        return states.get(self.t, {})

    def expect(self, key, value):
        try:
            self.wait(lambda: self.s.get(key) == value, key, 5)
        except AssertionError:
            self.assertEqual(self.s.get(key), value)
        self.assertEqual(self.s["untrusted"], 0, "the page received synthetic events")

    def scroll_to(self, text, top=110, bottom=560):
        """Scroll the page (outside nested areas) until the element is comfortably visible."""
        for _ in range(40):
            m = [p for p in self.places(text) if top < p[1] < bottom]
            if m:
                return m
            self.hands("scroll", "down", 3, "--at", "1235,500")
        self.fail(f"could not reach {text!r}")

    def test_delayed_autocomplete(self):
        self.hands("click", "Search birds", "--role", "combo box") if any(
            p[2] == "combo box" for p in self.places("Search birds")) else self.hands("click", "Search birds")
        self.hands("type", "žlu")
        self.expect("options", 3)
        self.hands("key", "down", "down", "enter")
        self.expect("bird", "Žluva hajní")

    def test_nested_frames_with_shadow_dom(self):
        self.scroll_to("Confirm in frame")
        self.hands("click", "Secret password", "--role", "entry")
        self.hands("type", "Příšerně tajné §1")
        self.hands("click", "Confirm in frame")
        self.expect("frame", {"text": "Příšerně tajné §1", "trusted": True})

    def test_drag_and_drop_board(self):
        self.scroll_to("Task B")
        self.hands("drag", "Task B", "Column Done")
        self.expect("board", {"waiting": ["Task A"], "done": ["Task B"]})

    def test_virtual_grid(self):
        self.scroll_to("Record grid")
        for _ in range(12):
            if any(p[2] == "button" for p in self.places("Record 00150")):
                break
            # A row is 28 px and a wheel click 100 px: work out how far to go.
            visible = [int(p[3][-5:]) for p in self.places("Record 0") if p[2] == "button"]
            missing = 150 - sum(visible) // len(visible)
            self.hands("scroll", "down" if missing > 0 else "up", max(1, abs(missing) * 28 // 100), "--at", "Record grid")
        row = [p for p in self.places("Record 00150") if p[2] == "button"]
        self.assertTrue(row, "row 150 did not appear")
        self.hands("click", "Record 00150")
        self.expect("record", 150)

    def test_identical_buttons_are_not_guessed(self):
        self.scroll_to("Gamma")
        self.assertIn("several matches", self.hands("click", "Delete", ok=False))
        self.assertNotIn("people", self.s)
        tl = sorted({(y, x) for x, y, role, _ in self.places("Delete") if role == "button"})
        self.assertEqual(len(tl), 3)
        self.hands("click", tl[1][1], tl[1][0])
        self.expect("people", ["Alpha", "Gamma"])

    def test_drawing_on_canvas(self):
        x, y, *_ = self.scroll_to("Drawing canvas", bottom=600)[0]
        a, b, c = f"{x-200},{y+100}", f"{x+200},{y+100}", f"{x},{y-100}"
        for z, do in ((a, b), (b, c), (c, a)):
            self.hands("drag", z, do)
        self.wait(lambda: self.s.get("canvas", {}).get("strokes") == 3, "three strokes", 5)
        # The triangle is about 966 px around and the line is 4 px wide.
        self.assertAlmostEqual(self.s["canvas"]["ink"], 966 * 4, delta=150)

    def test_editor_and_bold_text(self):
        x, y, *_ = self.scroll_to("Text editor")[0]
        self.hands("click", x, y)
        self.hands("type", "Tlustoučký kocour")
        self.hands("key", "home", "ctrl+shift+right", "ctrl+b")
        self.wait(lambda: "<b>" in self.s.get("editor", ""), "bold text", 5)
        self.assertRegex(self.s["editor"], r"^<b>Tlustoučký ?(&nbsp;)?</b>.*kocour$")

    def test_right_click_and_double_click(self):
        self.scroll_to("Context spot")
        self.hands("click", "Context spot", "--double")
        self.expect("clicks", ["double"])
        self.hands("click", "Context spot", "--right")
        self.wait(lambda: self.places("Archive"), "context menu", 5)
        self.hands("click", "Archive")
        self.expect("menu", "Archive")

    def test_form_with_validation(self):
        self.scroll_to("Submit form", bottom=700)
        self.assertIn("cannot find", self.hands("click", "Submit form", ok=False))  # disabled
        self.hands("click", "E-mail", "--role", "entry")
        self.hands("type", "test@example.com")
        self.hands("key", "tab")
        self.hands("type", "Zl")
        self.hands("click", "I accept the terms", "--role", "check box")
        self.wait(lambda: "disabled" not in self.hands("find", "Submit form"), "enabled button", 5)
        self.hands("click", "Submit form")
        self.expect("form", {"mail": "test@example.com", "region": "Zlínský", "terms": "on"})

    def elements(self):
        """Without the tab: Chrome adds memory usage to its name whenever it likes."""
        return [l for l in self.hands("find").splitlines() if "  page tab " not in l]

    def test_positions_are_valid_right_after_scrolling(self):
        for direction, count in (("down", 7), ("down", 5), ("up", 4), ("down", 9)):
            self.hands("scroll", direction, count, "--at", "1235,500")
            at_once = self.elements()
            time.sleep(1.2)
            self.assertEqual(at_once, self.elements(), "the tool reported stale positions")

    def test_several_steps_in_one_call(self):
        out = self.hands("click", "Search birds", "--role", "combo box", "--then", "type", "žlu", "--then", "wait", "Žluva hajní",
                         "--then", "key", "down", "down", "enter")
        self.assertIn("Žluva hajní", out)
        self.expect("bird", "Žluva hajní")
        # A mistake in any step is found before the first one runs.
        self.assertIn("invalid choice", self.hands("click", "Order now", "--then", "clik", "x", ok=False))
        self.assertEqual(self.s["clicks"], [])
        # A step that fails stops the rest.
        out = self.hands("click", "Order now", "--then", "click", "Nonexistent", "--then", "click", "Order now", ok=False)
        self.assertIn("step 2 of 3", out)
        self.expect("clicks", ["order"])

    def test_waiting(self):
        self.hands("click", "Search birds", "--role", "combo box", "--then", "type", "čáp", "--then", "wait", "Čáp bílý")
        self.assertIn("is not visible after 0.5 s", self.hands("wait", "Nonexistent", "--timeout", 0.5, ok=False))
        self.assertIn("gone", self.hands("wait", "Nonexistent", "--gone"))
        self.assertIn("still", self.hands("wait"))

    @unittest.skipIf(WINDOWS, "compares the colours with another program through X11")
    def test_picture_is_the_whole_output(self):
        import base64, io
        from PIL import Image, ImageGrab
        out = self.hands("hover", "700,300", "--then", "look", "-")
        self.assertRegex(out, r"^data:image/png;base64,[A-Za-z0-9+/=]+\n$")
        with Image.open(io.BytesIO(base64.b64decode(out.split(",")[1]))) as i:
            self.assertEqual((i.size, i.mode), ((1280, 800), "RGB"))
            # An independent program has to see the same colours.
            s = json.loads(next(Path(os.environ["XDG_RUNTIME_DIR"]).glob(f"hands-session-{self.env['HANDS_SESSION']}/state.json")).read_text())
            os.environ["XAUTHORITY"] = s["xauth"]
            self.assertEqual(i.tobytes(), ImageGrab.grab(xdisplay=s["display"]).convert("RGB").tobytes())

    def test_typing_in_many_alphabets(self):
        x, y, *_ = self.scroll_to("Text editor")[0]
        # More different letters than there are spare keys, then Czech again.
        for text in ("Příliš žluťoučký KŮŇ", "Съешь ещё этих мягких французских булок", "Ξεσκεπάζω την ψυχοφθόρα", "漢字かな 😀 €„“", "Ďábelské ÓDY ěščřžýáíéůúťň"):
            self.hands("click", x, y, "--then", "key", "ctrl+a", "delete", "--then", "type", text)
            self.expect("editor", text)

    def test_offscreen_element_is_refused(self):
        self.hands("click", "Submit form", ok=False)
        self.scroll_to("Drawing canvas", bottom=600)
        # The button at the top is scrolled away: the click must not land on the browser toolbar.
        self.hands("click", "Order now", ok=False)
        self.assertEqual(self.s["clicks"], [])


class ChromeModal(Chrome):
    session = "test-modal"
    extra = "&modal=1&late=1"

    def test_modal_dialog_blocks_the_rest(self):
        self.wait(lambda: self.places("Accept all"), "modal dialog", 5)
        self.hands("click", "Order now", ok=False)
        self.hands("click", "Accept all")
        self.expect("consent", True)
        self.wait(lambda: self.places("Order now"), "unblocked page", 5)
        self.hands("click", "Order now")
        self.expect("clicks", ["order"])
        self.wait(lambda: self.places("Latecomer"), "late button", 5)
        self.hands("click", "Latecomer")
        self.expect("clicks", ["order", "late"])


# Do not repeat the inherited tests in the second class.
for _n in [n for n in dir(Chrome) if n.startswith("test_")]:
    setattr(ChromeModal, _n, None)

if __name__ == "__main__":
    unittest.main()
