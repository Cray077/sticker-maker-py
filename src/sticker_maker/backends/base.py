"""Platform adapter protocols for WhatsApp handoff, media, and background removal."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sticker_maker.models.pack import StickerPack


@dataclass(frozen=True)
class ActionResult:
    """Outcome of a platform integration call (Add to WhatsApp / Share MP4)."""

    ok: bool
    message: str
    simulated: bool = False


class WhatsAppBridge(Protocol):
    """Abstract interface for WhatsApp sticker pack handoff & MP4 sound sharing."""

    def is_whatsapp_installed(self) -> bool:
        """Return True if WhatsApp or WhatsApp Business is installed."""
        ...

    def is_pack_whitelisted(self, pack_id: str) -> bool:
        """Return True if WhatsApp already imported the given pack."""
        ...

    def add_pack_to_whatsapp(self, pack: StickerPack) -> ActionResult:
        """Trigger ENABLE_STICKER_PACK intent (or desktop simulation)."""
        ...

    def share_sound_mp4(self, mp4_path: Path, *, target_whatsapp: bool = False) -> ActionResult:
        """Share a Sound Sticker MP4 video via Android FileProvider + ACTION_SEND."""
        ...
