"""Entry point of the Windows build (PyInstaller)."""

import sys

from emojify.cli import main

if __name__ == "__main__":
    sys.exit(main())
