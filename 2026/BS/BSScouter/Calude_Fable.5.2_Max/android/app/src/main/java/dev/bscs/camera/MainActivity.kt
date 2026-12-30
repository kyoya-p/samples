// 🤖 AI 作成 (Claude Fable 5.2): カメラ App の画面 (権限の確認・QR での接続・ライブ送信・スチル・重ね描き・省電力)
package dev.bscs.camera

import android.Manifest
import android.content.ComponentCallbacks2
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.ImageFormat
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.util.Size
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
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
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import dev.bscs.core.CameraConfig
import dev.bscs.core.CardResult
import dev.bscs.core.ConnectInfo
import dev.bscs.core.Luma
import dev.bscs.core.QrReader
import java.nio.ByteBuffer
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.max
import kotlin.math.roundToInt

class MainActivity : ComponentActivity(), Session.Ui {
    private lateinit var preview: PreviewView
    private lateinit var stillView: ImageView
    private lateinit var overlay: OverlayView
    private lateinit var hud: View
    private lateinit var controls: View
    private lateinit var hudConn: TextView
    private lateinit var hudInfo: TextView
    private lateinit var hudNote: TextView
    private lateinit var btnStill: Button
    private lateinit var btnLive: Button
    private lateinit var btnSetup: Button
    private lateinit var panel: View
    private lateinit var panelTitle: TextView
    private lateinit var panelText: TextView
    private lateinit var panelError: TextView
    private lateinit var inputUrl: EditText
    private lateinit var btnConnect: Button
    private lateinit var btnGrant: Button
    private lateinit var btnForget: Button
    private lateinit var btnClose: Button
    private lateinit var store: ConnectionStore

    private val handler = Handler(Looper.getMainLooper())
    private val cameraExecutor: ExecutorService = Executors.newSingleThreadExecutor { r -> Thread(r, "bscs-camera") }
    private var provider: ProcessCameraProvider? = null
    private var imageCapture: ImageCapture? = null
    private var boundLongSide = 0
    private var cameraRequested = false
    private var started = false
    private var permissionDenied = false

    @Volatile private var session: Session? = null
    @Volatile private var scanning = false
    @Volatile private var frameW = 0
    @Volatile private var frameH = 0
    private val stillFromFrame = AtomicBoolean(false)
    private val errorReported = AtomicBoolean(false)
    private var stillBusy = false
    private var frozen = false
    private var stillBitmap: Bitmap? = null
    private var lumaBuf = ByteArray(0)
    private var lastScanMs = 0L
    private var lowMemoryUntil = 0L
    private var noteUntil = 0L
    private var cardCount = 0
    private var confirmedCount = 0

    private val permissionLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) {
            permissionDenied = false
            startCamera()
            if (session == null) showSetupPanel() else hidePanel()
        } else {
            // 2 回断られると以後は確認が出ないので、設定アプリへ案内する
            permissionDenied = !shouldShowRequestPermissionRationale(Manifest.permission.CAMERA)
            showPermissionPanel()
        }
    }

    // ------------------------------------------------------------------ 画面の準備

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        preview = findViewById(R.id.preview)
        stillView = findViewById(R.id.still)
        overlay = findViewById(R.id.overlay)
        hud = findViewById(R.id.hud)
        controls = findViewById(R.id.controls)
        hudConn = findViewById(R.id.hudConn)
        hudInfo = findViewById(R.id.hudInfo)
        hudNote = findViewById(R.id.hudNote)
        btnStill = findViewById(R.id.btnStill)
        btnLive = findViewById(R.id.btnLive)
        btnSetup = findViewById(R.id.btnSetup)
        panel = findViewById(R.id.panel)
        panelTitle = findViewById(R.id.panelTitle)
        panelText = findViewById(R.id.panelText)
        panelError = findViewById(R.id.panelError)
        inputUrl = findViewById(R.id.inputUrl)
        btnConnect = findViewById(R.id.btnConnect)
        btnGrant = findViewById(R.id.btnGrant)
        btnForget = findViewById(R.id.btnForget)
        btnClose = findViewById(R.id.btnClose)
        store = ConnectionStore(this)

        // 映像の全体が見えるように置く (重ね描きの位置合わせも同じ計算: OverlayMath.fitCenter)
        preview.scaleType = PreviewView.ScaleType.FIT_CENTER
        applyInsets()

        btnStill.setOnClickListener { takeStill() }
        btnLive.setOnClickListener { backToLive() }
        btnSetup.setOnClickListener { showSetupPanel() }
        btnClose.setOnClickListener { hidePanel() }
        btnConnect.setOnClickListener { connectWith(inputUrl.text.toString(), fromQr = false) }
        btnForget.setOnClickListener { forgetConnection() }
        btnGrant.setOnClickListener {
            if (permissionDenied) {
                startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
            } else {
                permissionLauncher.launch(Manifest.permission.CAMERA)
            }
        }

        store.load()?.let { openSession(it) }
        when {
            !hasCameraPermission() -> showPermissionPanel()
            session == null -> { startCamera(); showSetupPanel() }
            else -> startCamera()
        }
        updateButtons()
    }

    /** システムバーや切り欠きに操作部が隠れないよう、上下の帯に余白を足す。 */
    private fun applyInsets() {
        val hudPad = intArrayOf(hud.paddingLeft, hud.paddingTop, hud.paddingRight, hud.paddingBottom)
        val ctlPad = intArrayOf(controls.paddingLeft, controls.paddingTop, controls.paddingRight, controls.paddingBottom)
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.root)) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            hud.setPadding(hudPad[0] + bars.left, hudPad[1] + bars.top, hudPad[2] + bars.right, hudPad[3])
            controls.setPadding(ctlPad[0] + bars.left, ctlPad[1], ctlPad[2] + bars.right, ctlPad[3] + bars.bottom)
            insets
        }
    }

    override fun onStart() {
        super.onStart()
        started = true
        // 設定アプリでカメラを許可して戻ってきた場合
        if (!cameraRequested && hasCameraPermission()) {
            permissionDenied = false
            startCamera()
            if (session == null) showSetupPanel() else hidePanel()
        }
        session?.start()
        handler.post(tick)
    }

    override fun onStop() {
        // 画面を離れたら通信を止める (カメラは CameraX が画面の状態に合わせて止める)。電池とプライバシーのため
        started = false
        handler.removeCallbacks(tick)
        session?.stop()
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        super.onStop()
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        session?.release()
        session = null
        cameraExecutor.shutdown()
        stillView.setImageDrawable(null)
        stillBitmap?.recycle()
        stillBitmap = null
        super.onDestroy()
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        @Suppress("DEPRECATION")
        when {
            level >= ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN -> session?.trimMemory()      // 画面が隠れた: 作業用のメモリを返す
            level >= ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW -> relieveMemory()
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onLowMemory() {
        super.onLowMemory()
        relieveMemory()
    }

    /** メモリ不足: 作業用のメモリを返し、1 分間は送信を控えめにする。 */
    private fun relieveMemory() {
        lowMemoryUntil = System.currentTimeMillis() + 60_000
        session?.rate?.lowMemory = true
        session?.trimMemory()
        session?.log("info", "low memory: throttling for 60 s")
    }

    // ------------------------------------------------------------------ 権限

    private fun hasCameraPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    private fun showPermissionPanel() {
        scanning = false
        panelTitle.setText(R.string.perm_title)
        panelText.setText(if (permissionDenied) R.string.perm_denied else R.string.perm_text)
        btnGrant.setText(if (permissionDenied) R.string.btn_settings else R.string.btn_grant)
        panelError.visibility = View.GONE
        btnGrant.visibility = View.VISIBLE
        inputUrl.visibility = View.GONE
        btnConnect.visibility = View.GONE
        btnForget.visibility = View.GONE
        btnClose.visibility = View.GONE
        panel.visibility = View.VISIBLE
    }

    // ------------------------------------------------------------------ 接続

    private fun showSetupPanel() {
        if (!hasCameraPermission()) {
            showPermissionPanel()
            return
        }
        panelTitle.setText(R.string.setup_title)
        panelText.setText(R.string.setup_text)
        panelError.visibility = View.GONE
        btnGrant.visibility = View.GONE
        inputUrl.visibility = View.VISIBLE
        btnConnect.visibility = View.VISIBLE
        btnForget.visibility = if (session != null) View.VISIBLE else View.GONE
        btnClose.visibility = if (session != null) View.VISIBLE else View.GONE
        panel.visibility = View.VISIBLE
        scanning = true                      // パネルを出している間は QR コードを探す
        if (session == null) hudConn.setText(R.string.setup_scanning)
    }

    private fun hidePanel() {
        panel.visibility = View.GONE
        scanning = false
    }

    private fun panelError(message: String) {
        panelError.text = message
        panelError.visibility = View.VISIBLE
    }

    /** QR または手入力の文字列で接続する。受け入れるのは LAN 内のアドレスで、証明書のピンがついているものだけ。 */
    private fun connectWith(text: String, fromQr: Boolean) {
        val parsed = ConnectInfo.parse(text)
        if (parsed == null) {
            if (!fromQr) panelError(getString(R.string.setup_bad_url))     // 関係のない QR は黙って無視する
            return
        }
        if (!parsed.isLocalAddress()) {
            panelError(getString(R.string.setup_not_lan, parsed.host))
            return
        }
        if (parsed.pin.isNullOrEmpty()) {
            panelError(getString(R.string.setup_no_pin))
            return
        }
        if (session?.info != parsed) {
            store.save(text)
            openSession(parsed)
        }
        inputUrl.text.clear()
        hidePanel()
    }

    private fun openSession(info: ConnectInfo) {
        session?.release()
        if (frozen) unfreeze()
        overlay.clear()
        val device = "${Build.MANUFACTURER} ${Build.MODEL} (Android ${Build.VERSION.RELEASE})"
        val s = Session(info, device, this) { r -> handler.post(r) }
        session = s
        hudConn.text = getString(R.string.conn_connecting, "${info.host}:${info.port}")
        hudConn.setTextColor(getColor(R.color.text))
        if (started) s.start()
        updateButtons()
    }

    private fun forgetConnection() {
        store.clear()
        session?.release()
        session = null
        if (frozen) unfreeze()
        overlay.clear()
        hudConn.setText(R.string.conn_none)
        hudConn.setTextColor(getColor(R.color.text))
        hudInfo.text = ""
        updateButtons()
        showSetupPanel()
    }

    // ------------------------------------------------------------------ カメラ

    private fun startCamera() {
        if (cameraRequested) return
        cameraRequested = true
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                provider = future.get()
                bindCamera()
            } catch (e: Exception) {
                cameraRequested = false
                cameraError(e)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun cameraError(e: Exception) {
        showNote(getString(R.string.camera_failed, e.message ?: e.javaClass.simpleName), 0)
        session?.log("error", "camera: $e")
    }

    private fun selector(size: Size, rule: Int): ResolutionSelector = ResolutionSelector.Builder()
        .setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
        .setResolutionStrategy(ResolutionStrategy(size, rule))
        .build()

    private fun wantedLongSide(): Int = if ((session?.rate?.config?.longSide ?: 960) > 1280) 1920 else 1280

    /**
     * 表示 (Preview)・ライブ送信 (ImageAnalysis)・スチル (ImageCapture) を背面カメラにつなぐ。
     * 3 つとも 16:9 にそろえ、表示と送信フレームの写る範囲を合わせる。
     */
    private fun bindCamera() {
        val p = provider ?: return
        val camera = listOf(CameraSelector.DEFAULT_BACK_CAMERA, CameraSelector.DEFAULT_FRONT_CAMERA).firstOrNull {
            try { p.hasCamera(it) } catch (e: Exception) { false }
        }
        if (camera == null) {
            showNote(getString(R.string.camera_none), 0)
            return
        }
        val longSide = wantedLongSide()
        val analysisSize = if (longSide > 1280) Size(1920, 1080) else Size(1280, 720)
        val previewUse = Preview.Builder()
            .setResolutionSelector(selector(Size(1280, 720), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER))
            .build()
        previewUse.surfaceProvider = preview.surfaceProvider
        val analysis = ImageAnalysis.Builder()
            .setResolutionSelector(selector(analysisSize, ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER))
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)      // 処理が追いつかなければ古いフレームを捨てる
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .setOutputImageRotationEnabled(true)                                  // 正立させた画像を受け取る
            .build()
        analysis.setAnalyzer(cameraExecutor) { image -> analyze(image) }
        val capture = ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
            .setResolutionSelector(selector(Size(3840, 2160), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER))
            .build()
        try {
            p.unbindAll()
            try {
                p.bindToLifecycle(this, camera, previewUse, analysis, capture)
                imageCapture = capture
            } catch (e: IllegalArgumentException) {
                // 3 つを同時に使えない端末: スチルはライブ用のフレームで代用する
                p.unbindAll()
                p.bindToLifecycle(this, camera, previewUse, analysis)
                imageCapture = null
                session?.log("info", "ImageCapture unavailable, still uses analysis frames: ${e.message}")
            }
            boundLongSide = longSide
        } catch (e: Exception) {
            cameraError(e)
        }
    }

    /** カメラのスレッドで毎フレーム呼ばれる。 */
    private fun analyze(image: ImageProxy) {
        try {
            val plane = image.planes[0]
            val buffer = plane.buffer
            val w = image.width
            val h = image.height
            frameW = w
            frameH = h
            val now = System.currentTimeMillis()
            if (scanning) scanQr(buffer, w, h, plane.rowStride, plane.pixelStride, now)
            val s = session ?: return
            if (stillFromFrame.compareAndSet(true, false)) {
                deliverStill(s.encodeStill(buffer, w, h, plane.rowStride), 0)
            } else {
                s.offerFrame(buffer, w, h, plane.rowStride, plane.pixelStride, now)
            }
        } catch (e: OutOfMemoryError) {
            handler.post { relieveMemory() }
        } catch (e: Exception) {
            if (errorReported.compareAndSet(false, true)) session?.log("error", "analyze: $e")
        } finally {
            image.close()
        }
    }

    /** 接続用の QR コードを探す (1 秒に 4 回まで)。 */
    private fun scanQr(buffer: ByteBuffer, w: Int, h: Int, rowStride: Int, pixelStride: Int, now: Long) {
        if (now - lastScanMs < 250) return
        lastScanMs = now
        val step = if (max(w, h) > 1400) 2 else 1
        val need = ((w + step - 1) / step) * ((h + step - 1) / step)
        if (lumaBuf.size < need) lumaBuf = ByteArray(need)
        val (lw, lh) = Luma.fromRgba(buffer, w, h, rowStride, pixelStride, lumaBuf, step)
        val text = QrReader.decode(lumaBuf, lw, lh) ?: return
        if (ConnectInfo.parse(text) == null) return
        handler.post { if (scanning) connectWith(text, fromQr = true) }
    }

    // ------------------------------------------------------------------ スチル

    private fun takeStill() {
        if (stillBusy || frozen || session == null || provider == null) return
        stillBusy = true
        showNote(getString(R.string.still_capturing), 0)
        val capture = imageCapture
        if (capture == null) {
            stillFromFrame.set(true)
            return
        }
        capture.takePicture(cameraExecutor, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                var jpeg: ByteArray? = null
                var rotation = 0
                var problem = ""
                try {
                    rotation = image.imageInfo.rotationDegrees
                    if (image.format == ImageFormat.JPEG) {
                        // JPEG は回転されずに届き、向きは EXIF に入っている (サーバが EXIF に従って正立させる)
                        val buffer = image.planes[0].buffer
                        jpeg = ByteArray(buffer.remaining()).also { buffer.get(it) }
                    } else {
                        val bitmap = image.toBitmap()
                        jpeg = FrameEncoder.toUprightJpeg(bitmap, rotation)
                        bitmap.recycle()
                        rotation = 0
                    }
                } catch (e: OutOfMemoryError) {
                    problem = "メモリ不足"
                } catch (e: Exception) {
                    problem = e.message ?: e.javaClass.simpleName
                } finally {
                    image.close()
                }
                if (jpeg != null) deliverStill(jpeg, rotation) else failStill(problem)
            }

            override fun onError(exception: ImageCaptureException) {
                failStill(exception.message ?: "error ${exception.imageCaptureError}")
            }
        })
    }

    /** 撮れたスチルをサーバへ送り、画面に止めて表示する。カメラのスレッドで呼ぶ。 */
    private fun deliverStill(jpeg: ByteArray, rotation: Int) {
        val shown = try {
            FrameEncoder.decodeForDisplay(jpeg, rotation, 1600)
        } catch (e: OutOfMemoryError) {
            null
        }
        if (shown == null) {
            failStill("表示用の展開に失敗")
            return
        }
        val sent = session?.sendStill(jpeg) ?: false
        handler.post {
            stillBusy = false
            if (isDestroyed) {
                shown.recycle()
                return@post
            }
            freeze(shown)
            if (sent) hideNote() else showNote(getString(R.string.still_not_sent), 5000)
        }
    }

    private fun failStill(problem: String) {
        session?.log("error", "still: $problem")
        handler.post {
            stillBusy = false
            showNote(getString(R.string.still_failed, problem), 5000)
        }
    }

    private fun freeze(bitmap: Bitmap) {
        val old = stillBitmap
        stillBitmap = bitmap
        frozen = true
        session?.frozen = true
        overlay.clear()
        stillView.setImageBitmap(bitmap)
        stillView.visibility = View.VISIBLE
        old?.recycle()
        updateButtons()
    }

    private fun unfreeze() {
        frozen = false
        session?.frozen = false
        stillView.visibility = View.GONE
        stillView.setImageDrawable(null)
        stillBitmap?.recycle()
        stillBitmap = null
        overlay.clear()
        updateButtons()
    }

    private fun backToLive() {
        if (frozen) unfreeze()
        session?.backToLive()
    }

    private fun updateButtons() {
        val s = session
        val still = frozen || (s != null && s.mode == "still")
        btnStill.visibility = if (still) View.GONE else View.VISIBLE
        btnLive.visibility = if (still) View.VISIBLE else View.GONE
        btnStill.isEnabled = s != null
    }

    // ------------------------------------------------------------------ サーバからの通知 (Session.Ui)

    override fun onConnection(state: Session.Conn, detail: String) {
        val s = session ?: return
        val where = "${s.info.host}:${s.info.port}"
        when (state) {
            Session.Conn.CONNECTED -> {
                hudConn.text = getString(R.string.conn_connected, where)
                hudConn.setTextColor(getColor(R.color.accent))
            }
            Session.Conn.STANDBY -> {
                hudConn.setText(R.string.conn_standby)
                hudConn.setTextColor(getColor(R.color.warn))
            }
            Session.Conn.LOST -> {
                hudConn.text = getString(R.string.conn_lost, detail)
                hudConn.setTextColor(getColor(R.color.bad))
                if (!frozen) overlay.clear()
            }
            Session.Conn.FAILED -> {
                hudConn.text = getString(R.string.conn_failed, detail)
                hudConn.setTextColor(getColor(R.color.bad))
                overlay.clear()
            }
        }
    }

    override fun onModeChanged(mode: String, spec: String) {
        if (mode == "live" && frozen) unfreeze()          // PC 側でライブへ戻された
        updateButtons()
    }

    override fun onConfigChanged(config: CameraConfig) {
        // 文字を読む仕様では高い解像度が要るので、カメラをつなぎ直す
        if (provider != null && wantedLongSide() != boundLongSide) bindCamera()
    }

    override fun onCards(cards: List<CardResult>, still: Boolean) {
        if (still) {
            val bitmap = stillBitmap ?: return
            overlay.setCards(cards, bitmap.width, bitmap.height)
        } else {
            if (frozen || frameW <= 0) return
            overlay.setCards(cards, frameW, frameH)
        }
        cardCount = cards.size
        confirmedCount = cards.count { it.confirmed }
    }

    override fun onStillRequested() = takeStill()

    override fun onNotice(message: String) {
        if (message.isNotEmpty()) showNote(message, 5000)
    }

    // ------------------------------------------------------------------ 状態の表示と報告

    /** 下段の注意書き。holdMs が 0 なら次に消すまで出したまま。 */
    private fun showNote(message: String, holdMs: Long) {
        hudNote.text = message
        hudNote.visibility = View.VISIBLE
        noteUntil = if (holdMs > 0) System.currentTimeMillis() + holdMs else Long.MAX_VALUE
    }

    private fun hideNote() {
        hudNote.visibility = View.GONE
        noteUntil = 0
    }

    private val tick = object : Runnable {
        override fun run() {
            val now = System.currentTimeMillis()
            val s = session
            if (noteUntil in 1 until now) hideNote()
            if (s != null) {
                updatePower(s, now)
                if (!frozen && overlay.cardCount > 0 && now - s.lastResultAt > 1500) {
                    overlay.clear()                                   // 結果が途絶えたら古い枠を消す
                    cardCount = 0
                    confirmedCount = 0
                }
                val fps = s.sendFps(now)
                val rtt = s.roundTripMs
                val mode = getString(if (frozen || s.mode == "still") R.string.mode_still else R.string.mode_live)
                val reason = s.rate.throttleReason()
                hudInfo.text = buildString {
                    append(mode).append(" / ").append(s.spec)
                    append("  送信 ").append("%.1f".format(fps)).append(" fps")
                    if (rtt >= 0) append("  往復 ").append(rtt.roundToInt()).append(" ms")
                    append("  カード ").append(cardCount).append(" 枚 (確定 ").append(confirmedCount).append(")")
                    if (reason.isNotEmpty()) append("\n").append(reason)
                }
                s.reportStatus(mapOf(
                    "sendFps" to (fps * 10).roundToInt() / 10.0,
                    "rttMs" to if (rtt >= 0) rtt.roundToInt() else null,
                    "idle" to s.rate.idle,
                    "frozen" to frozen,
                    "width" to frameW,
                    "height" to frameH,
                    "battery" to s.rate.batteryFraction,
                    "charging" to s.rate.charging,
                    "powerSave" to s.rate.powerSave,
                    "thermal" to s.rate.thermalStatus,
                    "lowMemory" to s.rate.lowMemory,
                    "stillCamera" to (imageCapture != null),
                ))
            }
            // 接続して送信している間だけ画面を消さない
            if (s != null && s.connected && provider != null) {
                window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            } else {
                window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
            handler.postDelayed(this, 2000)
        }
    }

    /** 電池・省電力モード・端末の温度を送信レートの制御へ伝える。 */
    private fun updatePower(s: Session, now: Long) {
        val battery = getSystemService(BatteryManager::class.java)
        val power = getSystemService(PowerManager::class.java)
        val level = battery?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: -1
        s.rate.batteryFraction = if (level in 1..100) level / 100.0 else null
        s.rate.charging = battery?.isCharging ?: false
        s.rate.powerSave = power?.isPowerSaveMode ?: false
        s.rate.thermalStatus = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) power?.currentThermalStatus ?: 0 else 0
        s.rate.lowMemory = now < lowMemoryUntil
    }
}
