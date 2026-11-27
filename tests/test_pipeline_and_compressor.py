"""Integration tests for adaptive WebP compression and StickerPipeline."""

from __future__ import annotations

import io
import random
from pathlib import Path

from PIL import Image, ImageDraw

from sticker_maker.core.compressor import compress_animated_webp, compress_static_webp
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.core.validator import StickerValidator, inspect_webp
from sticker_maker.models.validation import (
    MAX_ANIMATED_STICKER_BYTES,
    MAX_ANIMATION_DURATION_MS,
    MAX_STATIC_STICKER_BYTES,
    MIN_FRAME_DURATION_MS,
)


def _noisy_rgba(size=(512, 512), seed: int = 42) -> Image.Image:
    """Create a high-entropy random pixel image that stresses WebP compression."""
    rng = random.Random(seed)
    raw = bytes(rng.getrandbits(8) for _ in range(size[0] * size[1] * 4))
    return Image.frombytes("RGBA", size, raw)


def test_static_compression_handles_high_entropy_image():
    noisy = _noisy_rgba(seed=7)
    report = compress_static_webp(noisy)

    assert report.byte_size <= MAX_STATIC_STICKER_BYTES
    res = StickerValidator().validate_sticker_bytes(report.data, expect_animated=False)
    assert res.is_valid, res.errors


def test_animated_compression_clamps_over_10s_and_stays_under_500kb():
    frames = []
    for i in range(18):
        img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        x = 60 + i * 18
        draw.rounded_rectangle((x, 140, x + 160, 340), radius=24, fill=(30 + i * 10, 140, 220, 255))
        frames.append(img)

    # 18 * 800 ms = 14,400 ms (> 10s WhatsApp cap)
    report = compress_animated_webp(frames, [800] * len(frames))
    info = inspect_webp(report.data)

    assert report.byte_size <= MAX_ANIMATED_STICKER_BYTES
    assert info.total_duration_ms <= MAX_ANIMATION_DURATION_MS
    assert all(d >= MIN_FRAME_DURATION_MS for d in info.frame_durations_ms)
    res = StickerValidator().validate_sticker_bytes(report.data, expect_animated=True)
    assert res.is_valid, res.errors


def test_pipeline_gif_to_animated_webp():
    # Build a synthetic multi-frame GIF in memory
    gif_frames = []
    for i in range(6):
        frame = Image.new("RGBA", (240, 180), (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame)
        draw.ellipse((40 + i * 12, 30, 140 + i * 12, 130), fill=(255, 160, 30, 255))
        gif_frames.append(frame)

    gif_buf = io.BytesIO()
    gif_frames[0].save(
        gif_buf,
        format="GIF",
        save_all=True,
        append_images=gif_frames[1:],
        duration=90,
        loop=0,
    )

    pipeline = StickerPipeline()
    report, validation = pipeline.create_animated_sticker_from_gif(
        gif_buf.getvalue(), caption="NICE!"
    )
    assert validation.is_valid, validation.errors
    assert report.byte_size <= MAX_ANIMATED_STICKER_BYTES


def test_sample_static_and_animated_packs_validate_cleanly(tmp_path: Path):
    repo = PackRepository(tmp_path)
    pipeline = StickerPipeline()

    static_pack, static_val = pipeline.generate_sample_static_pack(repo)
    assert static_val.is_valid, static_val.errors
    assert len(static_pack.stickers) == 3
    assert static_pack.animated_sticker_pack is False

    anim_pack, anim_val = pipeline.generate_sample_animated_pack(repo)
    assert anim_val.is_valid, anim_val.errors
    assert len(anim_pack.stickers) == 3
    assert anim_pack.animated_sticker_pack is True
