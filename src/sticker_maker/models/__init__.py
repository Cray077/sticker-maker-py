"""Domain models and WhatsApp sticker specification constants."""

from sticker_maker.models.pack import StickerItem, StickerPack
from sticker_maker.models.validation import (
    ANDROID_PACKAGE_ID,
    CONTENT_PROVIDER_AUTHORITY,
    FILE_PROVIDER_AUTHORITY,
    MAX_ANIMATED_STICKER_BYTES,
    MAX_ANIMATION_DURATION_MS,
    MAX_EMOJIS_PER_STICKER,
    MAX_STATIC_STICKER_BYTES,
    MAX_STICKERS_PER_PACK,
    MAX_TRAY_ICON_BYTES,
    MIN_EMOJIS_PER_STICKER,
    MIN_FRAME_DURATION_MS,
    MIN_STICKERS_PER_PACK,
    STICKER_SIZE,
    TRAY_ICON_SIZE,
    ValidationIssue,
    ValidationResult,
)

__all__ = [
    "ANDROID_PACKAGE_ID",
    "CONTENT_PROVIDER_AUTHORITY",
    "FILE_PROVIDER_AUTHORITY",
    "MAX_ANIMATED_STICKER_BYTES",
    "MAX_ANIMATION_DURATION_MS",
    "MAX_EMOJIS_PER_STICKER",
    "MAX_STATIC_STICKER_BYTES",
    "MAX_STICKERS_PER_PACK",
    "MAX_TRAY_ICON_BYTES",
    "MIN_EMOJIS_PER_STICKER",
    "MIN_FRAME_DURATION_MS",
    "MIN_STICKERS_PER_PACK",
    "STICKER_SIZE",
    "TRAY_ICON_SIZE",
    "StickerItem",
    "StickerPack",
    "ValidationIssue",
    "ValidationResult",
]
