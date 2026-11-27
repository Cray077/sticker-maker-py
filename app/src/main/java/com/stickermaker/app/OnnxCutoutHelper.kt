package com.stickermaker.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.graphics.Bitmap
import java.io.File
import java.nio.ByteBuffer
import java.nio.FloatBuffer
import java.util.Collections

/**
 * On-device U2-NetP (`u2netp.onnx`) background segmentation helper backed by
 * Microsoft ONNX Runtime Android. Invoked from Python (`sticker_maker.core.cutout`).
 */
object OnnxCutoutHelper {
    private const val INPUT_SIZE = 320
    private val MEAN = floatArrayOf(0.485f, 0.456f, 0.406f)
    private val STD = floatArrayOf(0.229f, 0.224f, 0.225f)

    @Volatile
    private var cachedPath: String? = null
    private var cachedSession: OrtSession? = null

    @Synchronized
    private fun getOrCreateSession(modelPath: String): OrtSession {
        if (cachedSession != null && cachedPath == modelPath) {
            return cachedSession!!
        }
        val file = File(modelPath)
        if (!file.isFile) {
            throw IllegalStateException("ONNX cutout model not found at $modelPath")
        }
        cachedSession?.close()
        val env = OrtEnvironment.getEnvironment()
        val opts = OrtSession.SessionOptions().apply {
            setIntraOpNumThreads(2)
        }
        val session = env.createSession(modelPath, opts)
        cachedSession = session
        cachedPath = modelPath
        return session
    }

    /**
     * Runs u2netp.onnx on an RGBA image buffer and returns a 320x320 grayscale [0..255] alpha mask.
     */
    @JvmStatic
    fun computeMask(rgbaBytes: ByteArray, width: Int, height: Int, modelPath: String): ByteArray {
        val env = OrtEnvironment.getEnvironment()
        val session = getOrCreateSession(modelPath)

        val srcBitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val scaledBitmap: Bitmap
        try {
            srcBitmap.copyPixelsFromBuffer(ByteBuffer.wrap(rgbaBytes))
            scaledBitmap = Bitmap.createScaledBitmap(srcBitmap, INPUT_SIZE, INPUT_SIZE, true)
        } finally {
            srcBitmap.recycle()
        }

        val pixels = IntArray(INPUT_SIZE * INPUT_SIZE)
        try {
            scaledBitmap.getPixels(pixels, 0, INPUT_SIZE, 0, 0, INPUT_SIZE, INPUT_SIZE)
        } finally {
            scaledBitmap.recycle()
        }

        // Convert to NCHW [1, 3, 320, 320] float32 normalized with ImageNet mean/std
        val planeSize = INPUT_SIZE * INPUT_SIZE
        val floatData = FloatArray(3 * planeSize)
        for (i in 0 until planeSize) {
            val px = pixels[i]
            val r = ((px shr 16) and 0xFF) / 255.0f
            val g = ((px shr 8) and 0xFF) / 255.0f
            val b = (px and 0xFF) / 255.0f
            floatData[i] = (r - MEAN[0]) / STD[0]
            floatData[planeSize + i] = (g - MEAN[1]) / STD[1]
            floatData[2 * planeSize + i] = (b - MEAN[2]) / STD[2]
        }

        val inputName = session.inputNames.iterator().next()
        val shape = longArrayOf(1L, 3L, INPUT_SIZE.toLong(), INPUT_SIZE.toLong())

        OnnxTensor.createTensor(env, FloatBuffer.wrap(floatData), shape).use { inputTensor ->
            session.run(Collections.singletonMap(inputName, inputTensor)).use { results ->
                val rawOut = results[0].value
                val saliency = flattenOutput(rawOut, planeSize)
                return normalizeToBytes(saliency)
            }
        }
    }

    @Suppress("UNCHECKED_CAST")
    private fun flattenOutput(value: Any, expectedLen: Int): FloatArray {
        val out = FloatArray(expectedLen)
        when (value) {
            is Array<*> -> {
                // Typical U2-Net shape: float[1][1][320][320]
                val batch = value[0] as Array<*>
                val channel = batch[0] as Array<FloatArray>
                var idx = 0
                for (row in channel) {
                    for (v in row) {
                        if (idx < expectedLen) out[idx++] = v
                    }
                }
            }
            is FloatArray -> {
                System.arraycopy(value, 0, out, 0, minOf(value.size, expectedLen))
            }
            else -> throw IllegalStateException("Unexpected ONNX output type: ${value.javaClass}")
        }
        return out
    }

    private fun normalizeToBytes(values: FloatArray): ByteArray {
        var minV = Float.POSITIVE_INFINITY
        var maxV = Float.NEGATIVE_INFINITY
        for (v in values) {
            if (v < minV) minV = v
            if (v > maxV) maxV = v
        }
        val range = maxV - minV
        val result = ByteArray(values.size)
        if (range <= 1e-6f) {
            // Avoid blanking the whole subject if output is flat
            result.fill(255.toByte())
            return result
        }
        for (i in values.indices) {
            val norm = ((values[i] - minV) / range).coerceIn(0f, 1f)
            result[i] = (norm * 255f + 0.5f).toInt().coerceIn(0, 255).toByte()
        }
        return result
    }
}
