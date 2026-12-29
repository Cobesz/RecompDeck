"""Decky backend entrypoint; implementation lives in the recompdeck package."""

from pathlib import Path
import sys

_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from recompdeck.plugin import Plugin

__all__ = ["Plugin"]
