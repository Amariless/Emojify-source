"""Entry point of the self-contained builds (PyInstaller): Windows, and Linux's bundle/."""

import os
import sys

if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
    # The bootloader points LD_LIBRARY_PATH at our bundled libraries; the system programs we
    # start (kreadconfig6, busctl, the browser...) must get their own.
    orig = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if orig is None:
        os.environ.pop("LD_LIBRARY_PATH", None)
    else:
        os.environ["LD_LIBRARY_PATH"] = orig

from emojify.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
