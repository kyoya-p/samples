package com.bscardscouter.app

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.os.Bundle
import android.view.WindowManager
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
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.bscardscouter.app.databinding.ActivityMainBinding
import kotlinx.coroutines.launch
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var prefs: SecurePrefs
    private lateinit var monitor: ThermalBatteryMonitor
    private val differ = FrameDiffer()
    private val executor = Executors.newSingleThreadExecutor()

    private var streaming = false
    private val inFlight = AtomicBoolean(false)
    private var lastSentMs = 0L
    private var imageCapture: ImageCapture? = null // 🤖 CameraX高解像度スチル撮影用
    private var client = RecognitionClient()

    private val permLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) startCameraPreview()
        else Toast.makeText(this, "カメラ権限が必要です", Toast.LENGTH_LONG).show()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        prefs = SecurePrefs(this)
        monitor = ThermalBatteryMonitor(this)
        monitor.start()

        binding.edtServerUrl.setText(prefs.serverUrl)
        binding.edtToken.setText(prefs.token)
        binding.edtPinSha256.setText(prefs.tlsSha256Pin)

        binding.btnToggle.setOnClickListener {
            savePrefs()
            streaming = !streaming
            binding.btnToggle.setText(if (streaming) R.string.stop_camera else R.string.start_camera)
            if (streaming) differ.reset()
        }
        binding.btnStill.setOnClickListener {
            savePrefs()
            takeHighResStill() // 🤖 スチルボタン押下時に ImageCapture で高解像度撮影
        }

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCameraPreview()
        } else {
            permLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    private fun savePrefs() {
        prefs.serverUrl = binding.edtServerUrl.text.toString()
        prefs.token = binding.edtToken.text.toString()
        prefs.tlsSha256Pin = binding.edtPinSha256.text.toString()
        client = RecognitionClient(prefs.tlsSha256Pin)
    }

    private fun startCameraPreview() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            val provider = future.get()
            val preview = Preview.Builder().build().also {
                it.setSurfaceProvider(binding.previewView.surfaceProvider)
            }
            // 🤖 スチルモード用に高解像度 ImageCapture をバインド
            val capture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .build()
            imageCapture = capture
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .build()

            analysis.setAnalyzer(executor) { proxy ->
                try {
                    val now = System.currentTimeMillis()
                    val targetFps = monitor.recommendedFps()
                    val intervalMs = (1000f / targetFps).toLong()
                    if (streaming && (now - lastSentMs >= intervalMs) && inFlight.compareAndSet(false, true)) {
                        val bmp = proxy.toBitmap()
                        val diff = differ.meanDiff(bmp)
                        if (diff < 2.2f) {
                            bmp.recycle()
                            inFlight.set(false)
                        } else {
                            lastSentMs = now
                            val jpeg = compressJpeg(bmp, monitor.recommendedJpegQuality())
                            bmp.recycle()
                            lifecycleScope.launch {
                                try {
                                    val res = client.uploadFrame(prefs.serverUrl, prefs.token, jpeg, false)
                                    binding.overlayView.updateResults(res.imageWidth, res.imageHeight, res.cards)
                                    binding.txtHud.text = "[LIVE] FPS:${"%.1f".format(res.fps)} | ${res.cards.size}枚 | det:${res.detectMs}ms | bat:${monitor.batteryPct}%"
                                    if (res.requestStill) takeHighResStill() // 🤖 リモートスチル要求応答
                                } catch (e: Exception) {
                                    binding.txtHud.text = "ERR: ${e.message?.take(60)}"
                                } finally {
                                    inFlight.set(false)
                                }
                            }
                        }
                    }
                } finally {
                    proxy.close()
                }
            }

            provider.unbindAll()
            provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture, analysis)
        }, ContextCompat.getMainExecutor(this))
    }

    private fun takeHighResStill() {
        val capture = imageCapture ?: return
        capture.takePicture(
            executor,
            object : ImageCapture.OnImageCapturedCallback() {
                override fun onCaptureSuccess(image: ImageProxy) {
                    try {
                        val buf = image.planes[0].buffer
                        val bytes = ByteArray(buf.remaining())
                        buf.get(bytes)
                        lifecycleScope.launch {
                            try {
                                val res = client.uploadFrame(prefs.serverUrl, prefs.token, bytes, true)
                                binding.overlayView.updateResults(res.imageWidth, res.imageHeight, res.cards)
                                binding.txtHud.text = "[STILL] ${res.cards.size}枚 | det:${res.detectMs}ms | inf:${res.inferMsPerCard}ms"
                            } catch (e: Exception) {
                                binding.txtHud.text = "STILL ERR: ${e.message?.take(60)}"
                            }
                        }
                    } finally {
                        image.close()
                    }
                }

                override fun onError(exception: ImageCaptureException) {
                    runOnUiThread { binding.txtHud.text = "CAPTURE ERR: ${exception.message?.take(60)}" }
                }
            },
        )
    }

    private fun compressJpeg(src: Bitmap, quality: Int): ByteArray {
        val baos = ByteArrayOutputStream()
        src.compress(Bitmap.CompressFormat.JPEG, quality, baos)
        return baos.toByteArray()
    }

    override fun onDestroy() {
        super.onDestroy()
        monitor.stop()
        executor.shutdown()
    }
}
