// 🤖 AI 生成
package jp.local.bscardscouter

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.util.Size
import android.util.Log
import android.view.Gravity
import android.view.WindowManager
import android.widget.Button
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
import androidx.camera.core.UseCaseGroup
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.view.doOnLayout
import androidx.lifecycle.Lifecycle
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : ComponentActivity() {
    // モデル読込と推論はこの 1 スレッドで実行。撮影は認識完了後に次を実行
    private val worker = Executors.newSingleThreadExecutor()
    // 枠の検出は推論を待たずに毎フレーム実行
    private val analyzer = Executors.newSingleThreadExecutor()
    private val tracker = CardTracker()
    // テスト Web サーバへの送信 (起動時の extra "report_url" 指定時のみ)
    private val sender = Executors.newSingleThreadExecutor()
    private val sending = AtomicBoolean()
    private var lastReport = 0L
    private val reportUrl by lazy { intent.getStringExtra("report_url")?.takeIf(Reporter::allowed) }
    @Volatile private var scanner: CardScanner? = null

    private lateinit var preview: PreviewView
    private lateinit var cardOverlay: OverlayView
    private lateinit var status: TextView

    private val modelFile by lazy { File(filesDir, "gemma-4-E2B-it.litertlm") }

    private val requestCamera =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startCamera() else status.text = "カメラ権限なし"
        }

    private val pickModel =
        registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) worker.execute { importModel(uri) }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        preview = PreviewView(this)
        cardOverlay = OverlayView(this)
        status = TextView(this).apply { textSize = 16f }
        val select = Button(this).apply {
            text = "モデル選択"
            setOnClickListener { pickModel.launch(arrayOf("*/*")) }
        }
        val camera = FrameLayout(this).apply {
            addView(preview)
            addView(cardOverlay)
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
            addView(status)
            addView(select, LinearLayout.LayoutParams(-2, -2).apply { gravity = Gravity.CENTER_HORIZONTAL })
            addView(camera, LinearLayout.LayoutParams(-1, 0, 1f))
        })

        worker.execute { loadModel() }
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            requestCamera.launch(Manifest.permission.CAMERA)
        }
    }

    private fun show(message: String) = runOnUiThread { status.text = message }

    private fun loadModel() {
        if (!modelFile.exists()) return show("モデル未設定: ${modelFile.name} を選択")
        show("モデル読込中")
        try {
            scanner?.close()
            scanner = null
            scanner = CardScanner.create(modelFile.path, cacheDir.path)
            show("認識中")
        } catch (e: Exception) {
            Log.e(TAG, "model load failed", e)
            show("モデル読込失敗: ${e.message}")
        }
    }

    private fun importModel(uri: Uri) {
        show("モデルコピー中")
        val temp = File(filesDir, "model.tmp")
        try {
            contentResolver.openInputStream(uri)!!.use { input ->
                temp.outputStream().use { input.copyTo(it) }
            }
            scanner?.close()
            scanner = null
            check(temp.renameTo(modelFile)) { "rename failed" }
            loadModel()
        } catch (e: Exception) {
            Log.e(TAG, "model import failed", e)
            temp.delete()
            show("モデルコピー失敗: ${e.message}")
        }
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            // viewPort はレイアウト後に確定。post では初回レイアウト前に実行され null になる場合あり
            preview.doOnLayout {
                val previewCase = Preview.Builder().build()
                previewCase.surfaceProvider = preview.surfaceProvider
                val capture = ImageCapture.Builder()
                    .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
                    .setResolutionSelector(
                        ResolutionSelector.Builder()
                            .setResolutionStrategy(ResolutionStrategy.HIGHEST_AVAILABLE_STRATEGY)
                            .build()
                    )
                    .build()

                val analysis = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setResolutionSelector(
                        ResolutionSelector.Builder()
                            .setResolutionStrategy(
                                ResolutionStrategy(Size(1280, 960), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)
                            )
                            .build()
                    )
                    .build()
                analysis.setAnalyzer(analyzer) { track(it) }

                // プレビューと撮影の表示範囲を一致させ、枠の位置ずれを防止
                val group = UseCaseGroup.Builder()
                    .setViewPort(preview.viewPort!!)
                    .addUseCase(previewCase)
                    .addUseCase(capture)
                    .addUseCase(analysis)
                    .build()
                future.get().apply {
                    unbindAll()
                    bindToLifecycle(this@MainActivity, CameraSelector.DEFAULT_BACK_CAMERA, group)
                }
                captureNext(capture)
            }
        }, mainExecutor)
    }

    // 撮影 → 認識が終わるたびに次を撮影。モデル読込前と画面非表示中は待機
    private fun captureNext(capture: ImageCapture) {
        if (isDestroyed) return
        if (scanner == null || !lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) {
            preview.postDelayed({ captureNext(capture) }, RETRY_MILLIS)
            return
        }
        capture.takePicture(worker, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                analyze(image)
                runOnUiThread { captureNext(capture) }
            }

            override fun onError(exception: ImageCaptureException) {
                Log.e(TAG, "capture failed", exception)
                // 画面が隠れた時の中断は表示しない
                if (exception.imageCaptureError != ImageCapture.ERROR_CAMERA_CLOSED) {
                    show("撮影失敗: ${exception.message}")
                }
                preview.postDelayed({ captureNext(capture) }, RETRY_MILLIS)
            }
        })
    }

    // 毎フレームの枠検出。番号は読取済の値を重ねる
    private fun track(image: ImageProxy) {
        try {
            val frame = image.use { upright(it) }
            val cards = tracker.update(CardDetector.detect(frame))
            show(cards)
            report(frame, cards)
        } catch (e: Exception) {
            Log.e(TAG, "detect failed", e)
            show("検出失敗: ${e.message}")
        }
    }

    // 送信中と間隔内は送らず、枠の検出を止めない
    private fun report(frame: Bitmap, cards: List<TrackedCard>) {
        val url = reportUrl ?: return
        val now = SystemClock.elapsedRealtime()
        if (now - lastReport < REPORT_MILLIS || !sending.compareAndSet(false, true)) return
        lastReport = now
        sender.execute {
            try {
                Reporter.post(url, frame, cards)
            } catch (e: Exception) {
                Log.w(TAG, "report failed: ${e.message}")
            } finally {
                sending.set(false)
            }
        }
    }

    // 撮影画像 (高解像度) から 1 枚ずつ番号を読む
    private fun analyze(image: ImageProxy) {
        try {
            val frame = image.use { upright(it) }
            val current = scanner ?: return
            val (id, quad) = tracker.pick(CardDetector.detect(frame)) ?: return SystemClock.sleep(IDLE_MILLIS)
            val start = SystemClock.elapsedRealtime()
            val cardNo = current.read(CardDetector.crop(frame, quad))
            Log.i(TAG, "read ${frame.width}x${frame.height} ${SystemClock.elapsedRealtime() - start}ms #$id $cardNo")
            show(tracker.setCardNo(id, cardNo))
        } catch (e: Exception) {
            Log.e(TAG, "read failed", e)
            show("認識失敗: ${e.message}")
        }
    }

    private fun show(cards: List<TrackedCard>) = runOnUiThread {
        cardOverlay.cards = cards
        if (scanner != null) status.text = "検出 ${cards.size} 枚"
    }

    private fun upright(image: ImageProxy): Bitmap {
        val crop = image.cropRect
        val matrix = Matrix().apply { postRotate(image.imageInfo.rotationDegrees.toFloat()) }
        return Bitmap.createBitmap(image.toBitmap(), crop.left, crop.top, crop.width(), crop.height(), matrix, true)
    }

    override fun onDestroy() {
        worker.execute {
            scanner?.close()
            scanner = null
        }
        worker.shutdown()
        analyzer.shutdown()
        sender.shutdown()
        super.onDestroy()
    }

    private companion object {
        const val TAG = "BSCardScouter"
        const val RETRY_MILLIS = 1000L
        const val IDLE_MILLIS = 300L
        const val REPORT_MILLIS = 2000L
    }
}
