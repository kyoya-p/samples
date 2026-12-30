// 🤖[AI 生成 (Claude)]
package jp.bsscouter.camera

import android.Manifest
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.SystemClock
import android.text.InputType
import android.util.Size
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import jp.bsscouter.core.FramePacer
import jp.bsscouter.core.ScoutClient
import jp.bsscouter.core.Thermal
import java.io.ByteArrayOutputStream
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * 定点カメラ。解析用の映像 (長辺 960 前後) を送り続け、サーバが番号を読めないと
 * 返した時だけ静止画を撮って送る。
 */
class MainActivity : ComponentActivity() {
    private lateinit var preview: PreviewView
    private lateinit var marks: OverlayView // View.overlay と衝突しない名前
    private lateinit var status: TextView
    private lateinit var button: Button
    private lateinit var fields: List<EditText>

    private val worker: ExecutorService = Executors.newSingleThreadExecutor()
    private val pacer = FramePacer()
    @Volatile internal var client: ScoutClient? = null
        private set
    private var provider: ProcessCameraProvider? = null
    private var capture: ImageCapture? = null
    @Volatile private var capturing = false
    private var lastStatusAt = 0L
    private var lastRtt = 0L
    private var errors = 0

    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) bindCamera() else status.text = "カメラの権限が必要です"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences("settings", MODE_PRIVATE)
        fields = listOf(
            "url" to R.string.url_hint, "token" to R.string.token_hint,
            "pin" to R.string.pin_hint, "camera" to R.string.camera_hint,
        ).map { (key, hintId) ->
            EditText(this).apply {
                setHint(hintId)
                tag = key
                setSingleLine()
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                setText(prefs.getString(key, if (key == "camera") "android" else ""))
            }
        }
        preview = PreviewView(this).apply { scaleType = PreviewView.ScaleType.FIT_CENTER }
        marks = OverlayView(this)
        status = TextView(this).apply { text = "停止中" }
        button = Button(this).apply {
            setText(R.string.start)
            setOnClickListener { if (client == null) start() else stop() }
        }
        val stage = FrameLayout(this).apply {
            addView(preview, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(marks, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
            fields.forEach { addView(it, MATCH_PARENT, WRAP_CONTENT) }
            addView(button, MATCH_PARENT, WRAP_CONTENT)
            addView(status, MATCH_PARENT, WRAP_CONTENT)
            addView(stage, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        })
    }

    private fun value(key: String) = fields.first { it.tag == key }.text.toString().trim()

    private fun start() {
        client = try {
            ScoutClient(value("url"), value("token"), value("camera"), value("pin"))
        } catch (e: IllegalArgumentException) {
            status.text = e.message
            return
        }
        getSharedPreferences("settings", MODE_PRIVATE).edit().apply {
            fields.forEach { putString(it.tag as String, it.text.toString().trim()) }
            apply()
        }
        fields.forEach { it.visibility = android.view.View.GONE }
        button.setText(R.string.stop)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            bindCamera()
        } else {
            permission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun stop() {
        client = null
        capturing = false
        provider?.unbindAll()
        marks.show(emptyList(), 3, 4)
        fields.forEach { it.visibility = android.view.View.VISIBLE }
        button.setText(R.string.start)
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        status.text = "停止中"
    }

    private fun bindCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            if (client == null) return@addListener
            val cameras = future.get()
            val ratio = AspectRatioStrategy.RATIO_4_3_FALLBACK_AUTO_STRATEGY
            val small = ResolutionSelector.Builder()
                .setAspectRatioStrategy(ratio)
                .setResolutionStrategy(
                    ResolutionStrategy(Size(960, 720), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER),
                )
                .build()
            val large = ResolutionSelector.Builder()
                .setAspectRatioStrategy(ratio)
                .setResolutionStrategy(ResolutionStrategy.HIGHEST_AVAILABLE_STRATEGY)
                .build()
            val view = Preview.Builder()
                .setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(ratio).build())
                .build()
            view.surfaceProvider = preview.surfaceProvider
            val analysis = ImageAnalysis.Builder()
                .setResolutionSelector(small)
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .build()
            analysis.setAnalyzer(worker, ::analyze)
            val still = ImageCapture.Builder()
                .setResolutionSelector(large)
                .setJpegQuality(95)
                .build()
            cameras.unbindAll()
            cameras.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, view, analysis, still)
            provider = cameras
            capture = still
        }, mainExecutor)
    }

    /** worker スレッドで実行する。送信が終わるまで次のフレームは捨てられる。 */
    internal fun analyze(image: ImageProxy) {
        image.use {
            val target = client ?: return
            if (!pacer.tryAcquire(SystemClock.elapsedRealtime())) return
            val bitmap = upright(it)
            val jpeg = ByteArrayOutputStream().also { out -> bitmap.compress(Bitmap.CompressFormat.JPEG, 80, out) }.toByteArray()
            try {
                val started = SystemClock.elapsedRealtime()
                val result = target.sendFrame(jpeg)
                lastRtt = SystemClock.elapsedRealtime() - started
                pacer.serverSuggestedMs = result.suggestedIntervalMs
                val width = bitmap.width
                val height = bitmap.height
                runOnUiThread {
                    if (client === target) {
                        marks.show(result.cards, width, height)
                        status.text = "送信中: ${result.cards.size} 枚 / 往復 $lastRtt ms / サーバ ${result.serverMs} ms"
                    }
                }
                if (result.needHires) takeStill(target)
                reportStatus(target)
            } catch (e: Exception) {
                errors++
                runOnUiThread { if (client === target) status.text = "送信失敗: ${e.message}" }
                SystemClock.sleep(1000)
            } finally {
                bitmap.recycle()
            }
        }
    }

    private fun upright(image: ImageProxy): Bitmap {
        val source = image.toBitmap()
        val degrees = image.imageInfo.rotationDegrees
        if (degrees == 0) return source
        val matrix = Matrix().apply { postRotate(degrees.toFloat()) }
        return Bitmap.createBitmap(source, 0, 0, source.width, source.height, matrix, true).also {
            if (it !== source) source.recycle()
        }
    }

    private fun takeStill(target: ScoutClient) {
        val still = capture ?: return
        if (capturing) return
        capturing = true
        still.takePicture(worker, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                try {
                    sendStill(image, target)
                } finally {
                    capturing = false
                }
            }

            override fun onError(exception: ImageCaptureException) {
                errors++
                capturing = false
            }
        })
    }

    internal fun sendStill(image: ImageProxy, target: ScoutClient) {
        try {
            image.use {
                val buffer = it.planes[0].buffer
                val bytes = ByteArray(buffer.remaining())
                buffer.get(bytes) // JPEG のまま送る (向きはサーバ側で両方試す)
                target.sendHires(bytes)
            }
        } catch (e: Exception) {
            errors++
        }
    }

    private fun reportStatus(target: ScoutClient) {
        val now = SystemClock.elapsedRealtime()
        if (now - lastStatusAt < 5000) return
        lastStatusAt = now
        val battery = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = battery?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = battery?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        if (level >= 0 && scale > 0) pacer.batteryPercent = level * 100 / scale
        pacer.charging = (battery?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
        var thermalName = "unknown"
        if (Build.VERSION.SDK_INT >= 29) {
            val code = getSystemService(PowerManager::class.java).currentThermalStatus
            pacer.thermal = when {
                code >= PowerManager.THERMAL_STATUS_CRITICAL -> Thermal.CRITICAL
                code >= PowerManager.THERMAL_STATUS_SEVERE -> Thermal.SEVERE
                code >= PowerManager.THERMAL_STATUS_MODERATE -> Thermal.MODERATE
                else -> Thermal.NORMAL
            }
            thermalName = pacer.thermal.name.lowercase()
        }
        target.sendStatus(
            mapOf(
                "app" to "android", "device" to "${Build.MANUFACTURER} ${Build.MODEL} API${Build.VERSION.SDK_INT}",
                "battery" to pacer.batteryPercent, "charging" to pacer.charging, "thermal" to thermalName,
                "send_fps" to (1000.0 / maxOf(pacer.intervalMs(), lastRtt)), "rtt_ms" to lastRtt, "dropped" to errors,
            ),
        )
    }

    override fun onDestroy() {
        client = null
        worker.shutdown()
        super.onDestroy()
    }
}
