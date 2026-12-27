"""DeepCW model wrapper and streaming decoder.

The code is in the program (cwstation/rx/deepcw.py); the tools in this folder use the same one.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cwstation.rx.deepcw import *  # noqa: E402,F401,F403
