package com.stickermaker.app

import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/**
 * Full Pack Builder screen: edit pack metadata, view 3-column sticker grid,
 * manage emoji tags / tray icon / deletions, launch StickerEditorActivity, and export to WhatsApp.
 */
class PackDetailActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_PACK_ID = "extra_pack_id"
    }

    private val worker = Executors.newSingleThreadExecutor()
    private lateinit var api: PyObject
    private lateinit var filesDirPath: String
    private lateinit var packId: String

    private var packName: String = ""
    private var packPublisher: String = ""
    private var packAnimated: Boolean = false
    private var pendingPickerMime: String = "image/*"

    private lateinit var trayImageView: ImageView
    private lateinit var packTitleView: TextView
    private lateinit var packMetaView: TextView
    private lateinit var complianceView: TextView
    private lateinit var gridContainer: LinearLayout
    private lateinit var addToWaBtn: Button

    private val editorLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) {
        refreshPack()
    }

    private val pickMediaLauncher = registerForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        if (uri == null) return@registerForActivityResult
        val detectedMime = contentResolver.getType(uri) ?: pendingPickerMime
        val intent = Intent(this, StickerEditorActivity::class.java).apply {
            putExtra(StickerEditorActivity.EXTRA_PACK_ID, packId)
            putExtra(StickerEditorActivity.EXTRA_PACK_ANIMATED, packAnimated)
            putExtra(StickerEditorActivity.EXTRA_MEDIA_URI, uri.toString())
            putExtra(StickerEditorActivity.EXTRA_MEDIA_MIME, detectedMime)
        }
        editorLauncher.launch(intent)
    }

    private val addPackLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val err = result.data?.getStringExtra("validation_error")
        if (!err.isNullOrBlank()) {
            Toast.makeText(this, "WhatsApp error: $err", Toast.LENGTH_LONG).show()
        }
        refreshPack()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        packId = intent.getStringExtra(EXTRA_PACK_ID) ?: run { finish(); return }
        api = Python.getInstance().getModule("sticker_maker.android_api")
        filesDirPath = filesDir.absolutePath

        setContentView(buildRootView())
        refreshPack()
    }

    override fun onDestroy() {
        super.onDestroy()
        worker.shutdown()
    }

    private fun buildRootView(): LinearLayout {
        val outer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#161922"))
        }

        // Top bar
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(38), dp(12), dp(10))
            setBackgroundColor(Color.parseColor("#1D2230"))
        }
        val backBtn = Button(this).apply {
            text = "Back"
            setOnClickListener { finish() }
        }
        val editMetaBtn = Button(this).apply {
            text = "Edit Info"
            setOnClickListener { showEditMetadataDialog() }
        }
        val deleteBtn = Button(this).apply {
            text = "Delete"
            setOnClickListener { confirmDeletePack() }
        }
        topBar.addView(backBtn)
        topBar.addView(TextView(this).apply {
            text = "Pack Builder"
            textSize = 18f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        topBar.addView(editMetaBtn)
        topBar.addView(deleteBtn)
        outer.addView(topBar, matchWrap())

        val scroll = ScrollView(this).apply { isFillViewport = true }
        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(20))
        }

        // Pack header card with 96x96 tray icon preview
        val headerCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(14), dp(14), dp(14), dp(14))
        }
        trayImageView = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            setBackgroundColor(Color.parseColor("#161922"))
            setPadding(dp(4), dp(4), dp(4), dp(4))
        }
        headerCard.addView(trayImageView, LinearLayout.LayoutParams(dp(64), dp(64)).apply {
            marginEnd = dp(12)
        })

        val metaCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        packTitleView = TextView(this).apply {
            text = "Loading..."
            textSize = 18f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }
        packMetaView = TextView(this).apply {
            textSize = 13f
            setTextColor(Color.parseColor("#B0BAC9"))
        }
        complianceView = TextView(this).apply {
            textSize = 12f
            setPadding(0, dp(4), 0, 0)
        }
        metaCol.addView(packTitleView)
        metaCol.addView(packMetaView)
        metaCol.addView(complianceView)
        headerCard.addView(metaCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        body.addView(headerCard, matchWrap(bottomMargin = dp(14)))

        // Add sticker button
        val addStickerBtn = Button(this).apply {
            text = "+ Add New Sticker (Open Editor)"
            setOnClickListener { launchAddStickerPicker() }
        }
        body.addView(addStickerBtn, matchWrap(bottomMargin = dp(14)))

        // 3-column sticker grid container
        gridContainer = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        body.addView(gridContainer, matchWrap())

        scroll.addView(body)
        outer.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        // Bottom WhatsApp export bar
        val bottomBar = LinearLayout(this).apply {
            setPadding(dp(16), dp(10), dp(16), dp(18))
            setBackgroundColor(Color.parseColor("#1D2230"))
        }
        addToWaBtn = Button(this).apply {
            text = "Add to WhatsApp"
            isEnabled = false
            setOnClickListener { sendPackToWhatsApp() }
        }
        bottomBar.addView(addToWaBtn, matchWrap())
        outer.addView(bottomBar, matchWrap())

        return outer
    }

    private fun refreshPack() {
        worker.execute {
            val res = JSONObject(api.callAttr("get_pack_detail_json", filesDirPath, packId).toString())
            runOnUiThread {
                if (!res.optBoolean("ok")) {
                    Toast.makeText(this, res.optString("error"), Toast.LENGTH_LONG).show()
                    finish()
                    return@runOnUiThread
                }
                bindPack(res.getJSONObject("pack"))
            }
        }
    }

    private fun bindPack(pack: JSONObject) {
        packName = pack.getString("name")
        packPublisher = pack.getString("publisher")
        packAnimated = pack.optBoolean("animated")
        val count = pack.optInt("sticker_count")
        val version = pack.optString("image_data_version", "1")
        val isValid = pack.optBoolean("is_valid")
        val trayPath = pack.optString("tray_icon_path", "")
        val whitelisted = WhatsAppHelper.isPackWhitelisted(this, packId)

        packTitleView.text = packName
        val kind = if (packAnimated) "Animated" else "Static"
        packMetaView.text = "By $packPublisher  •  $kind  •  $count/30 stickers  •  v$version"

        if (trayPath.isNotEmpty() && File(trayPath).isFile) {
            trayImageView.setImageBitmap(BitmapFactory.decodeFile(trayPath))
        } else {
            trayImageView.setImageDrawable(null)
        }

        if (isValid) {
            complianceView.text = if (whitelisted) "✓ Added to WhatsApp (tap below to update)" else "✓ Ready for WhatsApp"
            complianceView.setTextColor(Color.parseColor("#8CE0B0"))
        } else {
            val errs = pack.optJSONArray("errors")
            val firstErr = if (errs != null && errs.length() > 0) errs.getString(0) else "Add at least 3 stickers"
            complianceView.text = "• $firstErr"
            complianceView.setTextColor(Color.parseColor("#F5C16C"))
        }

        addToWaBtn.isEnabled = isValid
        addToWaBtn.text = if (whitelisted) "Update Pack in WhatsApp" else "Add Pack to WhatsApp"

        renderStickerGrid(pack.optJSONArray("stickers") ?: JSONArray())
    }

    private fun renderStickerGrid(stickers: JSONArray) {
        gridContainer.removeAllViews()
        if (stickers.length() == 0) {
            gridContainer.addView(TextView(this).apply {
                text = "No stickers yet. Tap '+ Add New Sticker' above to open the editor."
                setTextColor(Color.parseColor("#8892A4"))
                setPadding(dp(4), dp(12), dp(4), dp(12))
            })
            return
        }

        val cols = 3
        var row: LinearLayout? = null
        for (i in 0 until stickers.length()) {
            if (i % cols == 0) {
                row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                gridContainer.addView(row, matchWrap(bottomMargin = dp(8)))
            }
            val item = stickers.getJSONObject(i)
            row!!.addView(buildStickerTile(item), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = if (i % cols < cols - 1) dp(8) else 0
            })
        }
        // Pad incomplete final row for clean alignment
        val remainder = stickers.length() % cols
        if (remainder != 0 && row != null) {
            for (j in remainder until cols) {
                row.addView(LinearLayout(this), LinearLayout.LayoutParams(0, 1, 1f))
            }
        }
    }

    private fun buildStickerTile(sticker: JSONObject): LinearLayout {
        val stickerId = sticker.getString("id")
        val imagePath = sticker.getString("image_path")
        val emojisArr = sticker.optJSONArray("emojis")
        val emojisList = mutableListOf<String>()
        if (emojisArr != null) {
            for (k in 0 until emojisArr.length()) emojisList.add(emojisArr.getString(k))
        }

        val tile = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(8), dp(8), dp(8), dp(8))
            setOnClickListener { showStickerActionsDialog(stickerId, imagePath, emojisList) }
        }

        val thumb = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            if (File(imagePath).isFile) {
                setImageBitmap(BitmapFactory.decodeFile(imagePath))
            }
        }
        tile.addView(thumb, LinearLayout.LayoutParams(dp(88), dp(88)))

        tile.addView(TextView(this).apply {
            text = emojisList.joinToString(" ")
            textSize = 14f
            gravity = Gravity.CENTER
            setPadding(0, dp(4), 0, 0)
        })

        return tile
    }

    private fun launchAddStickerPicker() {
        if (!packAnimated) {
            pendingPickerMime = "image/*"
            pickMediaLauncher.launch("image/*")
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Add Animated Sticker")
            .setItems(arrayOf("Pick Animated GIF", "Pick Short Video (<= 10 s)")) { _, which ->
                pendingPickerMime = if (which == 0) "image/gif" else "video/*"
                pickMediaLauncher.launch(pendingPickerMime)
            }
            .show()
    }

    private fun showStickerActionsDialog(stickerId: String, imagePath: String, emojis: List<String>) {
        AlertDialog.Builder(this)
            .setTitle("Sticker Options")
            .setItems(arrayOf("Edit Emojis", "Set as Pack Tray Icon", "Delete Sticker")) { _, which ->
                when (which) {
                    0 -> showEditEmojisDialog(stickerId, emojis)
                    1 -> setStickerAsTrayIcon(imagePath)
                    2 -> deleteSticker(stickerId)
                }
            }
            .show()
    }

    private fun showEditEmojisDialog(stickerId: String, emojis: List<String>) {
        val input = EditText(this).apply {
            setText(emojis.joinToString(","))
            hint = "1-3 emojis, comma-separated"
        }
        AlertDialog.Builder(this)
            .setTitle("Edit Sticker Emojis")
            .setView(input)
            .setPositiveButton("Save") { _, _ ->
                val csv = input.text.toString()
                worker.execute {
                    val res = JSONObject(
                        api.callAttr("update_sticker_emojis_json", filesDirPath, packId, stickerId, csv).toString()
                    )
                    runOnUiThread {
                        if (res.optBoolean("ok")) {
                            bindPack(res.getJSONObject("pack"))
                        } else {
                            Toast.makeText(this, res.optString("error"), Toast.LENGTH_LONG).show()
                        }
                    }
                }
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun setStickerAsTrayIcon(imagePath: String) {
        worker.execute {
            try {
                val bmp = BitmapFactory.decodeFile(imagePath)
                    ?: throw IllegalStateException("Could not decode sticker image")
                val pngBytes = VideoFrameExtractor.bitmapToScaledPng(bmp, maxDim = 256)
                val res = JSONObject(
                    api.callAttr("set_tray_icon_from_png_json", filesDirPath, packId, pngBytes).toString()
                )
                runOnUiThread {
                    if (res.optBoolean("ok")) {
                        Toast.makeText(this, "Updated pack tray icon", Toast.LENGTH_SHORT).show()
                        bindPack(res.getJSONObject("pack"))
                    } else {
                        Toast.makeText(this, res.optString("error"), Toast.LENGTH_LONG).show()
                    }
                }
            } catch (e: Exception) {
                runOnUiThread { Toast.makeText(this, "Failed: ${e.message}", Toast.LENGTH_LONG).show() }
            }
        }
    }

    private fun deleteSticker(stickerId: String) {
        worker.execute {
            val res = JSONObject(
                api.callAttr("delete_sticker_json", filesDirPath, packId, stickerId).toString()
            )
            runOnUiThread {
                if (res.optBoolean("ok")) {
                    bindPack(res.getJSONObject("pack"))
                } else {
                    Toast.makeText(this, res.optString("error"), Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun showEditMetadataDialog() {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(12), dp(20), dp(4))
        }
        val nameIn = EditText(this).apply {
            hint = "Pack Name"
            setText(packName)
        }
        val pubIn = EditText(this).apply {
            hint = "Publisher"
            setText(packPublisher)
        }
        box.addView(nameIn)
        box.addView(pubIn)

        AlertDialog.Builder(this)
            .setTitle("Edit Pack Info")
            .setView(box)
            .setPositiveButton("Save") { _, _ ->
                worker.execute {
                    val res = JSONObject(
                        api.callAttr(
                            "update_pack_metadata_json",
                            filesDirPath,
                            packId,
                            nameIn.text.toString(),
                            pubIn.text.toString()
                        ).toString()
                    )
                    runOnUiThread {
                        if (res.optBoolean("ok")) {
                            bindPack(res.getJSONObject("pack"))
                        } else {
                            Toast.makeText(this, res.optString("error"), Toast.LENGTH_LONG).show()
                        }
                    }
                }
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun confirmDeletePack() {
        AlertDialog.Builder(this)
            .setTitle("Delete '$packName'?")
            .setMessage("This permanently removes the pack and all stickers inside it.")
            .setPositiveButton("Delete") { _, _ ->
                worker.execute {
                    api.callAttr("delete_pack_json", filesDirPath, packId)
                    runOnUiThread { finish() }
                }
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun sendPackToWhatsApp() {
        try {
            addPackLauncher.launch(WhatsAppHelper.buildAddPackIntent(packId, packName))
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, "WhatsApp is not installed on this device.", Toast.LENGTH_LONG).show()
        }
    }

    private fun matchWrap(bottomMargin: Int = 0): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { this.bottomMargin = bottomMargin }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
}
