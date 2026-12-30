// 🤖 AI 作成 (Claude Fable 5.2): プラグインの版の宣言 (各モジュールで適用する)
// AGP 9 は Kotlin を内蔵している (org.jetbrains.kotlin.android は適用しない)。
// :core は Android に依存しない JVM モジュールなので kotlin.jvm を使い、版は AGP の既定 (KGP 2.2.10) に合わせる。
plugins {
    id("com.android.application") version "9.5.3" apply false
    id("org.jetbrains.kotlin.jvm") version "2.2.10" apply false
}
