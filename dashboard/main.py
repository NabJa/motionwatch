"""Entry point for `uv run dashboard` / the `dashboard` console script."""

import os
import subprocess
import sys


def run() -> None:
    app = os.path.join(os.path.dirname(__file__), "app.py")
    cmd = [sys.executable, "-m", "streamlit", "run", app] + sys.argv[1:]
    sys.exit(subprocess.call(cmd))
