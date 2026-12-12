"""Frozen-mode entry point for the PyInstaller build of the backend.

Runs the normal CLI (``dtu02405 import|serve|check ...``), so the bundled
``dtu02405-backend.exe`` accepts exactly the same subcommands and options as
``python -m dtu02405``.
"""
from __future__ import annotations

import multiprocessing
import sys

from dtu02405.cli import main

if __name__ == "__main__":
    # Harmless when nothing uses multiprocessing; required on Windows if
    # anything (e.g. a future parallel import) ever does in a frozen build.
    multiprocessing.freeze_support()
    sys.exit(main())
