package com.bsscouter.camera

import android.os.Build
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONObject
import java.io.IOException

/**
 * Posts real-device diagnostics to POST /api/v1/diag/client-telemetry so an LLM
 * inspecting the server can diagnose thermal throttling, battery drain, or FPS drops.
 */
class TelemetryReporter(private val client: OkHttpClient) {

    fun report(
        serverBaseUrl: String,
        cameraToken: String,
        thermal: DeviceThermalSnapshot,
        cameraFps: Float,
        droppedFrames: Int,
        skippedMotionFrames: Int,
        rttMs: Float,
        resolution: String,
    ) {
        val base = serverBaseUrl.trimEnd('/')
        val bodyJson = JSONObject().apply {
            put("device_id", "android-${Build.MODEL.replace(" ", "_")}")
            put("platform", "android-${Build.VERSION.RELEASE}")
            put("battery_pct", thermal.batteryPct)
            put("is_charging", thermal.isCharging)
            put("temperature_c", thermal.temperatureC)
            put("thermal_status", thermal.thermalStatus)
            put("camera_fps", cameraFps)
            put("dropped_frames", droppedFrames)
            put("motion_skipped_frames", skippedMotionFrames)
            put("rtt_ms", rttMs)
            put("resolution", resolution)
        }
        val reqBuilder = Request.Builder()
            .url("$base/api/v1/diag/client-telemetry")
            .post(bodyJson.toString().toRequestBody("application/json".toMediaType()))
        if (cameraToken.isNotBlank()) {
            reqBuilder.header("Authorization", "Bearer $cameraToken")
        }
        client.newCall(reqBuilder.build()).enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) = Unit
            override fun onResponse(call: Call, response: Response) {
                response.close()
            }
        })
    }
}
