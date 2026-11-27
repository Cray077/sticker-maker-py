"""High-level StickerPipeline facade and procedural sample pack builders."""

from __future__ import annotations

import io
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageSequence

from sticker_maker.core.compressor import (
    CompressionReport,
    compress_animated_webp,
    compress_static_webp,
)
from sticker_maker.core.image_ops import (
    FitMode,
    TextPosition,
    add_sticker_outline,
    add_text_overlay,
    generate_tray_icon,
    normalize_to_canvas,
)
from sticker_maker.core.repository import PackRepository
from sticker_maker.core.validator import StickerValidator
from sticker_maker.models.pack import StickerPack
from sticker_maker.models.validation import STICKER_SIZE, ValidationResult


class StickerPipeline:
    """Coordinates image/GIF normalization, editing, compression, and spec validation."""

    def __init__(self, validator: StickerValidator | None = None) -> None:
        self.validator = validator or StickerValidator()

    def create_static_sticker(
        self,
        source: Image.Image | Path | bytes,
        *,
        mode: FitMode = "contain",
        padding: int = 16,
        outline_px: int = 0,
        outline_color: tuple[int, int, int, int] = (255, 255, 255, 255),
        caption: str = "",
        caption_position: TextPosition = "bottom",
    ) -> tuple[CompressionReport, ValidationResult]:
        img = self._load_image(source)
        canvas = normalize_to_canvas(img, size=STICKER_SIZE, mode=mode, padding=padding)
        if outline_px > 0:
            canvas = add_sticker_outline(canvas, width=outline_px, color=outline_color)
        if caption.strip():
            canvas = add_text_overlay(canvas, caption, position=caption_position)

        report = compress_static_webp(canvas)
        validation = self.validator.validate_sticker_bytes(report.data, expect_animated=False)
        return report, validation

    def create_animated_sticker_from_gif(
        self,
        source: Path | bytes,
        *,
        mode: FitMode = "contain",
        padding: int = 8,
        caption: str = "",
        caption_position: TextPosition = "bottom",
    ) -> tuple[CompressionReport, ValidationResult]:
        raw = source.read_bytes() if isinstance(source, Path) else source
        frames: list[Image.Image] = []
        durations: list[int] = []

        with Image.open(io.BytesIO(raw)) as gif:
            for frame in ImageSequence.Iterator(gif):
                dur = int(frame.info.get("duration", 80) or 80)
                canvas = normalize_to_canvas(frame, size=STICKER_SIZE, mode=mode, padding=padding)
                if caption.strip():
                    canvas = add_text_overlay(canvas, caption, position=caption_position)
                frames.append(canvas)
                durations.append(dur)

        report = compress_animated_webp(frames, durations)
        validation = self.validator.validate_sticker_bytes(report.data, expect_animated=True)
        return report, validation

    def create_tray_icon(
        self,
        source: Image.Image | Path | bytes,
    ) -> tuple[bytes, ValidationResult]:
        img = self._load_image(source)
        png_bytes = generate_tray_icon(img)
        validation = self.validator.validate_tray_icon_bytes(png_bytes)
        return png_bytes, validation

    def generate_sample_static_pack(
        self,
        repo: PackRepository,
        *,
        name: str = "Spike Static Pack",
        publisher: str = "Sticker Maker",
        identifier: str | None = None,
    ) -> tuple[StickerPack, ValidationResult]:
        """Generate a valid 3-sticker static pack for Phase 0 WhatsApp testing."""
        pack = repo.create_pack(
            name=name,
            publisher=publisher,
            animated=False,
            identifier=identifier,
        )
        samples = [
            ("HI!", (46, 204, 113, 255), ["👋", "😀"], "Friendly greeting badge"),
            ("LOL", (241, 196, 15, 255), ["😂", "🤣"], "Laughing badge"),
            ("WOW", (155, 89, 182, 255), ["🤯", "🔥"], "Amazed badge"),
        ]
        tray_img: Image.Image | None = None

        for label, color, emojis, alt in samples:
            base = _draw_badge_image(label, color)
            if tray_img is None:
                tray_img = base
            report, _ = self.create_static_sticker(base, outline_px=8)
            repo.add_sticker(
                pack.identifier,
                report.data,
                emojis=emojis,
                accessibility_text=alt,
                is_animated=False,
            )

        assert tray_img is not None
        tray_bytes, _ = self.create_tray_icon(tray_img)
        repo.set_tray_icon(pack.identifier, tray_bytes)

        updated = repo.get_pack(pack.identifier)
        assert updated is not None
        validation = self.validator.validate_pack(updated, repo.pack_dir(updated.identifier))
        return updated, validation

    def generate_sample_animated_pack(
        self,
        repo: PackRepository,
        *,
        name: str = "Spike Animated Pack",
        publisher: str = "Sticker Maker",
        identifier: str | None = None,
    ) -> tuple[StickerPack, ValidationResult]:
        """Generate a valid 3-sticker animated pack for Phase 0 WhatsApp testing."""
        pack = repo.create_pack(
            name=name,
            publisher=publisher,
            animated=True,
            identifier=identifier,
        )
        specs = [
            ("BOUNCE", (52, 152, 219, 255), ["🎉", "✨"], "Bouncing blue badge"),
            ("PULSE", (231, 76, 60, 255), ["❤️", "🔥"], "Pulsing red badge"),
            ("VIBE", (26, 188, 156, 255), ["🎵", "😎"], "Vibing teal badge"),
        ]
        tray_img: Image.Image | None = None

        for label, color, emojis, alt in specs:
            frames, durations = _draw_animated_badge_frames(label, color, num_frames=10)
            if tray_img is None:
                tray_img = frames[0]
            report = compress_animated_webp(frames, durations)
            repo.add_sticker(
                pack.identifier,
                report.data,
                emojis=emojis,
                accessibility_text=alt,
                is_animated=True,
            )

        assert tray_img is not None
        tray_bytes, _ = self.create_tray_icon(tray_img)
        repo.set_tray_icon(pack.identifier, tray_bytes)

        updated = repo.get_pack(pack.identifier)
        assert updated is not None
        validation = self.validator.validate_pack(updated, repo.pack_dir(updated.identifier))
        return updated, validation

    @staticmethod
    def _load_image(source: Image.Image | Path | bytes) -> Image.Image:
        if isinstance(source, Image.Image):
            return source
        if isinstance(source, Path):
            with Image.open(source) as img:
                return img.copy()
        with Image.open(io.BytesIO(source)) as img:
            return img.copy()


def _draw_badge_image(
    label: str,
    fill_color: tuple[int, int, int, int],
    *,
    y_offset: int = 0,
    scale: float = 1.0,
) -> Image.Image:
    """Draw a clean 512x512 transparent badge for tests and Phase 0 sample packs."""
    img = Image.new("RGBA", STICKER_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    radius = int(185 * scale)
    cx = STICKER_SIZE[0] // 2
    cy = STICKER_SIZE[1] // 2 + y_offset
    bbox = (cx - radius, cy - radius, cx + radius, cy + radius)

    draw.ellipse(bbox, fill=fill_color, outline=(255, 255, 255, 255), width=12)
    return add_text_overlay(img, label, position="center", font_size=int(64 * scale))


def _draw_animated_badge_frames(
    label: str,
    fill_color: tuple[int, int, int, int],
    *,
    num_frames: int = 10,
    frame_duration_ms: int = 100,
) -> tuple[list[Image.Image], list[int]]:
    frames: list[Image.Image] = []
    durations: list[int] = []
    for idx in range(num_frames):
        phase = (idx / num_frames) * 2.0 * math.pi
        y_off = int(round(math.sin(phase) * 26))
        scale = 0.94 + 0.08 * math.cos(phase)
        frames.append(_draw_badge_image(label, fill_color, y_offset=y_off, scale=scale))
        durations.append(frame_duration_ms)
    return frames, durations
