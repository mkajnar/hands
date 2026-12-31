"""Installs hands-desktop on Windows 11: copies it to ~/.local/share/hands and adds the command to ~/.local/bin.

  py install.py

Needs no administrator rights and never overwrites existing files. On Ubuntu use install.sh.
"""
import os, shutil, sys
from pathlib import Path

if sys.platform != "win32":
    sys.exit("this is for Windows, use ./install.sh")
source, home = Path(__file__).resolve().parent, Path.home()
app, bin = home / ".local/share/hands", home / ".local/bin"
command, script = bin / "hands-desktop.cmd", bin / "hands-desktop"  # for cmd and PowerShell, for Git Bash
for f in (app, command, script):
    if f.exists():
        sys.exit(f"already exists, nothing changed: {f}")
bin.mkdir(parents=True, exist_ok=True)
(app / "bin").mkdir(parents=True)
shutil.copy(source / "bin/hands-desktop", app / "bin")
shutil.copytree(source / "hands", app / "hands", ignore=shutil.ignore_patterns("__pycache__", "ubuntu"))
target = app / "bin/hands-desktop"
python = "py -3" if shutil.which("py") else f'"{sys.executable}"'
command.write_text(f'@{python} -I "{target}" %*\n', encoding="oem")
# Git Bash would turn a text such as /help into a path.
script.write_text(f"#!/bin/sh\nMSYS2_ARG_CONV_EXCL='*' exec {python} -I '{target}' \"$@\"\n", encoding="utf-8", newline="\n")
print("Done. Try: hands-desktop --help")
if str(bin).lower() not in (p.rstrip("\\").lower() for p in os.environ["PATH"].split(os.pathsep)):
    print("Add this folder to PATH first:", bin)
