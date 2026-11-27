"""Buildozer and desktop launch entrypoint for WhatsApp Sticker Maker."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure `src/` is importable when packaged directly by Buildozer (no editable install)
_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from sticker_maker.app import run  # noqa: E402

if __name__ == "__main__":
    run()
