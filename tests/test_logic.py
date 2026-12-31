"""Logic that needs no screen: settings, chains of steps, consent and the daemon. Nothing here connects or asks the user.
"""
import argparse, contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hands
from hands import desktop, screen
from hands import Error

LINUX = sys.platform == "linux"


class Temporary(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)
        return value


class Settings(Temporary):
    def setUp(self):
        super().setUp()
        self.file = self.patch(hands, "SETTINGS", self.tmp / "settings.json")

    def write(self, content, encoding="utf-8"):
        self.file.write_text(content, encoding=encoding)

    def test_defaults_without_a_file(self):
        self.assertEqual(hands.settings(), {"consent": "ask", "idle_minutes": 30, "remember_consent": True})

    def test_the_rest_stays_at_its_default(self):
        self.write('{"consent": "never"}', "utf-8-sig")  # Notepad adds a BOM
        self.assertEqual((hands.settings()["consent"], hands.settings()["idle_minutes"]), ("never", 30))

    def test_anything_unclear_is_an_error_never_a_looser_setting(self):
        for content in ("{", "[]", '{"consnet": "never"}', '{"consent": "Never"}', '{"consent": false}',
                        '{"idle_minutes": -1}', '{"idle_minutes": "0"}', '{"idle_minutes": true}', '{"remember_consent": 1}'):
            with self.subTest(content):
                self.write(content)
                self.assertRaises(Error, hands.settings)

    def test_show_creates_the_file_and_keeps_an_existing_one(self):
        hands.show_settings()
        self.assertEqual(json.loads(self.file.read_text())["consent"], "ask")
        self.write('{"idle_minutes": 0}')
        self.assertIn("idle_minutes: 0", hands.show_settings())
        self.assertEqual(self.file.read_text(), '{"idle_minutes": 0}')


class Chain(unittest.TestCase):
    def setUp(self):
        self.done = []
        self.ap = argparse.ArgumentParser(prog="test")
        sp = self.ap.add_subparsers(dest="cmd", required=True)
        p = sp.add_parser("say"); p.add_argument("word"); p.set_defaults(f=lambda a: self.done.append(a.word) or a.word)
        p = sp.add_parser("look"); p.add_argument("file", nargs="?"); p.set_defaults(f=lambda a: "data:picture")

        def fail(a):
            raise Error("no")
        sp.add_parser("fail").set_defaults(f=fail)

    def run_chain(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            hands.perform(self.ap, list(argv))
        return out.getvalue()

    def test_a_picture_is_the_whole_output(self):
        self.assertEqual(self.run_chain("say", "a", "--then", "look", "-"), "data:picture\n")

    def test_a_failure_skips_the_rest(self):
        with self.assertRaises(SystemExit):
            self.run_chain("say", "a", "--then", "fail", "--then", "say", "b")
        self.assertEqual(self.done, ["a"])

    def test_nothing_runs_when_any_step_is_wrong(self):
        for argv in (("say", "a", "--then", "nonsense"), ("say", "a", "--then", "look", "-", "--then", "say", "b")):
            with self.subTest(argv), self.assertRaises(SystemExit):
                self.run_chain(*argv)
        self.assertEqual(self.done, [])


class Requests(unittest.TestCase):
    """What the daemon of hands-desktop does with a request."""

    def setUp(self):
        self.p = mock.Mock()
        self.p.password_prompt.return_value = None

    def request(self, *request):
        return desktop.handle(self.p, lambda: json.dumps(list(request)))

    def test_input_is_refused_on_a_password(self):
        self.p.refuse_on_password.side_effect = Error("STOP")
        for name in ("click", "hover", "scroll", "drag", "type", "keys"):
            with self.subTest(name):
                self.assertEqual(self.request(name, [])[0], ["error", "STOP"])
                getattr(self.p, name).assert_not_called()

    def test_a_picture_warns_about_the_password(self):
        self.p.look.return_value, self.p.password_prompt.return_value = "a.png", "sudo"
        self.assertIn("WARNING", self.request("look", ["a.png", None])[0][1])

    def test_only_known_commands(self):
        for request in (["connect", []], ["__init__", []], ["finish", []]):
            with self.subTest(request):
                self.assertEqual(self.request(*request)[0][0], "error")
        self.assertEqual(desktop.handle(self.p, lambda: "")[0][0], "error")

    def test_stop_ends_the_daemon(self):
        self.assertEqual(self.request("stop", []), (["ok", "disconnected"], "stop"))


class Start(Temporary):
    def setUp(self):
        super().setUp()
        self.system = self.patch(desktop, "system", mock.Mock(RT=self.tmp))

    def test_a_running_connection_is_reused(self):
        self.patch(desktop, "send", mock.Mock(return_value="connected"))
        self.assertEqual(desktop.start(), "connected")
        self.system.launch.assert_not_called()

    def test_a_start_joins_the_one_that_is_waiting(self):
        waiting = desktop.lock()  # a daemon whose command was killed still waits for the answer
        self.addCleanup(waiting.close)
        self.patch(desktop, "send", mock.Mock(side_effect=[Error("not yet"), Error("not yet"), "connected"]))
        self.patch(desktop.time, "sleep", mock.Mock())
        self.assertEqual(desktop.start(), "connected")
        self.system.launch.assert_not_called()

    def test_a_declined_consent_does_not_ask_again(self):
        waiting = desktop.lock()
        self.system.LOG.read_text.return_value = "ERROR the user declined the request"
        self.patch(desktop, "send", mock.Mock(side_effect=Error("not connected")))
        self.patch(desktop.time, "sleep", lambda s: waiting.close())
        self.assertRaisesRegex(Error, "declined", desktop.start)
        self.system.launch.assert_not_called()

    def test_a_second_daemon_gives_way_before_asking(self):
        waiting = desktop.lock()
        self.addCleanup(waiting.close)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            desktop.daemon()
        self.system.Desktop.assert_not_called()


@unittest.skipUnless(LINUX, "the Ubuntu daemon")
class Daemon(Temporary):
    def test_an_older_daemon_leaves_the_newer_socket(self):
        import socket
        from hands.ubuntu import desktop as ubuntu
        sock = self.patch(ubuntu, "SOCK", self.tmp / "sock")
        older, newer = socket.socket(socket.AF_UNIX), socket.socket(socket.AF_UNIX)
        self.addCleanup(older.close), self.addCleanup(newer.close)
        older.bind(str(sock))
        self.patch(ubuntu, "bound", sock.stat().st_ino)
        sock.unlink()  # what the newer daemon does before it binds
        newer.bind(str(sock))
        with mock.patch("os._exit"), contextlib.redirect_stdout(io.StringIO()):
            ubuntu.finish("idle")
        self.assertTrue(sock.exists())

    def test_a_daemon_removes_its_own_socket(self):
        from hands.ubuntu import desktop as ubuntu
        sock = self.patch(ubuntu, "SOCK", self.tmp / "sock")
        sock.touch()
        self.patch(ubuntu, "bound", sock.stat().st_ino)
        with mock.patch("os._exit"), contextlib.redirect_stdout(io.StringIO()):
            ubuntu.finish("stop")
        self.assertFalse(sock.exists())


@unittest.skipUnless(LINUX, "the virtual screen on Ubuntu")
class VirtualScreen(Temporary):
    def shortcut(self, text):
        from hands.ubuntu.screen import Input, keysym
        x = Input.__new__(Input)  # without a screen
        x.map = {ord("s"): (39, 0), keysym("č"): (200, 0)}  # č has its own key, see CZECH
        x._sym, x.focus, x.press = lambda name: hash(name), mock.Mock(), mock.Mock()
        x.shortcut(text)
        return x.press

    def test_a_shortcut_presses_its_key(self):
        self.assertEqual(self.shortcut("ctrl+s").call_args.args[0], ord("s"))

    def test_an_unknown_key_presses_nothing(self):
        for text in ("hyper+s", "ctrl+q"):
            with self.subTest(text):
                self.assertRaises(Error, self.shortcut, text)

    def test_a_czech_letter_can_be_pressed(self):
        self.shortcut("č")

    def wait_for_nothing(self, timeout):
        """How long 'wait TEXT --timeout N' really waits for a text that never appears, on a pretend clock."""
        clock = [0.0]
        self.patch(screen, "search", mock.Mock(return_value=[]))
        self.patch(screen.time, "monotonic", lambda: clock[0])
        self.patch(screen.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
        with self.assertRaises(Error):
            screen.c_wait(argparse.Namespace(text="x", gone=False, timeout=timeout))
        return clock[0]

    def test_gone_needs_a_text(self):
        self.assertRaises(Error, screen.c_wait, argparse.Namespace(text=None, gone=True, timeout=None))

    def test_wait_keeps_its_timeout(self):
        self.assertAlmostEqual(self.wait_for_nothing(2), 2, delta=0.2)

    def test_wait_with_no_time_gives_up_at_once(self):
        self.assertLess(self.wait_for_nothing(0), 1)


if __name__ == "__main__":
    unittest.main()
