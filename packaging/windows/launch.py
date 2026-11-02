"""Entry point of the Windows build (PyInstaller)."""

import sys

from emojify.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
