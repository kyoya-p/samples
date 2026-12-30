package com.bscardscouter.app

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

class SecurePrefs(context: Context) {
    private val prefs = run {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context,
            "bscs_secure_prefs",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }

    var serverUrl: String
        get() = prefs.getString("server_url", "https://192.168.11.10:8503") ?: "https://192.168.11.10:8503"
        set(v) { prefs.edit().putString("server_url", v.trim().trimEnd('/')).apply() }

    var token: String
        get() = prefs.getString("token", "") ?: ""
        set(v) { prefs.edit().putString("token", v.trim()).apply() }

    var tlsSha256Pin: String
        get() = prefs.getString("tls_pin", "") ?: ""
        set(v) { prefs.edit().putString("tls_pin", v.trim().lowercase()).apply() }
}
