"""Tests for PackRepository, Android ContentProvider contract, p4a hook, and ModelManager."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from sticker_maker.backends.desktop import DesktopWhatsAppBridge
from sticker_maker.core.compressor import compress_static_webp
from sticker_maker.core.model_manager import ModelManager
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.models.validation import (
    ANDROID_PACKAGE_ID,
    CONTENT_PROVIDER_AUTHORITY,
    FILE_PROVIDER_AUTHORITY,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_NS = "http://schemas.android.com/apk/res/android"


def _load_p4a_hook():
    hook_path = REPO_ROOT / "android_src" / "p4a_hook.py"
    spec = importlib.util.spec_from_file_location("p4a_hook", hook_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repository_atomic_versioning_and_uniformity(tmp_path: Path):
    repo = PackRepository(tmp_path)
    pack = repo.create_pack("My Pack", "Author", animated=False)
    assert pack.image_data_version == "1"

    webp = compress_static_webp(Image.new("RGBA", (512, 512), (20, 100, 200, 255))).data
    repo.add_sticker(pack.identifier, webp, emojis=["😎"], is_animated=False)
    reloaded = repo.get_pack(pack.identifier)
    assert reloaded is not None
    assert reloaded.image_data_version == "2"

    # Mixing animated sticker into static pack is blocked
    with pytest.raises(ValueError, match="forbids mixing"):
        repo.add_sticker(pack.identifier, webp, emojis=["🔥"], is_animated=True)

    # Path traversal is blocked
    with pytest.raises(ValueError):
        repo.asset_path(pack.identifier, "../packs.json")


def test_packs_json_matches_java_content_provider_contract(tmp_path: Path):
    repo = PackRepository(tmp_path)
    StickerPipeline().generate_sample_static_pack(repo)

    raw = json.loads(repo.index_path.read_text(encoding="utf-8"))
    pack_obj = raw["packs"][0]
    sticker_obj = pack_obj["stickers"][0]

    java_path = (
        REPO_ROOT
        / "android_src"
        / "java"
        / "com"
        / "stickermaker"
        / "app"
        / "StickerContentProvider.java"
    )
    java_src = java_path.read_text(encoding="utf-8")

    # Authority and package match
    assert f"package {ANDROID_PACKAGE_ID};" in java_src
    assert f'"{CONTENT_PROVIDER_AUTHORITY}"' in java_src

    # Every JSON key Java reads exists in Python's serialized packs.json
    expected_pack_keys = (
        "identifier",
        "name",
        "publisher",
        "tray_image_file",
        "android_play_store_link",
        "ios_app_download_link",
        "publisher_email",
        "publisher_website",
        "privacy_policy_website",
        "license_agreement_website",
        "image_data_version",
        "avoid_cache",
        "animated_sticker_pack",
        "stickers",
    )
    for key in expected_pack_keys:
        assert key in pack_obj, f"Missing pack JSON key: {key}"
        assert f'"{key}"' in java_src, f"Java provider does not reference key: {key}"

    for skey in ("image_file", "emojis", "accessibility_text"):
        assert skey in sticker_obj, f"Missing sticker JSON key: {skey}"
        assert f'"{skey}"' in java_src, f"Java provider does not reference sticker key: {skey}"


def test_p4a_hook_patches_manifest_idempotently(tmp_path: Path):
    hook = _load_p4a_hook()
    dist_dir = tmp_path / "dist"
    manifest_path = dist_dir / "src" / "main" / "AndroidManifest.xml"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
        'package="com.stickermaker.app">\n'
        '    <application android:label="Sticker Maker" />\n'
        "</manifest>\n",
        encoding="utf-8",
    )

    assert hook.patch_android_manifest(manifest_path, package_id=ANDROID_PACKAGE_ID) is True
    # Second call must be a no-op (idempotent)
    assert hook.patch_android_manifest(manifest_path, package_id=ANDROID_PACKAGE_ID) is False

    copied_xml = hook.install_android_resources(dist_dir, REPO_ROOT)
    assert copied_xml.is_file()
    assert "exports/" in copied_xml.read_text(encoding="utf-8")

    root = ET.parse(manifest_path).getroot()
    queries = root.find("queries")
    assert queries is not None
    pkg_names = {p.get(f"{{{ANDROID_NS}}}name") for p in queries.findall("package")}
    assert {"com.whatsapp", "com.whatsapp.w4b"}.issubset(pkg_names)

    app = root.find("application")
    assert app is not None
    providers = {p.get(f"{{{ANDROID_NS}}}name"): p for p in app.findall("provider")}

    wa_provider = providers[f"{ANDROID_PACKAGE_ID}.StickerContentProvider"]
    assert wa_provider.get(f"{{{ANDROID_NS}}}authorities") == CONTENT_PROVIDER_AUTHORITY
    assert wa_provider.get(f"{{{ANDROID_NS}}}exported") == "true"
    assert wa_provider.get(f"{{{ANDROID_NS}}}readPermission") == "com.whatsapp.sticker.READ"

    fp_provider = providers["androidx.core.content.FileProvider"]
    assert fp_provider.get(f"{{{ANDROID_NS}}}authorities") == FILE_PROVIDER_AUTHORITY
    assert fp_provider.get(f"{{{ANDROID_NS}}}exported") == "false"
    assert fp_provider.get(f"{{{ANDROID_NS}}}grantUriPermissions") == "true"


def test_model_manager_first_launch_download_and_checksum(tmp_path: Path):
    payload = b"fake-onnx-model-bytes-for-testing"
    sha = hashlib.sha256(payload).hexdigest()

    class _FakeResp:
        headers = {"Content-Length": str(len(payload))}

        def __init__(self) -> None:
            self._pos = 0

        def read(self, n: int) -> bytes:
            chunk = payload[self._pos : self._pos + n]
            self._pos += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    mgr = ModelManager(
        tmp_path / "models",
        url="https://example.invalid/u2netp.onnx",
        expected_sha256=sha,
    )
    assert mgr.status().available is False

    progress_events: list[tuple[int, int | None]] = []
    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        status = mgr.ensure_downloaded(on_progress=lambda d, t: progress_events.append((d, t)))

    assert status.available is True
    assert status.byte_size == len(payload)
    assert progress_events and progress_events[-1] == (len(payload), len(payload))

    # Mismatched checksum cleans up partial file
    bad_mgr = ModelManager(
        tmp_path / "models_bad",
        url="https://example.invalid/u2netp.onnx",
        expected_sha256="0" * 64,
    )
    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        bad_status = bad_mgr.ensure_downloaded()
    assert bad_status.available is False
    assert "checksum" in (bad_status.error or "").lower()
    assert not bad_mgr.model_path.exists()


def test_desktop_whatsapp_bridge_records_intent(tmp_path: Path):
    repo = PackRepository(tmp_path)
    pack, _ = StickerPipeline().generate_sample_static_pack(repo)

    bridge = DesktopWhatsAppBridge()
    assert bridge.is_pack_whitelisted(pack.identifier) is False

    res = bridge.add_pack_to_whatsapp(pack)
    assert res.ok is True
    assert res.simulated is True
    assert bridge.is_pack_whitelisted(pack.identifier) is True
    assert bridge.sent_intents[0]["sticker_pack_authority"] == CONTENT_PROVIDER_AUTHORITY
