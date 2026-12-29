"""Shared by both commands: hands/screen.py and hands/desktop.py.

Everything that talks to the operating system lives in a package of its own, for example hands/ubuntu.
"""
import importlib, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = 1280, 800  # the virtual screen


class Error(Exception):
    pass


def this_system(module):
    """The half of a command that belongs to this operating system."""
    if sys.platform != "linux":
        sys.exit("hands: this operating system is not supported yet")
    return importlib.import_module("hands.ubuntu." + module)
