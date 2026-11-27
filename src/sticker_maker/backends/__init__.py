"""Runtime platform detection and adapter factories."""

from __future__ import annotations

import os
from pathlib import Path

from sticker_maker.backends.android import AndroidWhatsAppBridge
from sticker_maker.backends.base import ActionResult, WhatsAppBridge
from sticker_maker.backends.desktop import DesktopWhatsAppBridge


def is_android() -> bool:
    """Return True when running inside python-for-android / Buildozer APK."""
    return "ANDROID_ARGUMENT" in os.environ or "ANDROID_PRIVATE" in os.environ


def get_app_data_dir(fallback_root: Path | None = None) -> Path:
    """Return Android `context.getFilesDir()` on device, or `.local_data/` on desktop."""
    if is_android():
        try:
            from jnius import autoclass

            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            files_dir = PythonActivity.mActivity.getFilesDir().getAbsolutePath()
            return Path(files_dir)
        except Exception:
            pass
    root = fallback_root or Path.cwd()
    path = root / ".local_data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_whatsapp_bridge() -> WhatsAppBridge:
    if is_android():
        return AndroidWhatsAppBridge()
    return DesktopWhatsAppBridge()


__all__ = [
    "ActionResult",
    "AndroidWhatsAppBridge",
    "DesktopWhatsAppBridge",
    "WhatsAppBridge",
    "get_app_data_dir",
    "get_whatsapp_bridge",
    "is_android",
]
