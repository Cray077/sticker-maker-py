"""Phase 1 tests: ONNX cutout masking, EditSpec transforms/filters, video frames, & Pack Builder."""

from __future__ import annotations

import io
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from sticker_maker import android_api
from sticker_maker.core.cutout import MASK_INPUT_SIZE, apply_saliency_mask, remove_background
from sticker_maker.core.image_ops import EditSpec, apply_color_filter, resolve_rgba_color
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.validator import StickerValidator, inspect_webp
from sticker_maker.models.validation import MAX_ANIMATED_STICKER_BYTES, STICKER_SIZE

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_NS = "http://schemas.android.com/apk/res/android"


def _circle_mask_bytes(size=MASK_INPUT_SIZE) -> bytes:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse((60, 60, size[0] - 60, size[1] - 60), fill=255)
    return mask.tobytes()


def test_cutout_saliency_mask_removes_background_and_keeps_subject(tmp_path: Path):
    src = Image.new("RGBA", (400, 400), (220, 80, 60, 255))
    fake_model = tmp_path / "u2netp.onnx"
    fake_model.write_bytes(b"stub-model")

    cut = remove_background(
        src,
        fake_model,
        mask_provider=lambda _b, _w, _h, _p: _circle_mask_bytes(),
        feather_px=0.5,
    )
    assert cut.size == (400, 400)
    # Corner is transparent; center subject stays opaque
    assert cut.getpixel((5, 5))[3] == 0
    assert cut.getpixel((200, 200))[3] == 255

    with pytest.raises(ValueError):
        apply_saliency_mask(src, b"too-short")

    with pytest.raises(FileNotFoundError):
        remove_background(src, tmp_path / "missing.onnx")


def test_edit_spec_transforms_filters_and_preview_png(tmp_path: Path):
    src = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    ImageDraw.Draw(src).rounded_rectangle((20, 20, 280, 180), radius=24, fill=(80, 180, 240, 255))

    for flt in ("none", "vivid", "bw", "warm", "cool"):
        filtered = apply_color_filter(src, flt)
        assert filtered.size == src.size
        assert filtered.getpixel((2, 2))[3] == 0

    assert resolve_rgba_color("#FF00AA") == (255, 0, 170, 255)
    assert resolve_rgba_color("yellow") == (255, 224, 66, 255)

    spec = EditSpec(
        zoom=1.35,
        pan_x=0.1,
        pan_y=-0.05,
        rotate_deg=25.0,
        color_filter="vivid",
        outline_px=10,
        outline_color="yellow",
        caption="PHASE 1",
        caption_position="top",
    )
    pipeline = StickerPipeline()
    preview_png = pipeline.render_preview_png(src, spec)
    with Image.open(io.BytesIO(preview_png)) as decoded:
        assert decoded.format == "PNG"
        assert decoded.size == STICKER_SIZE

    report, validation = pipeline.create_static_sticker(src, edit=spec)
    assert validation.is_valid, validation.errors


def test_pack_builder_crud_and_video_frames_via_android_api(tmp_path: Path):
    base = str(tmp_path)

    # Create animated pack & import extracted PNG video frames
    created = json.loads(android_api.create_pack_json(base, "Clips", "Creator", animated=True))
    assert created["ok"] is True
    pack_id = created["pack"]["identifier"]

    png_frames: list[bytes] = []
    for i in range(6):
        img = Image.new("RGBA", (320, 320), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((40 + i * 14, 60, 180 + i * 14, 200), fill=(255, 110, 60, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_frames.append(buf.getvalue())

    edit_json = json.dumps({"zoom": 1.1, "color_filter": "warm", "caption": "GO!"})
    saved = json.loads(
        android_api.save_video_frames_sticker_json(
            base,
            pack_id,
            png_frames,
            frame_duration_ms=100,
            edit_json=edit_json,
            emojis_csv="🎬,🔥",
        )
    )
    assert saved["ok"] is True, saved
    assert saved["byte_size"] <= MAX_ANIMATED_STICKER_BYTES
    sticker_id = saved["sticker_id"]

    # Verify the generated WebP on disk is valid animated WebP
    detail = json.loads(android_api.get_pack_detail_json(base, pack_id))
    assert detail["ok"] is True
    sticker_path = Path(detail["pack"]["stickers"][0]["image_path"])
    assert sticker_path.is_file()
    info = inspect_webp(sticker_path.read_bytes())
    assert info.is_animated is True
    assert StickerValidator().validate_sticker_bytes(
        sticker_path.read_bytes(), expect_animated=True
    ).is_valid

    # Update pack metadata & sticker emojis -> version bumps
    prev_ver = int(detail["pack"]["image_data_version"])
    meta_res = json.loads(
        android_api.update_pack_metadata_json(base, pack_id, "Renamed Clips", "Alex")
    )
    assert meta_res["ok"] is True
    assert meta_res["pack"]["name"] == "Renamed Clips"
    assert meta_res["pack"]["publisher"] == "Alex"
    assert int(meta_res["pack"]["image_data_version"]) > prev_ver

    emoji_res = json.loads(
        android_api.update_sticker_emojis_json(base, pack_id, sticker_id, "😂,✨,🎉")
    )
    assert emoji_res["ok"] is True
    assert emoji_res["pack"]["stickers"][0]["emojis"] == ["😂", "✨", "🎉"]

    # Set tray icon from PNG bytes
    tray_res = json.loads(android_api.set_tray_icon_from_png_json(base, pack_id, png_frames[0]))
    assert tray_res["ok"] is True
    assert Path(tray_res["pack"]["tray_icon_path"]).is_file()

    # Delete sticker -> removes file from disk
    del_res = json.loads(android_api.delete_sticker_json(base, pack_id, sticker_id))
    assert del_res["ok"] is True
    assert del_res["removed"] is True
    assert not sticker_path.exists()
    assert del_res["pack"]["sticker_count"] == 0


def test_manifest_registers_phase1_activities():
    manifest = REPO_ROOT / "app" / "src" / "main" / "AndroidManifest.xml"
    root = ET.parse(manifest).getroot()
    app = root.find("application")
    assert app is not None
    activities = {a.get(f"{{{ANDROID_NS}}}name") for a in app.findall("activity")}
    assert {".MainActivity", ".PackDetailActivity", ".StickerEditorActivity"}.issubset(activities)
