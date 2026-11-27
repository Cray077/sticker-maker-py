"""Desktop / Windows simulator adapter for WhatsApp integration."""

from __future__ import annotations

from pathlib import Path

from sticker_maker.backends.base import ActionResult
from sticker_maker.models.pack import StickerPack
from sticker_maker.models.validation import CONTENT_PROVIDER_AUTHORITY


class DesktopWhatsAppBridge:
    """Simulates WhatsApp intent handoffs on desktop for development and tests."""

    def __init__(self) -> None:
        self.whitelisted_pack_ids: set[str] = set()
        self.sent_intents: list[dict[str, str]] = []

    def is_whatsapp_installed(self) -> bool:
        return False

    def is_pack_whitelisted(self, pack_id: str) -> bool:
        return pack_id in self.whitelisted_pack_ids

    def add_pack_to_whatsapp(self, pack: StickerPack) -> ActionResult:
        intent_payload = {
            "action": "com.whatsapp.intent.action.ENABLE_STICKER_PACK",
            "sticker_pack_id": pack.identifier,
            "sticker_pack_authority": CONTENT_PROVIDER_AUTHORITY,
            "sticker_pack_name": pack.name,
        }
        self.sent_intents.append(intent_payload)
        self.whitelisted_pack_ids.add(pack.identifier)
        return ActionResult(
            ok=True,
            simulated=True,
            message=(
                f"[Desktop Simulation] Fired ENABLE_STICKER_PACK for '{pack.name}' "
                f"(id={pack.identifier}, authority={CONTENT_PROVIDER_AUTHORITY})."
            ),
        )

    def share_sound_mp4(self, mp4_path: Path, *, target_whatsapp: bool = False) -> ActionResult:
        if not mp4_path.is_file():
            return ActionResult(
                ok=False,
                simulated=True,
                message=f"MP4 file not found: {mp4_path}",
            )
        target = "WhatsApp" if target_whatsapp else "System Share Sheet"
        return ActionResult(
            ok=True,
            simulated=True,
            message=f"[Desktop Simulation] Shared Sound Sticker MP4 '{mp4_path.name}' to {target}.",
        )
