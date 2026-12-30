package com.bscardscouter.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager

/**
 * Monitors device battery level and Android Thermal API (API 29+) to throttle
 * target FPS and JPEG quality automatically under heat/battery pressure.
 */
class ThermalBatteryMonitor(private val context: Context) {
    @Volatile var batteryPct: Int = 100
        private set
    @Volatile var isCharging: Boolean = true
        private set
    @Volatile var thermalStatus: Int = 0
        private set

    private val powerManager = context.getSystemService(Context.POWER_SERVICE) as PowerManager
    private var thermalListener: Any? = null

    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            if (intent == null) return
            val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100).coerceAtLeast(1)
            batteryPct = (level * 100) / scale
            val status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
            isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
                status == BatteryManager.BATTERY_STATUS_FULL
        }
    }

    fun start() {
        context.registerReceiver(batteryReceiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val listener = PowerManager.OnThermalStatusChangedListener { s -> thermalStatus = s }
            powerManager.addThermalStatusListener(listener)
            thermalListener = listener
        }
    }

    fun stop() {
        try { context.unregisterReceiver(batteryReceiver) } catch (_: Exception) {}
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            (thermalListener as? PowerManager.OnThermalStatusChangedListener)?.let {
                powerManager.removeThermalStatusListener(it)
            }
        }
    }

    fun recommendedFps(): Float = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && thermalStatus >= PowerManager.THERMAL_STATUS_SEVERE -> 1.5f
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && thermalStatus >= PowerManager.THERMAL_STATUS_MODERATE -> 4.0f
        !isCharging && batteryPct < 20 -> 3.0f
        !isCharging && batteryPct < 40 -> 6.0f
        else -> 10.0f
    }

    fun recommendedJpegQuality(): Int = when {
        recommendedFps() <= 3.0f -> 60
        recommendedFps() <= 6.0f -> 70
        else -> 78
    }
}
