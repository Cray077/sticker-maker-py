package com.stickermaker.app

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import java.io.ByteArrayOutputStream
import kotlin.math.max
import kotlin.math.min

/**
 * Extracts bounded frames (<= 10 s, scaled <= 512 px) from short Android videos
 * using the platform's built-in MediaMetadataRetriever (zero APK bloat).
 */
object VideoFrameExtractor {
    const val MAX_DURATION_MS = 10_000L

    data class ExtractedClip(
        val pngFrames: List<ByteArray>,
        val frameDurationMs: Int
    )

    fun getVideoDurationMs(context: Context, uri: Uri): Long {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(context, uri)
            retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 3000L
        } finally {
            retriever.release()
        }
    }

    fun decodeVideoFramePng(context: Context, uri: Uri, timeMs: Long = 0L): ByteArray {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(context, uri)
            val bmp = retriever.getFrameAtTime(
                max(0L, timeMs) * 1000L,
                MediaMetadataRetriever.OPTION_CLOSEST_SYNC
            ) ?: throw IllegalStateException("Could not decode frame from video")
            bitmapToScaledPng(bmp, maxDim = 512)
        } finally {
            retriever.release()
        }
    }

    fun extractFramesAsPng(
        context: Context,
        uri: Uri,
        startMs: Long,
        endMs: Long,
        fps: Int = 10
    ): ExtractedClip {
        val retriever = MediaMetadataRetriever()
        try {
            retriever.setDataSource(context, uri)
            val totalDuration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull() ?: 3000L

            val safeStart = startMs.coerceIn(0L, max(0L, totalDuration - 200L))
            val safeEnd = min(totalDuration, min(endMs, safeStart + MAX_DURATION_MS))
            val clipDuration = max(200L, safeEnd - safeStart)

            val stepMs = max(50, 1000 / max(4, min(15, fps)))
            val targetCount = (clipDuration / stepMs).toInt().coerceIn(2, 60)
            val actualStepMs = max(16, (clipDuration / targetCount).toInt())

            val frames = ArrayList<ByteArray>(targetCount)
            for (i in 0 until targetCount) {
                val timeUs = (safeStart + i.toLong() * actualStepMs) * 1000L
                val raw = retriever.getFrameAtTime(timeUs, MediaMetadataRetriever.OPTION_CLOSEST)
                    ?: retriever.getFrameAtTime(timeUs, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                if (raw != null) {
                    frames.add(bitmapToScaledPng(raw, maxDim = 512))
                }
            }
            if (frames.size < 2) {
                throw IllegalStateException("Unable to extract enough frames from the selected video.")
            }
            return ExtractedClip(pngFrames = frames, frameDurationMs = actualStepMs)
        } finally {
            retriever.release()
        }
    }

    fun bitmapToScaledPng(bitmap: Bitmap, maxDim: Int = 512): ByteArray {
        val w = bitmap.width
        val h = bitmap.height
        val scaled = if (w > maxDim || h > maxDim) {
            val ratio = min(maxDim.toFloat() / w, maxDim.toFloat() / h)
            val nw = max(1, (w * ratio).toInt())
            val nh = max(1, (h * ratio).toInt())
            Bitmap.createScaledBitmap(bitmap, nw, nh, true)
        } else {
            bitmap
        }
        try {
            val out = ByteArrayOutputStream()
            scaled.compress(Bitmap.CompressFormat.PNG, 100, out)
            return out.toByteArray()
        } finally {
            if (scaled !== bitmap) {
                scaled.recycle()
            }
            bitmap.recycle()
        }
    }
}
