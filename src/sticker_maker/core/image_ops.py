"""Pure-Pillow image transformations for 512x512 stickers and 96x96 tray icons."""

from __future__ import annotations

import io
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from sticker_maker.models.validation import (
    MAX_TRAY_ICON_BYTES,
    STICKER_SIZE,
    TARGET_TRAY_ICON_BYTES,
    TRAY_ICON_SIZE,
)

FitMode = Literal["contain", "cover"]
TextPosition = Literal["top", "center", "bottom"]


def normalize_to_canvas(
    img: Image.Image,
    *,
    size: tuple[int, int] = STICKER_SIZE,
    mode: FitMode = "contain",
    padding: int = 0,
) -> Image.Image:
    """Apply EXIF orientation and fit/crop an image onto a transparent RGBA canvas."""
    transposed = ImageOps.exif_transpose(img).convert("RGBA")
    target_w, target_h = size
    inner_w = max(1, target_w - 2 * padding)
    inner_h = max(1, target_h - 2 * padding)

    if mode == "cover":
        fitted = ImageOps.fit(
            transposed,
            (inner_w, inner_h),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
    else:
        fitted = transposed.copy()
        fitted.thumbnail((inner_w, inner_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    offset_x = (target_w - fitted.width) // 2
    offset_y = (target_h - fitted.height) // 2
    canvas.alpha_composite(fitted, dest=(offset_x, offset_y))
    return canvas


def add_sticker_outline(
    img: Image.Image,
    *,
    width: int = 10,
    color: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> Image.Image:
    """Add a solid die-cut sticker border around non-transparent pixels."""
    if width <= 0:
        return img.convert("RGBA")

    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    # MaxFilter requires an odd kernel size >= 3
    kernel_size = width * 2 + 1
    if kernel_size < 3:
        kernel_size = 3
    dilated_alpha = alpha.filter(ImageFilter.MaxFilter(size=kernel_size))

    outline_layer = Image.new("RGBA", rgba.size, color)
    outline_layer.putalpha(dilated_alpha)
    outline_layer.alpha_composite(rgba)
    return outline_layer


def add_text_overlay(
    img: Image.Image,
    text: str,
    *,
    position: TextPosition = "bottom",
    fill: tuple[int, int, int, int] = (255, 255, 255, 255),
    stroke_fill: tuple[int, int, int, int] = (0, 0, 0, 255),
    font_size: int = 44,
    font_path: str | None = None,
) -> Image.Image:
    """Render stroked caption text onto a sticker canvas."""
    cleaned = text.strip()
    if not cleaned:
        return img.convert("RGBA")

    canvas = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(canvas)

    if font_path:
        font = ImageFont.truetype(font_path, size=font_size)
    else:
        font = ImageFont.load_default(size=font_size)

    stroke_width = max(2, font_size // 12)
    bbox = draw.multiline_textbbox((0, 0), cleaned, font=font, stroke_width=stroke_width)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    margin = 20
    x = (canvas.width - text_w) // 2
    if position == "top":
        y = margin
    elif position == "center":
        y = (canvas.height - text_h) // 2
    else:
        y = canvas.height - text_h - margin

    draw.multiline_text(
        (x, y),
        cleaned,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill,
        align="center",
    )
    return canvas


def generate_tray_icon(
    img: Image.Image,
    *,
    max_bytes: int = MAX_TRAY_ICON_BYTES,
    target_bytes: int = TARGET_TRAY_ICON_BYTES,
) -> bytes:
    """Create a 96x96 PNG tray icon guaranteed <= 50 KB."""
    canvas = normalize_to_canvas(img, size=TRAY_ICON_SIZE, mode="contain", padding=2)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True, compress_level=9)
    raw = buf.getvalue()
    if len(raw) <= target_bytes:
        return raw

    # Fallback: palette-quantize RGBA while preserving transparency
    best = raw
    for colors in (256, 128, 64, 32):
        quantized = canvas.quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
        buf = io.BytesIO()
        quantized.save(buf, format="PNG", optimize=True, compress_level=9)
        candidate = buf.getvalue()
        if len(candidate) < len(best):
            best = candidate
        if len(candidate) <= target_bytes:
            return candidate

    if len(best) > max_bytes:
        raise ValueError(f"Unable to compress tray icon under {max_bytes} bytes (got {len(best)})")
    return best
