"""Load Private HACS modules without importing Home Assistant."""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

PKG_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "private_hacs"
)
_PKG = "private_hacs_under_test"


def load(name: str):
    """Import a submodule that does not need Home Assistant (const, installer, github)."""
    if _PKG not in sys.modules:
        pkg = types.ModuleType(_PKG)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[_PKG] = pkg
    return importlib.import_module(f"{_PKG}.{name}")
