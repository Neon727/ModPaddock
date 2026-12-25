"""PyInstaller entry point (the package uses relative imports)."""
import os
import sys

# Windowed builds have no console streams, which logging expects.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

from modpaddock.main import cli

cli()
