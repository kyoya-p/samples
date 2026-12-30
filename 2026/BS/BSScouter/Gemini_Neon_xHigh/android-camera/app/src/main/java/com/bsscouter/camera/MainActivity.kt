package com.bsscouter.camera

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Size
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import okhttp3.OkHttpClient
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.min

/**
 * Fixed-point Battle Spirits Camera App:
 * - Launches rear camera with CameraX Preview + ImageAnalysis (KEEP_ONLY_LATEST) + ImageCapture
 * - Streams frames to BSCardScouter HTTP/HTTPS server (/ws/camera)
 * - Auto-triggers high-res keyframe capture when server requests `request_keyframe=true`
 * - Throttles FPS based on Android battery & thermal state and supports OLED dim mode
 */
class MainActivity : AppCompatActivity() {

    private lateinit var previewView: PreviewView
    private lateinit var txtStatus: TextView
    private lateinit var txtMetrics: TextView
    private lateinit var editServerUrl: EditText
    private lateinit var editToken: EditText
    private lateinit var btnToggleStream: Button
    private lateinit var btnKeyframe: Button
    private lateinit var btnOledDim: Button
    private lateinit var oledDimOverlay: View

    private lateinit var cameraExecutor: ExecutorService
    private lateinit var thermalMonitor: ThermalBatteryMonitor
    private lateinit var telemetryReporter: TelemetryReporter
    private lateinit var streamer: FrameStreamer

    private var imageCapture: ImageCapture? = null
    private var streaming = false
    private var stillMode = false  // 🤖 AI 追記 (2026-12-28): ライブ / スチル撮影モード状態
    private var serverRecommendedFps = 10f
    private var lastKeyframeTs = 0L
    private var ackTimestamps = ArrayDeque<Long>()

    private val httpClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.MILLISECONDS)
            .pingInterval(15, TimeUnit.SECONDS)
            .build()
    }

    private val handler = Handler(Looper.getMainLooper())
    private val telemetryRunnable = object : Runnable {
        override fun run() {
            if (streaming) {
                val snap = thermalMonitor.readSnapshot()
                val fps = computeRollingFps()
                telemetryReporter.report(
                    serverBaseUrl = editServerUrl.text.toString().trim(),
                    cameraToken = editToken.text.toString().trim(),
                    thermal = snap,
                    cameraFps = fps,
                    droppedFrames = streamer.droppedFrames.get(),
                    skippedMotionFrames = streamer.skippedMotionFrames.get(),
                    rttMs = streamer.lastRttMs,
                    resolution = "1280x720",
                )
            }
            handler.postDelayed(this, 5000L)
        }
    }

    private val requestPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) startCamera()
        else Toast.makeText(this, "カメラ権限が必要です", Toast.LENGTH_LONG).show()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        previewView = findViewById(R.id.previewView)
        txtStatus = findViewById(R.id.txtStatus)
        txtMetrics = findViewById(R.id.txtMetrics)
        editServerUrl = findViewById(R.id.editServerUrl)
        editToken = findViewById(R.id.editToken)
        btnToggleStream = findViewById(R.id.btnToggleStream)
        btnKeyframe = findViewById(R.id.btnKeyframe)
        btnOledDim = findViewById(R.id.btnOledDim)
        oledDimOverlay = findViewById(R.id.oledDimOverlay)

        editServerUrl.setText(BuildConfig.DEFAULT_SERVER_URL)

        cameraExecutor = Executors.newSingleThreadExecutor()
        thermalMonitor = ThermalBatteryMonitor(this)
        telemetryReporter = TelemetryReporter(httpClient)
        streamer = FrameStreamer(
            client = httpClient,
            onAck = { ack ->
                runOnUiThread {
                    val now = System.currentTimeMillis()
                    ackTimestamps.addLast(now)
                    while (ackTimestamps.size > 20 || (ackTimestamps.size > 1 && now - ackTimestamps.first() > 3000)) {
                        ackTimestamps.removeFirst()
                    }
                    serverRecommendedFps = ack.recommendedFps
                    val snap = thermalMonitor.readSnapshot()
                    txtMetrics.text = String.format(
                        "FPS: %.1f | RTT: %.0fms | Cards: %d/%d | BAT: %.0f%% %.1fC (%s)",
                        computeRollingFps(), ack.rttMs, ack.recognizedCount, ack.detectedCount,
                        snap.batteryPct, snap.temperatureC, snap.thermalStatus
                    )
                    if (ack.summaryText.isNotEmpty()) {
                        val tag = if (ack.isStill) "STILL" else "LIVE"
                        txtStatus.text = "[$tag] ${ack.summaryText}"
                    }
                    // 🤖 AI 修正 (2026-12-29): ライブ中の自動高画質takePictureはRTT悪化・FPS低下を招くため廃止。
                    // 高解像度認識は明示的「スチル撮影」ボタンまたはPC側リモートシャッターで実行する。
                    if (!ack.isStill && !stillMode && ack.requestKeyframe && (now - lastKeyframeTs) > 15000L) {
                        lastKeyframeTs = now
                        txtStatus.text = "[LIVE] 未学習カード検出中（「スチル撮影」で高精度認識）"
                    }
                }
            },
            onConnectionState = { st ->
                runOnUiThread { txtStatus.text = "BSCardScouter — $st" }
            },
            // 🤖 AI 追記 (2026-12-28): PC側スチル撮影指示およびライブ復帰指示に対応
            onRemoteStillRequest = { reqId ->
                runOnUiThread {
                    stillMode = true
                    btnKeyframe.text = "ライブ復帰"
                    captureAndSendStill(reqId)
                }
            },
            onModeChanged = { mode ->
                runOnUiThread {
                    stillMode = (mode == "still")
                    btnKeyframe.text = if (stillMode) "ライブ復帰" else "スチル撮影"
                }
            },
        )

        btnToggleStream.setOnClickListener {
            if (!streaming) {
                streaming = true
                btnToggleStream.text = "共有停止"
                streamer.connect(editServerUrl.text.toString().trim(), editToken.text.toString().trim())
                handler.postDelayed(telemetryRunnable, 2000L)
            } else {
                streaming = false
                btnToggleStream.text = "共有開始"
                handler.removeCallbacks(telemetryRunnable)
                streamer.disconnect()
            }
        }

        // 🤖 AI 修正 (2026-12-28): スチル撮影 <-> ライブ復帰のトグル操作
        btnKeyframe.setOnClickListener {
            if (!stillMode) {
                stillMode = true
                btnKeyframe.text = "ライブ復帰"
                captureAndSendStill(null)
            } else {
                stillMode = false
                btnKeyframe.text = "スチル撮影"
                streamer.sendResumeLive()
                txtStatus.text = "BSCardScouter — LIVE"
            }
        }
        btnOledDim.setOnClickListener { oledDimOverlay.visibility = View.VISIBLE }
        oledDimOverlay.setOnClickListener { oledDimOverlay.visibility = View.GONE }

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            requestPermission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun computeRollingFps(): Float {
        if (ackTimestamps.size < 2) return 0f
        val dt = (ackTimestamps.last() - ackTimestamps.first()).coerceAtLeast(1L)
        return ((ackTimestamps.size - 1) * 1000f) / dt
    }

    private fun startCamera() {
        val providerFuture = ProcessCameraProvider.getInstance(this)
        providerFuture.addListener({
            val provider = providerFuture.get()
            val preview = Preview.Builder().build().also {
                it.surfaceProvider = previewView.surfaceProvider
            }
            imageCapture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .build()

            val analysis = ImageAnalysis.Builder()
                .setTargetResolution(Size(720, 1280))
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()

            analysis.setAnalyzer(cameraExecutor) { image ->
                try {
                    // 🤖 AI 修正 (2026-12-28): スチル確認モード中はライブ送信を一時停止
                    if (streaming && !stillMode) {
                        val snap = thermalMonitor.readSnapshot()
                        val effFps = min(snap.recommendedMaxFps, serverRecommendedFps)
                        streamer.maybeSendFrame(image, effFps)
                    }
                } finally {
                    image.close()
                }
            }

            provider.unbindAll()
            provider.bindToLifecycle(
                this,
                CameraSelector.DEFAULT_BACK_CAMERA,
                preview,
                imageCapture,
                analysis,
            )
        }, ContextCompat.getMainExecutor(this))
    }

    // 🤖 AI 追記 (2026-12-28): 明示的スチル撮影 (still_next 送信)
    private fun captureAndSendStill(requestId: String?) {
        val cap = imageCapture ?: return
        cap.takePicture(cameraExecutor, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                try {
                    val buf = image.planes[0].buffer
                    val bytes = ByteArray(buf.remaining())
                    buf.get(bytes)
                    streamer.sendStillBytes(bytes, requestId)
                } finally {
                    image.close()
                }
            }

            override fun onError(exception: ImageCaptureException) {
                runOnUiThread { txtStatus.text = "Still error: ${exception.message}" }
            }
        })
    }

    private fun captureAndSendKeyframe() {
        val cap = imageCapture ?: return
        cap.takePicture(cameraExecutor, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                try {
                    val buf = image.planes[0].buffer
                    val bytes = ByteArray(buf.remaining())
                    buf.get(bytes)
                    streamer.sendKeyframeBytes(bytes)
                } finally {
                    image.close()
                }
            }

            override fun onError(exception: ImageCaptureException) {
                runOnUiThread { txtStatus.text = "Keyframe error: ${exception.message}" }
            }
        })
    }

    override fun onDestroy() {
        super.onDestroy()
        handler.removeCallbacks(telemetryRunnable)
        streamer.disconnect()
        cameraExecutor.shutdown()
    }
}
