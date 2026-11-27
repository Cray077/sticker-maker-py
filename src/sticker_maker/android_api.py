"""JSON-based Python entrypoints invoked from Android Kotlin/Java via Chaquopy.

All functions accept primitive arguments (`str`, `bool`, `int`, `bytes`) and return
UTF-8 JSON strings (or raw PNG bytes for live editor previews) so Android callers
get a clean, strongly structured contract that is 100% unit-testable with pytest.
"""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image

from sticker_maker.core.image_ops import EditSpec
from sticker_maker.core.model_manager import ModelManager
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.core.validator import StickerValidator
from sticker_maker.models.pack import StickerPack


def _ok(**payload: Any) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str, **extra: Any) -> str:
    return json.dumps({"ok": False, "error": message, **extra}, ensure_ascii=False)


def _parse_edit_spec(edit_json: str | None) -> EditSpec:
    if not edit_json:
        return EditSpec()
    data = json.loads(edit_json)
    fit_mode = data.get("fit_mode", "contain")
    if fit_mode not in ("contain", "cover"):
        fit_mode = "contain"
    color_filter = data.get("color_filter", "none")
    if color_filter not in ("none", "vivid", "bw", "warm", "cool"):
        color_filter = "none"
    caption_pos = data.get("caption_position", "bottom")
    if caption_pos not in ("top", "center", "bottom"):
        caption_pos = "bottom"

    return EditSpec(
        fit_mode=fit_mode,
        padding=int(data.get("padding", 16)),
        zoom=float(data.get("zoom", 1.0)),
        pan_x=float(data.get("pan_x", 0.0)),
        pan_y=float(data.get("pan_y", 0.0)),
        rotate_deg=float(data.get("rotate_deg", 0.0)),
        remove_bg=bool(data.get("remove_bg", False)),
        color_filter=color_filter,
        outline_px=max(0, int(data.get("outline_px", 0))),
        outline_color=str(data.get("outline_color", "white")),
        caption=str(data.get("caption", "")),
        caption_position=caption_pos,
        caption_color=str(data.get("caption_color", "white")),
    )


def _serialize_pack_summary(
    pack: StickerPack,
    repo: PackRepository,
    validator: StickerValidator,
) -> dict[str, Any]:
    pdir = repo.pack_dir(pack.identifier)
    val = validator.validate_pack(pack, pdir)
    tray_path = pdir / pack.tray_image_file
    return {
        "identifier": pack.identifier,
        "name": pack.name,
        "publisher": pack.publisher,
        "animated": pack.animated_sticker_pack,
        "image_data_version": pack.image_data_version,
        "sticker_count": len(pack.stickers),
        "tray_icon_path": str(tray_path) if tray_path.is_file() else "",
        "is_valid": val.is_valid,
        "errors": [e.message for e in val.errors],
        "warnings": [w.message for w in val.warnings],
    }


def _serialize_pack_detail(
    pack: StickerPack,
    repo: PackRepository,
    validator: StickerValidator,
) -> dict[str, Any]:
    summary = _serialize_pack_summary(pack, repo, validator)
    pdir = repo.pack_dir(pack.identifier)
    summary["stickers"] = [
        {
            "id": s.id,
            "image_file": s.image_file,
            "image_path": str(pdir / s.image_file),
            "emojis": list(s.emojis),
            "accessibility_text": s.accessibility_text,
            "has_sound": s.has_sound,
        }
        for s in pack.stickers
    ]
    return summary


def list_packs_json(files_dir: str) -> str:
    """List all stored packs with live WhatsApp spec-compliance status."""
    repo = PackRepository(Path(files_dir))
    validator = StickerValidator()
    packs = [_serialize_pack_summary(p, repo, validator) for p in repo.list_packs()]
    return _ok(packs=packs)


def get_pack_detail_json(files_dir: str, pack_id: str) -> str:
    """Return full pack metadata and sticker list for the Pack Builder screen."""
    repo = PackRepository(Path(files_dir))
    pack = repo.get_pack(pack_id)
    if pack is None:
        return _err(f"Pack not found: {pack_id}")
    detail = _serialize_pack_detail(pack, repo, StickerValidator())
    return _ok(pack=detail)


def create_pack_json(
    files_dir: str,
    name: str,
    publisher: str = "Sticker Maker",
    animated: bool = False,
) -> str:
    """Create an empty static or animated sticker pack."""
    try:
        clean_name = name.strip()
        if not clean_name:
            return _err("Pack name cannot be empty.")
        repo = PackRepository(Path(files_dir))
        pack = repo.create_pack(
            name=clean_name,
            publisher=publisher.strip() or "Sticker Maker",
            animated=bool(animated),
        )
        summary = _serialize_pack_summary(pack, repo, StickerValidator())
        return _ok(pack=summary)
    except Exception as exc:
        return _err(str(exc))


def update_pack_metadata_json(
    files_dir: str,
    pack_id: str,
    name: str,
    publisher: str,
) -> str:
    """Update a pack's name & publisher and bump image_data_version."""
    try:
        repo = PackRepository(Path(files_dir))
        pack = repo.update_pack_metadata(pack_id, name=name, publisher=publisher)
        return _ok(pack=_serialize_pack_detail(pack, repo, StickerValidator()))
    except Exception as exc:
        return _err(str(exc))


def update_sticker_emojis_json(
    files_dir: str,
    pack_id: str,
    sticker_id: str,
    emojis_csv: str,
) -> str:
    """Update a sticker's 1-3 emoji tags."""
    try:
        repo = PackRepository(Path(files_dir))
        emojis = [e.strip() for e in emojis_csv.split(",") if e.strip()][:3]
        repo.update_sticker_emojis(pack_id, sticker_id, emojis)
        pack = repo.get_pack(pack_id)
        assert pack is not None
        return _ok(pack=_serialize_pack_detail(pack, repo, StickerValidator()))
    except Exception as exc:
        return _err(str(exc))


def delete_sticker_json(files_dir: str, pack_id: str, sticker_id: str) -> str:
    """Delete a sticker from a pack and bump image_data_version."""
    try:
        repo = PackRepository(Path(files_dir))
        removed = repo.remove_sticker(pack_id, sticker_id)
        pack = repo.get_pack(pack_id)
        if pack is None:
            return _err(f"Pack not found: {pack_id}")
        return _ok(removed=removed, pack=_serialize_pack_detail(pack, repo, StickerValidator()))
    except Exception as exc:
        return _err(str(exc))


def set_tray_icon_from_png_json(files_dir: str, pack_id: str, image_bytes: bytes) -> str:
    """Generate and persist a valid 96x96 PNG tray icon for a pack."""
    try:
        repo = PackRepository(Path(files_dir))
        pipeline = StickerPipeline()
        tray_bytes, val = pipeline.create_tray_icon(bytes(image_bytes))
        if not val.is_valid:
            return _err("; ".join(e.message for e in val.errors))
        repo.set_tray_icon(pack_id, tray_bytes)
        pack = repo.get_pack(pack_id)
        assert pack is not None
        return _ok(pack=_serialize_pack_detail(pack, repo, pipeline.validator))
    except Exception as exc:
        return _err(str(exc))


def render_editor_preview_png(
    files_dir: str,
    source_bytes: bytes,
    edit_json: str = "{}",
) -> bytes:
    """Render a WYSIWYG 512x512 RGBA PNG preview for StickerEditorActivity."""
    repo = PackRepository(Path(files_dir))
    model_path = ModelManager(repo.models_dir).model_path
    spec = _parse_edit_spec(edit_json)
    pipeline = StickerPipeline()
    return pipeline.render_preview_png(bytes(source_bytes), spec, model_path=model_path)


def save_edited_sticker_json(
    files_dir: str,
    pack_id: str,
    source_bytes: bytes,
    is_gif: bool = False,
    edit_json: str = "{}",
    emojis_csv: str = "😀",
) -> str:
    """Apply full EditSpec to an image or GIF, compress to WhatsApp WebP, and save to pack."""
    try:
        raw_bytes = bytes(source_bytes)
        repo = PackRepository(Path(files_dir))
        pack = repo.get_pack(pack_id)
        if pack is None:
            return _err(f"Pack not found: {pack_id}")

        spec = _parse_edit_spec(edit_json)
        model_path = ModelManager(repo.models_dir).model_path
        pipeline = StickerPipeline()
        emojis = [e.strip() for e in emojis_csv.split(",") if e.strip()][:3] or ["😀"]

        if is_gif or pack.animated_sticker_pack:
            if not pack.animated_sticker_pack:
                return _err(
                    "This is a static pack. Create an animated pack for GIF/video stickers "
                    "(WhatsApp does not allow mixing static and animated stickers)."
                )
            if not is_gif:
                return _err("Animated packs require a GIF or short video.")
            report, validation = pipeline.create_animated_sticker_from_gif(raw_bytes, edit=spec)
            sticker_is_animated = True
        else:
            report, validation = pipeline.create_static_sticker(
                raw_bytes,
                edit=spec,
                model_path=model_path,
            )
            sticker_is_animated = False

        if not validation.is_valid:
            return _err("; ".join(e.message for e in validation.errors))

        item = repo.add_sticker(
            pack_id,
            report.data,
            emojis=emojis,
            accessibility_text=spec.caption.strip() or "Custom sticker",
            is_animated=sticker_is_animated,
        )

        # Auto-generate 96x96 tray icon from the first sticker (rendered with edits!) if missing
        tray_path = repo.pack_dir(pack_id) / pack.tray_image_file
        if not tray_path.is_file():
            tray_source: Image.Image | bytes = (
                pipeline.render_canvas(raw_bytes, spec, model_path=model_path)
                if not sticker_is_animated
                else raw_bytes
            )
            tray_bytes, tray_val = pipeline.create_tray_icon(tray_source)
            if tray_val.is_valid:
                repo.set_tray_icon(pack_id, tray_bytes)

        updated = repo.get_pack(pack_id)
        assert updated is not None
        return _ok(
            sticker_id=item.id,
            byte_size=report.byte_size,
            quality=report.quality,
            pack=_serialize_pack_detail(updated, repo, pipeline.validator),
        )
    except Exception as exc:
        return _err(str(exc))


def save_video_frames_sticker_json(
    files_dir: str,
    pack_id: str,
    png_frames: Sequence[bytes],
    frame_duration_ms: int = 100,
    edit_json: str = "{}",
    emojis_csv: str = "🎬",
) -> str:
    """Convert extracted video PNG frames into an animated WhatsApp WebP sticker."""
    try:
        repo = PackRepository(Path(files_dir))
        pack = repo.get_pack(pack_id)
        if pack is None:
            return _err(f"Pack not found: {pack_id}")
        if not pack.animated_sticker_pack:
            return _err("Video stickers can only be added to an animated pack.")

        decoded_frames: list[Image.Image] = []
        for raw in png_frames:
            with Image.open(io.BytesIO(bytes(raw))) as img:
                decoded_frames.append(img.convert("RGBA"))

        if len(decoded_frames) < 2:
            return _err("Video clip must produce at least 2 frames.")

        spec = _parse_edit_spec(edit_json)
        pipeline = StickerPipeline()
        durations = [max(8, int(frame_duration_ms))] * len(decoded_frames)
        report, validation = pipeline.create_animated_sticker_from_frames(
            decoded_frames,
            durations,
            edit=spec,
        )
        if not validation.is_valid:
            return _err("; ".join(e.message for e in validation.errors))

        emojis = [e.strip() for e in emojis_csv.split(",") if e.strip()][:3] or ["🎬"]
        item = repo.add_sticker(
            pack_id,
            report.data,
            emojis=emojis,
            accessibility_text=spec.caption.strip() or "Animated video sticker",
            is_animated=True,
        )

        tray_path = repo.pack_dir(pack_id) / pack.tray_image_file
        if not tray_path.is_file():
            tray_bytes, tray_val = pipeline.create_tray_icon(decoded_frames[0])
            if tray_val.is_valid:
                repo.set_tray_icon(pack_id, tray_bytes)

        updated = repo.get_pack(pack_id)
        assert updated is not None
        return _ok(
            sticker_id=item.id,
            byte_size=report.byte_size,
            quality=report.quality,
            frame_count=report.frame_count,
            total_duration_ms=report.total_duration_ms,
            pack=_serialize_pack_detail(updated, repo, pipeline.validator),
        )
    except Exception as exc:
        return _err(str(exc))


def add_media_to_pack_json(
    files_dir: str,
    pack_id: str,
    media_bytes: bytes,
    is_gif: bool = False,
    caption: str = "",
    outline_px: int = 10,
    emojis_csv: str = "😀",
) -> str:
    """Backwards-compatible wrapper around save_edited_sticker_json."""
    edit_json = json.dumps({"caption": caption, "outline_px": outline_px})
    return save_edited_sticker_json(
        files_dir,
        pack_id,
        media_bytes,
        is_gif=is_gif,
        edit_json=edit_json,
        emojis_csv=emojis_csv,
    )


def generate_sample_pack_json(files_dir: str, animated: bool = False) -> str:
    """Generate a valid 3-sticker sample pack (static or animated) for quick testing."""
    try:
        repo = PackRepository(Path(files_dir))
        pipeline = StickerPipeline()
        if animated:
            pack, validation = pipeline.generate_sample_animated_pack(repo)
        else:
            pack, validation = pipeline.generate_sample_static_pack(repo)

        if not validation.is_valid:
            return _err("; ".join(e.message for e in validation.errors))

        return _ok(pack=_serialize_pack_detail(pack, repo, pipeline.validator))
    except Exception as exc:
        return _err(str(exc))


def delete_pack_json(files_dir: str, pack_id: str) -> str:
    """Delete a sticker pack and its files."""
    try:
        repo = PackRepository(Path(files_dir))
        deleted = repo.delete_pack(pack_id)
        return _ok(deleted=deleted)
    except Exception as exc:
        return _err(str(exc))


def get_model_status_json(files_dir: str) -> str:
    """Return current status of the first-launch u2netp.onnx cutout model."""
    repo = PackRepository(Path(files_dir))
    status = ModelManager(repo.models_dir).status()
    return _ok(
        available=status.available,
        byte_size=status.byte_size,
        path=str(status.path),
        error=status.error,
    )


def ensure_model_downloaded_json(files_dir: str) -> str:
    """Download u2netp.onnx on first launch if missing."""
    repo = PackRepository(Path(files_dir))
    status = ModelManager(repo.models_dir).ensure_downloaded()
    return _ok(
        available=status.available,
        byte_size=status.byte_size,
        path=str(status.path),
        error=status.error,
    )
