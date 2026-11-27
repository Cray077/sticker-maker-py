package com.stickermaker.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File

object WhatsAppHelper {
    const val AUTHORITY = StickerContentProvider.AUTHORITY
    const val FILE_PROVIDER_AUTHORITY = "com.stickermaker.app.fileprovider"
    private val WHATSAPP_PACKAGES = listOf("com.whatsapp", "com.whatsapp.w4b")

    fun isWhatsAppInstalled(context: Context): Boolean {
        val pm = context.packageManager
        return WHATSAPP_PACKAGES.any { pkg ->
            try {
                pm.getPackageInfo(pkg, 0)
                true
            } catch (_: Exception) {
                false
            }
        }
    }

    fun isPackWhitelisted(context: Context, packId: String): Boolean {
        val resolver = context.contentResolver
        for (pkg in WHATSAPP_PACKAGES) {
            val uri = Uri.Builder()
                .scheme("content")
                .authority("$pkg.provider.sticker_whitelist_check")
                .appendPath("is_whitelisted")
                .appendQueryParameter("authority", AUTHORITY)
                .appendQueryParameter("identifier", packId)
                .build()
            try {
                resolver.query(uri, null, null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst() && cursor.getInt(0) == 1) {
                        return true
                    }
                }
            } catch (_: Exception) {
                // Package not installed or provider unreachable
            }
        }
        return false
    }

    fun buildAddPackIntent(packId: String, packName: String): Intent {
        return Intent().apply {
            action = "com.whatsapp.intent.action.ENABLE_STICKER_PACK"
            putExtra("sticker_pack_id", packId)
            putExtra("sticker_pack_authority", AUTHORITY)
            putExtra("sticker_pack_name", packName)
        }
    }

    fun buildShareMp4Intent(context: Context, mp4File: File, targetWhatsApp: Boolean = false): Intent {
        val uri = FileProvider.getUriForFile(context, FILE_PROVIDER_AUTHORITY, mp4File)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "video/mp4"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            if (targetWhatsApp) {
                setPackage("com.whatsapp")
            }
        }
        return Intent.createChooser(send, "Share Video with Sound (MP4)")
    }
}
