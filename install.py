"""Installs Hands on Windows 11: copies it to ~/.local/share/hands and adds the commands to ~/.local/bin.

  py install.py            both commands; needs no administrator rights
  py install.py --screen   also allows child sessions in Windows, once, as administrator; the command hands needs them

Never overwrites existing files. On Ubuntu use install.sh.
"""
import os, shutil, subprocess, sys
from pathlib import Path

if sys.platform != "win32":
    sys.exit("this is for Windows, use ./install.sh")
if sys.argv[1:] not in ([], ["--screen"]):
    sys.exit(__doc__)
source, home = Path(__file__).resolve().parent, Path.home()
if sys.argv[1:]:
    code = subprocess.run([sys.executable, "-I", str(source / "hands/windows/session.py"), "enable"]).returncode
    if code:
        sys.exit(code)
    print("Child sessions are allowed. To turn them off: py hands\\windows\\session.py disable")
app, bin = home / ".local/share/hands", home / ".local/bin"
commands = "hands", "hands-desktop"
files = [app, *(bin / (c + end) for c in commands for end in ("", ".cmd"))]  # .cmd for cmd and PowerShell, the other for Git Bash
if found := [f for f in files if f.exists()]:
    sys.exit(f"already exists, nothing changed: {found[0]}")
bin.mkdir(parents=True, exist_ok=True)
(app / "bin").mkdir(parents=True)
shutil.copytree(source / "hands", app / "hands", ignore=shutil.ignore_patterns("__pycache__", "ubuntu"))
python = "py -3" if shutil.which("py") else f'"{sys.executable}"'
for c in commands:
    target = app / "bin" / c
    shutil.copy(source / "bin" / c, target)
    (bin / (c + ".cmd")).write_text(f'@{python} -I "{target}" %*\n', encoding="oem")
    # Git Bash would turn a text such as /help into a path.
    (bin / c).write_text(f"#!/bin/sh\nMSYS2_ARG_CONV_EXCL='*' exec {python} -I '{target}' \"$@\"\n", encoding="utf-8", newline="\n")
print("Done. Try: hands --help")
if str(bin).lower() not in (p.rstrip("\\").lower() for p in os.environ["PATH"].split(os.pathsep)):
    print("Add this folder to PATH first:", bin)
