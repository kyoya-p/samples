<!-- 🤖 AI 生成 -->
# BSCardScouter (Android)

## ビルド

Android SDK (platform 37 / build-tools 36.0.0) と `local.properties` の `sdk.dir` が必要。

```sh
mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle testDebugUnitTest assembleDebug
```

## 使い方

1. `app/build/outputs/apk/debug/app-debug.apk` を端末 (Pixel 7 以降) にインストール
2. [gemma-4-E2B-it.litertlm](https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm) (約 2.5GB) を端末に保存
3. アプリの「モデル選択」で指定
4. カードにカメラを向ける (最大 6 枚)。枠は毎フレーム追従し、番号は 1 枚ずつ読取 (`…` 読取待ち、`?` 読取失敗) <!-- 🤖 -->

## 端末内の認識テスト (実モデル)

アプリの `files/` に `gemma-4-E2B-it.litertlm` と `sample.jpg` を配置して実行。枠と番号を描いた `files/overlay.png` を保存。`sample.txt` (正解の番号を 1 行 1 件) があれば照合。

```sh
mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle assembleDebug assembleDebugAndroidTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell am instrument -w jp.local.bscardscouter.test/androidx.test.runner.AndroidJUnitRunner
```

`connectedAndroidTest` は実行後にアプリを削除するため使わない (モデルも消える)。

## エミュレータ

- AVD: Pixel 7、`system-images/android-36/google_apis/x86_64`、RAM 8GB、data 16GB
- GPU の初期化に失敗するため CPU で推論
- カメラ: `emulator -avd <name> -camera-back videofile:<mp4>`。映像の一部だけが映る (幅 7–47%、高さ 28–70%) ため、余白を付けて範囲内に収めた動画を使用

<!-- 🤖 ここから -->
## テスト Web サーバ (デバッグ版)

アプリの認識結果 (画像、枠、番号) を PC で表示。送信先は `127.0.0.1` / `10.0.2.2` のみ。

```sh
python tools/test_server.py --port 8766 --save report.html   # ブラウザで http://127.0.0.1:8766/
adb reverse tcp:8766 tcp:8766
adb shell am start -n jp.local.bscardscouter/.MainActivity --es report_url http://127.0.0.1:8766/report
```

カメラを使わない確認は、`files/sample.jpg` を配置して `ReportTest` を実行 (`am instrument -e class jp.local.bscardscouter.ReportTest -e report_url ...`)。
<!-- 🤖 ここまで -->
