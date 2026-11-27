"""Adaptive static and animated WebP compression loops for WhatsApp limits."""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image

from sticker_maker.core.image_ops import normalize_to_canvas
from sticker_maker.models.validation import (
    MAX_ANIMATED_STICKER_BYTES,
    MAX_ANIMATION_DURATION_MS,
    MAX_STATIC_STICKER_BYTES,
    MIN_FRAME_DURATION_MS,
    STICKER_SIZE,
    TARGET_ANIMATED_STICKER_BYTES,
    TARGET_STATIC_STICKER_BYTES,
)

STATIC_QUALITY_STEPS = (90, 80, 70, 60, 50, 40, 30, 20, 12)
ANIMATED_QUALITY_STEPS = (80, 65, 50, 38, 28, 18)
ANIMATED_FRAME_KEEP_RATIOS = (1.0, 0.75, 0.55, 0.40, 0.25)


@dataclass(frozen=True)
class CompressionReport:
    """Result of compressing a static or animated sticker to WebP."""

    data: bytes
    quality: int
    frame_count: int
    total_duration_ms: int
    fps_scale: float = 1.0
    quantized_fallback: bool = False

    @property
    def byte_size(self) -> int:
        return len(self.data)


def _encode_static_webp(img: Image.Image, quality: int, method: int = 4) -> bytes:
    buf = io.BytesIO()
    img.save(
        buf,
        format="WEBP",
        lossless=False,
        quality=quality,
        method=method,
    )
    return buf.getvalue()


def _simplify_for_size(
    img: Image.Image,
    *,
    colors: int = 128,
    binarize_alpha: bool = False,
    soft_downscale: int | None = None,
) -> Image.Image:
    """Reduce RGB and (optionally) lossless-alpha entropy to fit WhatsApp byte caps."""
    rgba = img.convert("RGBA")
    if soft_downscale and soft_downscale < rgba.width:
        rgba = rgba.resize((soft_downscale, soft_downscale), Image.Resampling.BILINEAR).resize(
            rgba.size, Image.Resampling.BILINEAR
        )
    alpha = rgba.getchannel("A")
    if binarize_alpha:
        alpha = alpha.point(lambda a: 255 if a >= 128 else 0)
    rgb_q = rgba.convert("RGB").quantize(colors=colors).convert("RGB")
    result = rgb_q.convert("RGBA")
    result.putalpha(alpha)
    return result


def compress_static_webp(
    img: Image.Image,
    *,
    max_bytes: int = MAX_STATIC_STICKER_BYTES,
    target_bytes: int = TARGET_STATIC_STICKER_BYTES,
) -> CompressionReport:
    """Encode a 512x512 RGBA image to WebP <= 100 KB via adaptive quality stepping."""
    canvas = img.convert("RGBA")
    if canvas.size != STICKER_SIZE:
        canvas = normalize_to_canvas(canvas, size=STICKER_SIZE)

    best_bytes = b""
    best_quality = STATIC_QUALITY_STEPS[-1]

    for quality in STATIC_QUALITY_STEPS:
        candidate = _encode_static_webp(canvas, quality)
        if not best_bytes or len(candidate) < len(best_bytes):
            best_bytes = candidate
            best_quality = quality
        if len(candidate) <= target_bytes:
            return CompressionReport(
                data=candidate,
                quality=quality,
                frame_count=1,
                total_duration_ms=0,
            )

    # Fallback: reduce RGB & lossless-alpha entropy while preserving 512x512 output
    fallback_profiles = (
        (128, False, None, 35),
        (64, True, None, 25),
        (48, True, 320, 20),
        (32, True, 256, 12),
    )
    for colors, bin_alpha, downscale, quality in fallback_profiles:
        reduced = _simplify_for_size(
            canvas,
            colors=colors,
            binarize_alpha=bin_alpha,
            soft_downscale=downscale,
        )
        candidate = _encode_static_webp(reduced, quality)
        if len(candidate) < len(best_bytes):
            best_bytes = candidate
            best_quality = quality
        if len(candidate) <= max_bytes:
            return CompressionReport(
                data=candidate,
                quality=quality,
                frame_count=1,
                total_duration_ms=0,
                quantized_fallback=True,
            )

    if len(best_bytes) <= max_bytes:
        return CompressionReport(
            data=best_bytes,
            quality=best_quality,
            frame_count=1,
            total_duration_ms=0,
        )

    raise ValueError(
        f"Could not compress static sticker below {max_bytes} bytes "
        f"(smallest achieved: {len(best_bytes)} bytes)."
    )


def _clamp_animation_timeline(
    frames: Sequence[Image.Image],
    durations_ms: Sequence[int],
    max_duration_ms: int = MAX_ANIMATION_DURATION_MS,
) -> tuple[list[Image.Image], list[int]]:
    """Enforce >= 8 ms per frame and <= 10,000 ms total duration."""
    if len(frames) < 2:
        raise ValueError("Animated sticker requires at least 2 frames.")
    if len(frames) != len(durations_ms):
        raise ValueError("frames and durations_ms must have identical lengths.")

    kept_frames: list[Image.Image] = []
    kept_durations: list[int] = []
    elapsed = 0

    for frame, raw_dur in zip(frames, durations_ms, strict=True):
        dur = max(MIN_FRAME_DURATION_MS, int(raw_dur))
        if elapsed + dur > max_duration_ms:
            remaining = max_duration_ms - elapsed
            if remaining >= MIN_FRAME_DURATION_MS and len(kept_frames) >= 1:
                kept_frames.append(frame)
                kept_durations.append(remaining)
            break
        kept_frames.append(frame)
        kept_durations.append(dur)
        elapsed += dur

    if len(kept_frames) < 2:
        # Ensure at least two valid frames within max_duration_ms
        half = max(MIN_FRAME_DURATION_MS, min(500, max_duration_ms // 2))
        kept_frames = [frames[0], frames[1]]
        kept_durations = [half, half]

    return kept_frames, kept_durations


def _decimate_frames(
    frames: Sequence[Image.Image],
    durations_ms: Sequence[int],
    keep_ratio: float,
) -> tuple[list[Image.Image], list[int]]:
    """Drop intermediate frames while preserving total animation playback speed."""
    if keep_ratio >= 0.999 or len(frames) <= 2:
        return list(frames), list(durations_ms)

    target_count = max(2, int(round(len(frames) * keep_ratio)))
    if target_count >= len(frames):
        return list(frames), list(durations_ms)

    # Always keep frame 0 (WhatsApp stops animated stickers on frame 0!)
    indices = sorted(
        {int(round(i * (len(frames) - 1) / (target_count - 1))) for i in range(target_count)}
    )
    if indices[0] != 0:
        indices[0] = 0

    new_frames: list[Image.Image] = []
    new_durations: list[int] = []
    for pos, start_idx in enumerate(indices):
        end_idx = indices[pos + 1] if pos + 1 < len(indices) else len(frames)
        merged_dur = sum(durations_ms[start_idx:end_idx])
        new_frames.append(frames[start_idx])
        new_durations.append(max(MIN_FRAME_DURATION_MS, merged_dur))

    return new_frames, new_durations


def _encode_animated_webp(
    frames: Sequence[Image.Image],
    durations_ms: Sequence[int],
    quality: int,
) -> bytes:
    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="WEBP",
        save_all=True,
        append_images=list(frames[1:]),
        duration=list(durations_ms),
        loop=0,
        lossless=False,
        quality=quality,
        method=4,
        minimize_size=True,
    )
    return buf.getvalue()


def compress_animated_webp(
    frames: Sequence[Image.Image],
    durations_ms: Sequence[int],
    *,
    max_bytes: int = MAX_ANIMATED_STICKER_BYTES,
    target_bytes: int = TARGET_ANIMATED_STICKER_BYTES,
) -> CompressionReport:
    """Encode 512x512 RGBA frames into an animated WebP <= 500 KB and <= 10 s."""
    normalized = [
        f.convert("RGBA") if f.size == STICKER_SIZE else normalize_to_canvas(f, size=STICKER_SIZE)
        for f in frames
    ]
    clamped_frames, clamped_durations = _clamp_animation_timeline(normalized, durations_ms)

    best_report: CompressionReport | None = None

    for ratio in ANIMATED_FRAME_KEEP_RATIOS:
        sub_frames, sub_durations = _decimate_frames(clamped_frames, clamped_durations, ratio)
        quality_ladder = ANIMATED_QUALITY_STEPS if ratio == 1.0 else (65, 50, 35, 22, 14)

        for quality in quality_ladder:
            candidate = _encode_animated_webp(sub_frames, sub_durations, quality)
            report = CompressionReport(
                data=candidate,
                quality=quality,
                frame_count=len(sub_frames),
                total_duration_ms=sum(sub_durations),
                fps_scale=ratio,
            )
            if best_report is None or report.byte_size < best_report.byte_size:
                best_report = report
            if report.byte_size <= target_bytes:
                return report

    # Fallback: quantize decimated frames
    fallback_frames, fallback_durations = _decimate_frames(clamped_frames, clamped_durations, 0.35)
    for colors, bin_alpha, downscale in ((96, False, None), (48, True, 320), (24, True, 256)):
        quantized = [
            _simplify_for_size(f, colors=colors, binarize_alpha=bin_alpha, soft_downscale=downscale)
            for f in fallback_frames
        ]
        for quality in (30, 18, 10):
            candidate = _encode_animated_webp(quantized, fallback_durations, quality)
            report = CompressionReport(
                data=candidate,
                quality=quality,
                frame_count=len(quantized),
                total_duration_ms=sum(fallback_durations),
                fps_scale=0.35,
                quantized_fallback=True,
            )
            if best_report is None or report.byte_size < best_report.byte_size:
                best_report = report
            if report.byte_size <= max_bytes:
                return report

    if best_report is not None and best_report.byte_size <= max_bytes:
        return best_report

    smallest = best_report.byte_size if best_report else -1
    raise ValueError(
        f"Could not compress animated sticker below {max_bytes} bytes "
        f"(smallest achieved: {smallest} bytes)."
    )
