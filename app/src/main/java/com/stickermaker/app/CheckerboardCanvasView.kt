package com.stickermaker.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import kotlin.math.min

/**
 * Square 512x512 checkerboard preview canvas supporting smooth pinch-to-zoom
 * and drag-to-pan gestures for the Sticker Editor.
 */
class CheckerboardCanvasView(context: Context) : View(context) {

    var onTransformGestureEnd: ((zoom: Float, panX: Float, panY: Float) -> Unit)? = null

    private var previewBitmap: Bitmap? = null
    private var zoom: Float = 1.0f
    private var panX: Float = 0.0f
    private var panY: Float = 0.0f

    // Live transient deltas applied smoothly during touch before Python re-renders
    private var liveScale: Float = 1.0f
    private var liveDx: Float = 0.0f
    private var liveDy: Float = 0.0f

    private var lastTouchX = 0f
    private var lastTouchY = 0f
    private var isDragging = false

    private val lightPaint = Paint().apply { color = Color.parseColor("#2A3040") }
    private val darkPaint = Paint().apply { color = Color.parseColor("#1F2432") }
    private val borderPaint = Paint().apply {
        color = Color.parseColor("#3E475C")
        style = Paint.Style.STROKE
        strokeWidth = 3f
    }
    private val bitmapPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val dstRect = Rect()

    private val scaleDetector = ScaleGestureDetector(
        context,
        object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(detector: ScaleGestureDetector): Boolean {
                liveScale = (liveScale * detector.scaleFactor).coerceIn(0.35f, 4.0f)
                invalidate()
                return true
            }
        }
    )

    fun setPreviewBitmap(bitmap: Bitmap?) {
        previewBitmap = bitmap
        liveScale = 1.0f
        liveDx = 0f
        liveDy = 0f
        invalidate()
    }

    fun setTransformState(zoom: Float, panX: Float, panY: Float) {
        this.zoom = zoom
        this.panX = panX
        this.panY = panY
        liveScale = 1.0f
        liveDx = 0f
        liveDy = 0f
        invalidate()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val availW = MeasureSpec.getSize(widthMeasureSpec)
        val maxSide = (resources.displayMetrics.density * 300).toInt()
        val side = min(availW, maxSide)
        setMeasuredDimension(side, side)
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val cell = (resources.displayMetrics.density * 14).toInt().coerceAtLeast(12)
        var y = 0
        var row = 0
        while (y < height) {
            var x = 0
            var col = 0
            while (x < width) {
                val p = if ((row + col) % 2 == 0) lightPaint else darkPaint
                canvas.drawRect(
                    x.toFloat(),
                    y.toFloat(),
                    min(width, x + cell).toFloat(),
                    min(height, y + cell).toFloat(),
                    p
                )
                x += cell
                col++
            }
            y += cell
            row++
        }

        previewBitmap?.let { bmp ->
            canvas.save()
            canvas.translate(width / 2f + liveDx, height / 2f + liveDy)
            canvas.scale(liveScale, liveScale)
            canvas.translate(-width / 2f, -height / 2f)
            dstRect.set(0, 0, width, height)
            canvas.drawBitmap(bmp, null, dstRect, bitmapPaint)
            canvas.restore()
        }

        canvas.drawRect(1.5f, 1.5f, width - 1.5f, height - 1.5f, borderPaint)
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        parent?.requestDisallowInterceptTouchEvent(true)
        scaleDetector.onTouchEvent(event)

        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                lastTouchX = event.x
                lastTouchY = event.y
                isDragging = true
            }
            MotionEvent.ACTION_MOVE -> {
                if (!scaleDetector.isInProgress && isDragging) {
                    liveDx += event.x - lastTouchX
                    liveDy += event.y - lastTouchY
                    lastTouchX = event.x
                    lastTouchY = event.y
                    invalidate()
                }
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                isDragging = false
                parent?.requestDisallowInterceptTouchEvent(false)
                if (width > 0 && height > 0) {
                    val newZoom = (zoom * liveScale).coerceIn(0.4f, 4.0f)
                    val newPanX = (panX + liveDx / width.toFloat()).coerceIn(-0.85f, 0.85f)
                    val newPanY = (panY + liveDy / height.toFloat()).coerceIn(-0.85f, 0.85f)
                    zoom = newZoom
                    panX = newPanX
                    panY = newPanY
                    onTransformGestureEnd?.invoke(zoom, panX, panY)
                }
            }
        }
        return true
    }
}
