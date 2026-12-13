# 概要

(日記)形式検証言語なにそれ? Vol.2
実用的には何ができる? Firestoreを例に。

- Firestoreモデル定義をAI生成: `Spec_Database.md`
- モデル定義をLean化: `lean4/Database.lean`
- 🤖 IoTDvM v9 仕様をAI生成: `Spec_IoTApp_v9.md`
- 🤖 v9 仕様をLean化: `lean4/IoTApp.lean`

<!-- 🤖 AI 生成: 実行方法 -->
# 実行

```sh
cd lean4
mise install                      # Lean 4.36.0 導入 (mise.toml の [tools])
mise exec -- lean Database.lean   # 型検査・定理検証 (出力なし = 全成功)
mise exec -- lean IoTApp.lean     # 同上
```

