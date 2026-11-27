"""Data models for WhatsApp sticker packs and sound-enabled stickers.

The JSON serialization matches the shared contract read by
android_src/java/com/stickermaker/app/StickerContentProvider.java.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

PACK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
SAFE_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]+$")


def generate_id(prefix: str) -> str:
    """Create a filesystem- and WhatsApp-safe identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class StickerItem:
    """A single sticker inside a pack, with optional attached sound (Options A & C)."""

    id: str
    image_file: str
    emojis: list[str] = field(default_factory=lambda: ["😀"])
    accessibility_text: str = ""
    audio_file: str | None = None
    audio_duration_ms: int | None = None
    sound_bg_color: str = "#1E1E2E"

    @property
    def has_sound(self) -> bool:
        return bool(self.audio_file)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "image_file": self.image_file,
            "emojis": list(self.emojis),
            "accessibility_text": self.accessibility_text,
            "audio_file": self.audio_file,
            "audio_duration_ms": self.audio_duration_ms,
            "sound_bg_color": self.sound_bg_color,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StickerItem:
        return cls(
            id=str(data["id"]),
            image_file=str(data["image_file"]),
            emojis=[str(e) for e in data.get("emojis", ["😀"])],
            accessibility_text=str(data.get("accessibility_text", "")),
            audio_file=data.get("audio_file"),
            audio_duration_ms=data.get("audio_duration_ms"),
            sound_bg_color=str(data.get("sound_bg_color", "#1E1E2E")),
        )


@dataclass
class StickerPack:
    """A WhatsApp sticker pack (strictly all static OR all animated)."""

    identifier: str
    name: str
    publisher: str
    tray_image_file: str = "tray.png"
    animated_sticker_pack: bool = False
    image_data_version: str = "1"
    avoid_cache: bool = False
    android_play_store_link: str = ""
    ios_app_download_link: str = ""
    publisher_email: str = ""
    publisher_website: str = ""
    privacy_policy_website: str = ""
    license_agreement_website: str = ""
    stickers: list[StickerItem] = field(default_factory=list)

    def bump_version(self) -> str:
        """Increment image_data_version so WhatsApp invalidates cached pack assets."""
        try:
            next_val = int(self.image_data_version) + 1
        except ValueError:
            next_val = 2
        self.image_data_version = str(next_val)
        return self.image_data_version

    def to_dict(self) -> dict[str, Any]:
        return {
            "identifier": self.identifier,
            "name": self.name,
            "publisher": self.publisher,
            "tray_image_file": self.tray_image_file,
            "animated_sticker_pack": self.animated_sticker_pack,
            "image_data_version": self.image_data_version,
            "avoid_cache": self.avoid_cache,
            "android_play_store_link": self.android_play_store_link,
            "ios_app_download_link": self.ios_app_download_link,
            "publisher_email": self.publisher_email,
            "publisher_website": self.publisher_website,
            "privacy_policy_website": self.privacy_policy_website,
            "license_agreement_website": self.license_agreement_website,
            "stickers": [s.to_dict() for s in self.stickers],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StickerPack:
        return cls(
            identifier=str(data["identifier"]),
            name=str(data["name"]),
            publisher=str(data["publisher"]),
            tray_image_file=str(data.get("tray_image_file", "tray.png")),
            animated_sticker_pack=bool(data.get("animated_sticker_pack", False)),
            image_data_version=str(data.get("image_data_version", "1")),
            avoid_cache=bool(data.get("avoid_cache", False)),
            android_play_store_link=str(data.get("android_play_store_link", "")),
            ios_app_download_link=str(data.get("ios_app_download_link", "")),
            publisher_email=str(data.get("publisher_email", "")),
            publisher_website=str(data.get("publisher_website", "")),
            privacy_policy_website=str(data.get("privacy_policy_website", "")),
            license_agreement_website=str(data.get("license_agreement_website", "")),
            stickers=[StickerItem.from_dict(s) for s in data.get("stickers", [])],
        )
