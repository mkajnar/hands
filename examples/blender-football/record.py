"""Record the screen it runs on with ffmpeg until the file STOP appears: record.py VIDEO STOP. Started by demo.py."""
import subprocess, sys, time
from pathlib import Path

video, stop = sys.argv[1], Path(sys.argv[2])
# Windows Graphics Capture: ddagrab does not work in a child session and gdigrab gets half of the frames.
source = "gfxcapture=monitor_idx=0:max_framerate=60:capture_cursor=1,hwdownload,format=bgra"
start = Path(str(stop) + ".start")
end = time.time() + 60
while not start.exists():
    if time.time() > end:
        sys.exit("nobody wants the recording")
    time.sleep(.02)
with open(video + ".log", "wb") as log:
    p = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", source, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                          "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", "60", "-movflags", "+faststart", video],
                         stdin=subprocess.PIPE, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
    end = time.time() + 300
    while p.poll() is None and not stop.exists() and time.time() < end:
        time.sleep(.05)
    if p.poll() is None:
        p.communicate(b"q", timeout=120)
