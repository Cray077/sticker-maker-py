"""Atomic pack storage shared with Android StickerContentProvider.java."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from sticker_maker.models.pack import (
    PACK_ID_PATTERN,
    SAFE_FILENAME_PATTERN,
    StickerItem,
    StickerPack,
    generate_id,
)

SCHEMA_VERSION = 1


class PackRepository:
    """Manages packs.json and per-pack asset directories on disk.

    Directory layout under `base_dir` (Android `context.getFilesDir()`):
        packs.json
        packs/<pack_id>/tray.png
        packs/<pack_id>/<sticker_id>.webp
        packs/<pack_id>/audio/<sticker_id>.m4a
        exports/<sticker_id>_sound.mp4
    """

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.packs_dir = self.base_dir / "packs"
        self.exports_dir = self.base_dir / "exports"
        self.models_dir = self.base_dir / "models"
        self.index_path = self.base_dir / "packs.json"

        self.packs_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    def pack_dir(self, pack_id: str) -> Path:
        self._assert_safe_pack_id(pack_id)
        return self.packs_dir / pack_id

    def asset_path(self, pack_id: str, filename: str) -> Path:
        self._assert_safe_pack_id(pack_id)
        if not SAFE_FILENAME_PATTERN.match(filename):
            raise ValueError(f"Unsafe asset filename: {filename!r}")
        return self.pack_dir(pack_id) / filename

    def audio_dir(self, pack_id: str) -> Path:
        path = self.pack_dir(pack_id) / "audio"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def list_packs(self) -> list[StickerPack]:
        if not self.index_path.exists():
            return []
        raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        return [StickerPack.from_dict(item) for item in raw.get("packs", [])]

    def get_pack(self, pack_id: str) -> StickerPack | None:
        for pack in self.list_packs():
            if pack.identifier == pack_id:
                return pack
        return None

    def create_pack(
        self,
        name: str,
        publisher: str,
        *,
        animated: bool = False,
        identifier: str | None = None,
    ) -> StickerPack:
        pack_id = identifier or generate_id("pack")
        self._assert_safe_pack_id(pack_id)

        packs = self.list_packs()
        if any(p.identifier == pack_id for p in packs):
            raise ValueError(f"Pack with identifier {pack_id!r} already exists")

        pack = StickerPack(
            identifier=pack_id,
            name=name.strip(),
            publisher=publisher.strip(),
            animated_sticker_pack=animated,
        )
        self.pack_dir(pack_id).mkdir(parents=True, exist_ok=True)
        packs.append(pack)
        self._write_index(packs)
        return pack

    def save_pack(self, pack: StickerPack, *, bump_version: bool = True) -> StickerPack:
        """Upsert a pack and atomically update packs.json."""
        self._assert_safe_pack_id(pack.identifier)
        self.pack_dir(pack.identifier).mkdir(parents=True, exist_ok=True)

        packs = self.list_packs()
        replaced = False
        for idx, existing in enumerate(packs):
            if existing.identifier == pack.identifier:
                if bump_version:
                    pack.bump_version()
                packs[idx] = pack
                replaced = True
                break
        if not replaced:
            packs.append(pack)

        self._write_index(packs)
        return pack

    def add_sticker(
        self,
        pack_id: str,
        sticker_bytes: bytes,
        *,
        emojis: list[str] | None = None,
        accessibility_text: str = "",
        sticker_id: str | None = None,
        is_animated: bool | None = None,
    ) -> StickerItem:
        """Persist a sticker WebP file into a pack and update packs.json atomically."""
        pack = self.get_pack(pack_id)
        if pack is None:
            raise KeyError(f"Unknown pack: {pack_id!r}")

        if is_animated is not None and is_animated != pack.animated_sticker_pack:
            expected = "animated" if pack.animated_sticker_pack else "static"
            actual = "animated" if is_animated else "static"
            raise ValueError(
                f"Cannot add {actual} sticker to {expected} pack {pack_id!r}: "
                "WhatsApp forbids mixing static and animated stickers in one pack."
            )

        sid = sticker_id or generate_id("stk")
        filename = f"{sid}.webp"
        target = self.asset_path(pack_id, filename)
        self._atomic_write_bytes(target, sticker_bytes)

        item = StickerItem(
            id=sid,
            image_file=filename,
            emojis=list(emojis) if emojis else ["😀"],
            accessibility_text=accessibility_text,
        )
        pack.stickers.append(item)
        self.save_pack(pack, bump_version=True)
        return item

    def set_tray_icon(self, pack_id: str, png_bytes: bytes, filename: str = "tray.png") -> Path:
        pack = self.get_pack(pack_id)
        if pack is None:
            raise KeyError(f"Unknown pack: {pack_id!r}")
        target = self.asset_path(pack_id, filename)
        self._atomic_write_bytes(target, png_bytes)
        pack.tray_image_file = filename
        self.save_pack(pack, bump_version=True)
        return target

    def update_pack_metadata(
        self,
        pack_id: str,
        *,
        name: str | None = None,
        publisher: str | None = None,
    ) -> StickerPack:
        pack = self.get_pack(pack_id)
        if pack is None:
            raise KeyError(f"Unknown pack: {pack_id!r}")
        if name is not None:
            cleaned = name.strip()
            if not cleaned:
                raise ValueError("Pack name cannot be empty")
            pack.name = cleaned
        if publisher is not None:
            cleaned_pub = publisher.strip()
            if not cleaned_pub:
                raise ValueError("Pack publisher cannot be empty")
            pack.publisher = cleaned_pub
        return self.save_pack(pack, bump_version=True)

    def update_sticker_emojis(
        self,
        pack_id: str,
        sticker_id: str,
        emojis: list[str],
    ) -> StickerItem:
        pack = self.get_pack(pack_id)
        if pack is None:
            raise KeyError(f"Unknown pack: {pack_id!r}")
        cleaned = [e.strip() for e in emojis if e.strip()][:3]
        if not cleaned:
            raise ValueError("Sticker must have between 1 and 3 emojis")
        for item in pack.stickers:
            if item.id == sticker_id:
                item.emojis = cleaned
                self.save_pack(pack, bump_version=True)
                return item
        raise KeyError(f"Sticker {sticker_id!r} not found in pack {pack_id!r}")

    def remove_sticker(self, pack_id: str, sticker_id: str) -> bool:
        pack = self.get_pack(pack_id)
        if pack is None:
            raise KeyError(f"Unknown pack: {pack_id!r}")
        target_item = next((s for s in pack.stickers if s.id == sticker_id), None)
        if target_item is None:
            return False

        pack.stickers = [s for s in pack.stickers if s.id != sticker_id]
        self.save_pack(pack, bump_version=True)

        img_path = self.asset_path(pack_id, target_item.image_file)
        img_path.unlink(missing_ok=True)
        if target_item.audio_file:
            (self.pack_dir(pack_id) / target_item.audio_file).unlink(missing_ok=True)
        return True

    def delete_pack(self, pack_id: str) -> bool:
        self._assert_safe_pack_id(pack_id)
        packs = self.list_packs()
        remaining = [p for p in packs if p.identifier != pack_id]
        if len(remaining) == len(packs):
            return False

        self._write_index(remaining)
        pdir = self.pack_dir(pack_id)
        if pdir.exists():
            shutil.rmtree(pdir)
        return True

    def _write_index(self, packs: list[StickerPack]) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "packs": [p.to_dict() for p in packs],
        }
        data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self._atomic_write_bytes(self.index_path, data)

    @staticmethod
    def _atomic_write_bytes(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f".{path.name}.tmp")
        tmp_path.write_bytes(data)
        os.replace(tmp_path, path)

    @staticmethod
    def _assert_safe_pack_id(pack_id: str) -> None:
        if not PACK_ID_PATTERN.match(pack_id):
            raise ValueError(f"Invalid pack identifier: {pack_id!r}")
