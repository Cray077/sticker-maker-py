"""Unit tests for StickerValidator and low-level RIFF/WebP inspection."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw

from sticker_maker.core.compressor import compress_animated_webp, compress_static_webp
from sticker_maker.core.image_ops import generate_tray_icon
from sticker_maker.core.repository import PackRepository
from sticker_maker.core.validator import StickerValidator, inspect_webp
from sticker_maker.core.webp_codec import encode_static_webp_bytes, mux_animated_webp
from sticker_maker.models.validation import MAX_STATIC_STICKER_BYTES


def _solid_rgba(size=(512, 512), color=(40, 180, 120, 255)) -> Image.Image:
    return Image.new("RGBA", size, color)


def test_validate_valid_static_webp():
    validator = StickerValidator()
    report = compress_static_webp(_solid_rgba())
    info = inspect_webp(report.data)

    assert (info.width, info.height) == (512, 512)
    assert info.is_animated is False
    assert info.byte_size <= MAX_STATIC_STICKER_BYTES

    res = validator.validate_sticker_bytes(report.data, expect_animated=False)
    assert res.is_valid, res.errors


def test_validate_rejects_wrong_dimensions_and_non_webp():
    validator = StickerValidator()

    buf = io.BytesIO()
    _solid_rgba((256, 256)).save(buf, format="WEBP")
    res_dim = validator.validate_sticker_bytes(buf.getvalue())
    assert not res_dim.is_valid
    assert any(e.code == "INVALID_DIMENSIONS" for e in res_dim.errors)

    png_buf = io.BytesIO()
    _solid_rgba((512, 512)).save(png_buf, format="PNG")
    res_png = validator.validate_sticker_bytes(png_buf.getvalue())
    assert not res_png.is_valid
    assert any(e.code == "INVALID_WEBP" for e in res_png.errors)


def test_validate_animated_webp_duration_and_blank_first_frame_warning():
    validator = StickerValidator()

    # Valid animated WebP with visible frame 0
    f0 = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(f0).ellipse((120, 120, 392, 392), fill=(255, 80, 80, 255))
    f1 = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(f1).ellipse((140, 140, 372, 372), fill=(80, 120, 255, 255))

    report = compress_animated_webp([f0, f1], [120, 120])
    info = inspect_webp(report.data)
    assert info.is_animated is True
    assert info.frame_count == 2
    assert info.total_duration_ms == 240

    res = validator.validate_sticker_bytes(report.data, expect_animated=True)
    assert res.is_valid, res.errors
    assert not res.warnings

    # Blank first frame triggers warning (WhatsApp halts on frame 0)
    blank = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    blank_report = compress_animated_webp([blank, f1], [100, 100])
    res_blank = validator.validate_sticker_bytes(blank_report.data, expect_animated=True)
    assert res_blank.is_valid
    assert any(w.code == "BLANK_FIRST_FRAME" for w in res_blank.warnings)

    # Frame duration < 8 ms triggers error
    too_fast_buf = io.BytesIO()
    f0.save(
        too_fast_buf,
        format="WEBP",
        save_all=True,
        append_images=[f1],
        duration=[4, 100],
        loop=0,
    )
    res_fast = validator.validate_sticker_bytes(too_fast_buf.getvalue(), expect_animated=True)
    assert not res_fast.is_valid
    assert any(e.code == "FRAME_DURATION_TOO_SHORT" for e in res_fast.errors)

    # Total duration > 10s triggers error
    too_long_buf = io.BytesIO()
    f0.save(
        too_long_buf,
        format="WEBP",
        save_all=True,
        append_images=[f1],
        duration=[6000, 6000],
        loop=0,
    )
    res_long = validator.validate_sticker_bytes(too_long_buf.getvalue(), expect_animated=True)
    assert not res_long.is_valid
    assert any(e.code == "DURATION_TOO_LONG" for e in res_long.errors)


def test_validate_tray_icon_and_pack_rules(tmp_path: Path):
    validator = StickerValidator()
    tray_bytes = generate_tray_icon(_solid_rgba((300, 200)))
    assert validator.validate_tray_icon_bytes(tray_bytes).is_valid

    # Reject wrong tray format (WebP instead of PNG)
    webp_buf = io.BytesIO()
    _solid_rgba((96, 96)).save(webp_buf, format="WEBP")
    bad_tray = validator.validate_tray_icon_bytes(webp_buf.getvalue())
    assert not bad_tray.is_valid
    assert any(e.code == "TRAY_NOT_PNG" for e in bad_tray.errors)

    # Pack with fewer than 3 stickers fails validation
    repo = PackRepository(tmp_path)
    pack = repo.create_pack("Tiny Pack", "Tester", animated=False)
    repo.set_tray_icon(pack.identifier, tray_bytes)
    sticker_bytes = compress_static_webp(_solid_rgba()).data
    repo.add_sticker(pack.identifier, sticker_bytes, emojis=["🔥"])

    loaded = repo.get_pack(pack.identifier)
    assert loaded is not None
    res = validator.validate_pack(loaded, repo.pack_dir(loaded.identifier))
    assert not res.is_valid
    assert any(e.code == "TOO_FEW_STICKERS" for e in res.errors)

    # Adding 2 more stickers (total 3) makes it valid
    repo.add_sticker(pack.identifier, sticker_bytes, emojis=["😀", "✨"])
    repo.add_sticker(pack.identifier, sticker_bytes, emojis=["🎉"])
    loaded = repo.get_pack(pack.identifier)
    assert loaded is not None
    assert validator.validate_pack(loaded, repo.pack_dir(loaded.identifier)).is_valid

    # Too many emojis (> 3) fails validation
    loaded.stickers[0].emojis = ["😀", "😂", "🔥", "🎉"]
    res_emojis = validator.validate_pack(loaded, repo.pack_dir(loaded.identifier))
    assert not res_emojis.is_valid
    assert any(e.code == "INVALID_EMOJI_COUNT" for e in res_emojis.errors)


def test_pure_python_animated_webp_muxer_produces_valid_decodable_webp():
    f0 = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(f0).ellipse((100, 100, 412, 412), fill=(240, 80, 80, 255))
    f1 = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(f1).ellipse((140, 140, 372, 372), fill=(80, 140, 240, 255))

    w0 = encode_static_webp_bytes(f0, quality=80)
    w1 = encode_static_webp_bytes(f1, quality=80)
    muxed = mux_animated_webp([w0, w1], [120, 180], size=(512, 512))

    info = inspect_webp(muxed)
    assert info.is_animated is True
    assert (info.width, info.height) == (512, 512)
    assert info.frame_count == 2
    assert info.frame_durations_ms == (120, 180)
    assert StickerValidator().validate_sticker_bytes(muxed, expect_animated=True).is_valid

    # Verify Pillow itself decodes both muxed frames cleanly
    with Image.open(io.BytesIO(muxed)) as decoded:
        assert decoded.format == "WEBP"
        assert getattr(decoded, "n_frames", 1) == 2
        assert decoded.size == (512, 512)

