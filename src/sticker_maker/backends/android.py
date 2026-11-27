"""Android Pyjnius bridge for WhatsApp ContentProvider intents & FileProvider sharing."""

from __future__ import annotations

from pathlib import Path

from sticker_maker.backends.base import ActionResult
from sticker_maker.models.pack import StickerPack
from sticker_maker.models.validation import (
    CONTENT_PROVIDER_AUTHORITY,
    FILE_PROVIDER_AUTHORITY,
)

ADD_PACK_REQUEST_CODE = 200
WHATSAPP_PACKAGES = ("com.whatsapp", "com.whatsapp.w4b")


class AndroidWhatsAppBridge:
    """Invokes Android WhatsApp intents and queries via Pyjnius."""

    def _activity(self):
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        return PythonActivity.mActivity

    def is_whatsapp_installed(self) -> bool:
        try:
            activity = self._activity()
            pm = activity.getPackageManager()
            for pkg in WHATSAPP_PACKAGES:
                try:
                    pm.getPackageInfo(pkg, 0)
                    return True
                except Exception:
                    continue
            return False
        except Exception:
            return False

    def is_pack_whitelisted(self, pack_id: str) -> bool:
        try:
            from jnius import autoclass

            Uri = autoclass("android.net.Uri")
            activity = self._activity()
            resolver = activity.getContentResolver()

            for pkg in WHATSAPP_PACKAGES:
                authority = f"{pkg}.provider.sticker_whitelist_check"
                uri = (
                    Uri.Builder()
                    .scheme("content")
                    .authority(authority)
                    .appendPath("is_whitelisted")
                    .appendQueryParameter("authority", CONTENT_PROVIDER_AUTHORITY)
                    .appendQueryParameter("identifier", pack_id)
                    .build()
                )
                cursor = resolver.query(uri, None, None, None, None)
                if cursor is not None:
                    try:
                        if cursor.moveToFirst():
                            if cursor.getInt(0) == 1:
                                return True
                    finally:
                        cursor.close()
            return False
        except Exception:
            return False

    def add_pack_to_whatsapp(self, pack: StickerPack) -> ActionResult:
        try:
            from jnius import autoclass

            Intent = autoclass("android.content.Intent")
            activity = self._activity()

            intent = Intent()
            intent.setAction("com.whatsapp.intent.action.ENABLE_STICKER_PACK")
            intent.putExtra("sticker_pack_id", pack.identifier)
            intent.putExtra("sticker_pack_authority", CONTENT_PROVIDER_AUTHORITY)
            intent.putExtra("sticker_pack_name", pack.name)

            activity.startActivityForResult(intent, ADD_PACK_REQUEST_CODE)
            return ActionResult(
                ok=True,
                message=f"Sent '{pack.name}' to WhatsApp for import.",
            )
        except Exception as exc:
            return ActionResult(
                ok=False,
                message=f"Failed to launch WhatsApp sticker import: {exc}",
            )

    def share_sound_mp4(self, mp4_path: Path, *, target_whatsapp: bool = False) -> ActionResult:
        if not mp4_path.is_file():
            return ActionResult(ok=False, message=f"MP4 file not found: {mp4_path}")

        try:
            from jnius import autoclass

            File = autoclass("java.io.File")
            Intent = autoclass("android.content.Intent")
            FileProvider = autoclass("androidx.core.content.FileProvider")
            activity = self._activity()

            java_file = File(str(mp4_path))
            content_uri = FileProvider.getUriForFile(activity, FILE_PROVIDER_AUTHORITY, java_file)

            intent = Intent(Intent.ACTION_SEND)
            intent.setType("video/mp4")
            intent.putExtra(Intent.EXTRA_STREAM, content_uri)
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            if target_whatsapp:
                intent.setPackage("com.whatsapp")

            chooser = Intent.createChooser(intent, "Share Video with Sound (MP4)")
            activity.startActivity(chooser)
            return ActionResult(ok=True, message=f"Opened share sheet for {mp4_path.name}.")
        except Exception as exc:
            return ActionResult(ok=False, message=f"Failed to share MP4: {exc}")
