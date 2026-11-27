"""python-for-android build hook for Sticker Maker.

Injects the WhatsApp StickerContentProvider, AndroidX FileProvider, and
Android 11+ <queries> block into the generated AndroidManifest.xml and copies
res/xml/file_paths.xml into the Gradle project before APK compilation.

Pure helper functions are exposed so the manifest patching logic can be
unit-tested directly on Windows without running Buildozer.
"""

from __future__ import annotations

import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)

DEFAULT_PACKAGE_ID = "com.stickermaker.app"
WHATSAPP_PACKAGES = ("com.whatsapp", "com.whatsapp.w4b")


def _attr(name: str) -> str:
    return f"{{{ANDROID_NS}}}{name}"


def patch_android_manifest(
    manifest_path: Path,
    package_id: str = DEFAULT_PACKAGE_ID,
) -> bool:
    """Idempotently patch AndroidManifest.xml with WhatsApp providers & queries.

    Returns True if any changes were written.
    """
    tree = ET.parse(manifest_path)
    root = tree.getroot()
    changed = False

    # 1. Ensure <queries> contains WhatsApp & WhatsApp Business packages (API 30+)
    queries_el = root.find("queries")
    if queries_el is None:
        queries_el = ET.SubElement(root, "queries")
        changed = True

    existing_pkgs = {
        pkg.get(_attr("name"))
        for pkg in queries_el.findall("package")
        if pkg.get(_attr("name"))
    }
    for wa_pkg in WHATSAPP_PACKAGES:
        if wa_pkg not in existing_pkgs:
            ET.SubElement(queries_el, "package", {_attr("name"): wa_pkg})
            changed = True

    # 2. Inject providers inside <application>
    app_el = root.find("application")
    if app_el is None:
        raise ValueError(f"Manifest at {manifest_path} is missing <application> element")

    existing_providers = {
        p.get(_attr("name"))
        for p in app_el.findall("provider")
        if p.get(_attr("name"))
    }

    sticker_provider_cls = f"{package_id}.StickerContentProvider"
    sticker_authority = f"{package_id}.stickercontentprovider"
    if sticker_provider_cls not in existing_providers:
        ET.SubElement(
            app_el,
            "provider",
            {
                _attr("name"): sticker_provider_cls,
                _attr("authorities"): sticker_authority,
                _attr("enabled"): "true",
                _attr("exported"): "true",
                _attr("readPermission"): "com.whatsapp.sticker.READ",
            },
        )
        changed = True

    file_provider_cls = "androidx.core.content.FileProvider"
    file_authority = f"{package_id}.fileprovider"
    if file_provider_cls not in existing_providers:
        fp_el = ET.SubElement(
            app_el,
            "provider",
            {
                _attr("name"): file_provider_cls,
                _attr("authorities"): file_authority,
                _attr("exported"): "false",
                _attr("grantUriPermissions"): "true",
            },
        )
        ET.SubElement(
            fp_el,
            "meta-data",
            {
                _attr("name"): "android.support.FILE_PROVIDER_PATHS",
                _attr("resource"): "@xml/file_paths",
            },
        )
        changed = True

    if changed:
        ET.indent(tree, space="    ")
        tree.write(manifest_path, encoding="utf-8", xml_declaration=True)

    return changed


def install_android_resources(dist_dir: Path, project_root: Path) -> Path:
    """Copy android_src/res/xml/file_paths.xml into the p4a Gradle dist."""
    src_xml = project_root / "android_src" / "res" / "xml" / "file_paths.xml"
    dest_dir = dist_dir / "src" / "main" / "res" / "xml"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_xml = dest_dir / "file_paths.xml"
    shutil.copy2(src_xml, dest_xml)
    return dest_xml


def before_apk_build(toolchain) -> None:  # pragma: no cover - invoked by p4a on Linux
    """python-for-android hook entry point executed before Gradle runs."""
    dist_dir = Path(toolchain.dist.dist_dir)
    manifest_path = dist_dir / "src" / "main" / "AndroidManifest.xml"
    project_root = Path(__file__).resolve().parent.parent
    package_id = getattr(toolchain.args, "package", DEFAULT_PACKAGE_ID) or DEFAULT_PACKAGE_ID

    if manifest_path.exists():
        patch_android_manifest(manifest_path, package_id=package_id)
    install_android_resources(dist_dir, project_root)
