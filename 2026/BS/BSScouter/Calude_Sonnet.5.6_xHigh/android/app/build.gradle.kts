// 🤖[AI 生成 (Claude)]
plugins {
    id("com.android.application") // AGP 9 は Kotlin 対応を内蔵
}

android {
    namespace = "jp.bsscouter.camera"
    compileSdk = 37

    defaultConfig {
        applicationId = "jp.bsscouter.camera"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests {
            isIncludeAndroidResources = true // 画面テストで文字列とテーマを使う
        }
    }
}

dependencies {
    implementation(project(":client-core"))
    implementation("androidx.activity:activity:1.13.1")
    implementation("androidx.camera:camera-camera2:1.7.0")
    implementation("androidx.camera:camera-lifecycle:1.7.0")
    implementation("androidx.camera:camera-view:1.7.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16")
}

// 画面テスト (PC の JVM 上)。サーバ結合の項目は認識サーバを起動している時だけ動く
tasks.withType<Test>().configureEach {
    maxHeapSize = "1g"
    listOf(
        "BSSCOUTER_TEST_URL", "BSSCOUTER_TEST_TOKEN", "BSSCOUTER_TEST_CERT_SHA256",
        "BSSCOUTER_TEST_STILL", "BSSCOUTER_TEST_OUT",
    ).forEach { name -> systemProperty(name, System.getenv(name) ?: "") }
    inputs.property("server", System.getenv("BSSCOUTER_TEST_URL") ?: "")
    testLogging { events("passed", "skipped", "failed"); showStandardStreams = true }
}
