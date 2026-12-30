package com.bsscouter.camera

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager

data class DeviceThermalSnapshot(
    val batteryPct: Float,
    val isCharging: Boolean,
    val temperatureC: Float,
    val thermalStatus: String,
    val recommendedMaxFps: Float,
)

/**
 * Monitors Android battery percentage, battery temperature, and PowerManager thermal state
 * to protect the device from overheating during continuous fixed-point card capture.
 */
class ThermalBatteryMonitor(private val context: Context) {

    fun readSnapshot(): DeviceThermalSnapshot {
        val intent = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = intent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = intent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val batteryPct = if (level >= 0 && scale > 0) (level * 100f) / scale else -1f
        val status = intent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
            status == BatteryManager.BATTERY_STATUS_FULL
        val tempTenths = intent?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0
        val tempC = tempTenths / 10f

        val thermalStr = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager
            when (pm.currentThermalStatus) {
                PowerManager.THERMAL_STATUS_NONE -> "NONE"
                PowerManager.THERMAL_STATUS_LIGHT -> "LIGHT"
                PowerManager.THERMAL_STATUS_MODERATE -> "MODERATE"
                PowerManager.THERMAL_STATUS_SEVERE -> "SEVERE"
                PowerManager.THERMAL_STATUS_CRITICAL,
                PowerManager.THERMAL_STATUS_EMERGENCY,
                PowerManager.THERMAL_STATUS_SHUTDOWN -> "CRITICAL"
                else -> "NONE"
            }
        } else {
            when {
                tempC >= 45f -> "SEVERE"
                tempC >= 41f -> "MODERATE"
                tempC >= 38f -> "LIGHT"
                else -> "NONE"
            }
        }

        val maxFps = when {
            thermalStr == "CRITICAL" || thermalStr == "SEVERE" || tempC >= 44f -> 2f
            thermalStr == "MODERATE" || tempC >= 40f -> 5f
            !isCharging && batteryPct in 0f..20f -> 4f
            else -> 10f
        }

        return DeviceThermalSnapshot(
            batteryPct = batteryPct,
            isCharging = isCharging,
            temperatureC = tempC,
            thermalStatus = thermalStr,
            recommendedMaxFps = maxFps,
        )
    }
}
