# BSCardScouter

- カメラアプリ - Androidスマホカメラ
- 認識アプリ - HTTPサーバ

```plantuml
@startuml
participant "カメラApp" as cam
participant "認識App" as sco
participant "利用者" as usr
cam -> cam : 定点カメラ起動

loop 終了まで
  cam -> sco : 動画共有
  sco -> sco : 画像認識(Local LLM)
usr -> sco : 確認
end
@enduml
```

- 画像1,2...6からBSカードNoを識別しそれぞれにBSカードNoをつけ画像に重ねて表示
- カード画像の例

  - [静止画](https://qiita-user-contents.imgix.net/https%3A%2F%2Fqiita-image-store.s3.ap-northeast-1.amazonaws.com%2F0%2F285723%2F46154e89-5439-4fed-bc68-f4e96505a4f7.jpeg?ixlib=rb-4.1.1&auto=format&gif-q=60&q=75&s=d089e03e2548c2fe12fa2503239c6ba2)
  - [動画](https://qiita-user-contents.imgix.net/https%3A%2F%2Fqiita-image-store.s3.ap-northeast-1.amazonaws.com%2F0%2F285723%2F7f4d615c-488b-45fe-a5f1-ebb294f48cc4.webp?ixlib=rb-4.1.1&auto=format&gif-q=60&q=75&s=0621b6114a84d42dd608b5c483938c09)

- 要件
  - モデル仕様は可能な範囲で切り替え可能とする
  - ライブ検出 FPS 目標: 10 fps
  - 推論時間目標: 0.1 s / 枚
  - 撮影モード
    - ライブ: ストリーミング動画上に認識結果をオーバーレイ表示
    - スチル: スチルボタン押下時の画像をに対して認識結果をオーバーレイ
  - 出力項目
    - cardNo (識別不可ならUNK)
    - カード名
  - 非機能要件: 最善を尽くす（権限制御・低メモリ耐性・オフライン動作・発熱/バッテリー考慮等）
  - 開発補助の目的: 実機での動作を LLM が把握し改善につなげるため
  - 合否判定: 人間に確認する
    - 合否判定入力欄: `[ ] 合格 / [ ] 不合格` — コメント: `________________________`
