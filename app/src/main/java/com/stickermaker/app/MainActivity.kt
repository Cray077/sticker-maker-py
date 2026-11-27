package com.stickermaker.app

import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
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
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/**
 * Home & Pack Library screen: browse packs with tray thumbnails, create new packs,
 * open PackDetailActivity (Pack Builder & Sticker Editor), and manage first-launch u2netp.onnx.
 */
class MainActivity : AppCompatActivity() {

    private val worker = Executors.newSingleThreadExecutor()
    private lateinit var api: PyObject
    private lateinit var filesDirPath: String

    private lateinit var modelStatusText: TextView
    private lateinit var statusBanner: TextView
    private lateinit var packListLayout: LinearLayout

    private val addPackLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val err = result.data?.getStringExtra("validation_error")
        if (!err.isNullOrBlank()) {
            setStatus("WhatsApp validation error: $err")
        } else {
            setStatus("Returned from WhatsApp.")
        }
        refreshPacks()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        api = Python.getInstance().getModule("sticker_maker.android_api")
        filesDirPath = filesDir.absolutePath

        setContentView(buildRootView())
        startFirstLaunchModelCheck()
    }

    override fun onResume() {
        super.onResume()
        refreshPacks()
    }

    override fun onDestroy() {
        super.onDestroy()
        worker.shutdown()
    }

    private fun buildRootView(): ScrollView {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#161922"))
            isFillViewport = true
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(42), dp(18), dp(28))
        }

        root.addView(TextView(this).apply {
            text = "Sticker Maker"
            textSize = 24f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
        })

        val waLabel = if (WhatsAppHelper.isWhatsAppInstalled(this)) "Detected" else "Not installed"
        root.addView(TextView(this).apply {
            text = "WhatsApp: $waLabel  •  Python + Chaquopy"
            textSize = 13f
            setTextColor(Color.parseColor("#B0BAC9"))
            setPadding(0, dp(4), 0, dp(2))
        })

        modelStatusText = TextView(this).apply {
            text = "AI Cutout (u2netp.onnx): Checking..."
            textSize = 13f
            setTextColor(Color.parseColor("#8CE0B0"))
            setPadding(0, 0, 0, dp(14))
        }
        root.addView(modelStatusText)

        // Primary CTA: create custom pack
        val newPackBtn = Button(this).apply {
            text = "+ Create New Sticker Pack"
            setOnClickListener { showCreatePackDialog() }
        }
        root.addView(newPackBtn, matchWrap(bottomMargin = dp(10)))

        // Quick sample pack buttons
        val sampleRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val staticSampleBtn = Button(this).apply {
            text = "Sample Static"
            setOnClickListener { generateSamplePack(animated = false) }
        }
        val animSampleBtn = Button(this).apply {
            text = "Sample Animated"
            setOnClickListener { generateSamplePack(animated = true) }
        }
        sampleRow.addView(staticSampleBtn, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            marginEnd = dp(8)
        })
        sampleRow.addView(animSampleBtn, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(sampleRow, matchWrap(bottomMargin = dp(18)))

        root.addView(TextView(this).apply {
            text = "Your Sticker Packs"
            textSize = 16f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.parseColor("#D8E1EE"))
            setPadding(0, 0, 0, dp(8))
        })

        packListLayout = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(packListLayout, matchWrap(bottomMargin = dp(16)))

        statusBanner = TextView(this).apply {
            text = "Tap any pack to open the Pack Builder & visual Sticker Editor."
            textSize = 13f
            setTextColor(Color.parseColor("#E6ECF5"))
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        root.addView(statusBanner, matchWrap())

        scroll.addView(root)
        return scroll
    }

    private fun startFirstLaunchModelCheck() {
        worker.execute {
            val statusJson = JSONObject(api.callAttr("get_model_status_json", filesDirPath).toString())
            if (statusJson.optBoolean("available")) {
                val mb = statusJson.optLong("byte_size") / (1024.0 * 1024.0)
                runOnUiThread {
                    modelStatusText.text = String.format("AI Cutout (u2netp.onnx): Ready (%.1f MB)", mb)
                }
                return@execute
            }

            runOnUiThread {
                modelStatusText.text = "AI Cutout (u2netp.onnx): Downloading on first launch..."
            }
            val dlJson = JSONObject(api.callAttr("ensure_model_downloaded_json", filesDirPath).toString())
            runOnUiThread {
                if (dlJson.optBoolean("available")) {
                    val mb = dlJson.optLong("byte_size") / (1024.0 * 1024.0)
                    modelStatusText.text = String.format("AI Cutout (u2netp.onnx): Ready (%.1f MB)", mb)
                } else {
                    val err = dlJson.optString("error", "offline")
                    modelStatusText.text = "AI Cutout deferred ($err)"
                }
            }
        }
    }

    private fun showCreatePackDialog() {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(12), dp(20), dp(4))
        }
        val nameInput = EditText(this).apply { hint = "Pack Name (e.g. My Memes)" }
        val publisherInput = EditText(this).apply {
            hint = "Publisher Name"
            setText("Sticker Maker")
        }
        val animCheck = CheckBox(this).apply { text = "Animated Pack (GIFs & Videos)" }
        box.addView(nameInput)
        box.addView(publisherInput)
        box.addView(animCheck)

        AlertDialog.Builder(this)
            .setTitle("New Sticker Pack")
            .setView(box)
            .setPositiveButton("Create") { _, _ ->
                val name = nameInput.text.toString().trim()
                val pub = publisherInput.text.toString().trim().ifEmpty { "Sticker Maker" }
                if (name.isEmpty()) {
                    Toast.makeText(this, "Pack name is required", Toast.LENGTH_SHORT).show()
                    return@setPositiveButton
                }
                createPackAndOpen(name, pub, animCheck.isChecked)
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun createPackAndOpen(name: String, publisher: String, animated: Boolean) {
        setStatus("Creating '$name'...")
        worker.execute {
            val res = JSONObject(
                api.callAttr("create_pack_json", filesDirPath, name, publisher, animated).toString()
            )
            runOnUiThread {
                if (res.optBoolean("ok")) {
                    val packId = res.getJSONObject("pack").getString("identifier")
                    openPackDetail(packId)
                } else {
                    setStatus("Error: ${res.optString("error")}")
                }
            }
        }
    }

    private fun generateSamplePack(animated: Boolean) {
        val label = if (animated) "animated" else "static"
        setStatus("Generating $label sample pack...")
        worker.execute {
            val res = JSONObject(api.callAttr("generate_sample_pack_json", filesDirPath, animated).toString())
            runOnUiThread {
                if (res.optBoolean("ok")) {
                    val pack = res.getJSONObject("pack")
                    setStatus("Generated '${pack.getString("name")}' (${pack.getInt("sticker_count")} stickers).")
                    refreshPacks()
                    openPackDetail(pack.getString("identifier"))
                } else {
                    setStatus("Sample failed: ${res.optString("error")}")
                }
            }
        }
    }

    private fun refreshPacks() {
        worker.execute {
            val res = JSONObject(api.callAttr("list_packs_json", filesDirPath).toString())
            val packs = res.optJSONArray("packs")
            runOnUiThread {
                packListLayout.removeAllViews()
                if (packs == null || packs.length() == 0) {
                    packListLayout.addView(TextView(this).apply {
                        text = "No packs yet. Tap '+ Create New Sticker Pack' to begin."
                        setTextColor(Color.parseColor("#8892A4"))
                        setPadding(0, dp(6), 0, dp(6))
                    })
                    return@runOnUiThread
                }

                for (i in packs.length() - 1 downTo 0) {
                    val p = packs.getJSONObject(i)
                    packListLayout.addView(buildPackCard(p), matchWrap(bottomMargin = dp(10)))
                }
            }
        }
    }

    private fun buildPackCard(pack: JSONObject): LinearLayout {
        val packId = pack.getString("identifier")
        val name = pack.getString("name")
        val publisher = pack.optString("publisher", "")
        val animated = pack.optBoolean("animated")
        val count = pack.optInt("sticker_count")
        val valid = pack.optBoolean("is_valid")
        val trayPath = pack.optString("tray_icon_path", "")
        val whitelisted = WhatsAppHelper.isPackWhitelisted(this, packId)

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(Color.parseColor("#232836"))
            setPadding(dp(12), dp(12), dp(12), dp(12))
            setOnClickListener { openPackDetail(packId) }
        }

        val thumb = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            setBackgroundColor(Color.parseColor("#161922"))
            setPadding(dp(4), dp(4), dp(4), dp(4))
            if (trayPath.isNotEmpty() && File(trayPath).isFile) {
                setImageBitmap(BitmapFactory.decodeFile(trayPath))
            }
        }
        card.addView(thumb, LinearLayout.LayoutParams(dp(56), dp(56)).apply { marginEnd = dp(12) })

        val infoCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val kind = if (animated) "Animated" else "Static"
        val badge = when {
            whitelisted -> "Added to WA"
            valid -> "Ready for WA"
            else -> "Needs ${maxOf(0, 3 - count)} more"
        }

        infoCol.addView(TextView(this).apply {
            text = name
            textSize = 16f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
        })
        infoCol.addView(TextView(this).apply {
            text = "$kind • $count/30 stickers • $publisher"
            textSize = 12f
            setTextColor(Color.parseColor("#B0BAC9"))
        })
        infoCol.addView(TextView(this).apply {
            text = badge
            textSize = 12f
            setTextColor(if (valid) Color.parseColor("#8CE0B0") else Color.parseColor("#F5C16C"))
        })
        card.addView(infoCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))

        val actionBtn = Button(this).apply {
            text = if (valid) "Add WA" else "Edit"
            setOnClickListener {
                if (valid) {
                    launchAddPackToWhatsApp(packId, name)
                } else {
                    openPackDetail(packId)
                }
            }
        }
        card.addView(actionBtn)

        return card
    }

    private fun openPackDetail(packId: String) {
        val intent = Intent(this, PackDetailActivity::class.java).apply {
            putExtra(PackDetailActivity.EXTRA_PACK_ID, packId)
        }
        startActivity(intent)
    }

    private fun launchAddPackToWhatsApp(packId: String, packName: String) {
        try {
            addPackLauncher.launch(WhatsAppHelper.buildAddPackIntent(packId, packName))
        } catch (_: ActivityNotFoundException) {
            setStatus("WhatsApp is not installed on this device.")
        }
    }

    private fun setStatus(msg: String) {
        statusBanner.text = msg
    }

    private fun matchWrap(bottomMargin: Int = 0): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { this.bottomMargin = bottomMargin }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
}
