"""Pure-Pillow image transformations for 512x512 stickers and 96x96 tray icons."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from sticker_maker.models.validation import (
    MAX_TRAY_ICON_BYTES,
    STICKER_SIZE,
    TARGET_TRAY_ICON_BYTES,
    TRAY_ICON_SIZE,
)

FitMode = Literal["contain", "cover"]
TextPosition = Literal["top", "center", "bottom"]
ColorFilter = Literal["none", "vivid", "bw", "warm", "cool"]

NAMED_COLORS: dict[str, tuple[int, int, int, int]] = {
    "white": (255, 255, 255, 255),
    "black": (20, 20, 24, 255),
    "yellow": (255, 224, 66, 255),
    "pink": (255, 92, 168, 255),
    "cyan": (64, 224, 255, 255),
    "green": (46, 204, 113, 255),
}


@dataclass(frozen=True)
class EditSpec:
    """Deterministic set of editor adjustments applied to a static or animated sticker."""

    fit_mode: FitMode = "contain"
    padding: int = 16
    zoom: float = 1.0
    pan_x: float = 0.0  # Normalized fraction of canvas width (-1.0 .. 1.0)
    pan_y: float = 0.0  # Normalized fraction of canvas height (-1.0 .. 1.0)
    rotate_deg: float = 0.0
    remove_bg: bool = False
    color_filter: ColorFilter = "none"
    outline_px: int = 0
    outline_color: str = "white"
    caption: str = ""
    caption_position: TextPosition = "bottom"
    caption_color: str = "white"


def resolve_rgba_color(
    color: str | tuple[int, int, int, int],
    default: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> tuple[int, int, int, int]:
    """Parse a named color or #RRGGBB/#RRGGBBAA hex string into an RGBA tuple."""
    if isinstance(color, tuple):
        return color
    key = color.strip().lower()
    if key in NAMED_COLORS:
        return NAMED_COLORS[key]
    if key.startswith("#"):
        hex_str = key[1:]
        if len(hex_str) == 6:
            return (
                int(hex_str[0:2], 16),
                int(hex_str[2:4], 16),
                int(hex_str[4:6], 16),
                255,
            )
        if len(hex_str) == 8:
            return (
                int(hex_str[0:2], 16),
                int(hex_str[2:4], 16),
                int(hex_str[4:6], 16),
                int(hex_str[6:8], 16),
            )
    return default


def normalize_to_canvas(
    img: Image.Image,
    *,
    size: tuple[int, int] = STICKER_SIZE,
    mode: FitMode = "contain",
    padding: int = 0,
    zoom: float = 1.0,
    pan_x: float = 0.0,
    pan_y: float = 0.0,
    rotate_deg: float = 0.0,
) -> Image.Image:
    """Apply EXIF orientation, zoom/pan/rotate, and fit/crop onto a transparent RGBA canvas."""
    transposed = ImageOps.exif_transpose(img).convert("RGBA")
    target_w, target_h = size
    inner_w = max(1, target_w - 2 * padding)
    inner_h = max(1, target_h - 2 * padding)

    if mode == "cover":
        scale_base = max(inner_w / transposed.width, inner_h / transposed.height)
    else:
        scale_base = min(inner_w / transposed.width, inner_h / transposed.height)

    clamped_zoom = max(0.25, min(5.0, float(zoom)))
    final_scale = scale_base * clamped_zoom
    scaled_w = max(1, int(round(transposed.width * final_scale)))
    scaled_h = max(1, int(round(transposed.height * final_scale)))
    transformed = transposed.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

    if abs(rotate_deg) > 0.01:
        # Pillow rotates counter-clockwise; negate for intuitive clockwise UI angle
        transformed = transformed.rotate(
            -float(rotate_deg),
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )

    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    offset_x = (target_w - transformed.width) // 2 + int(round(pan_x * target_w))
    offset_y = (target_h - transformed.height) // 2 + int(round(pan_y * target_h))

    # Alpha-composite safely even when the zoomed/panned image extends outside canvas bounds
    src_x0 = max(0, -offset_x)
    src_y0 = max(0, -offset_y)
    dst_x0 = max(0, offset_x)
    dst_y0 = max(0, offset_y)
    copy_w = min(transformed.width - src_x0, target_w - dst_x0)
    copy_h = min(transformed.height - src_y0, target_h - dst_y0)

    if copy_w > 0 and copy_h > 0:
        crop = transformed.crop((src_x0, src_y0, src_x0 + copy_w, src_y0 + copy_h))
        canvas.alpha_composite(crop, dest=(dst_x0, dst_y0))

    return canvas


def apply_color_filter(img: Image.Image, filter_name: ColorFilter | str = "none") -> Image.Image:
    """Apply a lightweight color grade while preserving the alpha channel."""
    name = (filter_name or "none").strip().lower()
    rgba = img.convert("RGBA")
    if name == "none":
        return rgba

    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB")

    if name == "bw":
        rgb = ImageOps.grayscale(rgb).convert("RGB")
    elif name == "vivid":
        rgb = ImageEnhance.Color(rgb).enhance(1.45)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.12)
    elif name == "warm":
        r, g, b = rgb.split()
        r = r.point(lambda v: min(255, int(v * 1.12 + 8)))
        g = g.point(lambda v: min(255, int(v * 1.03)))
        b = b.point(lambda v: int(v * 0.88))
        rgb = Image.merge("RGB", (r, g, b))
    elif name == "cool":
        r, g, b = rgb.split()
        r = r.point(lambda v: int(v * 0.88))
        g = g.point(lambda v: min(255, int(v * 1.02)))
        b = b.point(lambda v: min(255, int(v * 1.14 + 8)))
        rgb = Image.merge("RGB", (r, g, b))

    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def add_sticker_outline(
    img: Image.Image,
    *,
    width: int = 10,
    color: str | tuple[int, int, int, int] = (255, 255, 255, 255),
) -> Image.Image:
    """Add a solid die-cut sticker border around non-transparent pixels."""
    if width <= 0:
        return img.convert("RGBA")

    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    kernel_size = max(3, int(width) * 2 + 1)
    dilated_alpha = alpha.filter(ImageFilter.MaxFilter(size=kernel_size))

    outline_layer = Image.new("RGBA", rgba.size, resolve_rgba_color(color))
    outline_layer.putalpha(dilated_alpha)
    outline_layer.alpha_composite(rgba)
    return outline_layer


def add_text_overlay(
    img: Image.Image,
    text: str,
    *,
    position: TextPosition = "bottom",
    fill: str | tuple[int, int, int, int] = (255, 255, 255, 255),
    stroke_fill: str | tuple[int, int, int, int] = (0, 0, 0, 255),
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
        fill=resolve_rgba_color(fill),
        stroke_width=stroke_width,
        stroke_fill=resolve_rgba_color(stroke_fill),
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
