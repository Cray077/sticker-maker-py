"""Core storage, validation, compression, and media pipelines."""

from sticker_maker.core.compressor import (
    CompressionReport,
    compress_animated_webp,
    compress_static_webp,
)
from sticker_maker.core.image_ops import (
    add_sticker_outline,
    add_text_overlay,
    generate_tray_icon,
    normalize_to_canvas,
)
from sticker_maker.core.model_manager import ModelManager, ModelStatus
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.core.validator import StickerValidator, WebPInfo, inspect_webp

__all__ = [
    "CompressionReport",
    "ModelManager",
    "ModelStatus",
    "PackRepository",
    "StickerPipeline",
    "StickerValidator",
    "WebPInfo",
    "add_sticker_outline",
    "add_text_overlay",
    "compress_animated_webp",
    "compress_static_webp",
    "generate_tray_icon",
    "inspect_webp",
    "normalize_to_canvas",
]
