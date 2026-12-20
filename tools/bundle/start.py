"""Starts Igor's Box in the copies that bring their own Python (AppImage and .exe)."""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
extra = os.path.join(here, "xcb")
if os.path.isdir(extra):  # small libraries Qt needs to open a window that some distros do not have: theirs first, ours if missing
    import ctypes
    with open(os.path.join(extra, "order.txt")) as f:
        for name in f.read().split():
            try:
                ctypes.CDLL(name, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                try:
                    ctypes.CDLL(os.path.join(extra, name), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass

from igorsbox.__main__ import main  # noqa: E402

main()
