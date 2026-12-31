"""Hands opens Blender on its separate screen and builds a scene with a bouncing football. Windows only.

  py demo.py                    as fast as it goes, about 20 seconds
  py demo.py --slow             slower, for an audience
  py demo.py football.mp4       also record the whole separate screen; needs ffmpeg 8 or newer in PATH

The mouse and the keyboard do the work: delete the default scene, open the Python console, type the steps from steps.py.
"""
import os, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from hands.windows import session  # noqa: E402

HANDS = [sys.executable, "-I", str(HERE.parents[1] / "bin" / "hands")]
PYTHONW = str(Path(sys.executable).with_name("pythonw.exe"))
OUT = Path(os.environ["LOCALAPPDATA"]) / "hands" / "blender-football"
PID, STEP = OUT / "pid", OUT / "step"
SLOW = "--slow" in sys.argv
VIDEO = next((Path(a).resolve() for a in sys.argv[1:] if a.endswith(".mp4")), None)
PLAY = 15  # seconds of the recording with the finished animation, three rounds
hands, started = session.request, time.time()


def pause(seconds):
    time.sleep(seconds if SLOW else 0)


def wait(condition, what, longest=60):
    end = time.time() + longest
    while not condition():
        if time.time() > end:
            sys.exit(f"{what}: nothing after {longest} s")
        time.sleep(.02)


def enter(text, step=None):
    STEP.unlink(missing_ok=True)
    print(f"{time.time() - started:5.1f} s  {text}", flush=True)
    hands("type", text + "\n")
    if step:
        wait(lambda: STEP.exists() and STEP.read_text() == step, step)
        pause(1.5)


def close_previous():
    """Only the Blender from the previous run of this demo."""
    if PID.exists():
        pid = PID.read_text()
        PID.unlink()
        if "blender.exe" in subprocess.run(["tasklist", "/fi", f"PID eq {pid}"], capture_output=True, text=True, errors="replace").stdout:
            subprocess.run(["taskkill", "/f", "/pid", pid], capture_output=True)
            time.sleep(1)
    if "Blender" in subprocess.run([*HANDS, "status"], capture_output=True, encoding="utf-8").stdout:
        sys.exit("another Blender is open on the separate screen, close it first")


def build():
    blender = sorted(Path(os.environ["ProgramFiles"]).glob("Blender Foundation/Blender */blender.exe"))
    if not blender:
        sys.exit("Blender is not installed")
    command = [str(blender[-1]), "--factory-startup", "--window-geometry", "0", "0", "2560", "1392",
               "--python-expr", f"import sys; sys.path.append({str(HERE)!r})", "--", "slow" if SLOW else "fast", str(OUT)]
    # Through pythonw and without a console, otherwise the black window of Blender flashes at the start.
    launch = f"import subprocess; open({str(PID)!r}, 'w').write(str(subprocess.Popen({command!r}, creationflags=0x08000000).pid))"
    hands("run", [PYTHONW, "-c", launch], str(HERE))
    pause(2)
    hands("keys", ["esc"])
    hands("hover", 1000, 700)
    hands("keys", ["a"])
    pause(.5)
    hands("keys", ["delete"])
    pause(.8)
    hands("hover", 1000, 1330)
    hands("keys", ["shift+f4"])  # the timeline becomes a Python console
    hands("drag", (1000, 1271), (1000, 1080))
    hands("hover", 1000, 1250)
    enter("from steps import *")
    pause(1)
    for step in ("ball", "pitch", "goal", "motion", "camera", "save"):
        enter(step + "()", step)
    hands("hover", 1000, 600)
    hands("keys", ["space"])
    print(f"{time.time() - started:5.1f} s  the ball bounces, the space bar stops it; the scene is in {OUT / 'football.blend'}", flush=True)


def main():
    global started
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run([*HANDS, "start"], check=True, stdout=subprocess.DEVNULL)
    close_previous()
    if not VIDEO:
        started = time.time()
        return build()
    log, stop = Path(str(VIDEO) + ".log"), Path(tempfile.mkdtemp()) / "stop"
    log.unlink(missing_ok=True)
    hands("run", [PYTHONW, str(HERE / "record.py"), str(VIDEO), str(stop)], str(HERE))
    Path(str(stop) + ".start").touch()
    try:
        wait(lambda: log.exists() and b"Output #0" in log.read_bytes(), f"recording, see {log}")
        time.sleep(.7)
        started = time.time()
        build()
        time.sleep(PLAY)
    finally:
        stop.touch()
    wait(lambda: b"Lsize" in log.read_bytes(), f"saving the video, see {log}", 120)
    print("video:", VIDEO)


main()
