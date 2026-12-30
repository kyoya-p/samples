// 🤖 AI 作成 (Claude Fable 5.2): カメラ App 本体 (Android)。Kotlin は AGP 9 の内蔵機能でコンパイルする
plugins {
    id("com.android.application")
}

android {
    namespace = "dev.bscs.camera"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "dev.bscs.camera"
        minSdk = 26
        // 36 に留める: 37 以上を対象にすると LAN 接続に実行時権限 ACCESS_LOCAL_NETWORK が必要になる
        // (https://developer.android.com/privacy-and-security/local-network-permission)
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
            isIncludeAndroidResources = true
            all { test ->
                // 結合試験の接続先 (未指定なら結合試験は飛ばす)
                listOf("BSCS_TEST_HTTP", "BSCS_TEST_FRAMES").forEach { key ->
                    System.getenv(key)?.let { test.environment(key, it) }
                }
                test.testLogging {
                    events("passed", "skipped", "failed")
                    showStandardStreams = true
                }
                test.outputs.upToDateWhen { false }
            }
        }
    }

    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
}

dependencies {
    implementation(project(":core"))
    implementation("androidx.activity:activity:1.13.1")
    implementation("androidx.core:core:1.18.0")
    implementation("androidx.camera:camera-core:1.7.0")
    implementation("androidx.camera:camera-camera2:1.7.0")
    implementation("androidx.camera:camera-lifecycle:1.7.0")
    implementation("androidx.camera:camera-view:1.7.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16")
    testImplementation("androidx.test:core:1.6.1")
}
