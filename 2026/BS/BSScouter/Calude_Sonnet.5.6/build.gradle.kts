// 🤖 AI 生成
buildscript {
    dependencies {
        // litertlm-android 0.21.0 は kotlin-reflect 2.4.0 に依存
        classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.4.20")
    }
}
plugins {
    id("com.android.application") version "9.5.3" apply false
}
