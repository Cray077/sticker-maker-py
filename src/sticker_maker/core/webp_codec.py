"""Cross-platform WebP encoder & pure-Python RIFF animated WebP muxer.

On desktop (where Pillow includes libwebp), encoding uses Pillow directly.
On Android under Chaquopy (where Pillow wheels omit `_webp.so`), single frames
are encoded via Android's built-in `WebPEncoder.encodeRgba` and animated stickers
are muxed into spec-compliant `VP8X` + `ANIM` + `ANMF` RIFF containers in Python.
"""

from __future__ import annotations

import io
import struct
from collections.abc import Sequence

from PIL import Image, features

from sticker_maker.models.validation import MIN_FRAME_DURATION_MS, STICKER_SIZE


def pillow_supports_webp() -> bool:
    return bool(features.check("webp"))


def _encode_via_android(img: Image.Image, quality: int) -> bytes:
    from com.stickermaker.app import WebPEncoder  # type: ignore[import-not-found]

    rgba = img.convert("RGBA")
    raw = rgba.tobytes()
    return bytes(WebPEncoder.encodeRgba(raw, rgba.width, rgba.height, int(quality)))


def encode_static_webp_bytes(img: Image.Image, quality: int, method: int = 4) -> bytes:
    """Encode a single RGBA Pillow image into a lossy WebP byte buffer."""
    rgba = img.convert("RGBA")
    if pillow_supports_webp():
        buf = io.BytesIO()
        rgba.save(buf, format="WEBP", lossless=False, quality=quality, method=method)
        return buf.getvalue()
    return _encode_via_android(rgba, quality)


def _extract_frame_subchunks(single_frame_webp: bytes) -> tuple[bytes, bool]:
    """Extract raw ALPH + VP8 /VP8L chunks from a single-frame WebP RIFF container."""
    if len(single_frame_webp) < 12 or single_frame_webp[:4] != b"RIFF":
        raise ValueError("Invalid single-frame WebP input")

    parts: list[bytes] = []
    has_alpha = False
    offset = 12
    total = len(single_frame_webp)

    while offset + 8 <= total:
        fourcc = single_frame_webp[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", single_frame_webp, offset + 4)[0]
        payload_start = offset + 8
        payload_end = payload_start + chunk_size
        if payload_end > total:
            break

        if fourcc == b"ALPH":
            has_alpha = True
            padded_end = payload_end + (chunk_size & 1)
            chunk = single_frame_webp[offset:padded_end]
            if len(chunk) % 2 == 1:
                chunk += b"\x00"
            parts.append(chunk)
        elif fourcc in (b"VP8 ", b"VP8L"):
            if fourcc == b"VP8L" and chunk_size >= 5:
                bits = struct.unpack_from("<I", single_frame_webp, payload_start + 1)[0]
                if (bits >> 28) & 1:
                    has_alpha = True
            padded_end = payload_end + (chunk_size & 1)
            chunk = single_frame_webp[offset:padded_end]
            if len(chunk) % 2 == 1:
                chunk += b"\x00"
            parts.append(chunk)

        offset = payload_end + (chunk_size & 1)

    if not parts:
        raise ValueError("No VP8/VP8L frame bitstream found in WebP buffer")
    return b"".join(parts), has_alpha


def _pack_chunk(fourcc: bytes, payload: bytes) -> bytes:
    pad = b"\x00" if (len(payload) & 1) else b""
    return fourcc + struct.pack("<I", len(payload)) + payload + pad


def mux_animated_webp(
    frame_webps: Sequence[bytes],
    durations_ms: Sequence[int],
    *,
    size: tuple[int, int] = STICKER_SIZE,
    loop_count: int = 0,
) -> bytes:
    """Mux single-frame WebP buffers into a WhatsApp-compliant animated WebP."""
    if len(frame_webps) < 2:
        raise ValueError("Animated WebP requires at least 2 frames")
    if len(frame_webps) != len(durations_ms):
        raise ValueError("frame_webps and durations_ms must have equal length")

    width, height = size
    w_m1 = (width - 1).to_bytes(3, "little")
    h_m1 = (height - 1).to_bytes(3, "little")

    anmf_chunks: list[bytes] = []
    any_alpha = False

    for frame_bytes, dur in zip(frame_webps, durations_ms, strict=True):
        subchunks, frame_has_alpha = _extract_frame_subchunks(frame_bytes)
        any_alpha = any_alpha or frame_has_alpha
        clamped_dur = max(MIN_FRAME_DURATION_MS, int(dur))
        # Flags: bit 1 (0x02) = do not blend (replace), bit 0 (0x01) = dispose to background
        anmf_header = (
            b"\x00\x00\x00"  # x // 2 = 0
            + b"\x00\x00\x00"  # y // 2 = 0
            + w_m1
            + h_m1
            + clamped_dur.to_bytes(3, "little")
            + bytes([0x03])
        )
        anmf_chunks.append(_pack_chunk(b"ANMF", anmf_header + subchunks))

    # VP8X flags: 0x02 = Animation, 0x10 = Alpha
    vp8x_flags = 0x02 | (0x10 if any_alpha else 0x00)
    vp8x_payload = bytes([vp8x_flags, 0, 0, 0]) + w_m1 + h_m1
    anim_payload = struct.pack("<IH", 0x00000000, loop_count)

    body = (
        b"WEBP"
        + _pack_chunk(b"VP8X", vp8x_payload)
        + _pack_chunk(b"ANIM", anim_payload)
        + b"".join(anmf_chunks)
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def encode_animated_webp_bytes(
    frames: Sequence[Image.Image],
    durations_ms: Sequence[int],
    quality: int,
) -> bytes:
    """Encode RGBA frames into an animated WebP on both desktop and Android."""
    if pillow_supports_webp():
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

    single_frames = [encode_static_webp_bytes(f, quality=quality) for f in frames]
    return mux_animated_webp(single_frames, durations_ms, size=frames[0].size)
