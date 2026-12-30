// 🤖 AI 生成: デッキ (カードと枚数)。カードごとの情報は cards/ 以下の .qnt に 1 種 1 ファイル。デッキ検討用のデータ
// 集計の表示: mise run deck
// カードを増やす時: cards/ に .qnt を足し (値の名前は card_<カード番号>)、ここに import と entries への追加を書く
// (import は「.*」で書く。「as 名前」で読み込むと quint compile が失敗する)
//
// 枚数の出典: ../../samples/cardlist.md (写真から作ったカードリスト。40 枚 / 15 種)
// カードの情報の出典 (取得日 2026-12-29):
//   [L] 公式カードリストの各カードのページ (各ファイルの 2 行目の URL)。
//       カード番号・レアリティ・カード名・カテゴリー・属性・コスト・軽減コスト・系統・BP/コア・能力/効果・
//       ブロックアイコン・作品アイコン
//   [I] 公式のカード画像 (各ファイルの illustration の URL) の右下。シンボルの有無と種類を、目で見て読み取った。
//       通常のシンボルと EX シンボルの区別は、公式マニュアルの見本と見比べた
//       https://www.battlespirits.com/rule/official-rule-manual-standard/page03.html
// 項目の扱い:
//   symbols         [I] による ([L] にシンボルの欄が無いため)
//   commons         Shinkaiho は [L] の Lv2 のコアの欄にソウルコアのアイコンがあるもの
//                   ([S 12-2-1-1-1] Lv2 コストに真界放と書かれているカード)。Keisho / SoulMagic は [L] の《継召》《ソウルマジック：色》
//   effects.text    [L] の文のうち、Lv・時・キーワード効果などの印を除いた部分。アイコン画像の箇所は （ソウルコア） と書く。
//                   《継召》《ソウルマジック》の説明の文は入れていない
//   effects.kind    カードに記載が無い。総合ルール 9-1 の定義を次のように当てはめた:
//                   [メイン] [フラッシュ] は宣言型 (9-1-7-1) / 『〜時』『〜ステップ』の指定か「〜時、」の条件があれば誘発型
//                   (9-1-5-2、12-2-1-8-2) / それ以外は常在型 (9-1-4)。「かわりに」(9-1-8-1-1) を含む文も、この分け方のまま
//   effects.limit   〔ターン1回〕などの印が [L] に無いので NoLimit (文中の「ターンに1回しか使えない」は text に残している)
//   入れていない項目  フレーバーテキスト・著作権表記・イラストレーター・ブロックアイコンの色 ([L] に無い)
// [S] = スタンダード 総合ルール Ver.1.1 https://www.battlespirits.com/pdf/comprehensive-rules-standard.pdf
module deck {
  import bscard.* from "./card"
  import deckstats.* from "./deckstats"
  import c_26RSD09_001.* from "./cards/26RSD09-001"
  import c_26RBS02_002.* from "./cards/26RBS02-002"
  import c_26RBS01_003.* from "./cards/26RBS01-003"
  import c_26RSD09_004.* from "./cards/26RSD09-004"
  import c_26RBS03_X01.* from "./cards/26RBS03-X01"
  import c_26RBS01_X03.* from "./cards/26RBS01-X03"
  import c_26RBS03_X03.* from "./cards/26RBS03-X03"
  import c_RPX26_01.* from "./cards/RPX26-01"
  import c_26RBS02_089.* from "./cards/26RBS02-089"
  import c_26RSD01_012.* from "./cards/26RSD01-012"
  import c_26RDB01_055.* from "./cards/26RDB01-055"
  import c_26RSD09_012.* from "./cards/26RSD09-012"
  import c_26RBS02_CP01.* from "./cards/26RBS02-CP01"
  import c_26RBS03_087.* from "./cards/26RBS03-087"
  import c_26RSD01_014.* from "./cards/26RSD01-014"

  // カードと枚数 (並びは samples/cardlist.md と同じ)
  pure val entries: List[Entry] = [
    { card: card_26RSD09_001, copies: 3 },   // ラライア
    { card: card_26RBS02_002, copies: 3 },   // ロップ＝ヤーラ
    { card: card_26RBS01_003, copies: 3 },   // スカッドビースト
    { card: card_26RSD09_004, copies: 3 },   // ファルテックス
    { card: card_26RBS03_X01, copies: 3 },   // 真紅の刀華リテニア
    { card: card_26RBS01_X03, copies: 2 },   // 轟風ヴァルディガイヤー
    { card: card_26RBS03_X03, copies: 3 },   // 煉凰ゼクーガ
    { card: card_RPX26_01, copies: 2 },   // 獅龍王レオン・ハウル
    { card: card_26RBS02_089, copies: 3 },   // ラピッドリッパー
    { card: card_26RSD01_012, copies: 3 },   // ブレイククロー
    { card: card_26RDB01_055, copies: 2 },   // ハートアロー
    { card: card_26RSD09_012, copies: 3 },   // ブレイズドロー
    { card: card_26RBS02_CP01, copies: 1 },   // ゲートオープン、界放
    { card: card_26RBS03_087, copies: 3 },   // フレイムストーム
    { card: card_26RSD01_014, copies: 3 }    // フレイムハリケーン
  ]

  // サーバーの deck コマンドが表示する集計
  pure val deckReport: Report = report("デッキの集計 (samples/cardlist.md の 40 枚)", entries)

  // 評価値の入力 (Token) に変換する時の番号の割り当て
  pure val vocab: Vocab = vocabOf(entries)
}
