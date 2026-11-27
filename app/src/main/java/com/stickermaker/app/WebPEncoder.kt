package com.stickermaker.app

import android.graphics.Bitmap
import android.os.Build
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer

/**
 * Native Android WebP encoder backed by Android's built-in libwebp.
 *
 * Called from Python (`sticker_maker.core.webp_codec`) via Chaquopy because
 * Chaquopy's prebuilt Pillow wheels do not bundle `_webp.so`.
 */
object WebPEncoder {

    @JvmStatic
    @Suppress("DEPRECATION")
    fun encodeRgba(rgbaBytes: ByteArray, width: Int, height: Int, quality: Int): ByteArray {
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        try {
            // Android ARGB_8888 byte buffer layout is R, G, B, A — matching Pillow RGBA.tobytes().
            bitmap.copyPixelsFromBuffer(ByteBuffer.wrap(rgbaBytes))
            val out = ByteArrayOutputStream()
            val fmt = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                Bitmap.CompressFormat.WEBP_LOSSY
            } else {
                Bitmap.CompressFormat.WEBP
            }
            val clampedQuality = quality.coerceIn(0, 100)
            if (!bitmap.compress(fmt, clampedQuality, out)) {
                throw IllegalStateException("Android Bitmap.compress(WEBP) returned false")
            }
            return out.toByteArray()
        } finally {
            bitmap.recycle()
        }
    }
}
