// 🤖 AI 作成 (Claude Fable 5.2): 通信・プロトコル部 (Android に依存しない JVM モジュール。PC 上で認識サーバとの結合試験ができる)
plugins {
    id("org.jetbrains.kotlin.jvm")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

dependencies {
    api("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.zxing:core:3.5.3")
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.google.zxing:core:3.5.3")
}

tasks.test {
    useJUnit()
    // 結合試験の接続先 (未指定なら結合試験は飛ばす)
    listOf("BSCS_TEST_HTTP", "BSCS_TEST_FRAMES", "BSCS_TEST_LAN", "BSCS_TEST_QR").forEach { key ->
        System.getenv(key)?.let { environment(key, it) }
    }
    testLogging {
        events("passed", "skipped", "failed")
        showStandardStreams = true
    }
    outputs.upToDateWhen { false }
}
