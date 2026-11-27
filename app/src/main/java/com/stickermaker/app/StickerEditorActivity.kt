package com.stickermaker.app

import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/**
 * Interactive 512x512 Sticker Editor supporting:
 * - Pinch-to-zoom, drag-to-pan, and rotation slider
 * - On-device AI background removal (u2netp.onnx via OnnxCutoutHelper)
 * - Outline thickness & color, color filters, text caption & position
 * - 1-3 emoji tag selector
 * - Video start/length trimmer (<= 10 s) for animated video stickers
 */
class StickerEditorActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_PACK_ID = "extra_pack_id"
        const val EXTRA_PACK_ANIMATED = "extra_pack_animated"
        const val EXTRA_MEDIA_URI = "extra_media_uri"
        const val EXTRA_MEDIA_MIME = "extra_media_mime"
    }

    private val worker = Executors.newSingleThreadExecutor()
    private val previewSeq = AtomicInteger(0)

    private lateinit var api: PyObject
    private lateinit var filesDirPath: String
    private lateinit var packId: String
    private lateinit var mediaUri: Uri
    private var packAnimated = false
    private var isGif = false
    private var isVideo = false

    // Loaded media buffers
    private var rawSourceBytes: ByteArray? = null
    private var previewSourcePng: ByteArray? = null
    private var cachedCutoutPng: ByteArray? = null

    // Editor state
    private var zoom = 1.0f
    private var panX = 0.0f
    private var panY = 0.0f
    private var rotateDeg = 0.0f
    private var removeBg = false
    private var colorFilter = "none"
    private var outlinePx = 8
    private var outlineColor = "white"
    private var caption = ""
    private var captionPosition = "bottom"
    private var videoTotalMs = 3000L
    private var videoStartMs = 0L
    private var videoLengthMs = 3000L

    // UI references
    private lateinit var canvasView: CheckerboardCanvasView
    private lateinit var statusLabel: TextView
    private lateinit var rotateLabel: TextView
    private lateinit var outlineLabel: TextView
    private lateinit var removeBgCheck: CheckBox
    private lateinit var captionInput: EditText
    private lateinit var emojiInput: EditText
    private lateinit var saveBtn: Button
    private var videoTrimSection: LinearLayout? = null
    private var videoTrimLabel: TextView? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        packId = intent.getStringExtra(EXTRA_PACK_ID) ?: run { finish(); return }
        packAnimated = intent.getBooleanExtra(EXTRA_PACK_ANIMATED, false)
        val uriStr = intent.getStringExtra(EXTRA_MEDIA_URI) ?: run { finish(); return }
        mediaUri = Uri.parse(uriStr)

        val mime = intent.getStringExtra(EXTRA_MEDIA_MIME) ?: contentResolver.getType(mediaUri) ?: ""
        isGif = mime.equals("image/gif", ignoreCase = true)
        isVideo = mime.startsWith("video/", ignoreCase = true)
        if (isGif || isVideo) {
            outlinePx = 0
        }

        api = Python.getInstance().getModule("sticker_maker.android_api")
        filesDirPath = filesDir.absolutePath

        setContentView(buildEditorView())
        loadSelectedMedia()
    }

    override fun onDestroy() {
        super.onDestroy()
        worker.shutdown()
    }

    private fun buildEditorView(): LinearLayout {
        val outer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#161922"))
        }

        // Top toolbar
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(38), dp(12), dp(10))
            setBackgroundColor(Color.parseColor("#1D2230"))
        }
        val cancelBtn = Button(this).apply {
            text = "Back"
            setOnClickListener { finish() }
        }
        val title = TextView(this).apply {
            text = when {
                isVideo -> "Video Sticker Editor"
                isGif -> "GIF Sticker Editor"
                else -> "Sticker Editor"
            }
            textSize = 18f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }
        saveBtn = Button(this).apply {
            text = "Save"
            isEnabled = false
            setOnClickListener { saveStickerToPack() }
        }
        topBar.addView(cancelBtn)
        topBar.addView(title, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        topBar.addView(saveBtn)
        outer.addView(topBar, matchWrap())

        // Scrollable body
        val scroll = ScrollView(this).apply { isFillViewport = true }
        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(28))
        }

        // 512x512 Interactive Canvas
        val canvasContainer = LinearLayout(this).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, 0, 0, dp(8))
        }
        canvasView = CheckerboardCanvasView(this).apply {
            onTransformGestureEnd = { z, px, py ->
                zoom = z
                panX = px
                panY = py
                schedulePreviewRender()
            }
        }
        canvasContainer.addView(canvasView)
        body.addView(canvasContainer, matchWrap())

        statusLabel = TextView(this).apply {
            text = "Loading media..."
            textSize = 12f
            setTextColor(Color.parseColor("#B0BAC9"))
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, 0, 0, dp(10))
        }
        body.addView(statusLabel, matchWrap())

        // Transform row (Reset + Rotation slider)
        val resetRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        rotateLabel = TextView(this).apply {
            text = "Rotate: 0°  (Pinch & drag canvas to zoom/pan)"
            textSize = 13f
            setTextColor(Color.WHITE)
        }
        val resetBtn = Button(this).apply {
            text = "Reset"
            setOnClickListener {
                zoom = 1.0f
                panX = 0.0f
                panY = 0.0f
                rotateDeg = 0.0f
                rotateLabel.text = "Rotate: 0°  (Pinch & drag canvas to zoom/pan)"
                canvasView.setTransformState(1.0f, 0.0f, 0.0f)
                schedulePreviewRender()
            }
        }
        resetRow.addView(rotateLabel, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        resetRow.addView(resetBtn)
        body.addView(resetRow, matchWrap())

        val rotateBar = SeekBar(this).apply {
            max = 360
            progress = 180
            setOnSeekBarChangeListener(simpleSeekListener { value ->
                rotateDeg = (value - 180).toFloat()
                rotateLabel.text = "Rotate: ${rotateDeg.toInt()}°"
                schedulePreviewRender()
            })
        }
        body.addView(rotateBar, matchWrap(bottomMargin = dp(10)))

        // Video trim section (visible only when editing a video)
        if (isVideo) {
            val vSection = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(Color.parseColor("#232836"))
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
            val vLabel = TextView(this).apply {
                text = "Video Clip: 0.0s – 3.0s (max 10s)"
                textSize = 13f
                setTextColor(Color.parseColor("#8CE0B0"))
            }
            videoTrimLabel = vLabel
            vSection.addView(vLabel)

            val startSeek = SeekBar(this).apply {
                max = 100
                progress = 0
                setOnSeekBarChangeListener(simpleSeekListener { pct ->
                    val maxStart = (videoTotalMs - 500L).coerceAtLeast(0L)
                    videoStartMs = (maxStart * pct) / 100L
                    updateVideoTrimLabel()
                    refreshVideoPreviewFrame()
                })
            }
            val lenSeek = SeekBar(this).apply {
                max = 95 // 0.5s .. 10.0s in 0.1s steps
                progress = 25 // 3.0s
                setOnSeekBarChangeListener(simpleSeekListener { step ->
                    videoLengthMs = ((5 + step) * 100L).coerceAtMost(10_000L)
                    updateVideoTrimLabel()
                })
            }
            vSection.addView(smallLabel("Clip Start"))
            vSection.addView(startSeek, matchWrap())
            vSection.addView(smallLabel("Clip Duration (0.5s – 10s)"))
            vSection.addView(lenSeek, matchWrap())

            videoTrimSection = vSection
            body.addView(vSection, matchWrap(bottomMargin = dp(12)))
        }

        // AI Background Removal (static photos)
        removeBgCheck = CheckBox(this).apply {
            text = "Remove Background (AI u2netp.onnx)"
            setTextColor(Color.WHITE)
            isEnabled = !isGif && !isVideo
            if (isGif || isVideo) {
                text = "Remove Background (Available for static photos)"
                setTextColor(Color.parseColor("#7D8799"))
            }
            setOnCheckedChangeListener { _, checked ->
                removeBg = checked
                schedulePreviewRender()
            }
        }
        body.addView(removeBgCheck, matchWrap(bottomMargin = dp(10)))

        // Outline width & color
        outlineLabel = TextView(this).apply {
            text = "Sticker Outline: ${outlinePx} px"
            textSize = 13f
            setTextColor(Color.WHITE)
        }
        body.addView(outlineLabel, matchWrap())

        val outlineSeek = SeekBar(this).apply {
            max = 20
            progress = outlinePx
            setOnSeekBarChangeListener(simpleSeekListener { value ->
                outlinePx = value
                outlineLabel.text = "Sticker Outline: ${outlinePx} px"
                schedulePreviewRender()
            })
        }
        body.addView(outlineSeek, matchWrap(bottomMargin = dp(6)))

        body.addView(
            chipRow(
                listOf("white" to "White", "black" to "Black", "yellow" to "Yellow", "pink" to "Pink", "cyan" to "Cyan")
            ) { key ->
                outlineColor = key
                if (outlinePx == 0) {
                    outlinePx = 8
                    outlineSeek.progress = 8
                    outlineLabel.text = "Sticker Outline: 8 px"
                }
                schedulePreviewRender()
            },
            matchWrap(bottomMargin = dp(12))
        )

        // Color filters
        body.addView(smallLabel("Filter"))
        body.addView(
            chipRow(
                listOf("none" to "Normal", "vivid" to "Vivid", "bw" to "B&W", "warm" to "Warm", "cool" to "Cool")
            ) { key ->
                colorFilter = key
                schedulePreviewRender()
            },
            matchWrap(bottomMargin = dp(12))
        )

        // Caption text & position
        body.addView(smallLabel("Text Caption"))
        captionInput = EditText(this).apply {
            hint = "Add text overlay (optional)"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#7D8799"))
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(12), dp(10), dp(12), dp(10))
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
                override fun afterTextChanged(s: Editable?) {
                    caption = s?.toString() ?: ""
                    schedulePreviewRender()
                }
            })
        }
        body.addView(captionInput, matchWrap(bottomMargin = dp(6)))
        body.addView(
            chipRow(listOf("top" to "Top", "center" to "Center", "bottom" to "Bottom")) { pos ->
                captionPosition = pos
                schedulePreviewRender()
            },
            matchWrap(bottomMargin = dp(12))
        )

        // Emoji tags (1-3)
        body.addView(smallLabel("Emojis (1–3, comma-separated)"))
        emojiInput = EditText(this).apply {
            setText("😀")
            setTextColor(Color.WHITE)
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        body.addView(emojiInput, matchWrap(bottomMargin = dp(6)))

        val quickEmojis = listOf("😂", "🔥", "❤️", "😎", "👍", "🎉", "😭", "🤯", "💀", "✨")
        body.addView(
            chipRow(quickEmojis.map { it to it }) { chosen ->
                val current = emojiInput.text.toString()
                    .split(",")
                    .map { it.trim() }
                    .filter { it.isNotEmpty() }
                    .toMutableList()
                if (chosen in current) {
                    if (current.size > 1) current.remove(chosen)
                } else {
                    if (current.size >= 3) current.removeAt(0)
                    current.add(chosen)
                }
                emojiInput.setText(current.joinToString(","))
            },
            matchWrap(bottomMargin = dp(16))
        )

        scroll.addView(body)
        outer.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        return outer
    }

    private fun loadSelectedMedia() {
        worker.execute {
            try {
                if (isVideo) {
                    videoTotalMs = VideoFrameExtractor.getVideoDurationMs(this, mediaUri)
                    videoLengthMs = videoTotalMs.coerceIn(500L, 5000L)
                    previewSourcePng = VideoFrameExtractor.decodeVideoFramePng(this, mediaUri, 0L)
                    runOnUiThread {
                        updateVideoTrimLabel()
                        saveBtn.isEnabled = true
                        schedulePreviewRender()
                    }
                } else if (isGif) {
                    val bytes = contentResolver.openInputStream(mediaUri)?.use { it.readBytes() }
                        ?: throw IllegalStateException("Could not read GIF file")
                    rawSourceBytes = bytes
                    previewSourcePng = bytes
                    runOnUiThread {
                        saveBtn.isEnabled = true
                        schedulePreviewRender()
                    }
                } else {
                    // Decode via Android BitmapFactory (supports HEIC/WebP/JPEG/PNG) & cap to 1024px PNG
                    val decoded = contentResolver.openInputStream(mediaUri)?.use {
                        BitmapFactory.decodeStream(it)
                    } ?: throw IllegalStateException("Could not decode image")
                    val normalizedPng = VideoFrameExtractor.bitmapToScaledPng(decoded, maxDim = 1024)
                    rawSourceBytes = normalizedPng
                    previewSourcePng = normalizedPng
                    runOnUiThread {
                        saveBtn.isEnabled = true
                        schedulePreviewRender()
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    statusLabel.text = "Failed to load media: ${e.message}"
                    Toast.makeText(this, "Error: ${e.message}", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun refreshVideoPreviewFrame() {
        if (!isVideo) return
        worker.execute {
            try {
                previewSourcePng = VideoFrameExtractor.decodeVideoFramePng(this, mediaUri, videoStartMs)
                runOnUiThread { schedulePreviewRender() }
            } catch (_: Exception) {
                // Keep last preview frame
            }
        }
    }

    private fun updateVideoTrimLabel() {
        val startSec = videoStartMs / 1000.0
        val endSec = ((videoStartMs + videoLengthMs).coerceAtMost(videoTotalMs)) / 1000.0
        videoTrimLabel?.text = String.format("Video Clip: %.1fs – %.1fs (max 10.0s)", startSec, endSec)
    }

    private fun buildEditSpecJson(includeBgRemoval: Boolean): String {
        return JSONObject().apply {
            put("fit_mode", "contain")
            put("padding", if (isGif || isVideo) 8 else 16)
            put("zoom", zoom.toDouble())
            put("pan_x", panX.toDouble())
            put("pan_y", panY.toDouble())
            put("rotate_deg", rotateDeg.toDouble())
            put("remove_bg", includeBgRemoval)
            put("color_filter", colorFilter)
            put("outline_px", outlinePx)
            put("outline_color", outlineColor)
            put("caption", caption)
            put("caption_position", captionPosition)
            put("caption_color", "white")
        }.toString()
    }

    private fun schedulePreviewRender() {
        val baseBytes = previewSourcePng ?: return
        val seq = previewSeq.incrementAndGet()
        statusLabel.text = if (removeBg && cachedCutoutPng == null) {
            "Running AI background cutout (u2netp.onnx)..."
        } else {
            "Updating preview..."
        }

        worker.execute {
            if (seq != previewSeq.get()) return@execute
            try {
                // Cache the AI cutout once so subsequent outline/text/zoom tweaks stay instantaneous!
                val sourceForRender: ByteArray
                val runBgInPipeline: Boolean
                if (removeBg && !isGif && !isVideo) {
                    val cached = cachedCutoutPng
                    if (cached != null) {
                        sourceForRender = cached
                        runBgInPipeline = false
                    } else {
                        val cutoutOnlySpec = JSONObject().apply {
                            put("remove_bg", true)
                            put("padding", 0)
                        }.toString()
                        val cutBytes = api.callAttr(
                            "render_editor_preview_png",
                            filesDirPath,
                            baseBytes,
                            cutoutOnlySpec
                        ).toJava(ByteArray::class.java)
                        cachedCutoutPng = cutBytes
                        sourceForRender = cutBytes
                        runBgInPipeline = false
                    }
                } else {
                    sourceForRender = baseBytes
                    runBgInPipeline = false
                }

                val previewBytes = api.callAttr(
                    "render_editor_preview_png",
                    filesDirPath,
                    sourceForRender,
                    buildEditSpecJson(includeBgRemoval = runBgInPipeline)
                ).toJava(ByteArray::class.java)

                val bmp = BitmapFactory.decodeByteArray(previewBytes, 0, previewBytes.size)
                runOnUiThread {
                    if (seq == previewSeq.get()) {
                        canvasView.setPreviewBitmap(bmp)
                        statusLabel.text = "512×512 preview ready • Pinch/drag to adjust"
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    if (removeBg && e.message?.contains("model", ignoreCase = true) == true) {
                        removeBg = false
                        removeBgCheck.isChecked = false
                    }
                    statusLabel.text = "Preview notice: ${e.message}"
                }
            }
        }
    }

    private fun saveStickerToPack() {
        saveBtn.isEnabled = false
        statusLabel.text = if (isVideo) {
            "Extracting video frames & compressing animated WebP..."
        } else {
            "Compressing to WhatsApp WebP & validating..."
        }
        val emojisCsv = emojiInput.text.toString().ifBlank { "😀" }

        worker.execute {
            try {
                val resJson: JSONObject = if (isVideo) {
                    val clip = VideoFrameExtractor.extractFramesAsPng(
                        this,
                        mediaUri,
                        startMs = videoStartMs,
                        endMs = videoStartMs + videoLengthMs,
                        fps = 10
                    )
                    val pyFrames = clip.pngFrames.toTypedArray()
                    JSONObject(
                        api.callAttr(
                            "save_video_frames_sticker_json",
                            filesDirPath,
                            packId,
                            pyFrames,
                            clip.frameDurationMs,
                            buildEditSpecJson(includeBgRemoval = false),
                            emojisCsv
                        ).toString()
                    )
                } else {
                    val source = if (removeBg && cachedCutoutPng != null && !isGif) {
                        cachedCutoutPng!!
                    } else {
                        rawSourceBytes ?: throw IllegalStateException("No media loaded")
                    }
                    val runBgNow = removeBg && cachedCutoutPng == null && !isGif
                    JSONObject(
                        api.callAttr(
                            "save_edited_sticker_json",
                            filesDirPath,
                            packId,
                            source,
                            isGif,
                            buildEditSpecJson(includeBgRemoval = runBgNow),
                            emojisCsv
                        ).toString()
                    )
                }

                runOnUiThread {
                    if (resJson.optBoolean("ok")) {
                        val kb = resJson.optInt("byte_size") / 1024.0
                        Toast.makeText(
                            this,
                            String.format("Saved sticker (%.1f KB, q=%d)", kb, resJson.optInt("quality")),
                            Toast.LENGTH_SHORT
                        ).show()
                        setResult(RESULT_OK)
                        finish()
                    } else {
                        saveBtn.isEnabled = true
                        statusLabel.text = "Error: ${resJson.optString("error")}"
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    saveBtn.isEnabled = true
                    statusLabel.text = "Save failed: ${e.message}"
                }
            }
        }
    }

    private fun chipRow(items: List<Pair<String, String>>, onSelect: (String) -> Unit): HorizontalScrollView {
        val hScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        for ((key, label) in items) {
            val btn = Button(this).apply {
                text = label
                textSize = 12f
                minWidth = 0
                minimumWidth = 0
                setPadding(dp(12), dp(6), dp(12), dp(6))
                setOnClickListener { onSelect(key) }
            }
            row.addView(btn, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(6) })
        }
        hScroll.addView(row)
        return hScroll
    }

    private fun simpleSeekListener(onStop: (Int) -> Unit): SeekBar.OnSeekBarChangeListener {
        return object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) = Unit
            override fun onStartTrackingTouch(seekBar: SeekBar?) = Unit
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                if (seekBar != null) onStop(seekBar.progress)
            }
        }
    }

    private fun smallLabel(text: String): TextView = TextView(this).apply {
        this.text = text
        textSize = 13f
        setTextColor(Color.parseColor("#D8E1EE"))
        setPadding(0, dp(2), 0, dp(4))
    }

    private fun matchWrap(bottomMargin: Int = 0): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { this.bottomMargin = bottomMargin }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
}
