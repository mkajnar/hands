#!/usr/bin/python3 -I
"""Run check_desktop.py in a separate GNOME that has no monitor: isolated_gnome.py [SCALE] [CZECH LAYOUT VARIANT]

It has its own D-Bus, PipeWire, home folder and runtime folder, so the real desktop is neither seen nor touched.
Needs, on top of what Hands needs: gir1.2-gcr-4."""
import json, os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

DIR = Path(__file__).resolve().parent
TOOL = str(DIR.parent / "bin/hands-desktop")


def wait(f, what, s=20):
    end = time.monotonic() + s
    while not (v := f()):
        if time.monotonic() > end:
            sys.exit(f"timed out waiting for {what}")
        time.sleep(.1)
    return v


def set_scale(wanted):
    from gi.repository import Gio, GLib
    bus, name = Gio.bus_get_sync(Gio.BusType.SESSION), "org.gnome.Mutter.DisplayConfig"

    def call(method, args=None):
        return bus.call_sync(name, "/org/gnome/Mutter/DisplayConfig", name, method, args, None, 0, 5000, None).unpack()
    serial, monitors, *_ = call("GetCurrentState")
    (connector, *_), modes, _ = monitors[0]
    mode = next(m for m in modes if m[6].get("is-current"))
    scale = min(mode[5], key=lambda s: abs(s - wanted))
    call("ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (
        serial, 1, [(0, 0, scale, 0, True, [(connector, mode[0], {})])], {})))


def consent():
    """Agree in the portal's dialog. Only here: on a real desktop that is up to the user."""
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    Atspi.init()

    def walk(o):
        if o:
            yield o
            for i in range(o.get_child_count()):
                yield from walk(o.get_child_at_index(i))

    def press(role, name=None):
        apps = Atspi.get_desktop(0)
        for i in range(apps.get_child_count()):
            app = apps.get_child_at_index(i)
            for o in walk(app) if app and app.get_name() == "xdg-desktop-portal-gnome" else ():
                if o.get_role_name() == role and name in (None, o.get_name()) and o.get_action_iface() \
                        and Atspi.Action.get_n_actions(o):
                    state = o.get_state_set()
                    on = any(state.contains(k) for k in (Atspi.StateType.CHECKED, Atspi.StateType.PRESSED))
                    return on or Atspi.Action.do_action(o, 0)
    wait(lambda: press("toggle button"), "the list of monitors")  # the first monitor
    press("switch")  # allow remote interaction
    time.sleep(.3)
    press("button", "Share")


def password_dialog():
    """The same kind of dialog as from pkexec, which would need the real system."""
    import gi
    gi.require_version("Gcr", "4")
    from gi.repository import Gcr, GLib
    p, loop = Gcr.SystemPrompt.open(5, None), GLib.MainLoop()
    p.set_message("Test")
    p.password_async(None, lambda *a: loop.quit())
    loop.run()


def main(scale="1.5", variant="qwerty"):
    tmp, processes = Path(tempfile.mkdtemp(prefix="hands-gnome-")), []
    run, home = tmp / "run", tmp / "home"
    run.mkdir(0o700), home.mkdir(0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_RUNTIME_DIR=str(run), LANG="C.UTF-8", HANDS_ISOLATED="1",
               XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="wayland", LIBGL_ALWAYS_SOFTWARE="1", GIO_USE_VFS="local")
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(1))

    def spawn(*cmd, **kw):
        with open(tmp / "log.txt", "ab") as log:
            processes.append(subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, start_new_session=True,
                                              **{"stdout": log, "stderr": log, **kw}))
        return processes[-1]

    def inside(*cmd):
        return subprocess.run(cmd, env=env, stderr=subprocess.DEVNULL, timeout=60).returncode
    try:
        d = spawn("dbus-daemon", "--session", "--nofork", "--print-address", stdout=subprocess.PIPE)
        # GNOME Shell crashes without a system bus, but it must not reach the real one either.
        env["DBUS_SESSION_BUS_ADDRESS"] = env["DBUS_SYSTEM_BUS_ADDRESS"] = d.stdout.readline().decode().strip()
        for key, value in {"org.gnome.desktop.interface toolkit-accessibility": "true",
                           "org.gnome.mutter experimental-features": "['scale-monitor-framebuffer']",
                           "org.gnome.desktop.session idle-delay": "0",
                           "org.gnome.shell welcome-dialog-last-shown-version": "'99'",
                           "org.gnome.desktop.input-sources sources": f"[('xkb', 'cz+{variant}')]"}.items():
            inside("gsettings", "set", *key.split(), value)
        spawn("pipewire")
        wait((run / "pipewire-0").exists, "PipeWire")
        spawn("wireplumber")
        env["WAYLAND_DISPLAY"] = "wayland-hands"
        spawn("gnome-shell", "--headless", "--wayland", "--no-x11", "--wayland-display", "wayland-hands",
              "--virtual-monitor", "3840x2160")
        wait((run / "wayland-hands").exists, "GNOME Shell")
        me = [sys.executable, "-I", "-W", "ignore", __file__]
        wait(lambda: not inside(*me, "_scale", scale), "the monitor")
        start = spawn(TOOL, "start")
        if inside(*me, "_consent") or start.wait(15):
            sys.exit("hands-desktop could not connect:\n" + (tmp / "log.txt").read_text()[-1500:])
        # There is no mouse and keyboard here, the first event only creates them and gets lost.
        inside(TOOL, "hover", "50", "50", "--then", "key", "esc", "--then", "wait")
        return inside(DIR / "check_desktop.py")
    finally:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for p in reversed(processes):
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    pass
            time.sleep(.5)
        subprocess.run(["fusermount3", "-uzq", str(run / "doc")], stderr=subprocess.DEVNULL)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    helper = {"_scale": lambda s: set_scale(float(s)), "_consent": consent, "_dialog": password_dialog}
    sys.exit(helper[sys.argv[1]](*sys.argv[2:]) if sys.argv[1:2] and sys.argv[1] in helper else main(*sys.argv[1:]))
