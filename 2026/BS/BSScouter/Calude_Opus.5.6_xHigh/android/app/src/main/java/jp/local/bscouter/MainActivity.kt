// 🤖 AI生成 (Claude Opus 5.6): 定点カメラ App。映像を PC の認識App へ送り、結果を重ねて表示する
package jp.local.bscouter

import android.Manifest
import android.app.ActivityManager
import android.app.AlertDialog
import android.content.ComponentCallbacks2
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Bitmap
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.SystemClock
import android.util.Size
import android.view.Gravity
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.AspectRatio
import androidx.camera.core.Camera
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
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class MainActivity : ComponentActivity() {
    private lateinit var preview: PreviewView
    private lateinit var marks: OverlayView
    private lateinit var status: TextView
    private lateinit var toggle: Button
    private lateinit var light: Button
    private val prefs by lazy { getSharedPreferences("pair", MODE_PRIVATE) }
    private val net = Executors.newSingleThreadExecutor()            // 撮影解析と送信を同じ1本で行い、フレームを溜めない
    private val aux = Executors.newSingleThreadScheduledExecutor()   // 端末状態と静止画
    private val photos = Executors.newFixedThreadPool(2)             // 🤖 AI 追記 (2026-12-31): 自動の静止画の認識を待つ間も、PC が要求した静止画と端末状態を送る
    private val pacer = Pacer(SystemClock::elapsedRealtime)
    private val errors = ConcurrentLinkedQueue<String>()
    private val sent = ArrayDeque<Long>()
    @Volatile private var client: ServerClient? = null
    @Volatile private var running = false
    @Volatile private var width = 1280
    @Volatile private var quality = 80
    @Volatile private var encodeMs = 0.0
    @Volatile private var rttMs = 0.0
    @Volatile private var fps = 0.0
    @Volatile private var dropped = 0
    private var camera: Camera? = null
    private var capture: ImageCapture? = null
    private var torch = false
    private var facing = -1      // 🤖 AI 追記 (2026-12-31): 撮影を始めた時の画面の向き

    private val askCamera = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) start() else say("カメラの権限が必要。設定 > アプリ > BSCardScouter > 権限 で許可。")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        buildUi()
        aux.scheduleWithFixedDelay(::telemetry, 3, 5, TimeUnit.SECONDS)
        if (Build.VERSION.SDK_INT >= 29) getSystemService(PowerManager::class.java).addThermalStatusListener(mainExecutor) { pacer.thermal = it }
        loadPair()
        handle(intent)
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); handle(intent) }

    private fun buildUi() {
        preview = PreviewView(this).apply { scaleType = PreviewView.ScaleType.FIT_CENTER }
        marks = OverlayView(this)
        status = TextView(this).apply { setTextColor(-1); textSize = 14f; accessibilityLiveRegion = TextView.ACCESSIBILITY_LIVE_REGION_POLITE }
        toggle = Button(this).apply { text = "開始"; setOnClickListener { if (running) stop() else begin() } }
        light = Button(this).apply { text = "ライト"; isEnabled = false; setOnClickListener { setTorch(!torch) } }
        val link = Button(this).apply { text = "接続先"; setOnClickListener { askPair() } }
        val pad = (12 * resources.displayMetrics.density).toInt()
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setBackgroundColor(0xA8000000.toInt()); setPadding(pad, pad, pad, pad)
            addView(status)
            addView(LinearLayout(context).apply { addView(toggle); addView(light); addView(link) })
        }
        val root = FrameLayout(this).apply {
            addView(preview, MATCH_PARENT, MATCH_PARENT); addView(marks, MATCH_PARENT, MATCH_PARENT)
            addView(bar, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))
        }
        ViewCompat.setOnApplyWindowInsetsListener(bar) { v, i ->
            val b = i.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(pad + b.left, pad, pad + b.right, pad + b.bottom); i
        }
        setContentView(root)
    }

    // ---- 接続先 ----
    private fun loadPair() {
        val p = prefs.getString("uri", null)?.let(PairInfo::parse)
        val id = prefs.getString("cam", null) ?: "android-${(1000..9999).random()}".also { prefs.edit().putString("cam", it).apply() }
        client = p?.let { ServerClient(it, id) }
        say(if (p == null) "PC の利用者画面で「カメラ接続」の QR を表示し、標準カメラで読み取る。" else "接続先 ${p.host}:${p.port}。「開始」で送信。")
    }

    private fun handle(i: Intent?) { i?.data?.toString()?.let(::confirmPair); i?.data = null }

    private fun confirmPair(text: String) {
        val p = PairInfo.parse(text) ?: run { say("接続情報の形式が違う、または LAN 外の宛先。"); return }
        AlertDialog.Builder(this).setTitle("接続先の確認").setMessage("カメラ映像の送信先:\n${p.host}:${p.port}\n\n自分の PC なら「接続」。")
            .setPositiveButton("接続") { _, _ -> stop(); prefs.edit().putString("uri", p.toUri()).apply(); loadPair() }
            .setNegativeButton("取消", null).show()
    }

    private fun askPair() {
        val e = EditText(this).apply { hint = "bscouter://pair?..." }
        AlertDialog.Builder(this).setTitle("接続情報の貼り付け").setView(e)
            .setPositiveButton("次へ") { _, _ -> confirmPair(e.text.toString()) }.setNegativeButton("取消", null).show()
    }

    // ---- カメラ ----
    private fun begin() {
        if (client == null) { askPair(); return }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) start()
        else askCamera.launch(Manifest.permission.CAMERA)
    }

    private fun start() {
        val f = ProcessCameraProvider.getInstance(this)
        f.addListener({
            try { bind(f.get()) } catch (e: Exception) { fail("カメラ起動失敗: ${e.message}") }
        }, mainExecutor)
    }

    private fun bind(provider: ProcessCameraProvider) {
        val ratio = AspectRatioStrategy(AspectRatio.RATIO_4_3, AspectRatioStrategy.FALLBACK_RULE_AUTO)
        val pv = Preview.Builder().setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(ratio).build()).build()
            .also { it.surfaceProvider = preview.surfaceProvider }
        val want = Size(width, width * 3 / 4)
        val an = ImageAnalysis.Builder()
            .setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(ratio)
                .setResolutionStrategy(ResolutionStrategy(want, ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)).build())
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageRotationEnabled(true)
            .build().also { it.setAnalyzer(net, ::analyze) }
        capture = ImageCapture.Builder().setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
            .setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(ratio).build()).setJpegQuality(92).build()
        provider.unbindAll()
        camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, pv, an, capture)
        light.isEnabled = camera?.cameraInfo?.hasFlashUnit() == true
        facing = preview.display?.rotation ?: -1
        running = true; toggle.text = "停止"
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    private fun stop() {
        running = false; toggle.text = "開始"; torch = false; light.isEnabled = false
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        ProcessCameraProvider.getInstance(this).let { f -> f.addListener({ runCatching { f.get().unbindAll() } }, mainExecutor) }
        marks.show(null); say("停止中")
    }

    private fun analyze(image: ImageProxy) {
        val c = client
        if (!running || c == null || !pacer.take()) { image.close(); return }
        try {
            val t0 = SystemClock.elapsedRealtimeNanos()
            val bmp = image.use { it.toBitmap() }
            val out = ByteArrayOutputStream(300_000)
            bmp.compress(Bitmap.CompressFormat.JPEG, quality, out); bmp.recycle()
            val t1 = SystemClock.elapsedRealtimeNanos()
            val r = c.sendFrame(out.toByteArray())
            val t2 = SystemClock.elapsedRealtimeNanos()
            encodeMs = (t1 - t0) / 1e6; rttMs = (t2 - t1) / 1e6
            if (r.dropped) dropped++
            pacer.ok(); pacer.serverIntervalMs = r.intervalMs
            val now = SystemClock.elapsedRealtime()
            sent.addLast(now); while (now - sent.first() > 5_000) sent.removeFirst()
            fps = if (sent.size > 1) (sent.size - 1) * 1000.0 / (now - sent.first()) else 0.0
            if (running) marks.show(r)
            say("%.1f fps / %d 枚 / 往復 %.0f ms%s".format(fps, r.cards.size, rttMs, r.throttle?.let { " / 抑制中 ($it)" } ?: ""))
            runOnUiThread { apply(r.command) }
            if (r.wantStill) still(c, r.shot)      // 🤖 AI 修正 (2026-12-29): PC 画面のスチル要求の番号を引き渡す
        } catch (e: AuthException) {
            errors.add(e.message ?: ""); runOnUiThread { stop(); say("${e.message}。QR を読み直す。") }
        } catch (e: Exception) {
            val w = pacer.failed(); fail("送信失敗: ${e.message}。${w / 1000.0} 秒後に再試行")
        }
    }

    private fun apply(cmd: JSONObject) {
        if (cmd.has("quality")) quality = cmd.getInt("quality").coerceIn(30, 95)
        if (cmd.has("torch")) setTorch(cmd.getBoolean("torch"))
        if (cmd.has("width") && cmd.getInt("width") != width) { width = cmd.getInt("width").coerceIn(320, 3840); if (running) start() }
    }

    private fun setTorch(on: Boolean) { if (camera?.cameraInfo?.hasFlashUnit() == true) { camera?.cameraControl?.enableTorch(on); torch = on } }

    // 🤖 AI 修正 (2026-12-29): shot を追加
    private fun still(c: ServerClient, shot: Int) {
        capture?.takePicture(photos, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                try {
                    val b = image.use { it.planes[0].buffer.let { p -> ByteArray(p.remaining()).also(p::get) } }
                    c.sendStill(b, shot)      // 🤖 AI 修正 (2026-12-29)
                } catch (e: Exception) { errors.add("静止画送信失敗: ${e.message}") }
            }
            override fun onError(e: ImageCaptureException) { errors.add("静止画撮影失敗: ${e.message}") }
        })
    }

    // ---- 端末状態 ----
    private fun telemetry() {
        try {
            val b = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
            pacer.battery = b?.getIntExtra(BatteryManager.EXTRA_LEVEL, 100) ?: 100
            pacer.charging = (b?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
            val c = client ?: return
            if (!running) return
            if (ActivityManager.MemoryInfo().also { getSystemService(ActivityManager::class.java).getMemoryInfo(it) }.lowMemory) shrink("lowMemory")
            val rt = Runtime.getRuntime()
            c.sendTelemetry(JSONObject()
                .put("kind", "android").put("device", "${Build.MANUFACTURER} ${Build.MODEL}").put("os", "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})").put("app", "1.0.0")
                .put("battery", pacer.battery).put("charging", pacer.charging).put("temp_c", (b?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0) / 10.0)
                .put("thermal", pacer.thermal).put("power_save", getSystemService(PowerManager::class.java).isPowerSaveMode)
                .put("fps", fps).put("encode_ms", encodeMs).put("rtt_ms", rttMs).put("dropped", dropped).put("width", width).put("torch", torch)
                .put("free_mb", (rt.maxMemory() - rt.totalMemory() + rt.freeMemory()) / 1_000_000)
                .put("errors", JSONArray(generateSequence { errors.poll() }.take(10).toList())))
        } catch (_: Exception) { /* 次の周期で再送 */ }
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level < ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN) shrink("level $level")
    }

    // 🤖 AI 追記 (2026-12-31): API 34 以降は使用中の onTrimMemory が届かないため、telemetry からも確かめる
    private fun shrink(why: String) {
        if (!running || width <= 960) return
        errors.add("メモリ逼迫 ($why): 送信画像を 960px に縮小"); width = 960; runOnUiThread { start() }
    }

    // 🤖 AI 追記 (2026-12-31): 回転しても画面を作り直さないため、撮影の向きは始めた時のまま。送信画像が横倒しになり枠がずれるので、始め直す
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        if (running && preview.display?.rotation != facing) start()
    }

    override fun onStop() { super.onStop(); if (running && !isChangingConfigurations) stop() }

    override fun onDestroy() { super.onDestroy(); net.shutdown(); aux.shutdownNow(); photos.shutdown() }

    private fun fail(m: String) { errors.add(m); say(m) }

    private fun say(m: String) { runOnUiThread { status.text = m } }
}
