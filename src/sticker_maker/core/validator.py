"""WhatsApp sticker specification validator with RIFF/WebP binary inspection."""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, features

from sticker_maker.models.pack import PACK_ID_PATTERN, StickerPack
from sticker_maker.models.validation import (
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
    ValidationResult,
)


@dataclass(frozen=True)
class WebPInfo:
    """Low-level metadata parsed from a WebP file's RIFF chunks and image header."""

    width: int
    height: int
    byte_size: int
    is_animated: bool
    has_alpha: bool
    frame_count: int
    frame_durations_ms: tuple[int, ...]

    @property
    def total_duration_ms(self) -> int:
        return sum(self.frame_durations_ms)


def inspect_webp(data: bytes) -> WebPInfo:
    """Inspect a WebP byte buffer purely via RIFF chunks (works without Pillow _webp)."""
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("Input is not a valid RIFF/WEBP file")

    has_anim_flag = False
    has_alpha_flag = False
    parsed_size: tuple[int, int] | None = None
    frame_durations: list[int] = []

    offset = 12
    total_len = len(data)
    while offset + 8 <= total_len:
        fourcc = data[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", data, offset + 4)[0]
        payload_start = offset + 8
        payload_end = payload_start + chunk_size
        if payload_end > total_len:
            break

        if fourcc == b"VP8X" and chunk_size >= 10:
            flags = data[payload_start]
            has_anim_flag = bool(flags & 0x02)
            has_alpha_flag = bool(flags & 0x10)
            w = int.from_bytes(data[payload_start + 4 : payload_start + 7], "little") + 1
            h = int.from_bytes(data[payload_start + 7 : payload_start + 10], "little") + 1
            parsed_size = (w, h)
        elif fourcc == b"VP8 " and chunk_size >= 10 and parsed_size is None:
            if data[payload_start + 3 : payload_start + 6] == b"\x9d\x01\x2a":
                w = struct.unpack_from("<H", data, payload_start + 6)[0] & 0x3FFF
                h = struct.unpack_from("<H", data, payload_start + 8)[0] & 0x3FFF
                parsed_size = (w, h)
        elif fourcc == b"VP8L" and chunk_size >= 5 and parsed_size is None:
            if data[payload_start] == 0x2F:
                bits = struct.unpack_from("<I", data, payload_start + 1)[0]
                w = (bits & 0x3FFF) + 1
                h = ((bits >> 14) & 0x3FFF) + 1
                has_alpha_flag = has_alpha_flag or bool((bits >> 28) & 1)
                parsed_size = (w, h)
        elif fourcc == b"ANMF" and chunk_size >= 16:
            dur = int.from_bytes(data[payload_start + 12 : payload_start + 15], "little")
            frame_durations.append(dur)
        elif fourcc == b"ALPH":
            has_alpha_flag = True

        # RIFF chunks are padded to even byte boundaries
        offset = payload_end + (chunk_size & 1)

    n_frames = len(frame_durations) if frame_durations else 1
    if features.check("webp"):
        with Image.open(io.BytesIO(data)) as img:
            if img.format != "WEBP":
                raise ValueError(f"Expected WEBP format, got {img.format!r}")
            parsed_size = parsed_size or img.size
            has_alpha_flag = has_alpha_flag or ("A" in img.getbands())
            n_frames = getattr(img, "n_frames", n_frames)

    if parsed_size is None:
        raise ValueError("Unable to parse WebP dimensions from RIFF chunks")

    width, height = parsed_size
    is_animated = bool(has_anim_flag or len(frame_durations) > 1 or n_frames > 1)
    if is_animated and not frame_durations:
        frame_durations = [0] * max(n_frames, 1)

    return WebPInfo(
        width=width,
        height=height,
        byte_size=len(data),
        is_animated=is_animated,
        has_alpha=has_alpha_flag,
        frame_count=len(frame_durations) if frame_durations else 1,
        frame_durations_ms=tuple(frame_durations),
    )


class StickerValidator:
    """Validates static/animated WebP stickers, tray icons, and full packs."""

    def validate_sticker_bytes(
        self,
        data: bytes,
        *,
        expect_animated: bool | None = None,
        field_prefix: str = "sticker",
    ) -> ValidationResult:
        result = ValidationResult()
        try:
            info = inspect_webp(data)
        except Exception as exc:
            result.add_error("INVALID_WEBP", f"Not a valid WebP image: {exc}", field=field_prefix)
            return result

        if (info.width, info.height) != STICKER_SIZE:
            result.add_error(
                "INVALID_DIMENSIONS",
                f"Sticker must be {STICKER_SIZE[0]}x{STICKER_SIZE[1]} px, "
                f"got {info.width}x{info.height} px.",
                field=field_prefix,
            )

        if expect_animated is not None and info.is_animated != expect_animated:
            expected_lbl = "animated" if expect_animated else "static"
            actual_lbl = "animated" if info.is_animated else "static"
            result.add_error(
                "PACK_TYPE_MISMATCH",
                f"Expected {expected_lbl} sticker, got {actual_lbl} WebP.",
                field=field_prefix,
            )

        if info.is_animated:
            if info.byte_size > MAX_ANIMATED_STICKER_BYTES:
                result.add_error(
                    "FILE_TOO_LARGE",
                    f"Animated sticker is {info.byte_size} bytes "
                    f"(max {MAX_ANIMATED_STICKER_BYTES} bytes / 500 KB).",
                    field=field_prefix,
                )
            if info.total_duration_ms <= 0:
                result.add_error(
                    "INVALID_DURATION",
                    "Animated sticker total duration must be greater than 0 ms.",
                    field=field_prefix,
                )
            elif info.total_duration_ms > MAX_ANIMATION_DURATION_MS:
                result.add_error(
                    "DURATION_TOO_LONG",
                    f"Animated sticker duration is {info.total_duration_ms} ms "
                    f"(max {MAX_ANIMATION_DURATION_MS} ms).",
                    field=field_prefix,
                )
            for idx, frame_ms in enumerate(info.frame_durations_ms):
                if frame_ms < MIN_FRAME_DURATION_MS:
                    result.add_error(
                        "FRAME_DURATION_TOO_SHORT",
                        f"Frame {idx} duration is {frame_ms} ms "
                        f"(min {MIN_FRAME_DURATION_MS} ms).",
                        field=field_prefix,
                    )
                    break

            # First-frame visual quality warning (WhatsApp stops animation on frame 0)
            if self._is_first_frame_blank(data):
                result.add_warning(
                    "BLANK_FIRST_FRAME",
                    "Frame 0 appears fully transparent; WhatsApp stops animated stickers on "
                    "frame 0 after looping.",
                    field=field_prefix,
                )
        else:
            if info.byte_size > MAX_STATIC_STICKER_BYTES:
                result.add_error(
                    "FILE_TOO_LARGE",
                    f"Static sticker is {info.byte_size} bytes "
                    f"(max {MAX_STATIC_STICKER_BYTES} bytes / 100 KB).",
                    field=field_prefix,
                )

        return result

    def validate_tray_icon_bytes(self, data: bytes) -> ValidationResult:
        result = ValidationResult()
        if len(data) > MAX_TRAY_ICON_BYTES:
            result.add_error(
                "TRAY_TOO_LARGE",
                f"Tray icon is {len(data)} bytes (max {MAX_TRAY_ICON_BYTES} bytes / 50 KB).",
                field="tray_image_file",
            )
        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.format != "PNG":
                    result.add_error(
                        "TRAY_NOT_PNG",
                        f"Tray icon must be PNG, got {img.format!r}.",
                        field="tray_image_file",
                    )
                if img.size != TRAY_ICON_SIZE:
                    result.add_error(
                        "TRAY_INVALID_DIMENSIONS",
                        f"Tray icon must be {TRAY_ICON_SIZE[0]}x{TRAY_ICON_SIZE[1]} px, "
                        f"got {img.size[0]}x{img.size[1]} px.",
                        field="tray_image_file",
                    )
        except Exception as exc:
            result.add_error(
                "INVALID_TRAY_ICON", f"Unable to decode tray icon: {exc}", field="tray_image_file"
            )
        return result

    def validate_pack(self, pack: StickerPack, pack_dir: Path) -> ValidationResult:
        result = ValidationResult()

        if not PACK_ID_PATTERN.match(pack.identifier):
            result.add_error(
                "INVALID_PACK_ID",
                f"Pack identifier {pack.identifier!r} contains disallowed characters.",
                field="identifier",
            )
        if not pack.name.strip():
            result.add_error("MISSING_PACK_NAME", "Pack name cannot be empty.", field="name")
        if not pack.publisher.strip():
            result.add_error(
                "MISSING_PUBLISHER", "Pack publisher cannot be empty.", field="publisher"
            )

        count = len(pack.stickers)
        if count < MIN_STICKERS_PER_PACK:
            result.add_error(
                "TOO_FEW_STICKERS",
                f"Pack has {count} stickers (WhatsApp requires at least {MIN_STICKERS_PER_PACK}).",
                field="stickers",
            )
        elif count > MAX_STICKERS_PER_PACK:
            result.add_error(
                "TOO_MANY_STICKERS",
                f"Pack has {count} stickers (WhatsApp allows at most {MAX_STICKERS_PER_PACK}).",
                field="stickers",
            )

        tray_path = pack_dir / pack.tray_image_file
        if not tray_path.is_file():
            result.add_error(
                "MISSING_TRAY_ICON",
                f"Tray icon file not found: {pack.tray_image_file}",
                field="tray_image_file",
            )
        else:
            result.merge(self.validate_tray_icon_bytes(tray_path.read_bytes()))

        for idx, sticker in enumerate(pack.stickers):
            field_name = f"stickers[{idx}]"
            emoji_count = len([e for e in sticker.emojis if e.strip()])
            if emoji_count < MIN_EMOJIS_PER_STICKER or emoji_count > MAX_EMOJIS_PER_STICKER:
                result.add_error(
                    "INVALID_EMOJI_COUNT",
                    f"Sticker {sticker.image_file} must have {MIN_EMOJIS_PER_STICKER}-"
                    f"{MAX_EMOJIS_PER_STICKER} emojis, got {emoji_count}.",
                    field=field_name,
                )

            sticker_path = pack_dir / sticker.image_file
            if not sticker_path.is_file():
                result.add_error(
                    "MISSING_STICKER_FILE",
                    f"Sticker file not found: {sticker.image_file}",
                    field=field_name,
                )
                continue

            result.merge(
                self.validate_sticker_bytes(
                    sticker_path.read_bytes(),
                    expect_animated=pack.animated_sticker_pack,
                    field_prefix=field_name,
                )
            )

        return result

    @staticmethod
    def _is_first_frame_blank(data: bytes) -> bool:
        if not features.check("webp"):
            return False
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.seek(0)
                rgba = img.convert("RGBA")
                alpha = rgba.getchannel("A")
                return alpha.getbbox() is None
        except Exception:
            return False
