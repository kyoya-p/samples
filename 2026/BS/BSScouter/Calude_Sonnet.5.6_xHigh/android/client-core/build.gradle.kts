// 🤖[AI 生成 (Claude)]
// Android に依存しない通信・送信間隔の制御。PC の JVM だけで試験できる。
plugins {
    id("org.jetbrains.kotlin.jvm")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    compileOnly("org.json:json:20250517") // 実機では Android 内蔵の org.json を使う
    testImplementation("org.json:json:20250517")
    testImplementation(kotlin("test"))
}

tasks.test {
    useJUnitPlatform()
    // 認識サーバを起動している時だけ結合試験が動く
    listOf("BSSCOUTER_TEST_URL", "BSSCOUTER_TEST_TOKEN", "BSSCOUTER_TEST_CERT_SHA256", "BSSCOUTER_TEST_STILL")
        .forEach { name -> systemProperty(name, System.getenv(name) ?: "") }
    inputs.property("server", System.getenv("BSSCOUTER_TEST_URL") ?: "")
    testLogging { events("passed", "skipped", "failed"); showStandardStreams = true }
}
