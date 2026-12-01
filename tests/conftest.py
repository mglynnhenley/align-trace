"""Let pytest import the application modules when a single test file is run.

`python -m unittest discover -s tests` already has the repository root on the path
(via `-m`); pytest's own entry point does not, so add it here.
"""
import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
