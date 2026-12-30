// 🤖 AI 生成: bs.md の「STANDARD rule」の進行と、デッキ 15 種のカードの効果の処理。デッキ検討用 (PC 同士でルール通りに進めた時の評価)。人が操作する対戦には使わない (下の evaluationOnly)
//
// ---- 出典 ----
//   [bs]  ../bs.md の「STANDARD rule」(ユーザーの記述。2026-12-30 17:54 の版)。書いてある手順はすべて入れた
//   [S]   公式 スタンダード 総合ルール Ver.1.1 (最終更新日 2026/11/27) https://www.battlespirits.com/pdf/comprehensive-rules-standard.pdf
//   [SM]  公式 オフィシャル・ルールマニュアル [スタンダード] https://www.battlespirits.com/rule/official-rule-manual-standard/page<NN>.html
//         (page03 ゲームを始める前に / page04 まずはこれだけ覚えよう / page05 ターンの進め方 / page06 メインステップの行動 /
//          page07 コストとコア / page08 アタックステップの行動 / page09 特殊な効果 / page10 その他のルール /
//          page11 よくある質問 / page12 用語集。page03 は 2026-12-29、ほかは 2026-12-30 に取得)
//   [L]   公式カードリストの各カードのページ (bs/cards/<カード番号>.qnt の 2 行目の URL)。効果の文と Q&A (Q の番号で示す)
//   bs.md に書かれていない細部は [S] [SM] の該当項目のとおりにした (各定義の注記に項目番号)。
//   カードの効果は bs.md に記述が無い。[L] の文のとおりに処理する (下の「カードの効果」。文は bs/cards/ のデータと同じもの)
//
// ---- bs.md の記述と定義の対応 ----
//   Player は 2 人                                                              State.players (席 0 が P1、席 1 が P2)
//   初期状態 (ライフのコア 5 個 / リザーブのコア 4 個 (ソウルコア 1 個、普通コア 3 個) /
//             デッキをシャッフル / 4 枚ドロー)                                  initial、newPlayer
//   Game   局面。この情報だけで状況を判断できる (過去の履歴は不要)              State。選択肢・次の局面・評価値の入力・表示は、どれも State だけから決まる
//     Board[Player]  FIELD (公開) / LIFE / DECK (非公開) / HAND (自分のみ公開)   Player の units / life / deck / hand
//                    TRUSH (公開) / CORE_RESERVE / CORE_TRASH                    Player の trash / reserve と reserveSoul / trashCores と trashSoul
//                    EFFECTS (期間中発揮し続ける効果)                            Player の effects
//                    公開・非公開は、表示と評価値の入力に出すかどうか            sideView、encode
//     Turn (最初は 1、ターンごとに +1) / Player (P1、P2)                        State の turnNo / turn (ターンを進めている席)
//     Steps  今いる所                                                          State の phase
//   交互にターンを実行し、相手のライフのコアが 0 個になれば勝利                 turnEndStep、resolveStep、battleEndStep
//   先攻後攻を乱数で決める                                                      initial
//   先攻後攻の順で [必要なら] マリガン (再初期化)                               A_MULLIGAN (引き直すかを選ぶ)、redraw、mulliganNext
//   START  デッキが 0 枚ならば敗北                                              startStep
//   [第 1 ターンを除く] CORE  ボイドからコアを 1 個、リザーブに移動             coreStep
//   DRAW   デッキから 1 枚ドロー                                                drawStep
//   REFRESH  全 UNIT を回復状態にする / トラッシュのコアをすべてリザーブに置く   refreshStep
//   MAIN   手札のカードをフィールドに配置または使用                             mainChoices、startUse
//          カードのコストを支払う / フィールドのシンボル数だけ軽減              costWith、costStep、coreChoices、takeCard、moved
//          (軽減数はカードごとの最大軽減数まで、属性ごと)
//          配置の場合、カードはフィールドに置き、Lv1 維持コア数以上を乗せる     placeChoices、putDone
//          使用の場合、カードはトラッシュに置かれる                             usedStep
//          支払いコストと維持コアはフィールドとリザーブから移動                 coreChoices (リザーブとフィールドのカードの上のコアから選ぶ)
//          リザーブ・フィールド上のコアを移動・交換する                         moveChoices、moveDownCore、moveUpCore、swapSoul
//   [第 1 ターンを除く] ATTACK                                                  applyChoice の EndStep (ターン 1 は MAIN の次が END)
//          [アタックする場合] ATTACK 宣言                                       attackChoices、declareAttack
//          1. ATTACK_FLASH (相手 → 自分。2 回続けてパスするまで)                flashChoices、applyChoice の PassFlash、usedStep
//          2. [ブロックする場合] BLOCK 宣言                                     blockChoices、declareBlock
//             1. BLOCK_FLASH (相手 → 自分 の 1 巡で両方パスするまで)            applyChoice の PassFlash
//             2. バトル解決。BP を比較し、相手の BP 以下であれば破壊            resolveStep (同じ BP なら両方)
//                破壊されたカードはトラッシュに置かれる                         destroyUnit
//          3. [ブロックしない場合] ライフ減少。減ったライフのコアはリザーブに移動   resolveStep
//   [第 1 ターンを除く] MAIN (2 回目。メインステップと同じことが行える [S 7-8-1])   P_MAIN2
//   END                                                                         endStep、endFxStep、turnEndStep
//
// ---- bs.md と違う所、bs.md に無く [S] [SM] で補った所 ----
//   マリガン            bs.md は「[必要なら] マリガン (再初期化)」。引き直すかを席ごとに 1 度だけ選ぶ [S 6-2-1-6]。
//                       引き直す時は、手札すべてをデッキに戻して並べ替え、4 枚ドロー [S 6-2-1-7] (ライフとコアは初期状態のままなので変わらない)
//   Game の項目         bs.md の Board に無いもの: 除外エリア (《継召》で使う [S 4-9])。ほかに、履歴なしで続きを決めるために、カードを使っている途中・
//                       効果の中で選んでいる途中・バトル中のスピリット・ターンごとの記録 (ライフが減ったか など) を State と Player に持つ。
//                       LIFE・CORE_RESERVE・CORE_TRASH・EFFECTS は公開・非公開の記載が無い。公開にした ([S 4-1-2、4-4-2、4-6-2、4-7-2]。
//                       EFFECTS は、使うマジックを提示する [S 11-3-1-1] ので、どちらの席にも分かっている)
//   EFFECTS             「このターン中、それをBP+Nする」(マジック 4 種の [フラッシュ])。発揮したカードがトラッシュへ行っても続き [S 9-3-1-4-1]、
//                       エンドステップで無くなる [S 7-9-1-1]。受けているスピリットがフィールドを離れた時も無くなる [S 4-1-4]。
//                       『アタック中』などの、フィールドにいる間ずっと発揮している効果は、FIELD のカードとアタックしているスピリットから決まるので、
//                       EFFECTS には持たない (unitBp、attackChoices、blockChoices で処理する)
//   REFRESH             「全UNIT」と「トラッシュのコア」は、ターンを進めている席のフィールドのカードすべてと、その席のトラッシュのコアと読んだ
//                       ([S 7-5-2] ターンプレイヤーは自分のフィールドのカードをすべて回復させ、トラッシュのコアすべてをリザーブに移動)
//   第 1 ターン         ターン 1 (先攻の最初のターン) と読んだ。CORE・ATTACK・2 回目の MAIN が無い ([S 7-3-3、7-7-2、7-8-2] も同じ)
//   支払ったコア        トラッシュに置く [S 11-1-1-5]。bs.md は移動元だけ
//   破壊・消滅したカードの上のコア   持ち主のリザーブに置く [S 4-5-4、10-2-2-5]。bs.md はカードの行き先 (トラッシュ) だけ
//   アタックとブロック  回復状態のスピリットだけが行え、宣言で疲労する [S 8-1-1-1、8-1-3-1]。アタックは何体でも続けられる [S 8-1-7-3]
//   ライフの減る数      bs.md は「ライフ減少」。アタックしているスピリットのシンボルの数にした [S 8-1-5-1]
//   勝敗                bs.md のとおり (相手のライフのコアが 0 個で勝利、START でデッキが 0 枚なら敗北)。
//                       ライフが 0 になった時点で、誘発する効果を解決せずに終える [S 1-3-1、1-3-7]
//   コアの移動・交換    bs.md は「リザーブ・フィールド上のコアを移動・交換する」。移動は、リザーブのコアをフィールドのカードに置くことと、
//                       フィールドのカードの上のコアをリザーブに置くこと (カードからカードへは、降ろしてから乗せる)。
//                       交換は、ソウルコアとコア 1 個の場所の入れ替え [S 7-6-1-2-2、SM page06「コアの移動」、SM page11 ソウルコア Q1]。
//                       コアが減って最低の Lv を保てなくなったスピリットは消滅する [SM page06、page07]
//   カードの効果        bs.md に記述なし。[L] の文と [S] [SM] のとおりに処理する
//
// ---- bs.md のとおりにして、[S] と違う所 ----
//   BLOCK_FLASH の終わり  bs.md は「両方パスするまで loop」。相手 → 自分 の 1 巡で両方がパスした時に終える。
//                       [S 8-1-4-1] は ATTACK_FLASH [S 8-1-2-1] と同じ進め方 (bs.md の ATTACK_FLASH は「2 回続けてパスするまで」)
//
// ---- カードの効果 (文は [L]。処理する定義) ----
//   ラライア            （ソウルコア）が置かれていないこのスピリットはアタックできない                     attackChoices
//   ファルテックス      『アタック中』BP+2000 / [Lv2]『アタック時』手札が 5 枚以下なら 1 枚ドロー           unitBp、attackedStep
//   真紅の刀華リテニア  『召喚時』BP4000 以下 (継召で除外した 紅雲/煉翼 の EX シンボル 1 つにつき +2000) の
//                       相手のスピリット 1 体を破壊 / [Lv2]『自分のエンドステップ』トラッシュのコア 1 個を置ける   summonedStep、endFxStep
//   轟風ヴァルディガイヤー  【激突】相手のスピリットは可能ならブロックする /
//                       [Lv2] BP5000 以下にブロックされた時、回復                                           blockChoices、blockedStep
//   煉凰ゼクーガ        【ソウル覚醒】『アタック時』ソウルコアを置ける。そうしたなら回復 (ターンに 1 回) /
//                       [Lv2] バトル終了時、相手のライフのコア 1 個をリザーブに置く (同じカード名でターンに 1 回)    attackedStep、useAwake、battleEndStep
//   獅龍王レオン・ハウル  『召喚時』BP4000 以下の自分と相手のスピリット合計 5 体を破壊し、1 体につき 1 枚ドロー /
//                       [Lv2]『アタック中』BP+4000                                                          summonedStep、leonResolve、unitBp
//   ラピッドリッパー    [フラッシュ] 回復状態の相手のスピリット 1 体を、相手が指定。それを疲労させる        effectStep、A_TIRE
//   ブレイククロー      [メイン] (ネクサスの破壊。その後) 疲労状態の自分の赤のスピリットがいるなら、
//                       トラッシュのコア 1 個をリザーブに置く / [フラッシュ] BP+3000                         effectStep、A_BPUP
//   ハートアロー        [メイン] (ネクサスの破壊) / [フラッシュ] BP+3000                                    effectStep、A_BPUP
//   ブレイズドロー      [メイン] 2 枚ドロー / [フラッシュ] BP+2000                                          effectStep、A_BPUP
//   ゲートオープン、界放  [メイン] デッキの上から 4 枚をオープンし、継召を持つスピリットカード 2 枚までを手札に。
//                       残りは好きな順でデッキの下 / [フラッシュ] BP+2000                                   effectStep、A_GATE_PICK、A_GATE_BOTTOM
//   フレイムストーム    [フラッシュ] BP 合計 7000 まで (このターンに自分のライフが減っていたなら 10000 まで)
//                       相手のスピリット 3 体までを破壊                                                     effectStep、A_STORM
//   フレイムハリケーン  [フラッシュ] BP7000 以下 (同 10000 以下) の相手のスピリット 1 体を破壊              effectStep、A_DESTROY
//   《真界放》          ソウルコア 1 個で Lv2 [S 12-2-1-1-2]                                                bs/card.qnt の levelOf
//   《継召》            トラッシュの EX シンボルを持つカードを除外して軽減シンボルを満たす [S 12-2-1-3]     keishoCands、A_KEISHO、costWith
//   《ソウルマジック》  指定されたシンボルがフィールドにあれば、ソウルコアのみで支払える [S 12-2-1-2-1]     canSoul、startSoulUse
//   ロップ＝ヤーラ・スカッドビースト は効果を持たない
//
// ---- 入っていないもの ----
//   ネクサスを指定する効果 (ブレイククローとハートアローの [メイン] の前半): このデッキにネクサスが無く (どちらの席も同じデッキ)、
//                 指定できるものが無い。ネクサスを入れたデッキにする時は、指定と破壊の処理を足す
//   スタンダードに無いカード種類 (アルティメット・ブレイヴ) は手札から使えない
//
// ---- AI が決めた点 (bs.md にも [S] [SM] [L] にも、そのままの記載が無い) ----
//   アタックしているスピリットがフィールドからいなくなっていたら、ブロックされなくてもライフは減らない (数えるシンボルが無いため)
//   選べるものが 1 つしか無い所 (パスしかできないフラッシュ、指定できるスピリットが 1 体だけの時 など) は、選ばずに進める。メインステップだけは必ず選ぶ
//   カードの上に乗せるコアは、そのカードの一番上の Lv の Lv コストまで ([SM page07] は上限なし。それより多く乗せても Lv は変わらない)
//   同じ種類の手札・同じ内容のスピリットは、選択肢を 1 つにまとめる (どれを選んでも結果が同じため)。バトルしているスピリットはまとめない
//   「このターンに自分のライフが減っていたなら」は、アタックで減った時と、効果でライフのコアがリザーブに置かれた時の両方を数える
//   複数を指定する効果 (レオン・ハウルの 5 体、フレイムストームの 3 体まで) は、1 体ずつ順に選ぶ。破壊は選び終えてからまとめて行う
//   エンドステップに Lv2 のリテニアが複数いる時は、フィールドに置いた順に 1 体ずつ、コアを置くかを選ぶ
//   マリガンの並べ替えは 1 回 ([S 6-2-1-7] は自分と相手が 1 回ずつ)
//   選んだ結果として引いたカード・オープンしたカードは、その選択の評価値の入力では伏せる (選ぶ時には分からない内容のため。Player.fresh、State.openFresh)
//   determinize は、デッキの下に戻したカードの並び (戻した席は知っている) を使わずに並べ直す
//   コアの移動は 1 回にコア 1 個 (続けて何回でも選べる)。乗せられるのは、そのカードの一番上の Lv の Lv コストまで (配置の時と同じ)
//   コアを乗せる移動をした後は、そのメインステップの間、降ろす移動を選べない。ソウルコアとコアの交換は、メインステップごとに 1 回
//   (同じコアの行き来で進行が終わらなくなるのを防ぐため。降ろす移動を先に済ませれば、同じ置き方にできる)
//
// ---- サーバーが呼ぶ定義 (名前と引数は変えない) ----
//   initial(seed)        最初の局面 (先攻がマリガンを選ぶ所)。同じ seed からは同じ局面 (サーバーが自分で決める seed は 0 以上 1073741824 未満)
//   choices(s)           局面 s での選択肢の一覧。終了後は空
//   nextState(s, c)      選択肢 c を選んだ次の局面 (次に誰かが選ぶ所まで進めた結果)
//   actor(s)             選ぶ番の席 (0 / 1)。終了後は -1
//   winner(s)            勝った席 (0 / 1)。未決着は -1
//   encodeShape / encode(s, seat)   評価値の入力 (席 seat から見える情報だけ)
//   view(s, viewer)      席 viewer から見た盤面 (画面表示用)。sides は席の順
//   describe(s, c)       選択肢の表示名と、対応するカードの id (無ければ -1)。表示名の {card} は、配信の時にサーバーがそのカードの名前に置き換える
//   determinize(s, seat, seed)      席 seat から見えない部分 (自分のデッキの並び、相手の手札とデッキ) を並べ直した局面 (2 手以上の先読み用)
//   evaluationOnly       true。サーバーは、人が操作する対戦 (serve --mode play) でこのルールを起動しない
//
// ---- 評価値 ----
//   選択肢ごとの評価値は「その選択肢を選んだ直後の局面で、選んだ席が勝つ見込み」(0〜1)。
//   入力 (encode) は、その席から見える局面の内容だけ。見える内容が違う局面は、入力も違う値になるようにしてある
//   (置き場の中の並び順と、自分がデッキの下に戻したカードの並びを除く)
//   決着する局面は 勝ち 1 / 負け 0。それ以外は、学習したパラメータで encode の内容から計算する (学習前は 0.5)
//
// ---- 実行 (プロジェクトの場所で) ----
//   mise run bsrules   型検査と変換 → build\rules\bsrule.json
//   mise run bscheck   確認: 場面ごとのテスト (../tests/bsrule_test.qnt)、不変条件 inv (選択肢を無作為に選んで進めて調べる)、
//                      公式の評価器が出した局面とサーバー側の評価器の結果の突き合わせ
//   mise run bstrain   学習 → build\params\bsrule.json
//   mise run bsduel    学習したパラメータで選ぶ側 対 パラメータなしで選ぶ側 の勝敗
//   mise run bswatch   PC 同士の自動進行の表示 → http://127.0.0.1:8122/ (操作なし、手ごとの評価値つき)
//   後ろに「-- --games 800」の形で付けた指定は、サーバーのコマンドに渡る (同じ指定は後のものが使われる)
//
// ---- 書き換える時の注意 ----
//   bs/card.qnt・bs/deckstats.qnt・bs/deck.qnt にある名前と同じ名前は定義できない (QNT101。Draw など)。
//   リストに map は使えない (foldl と append で書く)。文字はつなげられない (表示は { text: "{0} 枚", nums: [n] } の形)。
//   自作の高階関数に渡す関数の中から、同じ高階関数を呼ばない。集合の fold は順が評価器で違うので、リストで書く。
//   encode の globals の個数 (GLOBALS) か置き場の数 (ZONES) を変えたら、学習し直す (mise run bstrain)
module bsrule {
  import bscard.* from "./bs/card"
  import deckstats.* from "./bs/deckstats"
  import deck.* from "./bs/deck"

  // ================= サーバー・画面との約束の型 =================

  // 文の型 Text = { text: str, nums: List[int] } と、数値なしの文を作る txt(t) は bs/deckstats.qnt のものを使う。
  // 文中の {0} {1} … は nums の値で置き換えて表示される
  // カード 1 枚の表示。id は局面の中でカードを区別する番号 (describe の item と対応させる。対応させないものは -1)。face が false なら裏向き
  type Item = { id: int, face: bool, label: Text, detail: Text, tags: List[str] }
  // 置き場 1 つの表示 (名前と、そこにあるカード)
  type Zone = { name: str, items: List[Item] }
  // 席ごとの数値の表示 (名前と値)
  type Counter = { name: str, value: int }
  type Side = { name: str, counters: List[Counter], zones: List[Zone] }
  // title は題名、message は今の状況。
  // notes は直前の 1 手で起きた出来事 (起きた順。画面の「経過」に 1 行ずつ足される)。note はその最後の 1 つ (無ければ空の文)
  type View = { title: str, message: Text, note: Text, notes: List[Text], sides: List[Side] }
  type Desc = { label: Text, item: int }

  // 評価値の入力。Token (カード 1 枚ごとの zone / cats / sets / nums) は bs/card.qnt の型
  //   tokens   見えているカード 1 枚ごとの情報 (枚数は局面ごとに変わってよい)
  //   globals  カード以外の数値 (個数は encodeShape.globals)
  type Encoding = { globals: List[int], tokens: List[Token] }

  // ================= 部品 (進行に依らないもの) =================

  // ---- 乱数 (seed から決まる数の列。同じ seed からは同じ列になる) ----
  // seed を連番 (0, 1, 2, …) で与えると、並べ替えの結果の出方が均等に寄る (seed ごとに独立な並びにならない。
  // 先頭に来る種類や位置ごとの割合は偏らない)。サーバーが自分で決める seed は乱数なので、これには当たらない
  pure val RNG_MOD = 2147483648
  // seed を乱数の状態 (0 以上 RNG_MOD 未満) にする
  pure def normSeed(seed: int): int = ((seed % RNG_MOD) + RNG_MOD) % RNG_MOD
  // 次の乱数の状態
  pure def nextRng(r: int): int = (r * 1103515245 + 12345) % RNG_MOD
  // 乱数の状態 r から、0 以上 n 未満の数を取り出す (n は 1 以上 32768 以下)
  pure def rngBelow(r: int, n: int): int = (r / 65536) % n

  // ---- 並べ替え ----
  // リスト l から i 番目 (0 始まり) を除いたリスト
  pure def removeAt(l: List[a], i: int): List[a] = l.slice(0, i).concat(l.slice(i + 1, l.length()))

  // リスト l を、乱数の状態 rng から決まる順に並べ替える。
  // 結果の out が並べ替えたリスト、rng が使い終わった後の乱数の状態 (続けて別のリストを並べ替える時に渡す)。rest は空
  pure def shuffle(l: List[a], rng: int): { rest: List[a], out: List[a], rng: int } =
    range(0, l.length()).foldl({ rest: l, out: [], rng: rng }, (acc, _) => {
      val r = nextRng(acc.rng)
      val i = rngBelow(r, acc.rest.length())
      { rest: removeAt(acc.rest, i), out: acc.out.append(acc.rest[i]), rng: r }
    })

  // ---- デッキ ----
  // デッキのカード 1 枚。id は局面の中でカードを区別する番号 (席 × 100 + デッキの中の通し番号)。
  // kind はカードの種類の番号 (bs/deck.qnt の entries での位置 + 1。評価値の入力の kind と同じ)
  type DeckCard = { id: int, kind: int }

  // デッキの枚数
  pure val DECK_SIZE = deckSize(entries)

  // 席 seat のデッキのカードの一覧 (entries の並びの順に、枚数ぶん並ぶ)。
  // どちらの席も同じデッキ (bs/deck.qnt の entries)。席ごとに別のデッキにする時は、ここを席で分ける
  pure def deckCards(seat: int): List[DeckCard] =
    range(0, entries.length()).foldl([], (acc, k) =>
      range(0, entries[k].copies).foldl(acc, (a, _) => a.append({ id: seat * 100 + a.length(), kind: k + 1 })))

  // 種類の番号から、カードの情報
  pure def cardOf(kind: int): Card = entries[kind - 1].card

  // リスト l が、席 seat のデッキのカードを 1 枚ずつ含むか (並びは問わない)
  pure def sameCards(l: List[DeckCard], seat: int): bool = and {
    l.length() == DECK_SIZE,
    deckCards(seat).foldl(true, (ok, c) => ok and l.select(x => x == c).length() == 1),
  }

  // ---- 評価値の入力 ----
  // 種類ごとの Token (置き場の番号は 0)。種類の番号 - 1 の位置にある
  pure val baseTokens: List[Token] =
    entries.foldl([], (acc, e) => acc.append(cardToken(0, acc.length() + 1, e.card, vocab)))

  // 置き場ごと・種類ごとの Token ([置き場の番号][種類の番号 - 1] の位置)。フィールド以外にあるカードの Token は局面に依らないので、
  // 作っておいた値を使い回す (サーバーは、同じ値の変換を 1 回で済ませる。server/src/Host.kt の encode)
  pure val zoneTokens: List[List[Token]] =
    range(0, ZONES).foldl([], (acc, z) => acc.append(baseTokens.foldl([], (row, t) => row.append({ ...t, zone: z }))))

  // フィールド以外にあるカード c の Token (zone は置き場の番号)
  pure def deckCardToken(zone: int, c: DeckCard): Token = zoneTokens[zone][c.kind - 1]

  // ---- 表示 ----
  // 表向きのカード 1 枚の表示 (カード名とコスト)。tags はカードに付ける短い印 (状態など)
  pure def cardItem(c: DeckCard, tags: List[str]): Item = {
    val f = cardOf(c.kind).face
    { id: c.id, face: true, label: txt(f.name), detail: { text: "コスト {0}", nums: [f.cost] }, tags: tags }
  }

  // [bs] Player: P1, P2。席 0 が P1、席 1 が P2 (表示の文の「P{0}」に入れる番号)
  pure def playerNo(seat: int): int = seat + 1

  // 裏向きのカード 1 枚の表示 (内容を出さない)
  pure val backItem: Item = { id: -1, face: false, label: txt(""), detail: txt(""), tags: [] }

  // 表示のカードがすべて裏向きか (相手に見えない置き場の確認用)
  pure def allHidden(items: List[Item]): bool = items.foldl(true, (ok, x) => ok and not(x.face))

  // ================= 進行 (bs.md の STANDARD rule) =================

  // 人が操作する対戦には使わない印。サーバーは、この値が true のルールを serve --mode play で起動しない
  pure val evaluationOnly: bool = true

  // ---- 初期状態の数 [bs] ----
  // ライフのコア: 5 個
  pure val LIFE = 5
  // リザーブのコア: 4 個 (ソウルコア 1 個、普通コア 3 個) のうち、普通コアの数 ([S 6-2-1-3] も同じ)
  pure val RESERVE_CORES = 3
  // 最初の手札 (デッキから 4 枚ドロー) は bs/deckstats.qnt の OPENING_HAND (4)

  // ---- 局面 ----
  // フィールドのカード 1 枚。cores は上のコア (ソウルコアを除く)、soul はソウルコアが乗っているか、tired は疲労状態か
  type Unit = { card: DeckCard, cores: int, soul: bool, tired: bool }

  // [bs] EFFECTS: 期間中発揮し続ける効果 1 つ。「自分のスピリット1体を指定する。このターン中、それをBP+Nする。」
  // card は効果を発揮したカード、unit は指定したスピリットのカードの id、bp は N
  type Lasting = { card: DeckCard, unit: int, bp: int }

  // 席ごとの内容。deck はデッキ (先頭が一番上)、trash はトラッシュのカード、removed は除外したカード、
  // reserve と trashCores はソウルコアを除いたコアの数、fromVoid はボイドからリザーブに置いたコアの数 (確認用)
  type Player = {
    deck: List[DeckCard],
    hand: List[DeckCard],
    units: List[Unit],
    trash: List[DeckCard],
    removed: List[DeckCard],
    life: int,
    reserve: int,
    reserveSoul: bool,
    trashCores: int,
    trashSoul: bool,
    effects: List[Lasting],   // 続いている効果 (発揮した順)
    fromVoid: int,
    fresh: int,         // 手札の末尾のうち、最後に自分が選んだ後に引いた枚数 (その選択の評価値の入力では伏せる)
    lifeLost: bool,     // このターンにライフが減ったか
    awake: bool,        // このターンに【ソウル覚醒】を使ったか
    zeku: bool          // このターンに 煉凰ゼクーガ の「バトル終了時」の効果を使ったか
  }

  // 進行の位置 (phase)
  pure val P_OVER = 0      // 終了
  pure val P_MAIN1 = 1     // メインステップ
  pure val P_ATTACK = 2    // アタックステップ (アタックするかを選ぶ)
  pure val P_MAIN2 = 3     // 2 回目のメインステップ
  pure val P_PAY = 4       // コストの支払い (どのコアで支払うか)
  pure val P_PLACE = 5     // フィールドに置くカードの上に乗せるコア
  pure val P_FLASH1 = 6    // ATTACK_FLASH タイミング (ブロックの前)
  pure val P_BLOCK = 7     // ブロックするか
  pure val P_FLASH2 = 8    // BLOCK_FLASH タイミング (ブロックの後)
  pure val P_ASK = 9       // マリガンと、効果の中で選ぶ所 (何を選ぶかは ask)
  // ここから下は、選ばずに進む位置 (initial と nextState の結果には残らない)
  pure val P_START = 10    // スタートステップ
  pure val P_CORE = 11     // コアステップ
  pure val P_DRAW = 12     // ドローステップ
  pure val P_REFRESH = 13  // リフレッシュステップ
  pure val P_END = 14      // エンドステップ (「このターン中」の効果が終わる)
  pure val P_PAID = 15     // コストを支払い終えた
  pure val P_RESOLVE = 16  // バトルの解決
  pure val P_COST = 17     // 支払うコストを決める (《継召》の後)
  pure val P_EFFECT = 18   // マジックの効果を発揮する
  pure val P_USED = 19     // カードを使い終えた
  pure val P_SUMMONED = 20 // スピリットを置いた (『召喚時』)
  pure val P_ATTACKED = 21 // アタックを宣言した (『アタック時』)
  pure val P_BLOCKED = 22  // ブロックを宣言した (「ブロックされた時」)
  pure val P_BATTLE_END = 23 // バトル終了
  pure val P_END_FX = 24   // エンドステップ (『エンドステップ』の効果)
  pure val P_TURN_END = 25 // ターンを終える

  // P_ASK で選ぶ内容 (ask)。選ぶ席は askSeat
  pure val A_NONE = 0
  pure val A_MULLIGAN = 1     // 最初の手札を引き直すか (Yes / No)
  pure val A_KEISHO = 2       // 《継召》で除外するトラッシュのカード (Pick / PickDone)
  pure val A_BPUP = 3         // BP+askN する自分のスピリット 1 体 (Pick)
  pure val A_DESTROY = 4      // 破壊する、BP askN 以下の相手のスピリット 1 体 (Pick)
  pure val A_STORM = 5        // 破壊する相手のスピリット。BP 合計 askN まで、3 体まで (Pick / PickDone)
  pure val A_LEON = 6         // 破壊する、BP askN 以下の自分と相手のスピリット 合計 5 体 (Pick を 5 回)
  pure val A_TIRE = 7         // 疲労させる、回復状態の自分のスピリット 1 体 (Pick。相手が使ったラピッドリッパー)
  pure val A_GATE_PICK = 8    // オープンした中から手札に加える、継召を持つスピリットカード。2 枚まで (Pick / PickDone)
  pure val A_GATE_BOTTOM = 9  // オープンした残りのうち、次にデッキの下に戻すカード (Pick)
  pure val A_AWAKE = 10       // 【ソウル覚醒】を使うか (Yes / No)
  pure val A_RITENIA = 11     // エンドステップ: トラッシュのコア 1 個を リテニア に置くか (Yes / No)
  pure val ASK_COUNT = 11

  type State = {
    players: List[Player],     // 席の順
    first: int,                // 先攻の席
    turn: int,                 // ターンを進めている席
    turnNo: int,               // ターンの番号 (先攻の最初のターンが 1)
    phase: int,                // 進行の位置 (上の P_*)
    rng: int,                  // 乱数の状態 (マリガンの並べ替えに使う)
    // カードを使っている途中 (継召 → コストの支払い → 乗せるコア / 効果)
    user: int,                 // 使っている席 (途中でなければ -1)
    pending: List[DeckCard],   // 使っている途中のカード (0 枚か 1 枚)。手札を出て、まだどこにも置かれていない [S 11-3-1-6]
    useEff: int,               // 使っているマジックの効果: 0 [メイン] / 1 [フラッシュ] (スピリット・途中でない時は -1)
    exList: List[DeckCard],    // この《継召》で除外したカード
    vanRed: bool,              // この支払いで、疲労状態の自分の赤のスピリットが消滅したか (ブレイククロー Q31547)
    payLeft: int,              // まだ支払っていないコスト
    placed: int,               // 置くカードに乗せたコア (ソウルコアを除く)
    placedSoul: bool,          // 置くカードにソウルコアを乗せたか
    back: int,                 // 使い終わった後に戻る位置
    // 効果の中で選ぶ所
    ask: int,                  // 選ぶ内容 (上の A_*。無ければ A_NONE)
    askSeat: int,              // 選ぶ席 (無ければ -1)
    askN: int,                 // 選ぶ内容に付く数 (BP の上限、BP+ の数)
    askUnit: int,              // 効果を発揮しているフィールドのカードの id (置いたスピリット、ソウルコアやコアを置く先。無ければ -1)
    picked: List[int],         // 選び終えた id (A_STORM、A_LEON、A_GATE_PICK)
    opened: List[DeckCard],    // オープンしているカード
    openFresh: bool,           // オープンしたのが、最後に誰かが選んだ後か (その選択の評価値の入力では伏せる)
    scan: int,                 // エンドステップの効果を確かめ終えた、フィールドのカードの数
    // コアの移動・交換 (メインステップを終える時に戻す)
    movedUp: bool,             // このメインステップで、コアを乗せる移動をしたか (した後は、降ろす移動を選べない)
    swapped: bool,             // このメインステップで、ソウルコアとコアの場所を交換したか (メインステップごとに 1 回)
    // バトル
    attacker: int,             // アタックしているスピリットのカードの id (バトル中でなければ -1)
    blocker: int,              // ブロックしているスピリットのカードの id (無ければ -1)
    flashSeat: int,            // フラッシュの権利がある席
    passes: int,               // ATTACK_FLASH: 続けてパスした数 / BLOCK_FLASH: 今の巡で相手 (アタックされている側) がパスしたか
    winner: int,               // 勝った席 (未決着は -1)
    notes: List[Text]          // 直前の 1 手で起きた出来事 (起きた順。表示用。選択肢・次の局面・評価値の入力には使わない)
  }

  // ---- 選択肢 ----
  type Choice =
    | Play(int)                       // メインステップ: 手札のスピリット (ネクサス) のカード id を召喚 (配置) する
    | Use({ id: int, eff: int, soul: bool })
                                      // 手札のマジック id を使う。eff は 0 [メイン] / 1 [フラッシュ]。soul は《ソウルマジック》で支払うか
    | EndStep                         // メインステップ / アタックステップを終える
    | Attack(int)                     // スピリット id でアタックする
    | PassFlash                       // フラッシュタイミング: パスする
    | BlockWith(int)                  // スピリット id でブロックする
    | TakeLife                        // ブロックしない
    | CoreReserve(int)                // 支払い / 乗せるコア: リザーブのコア n 個
    | SoulReserve                     // 支払い / 乗せるコア: リザーブのソウルコア
    | CoreCard({ id: int, n: int })   // 支払い / 乗せるコア: フィールドのカード id の上のコア n 個
    | SoulCard(int)                   // 支払い / 乗せるコア: フィールドのカード id の上のソウルコア
    | PutDone                         // 乗せるコアはここまで
    | MoveDown(int)                   // メインステップのコアの移動: フィールドのカード id の上のコア 1 個をリザーブに置く
    | MoveDownSoul(int)               // 同: フィールドのカード id の上のソウルコアをリザーブに置く
    | MoveUp(int)                     // 同: リザーブのコア 1 個をフィールドのカード id に置く
    | MoveUpSoul(int)                 // 同: リザーブのソウルコアをフィールドのカード id に置く
    | Swap(int)                       // メインステップのコアの交換: ソウルコアと、フィールドのカード id の上 (-1 はリザーブ) のコア 1 個の場所を入れ替える
    | Pick(int)                       // P_ASK: カード id を選ぶ
    | PickDone                        // P_ASK: 選ぶのはここまで
    | Yes                             // P_ASK: 行う
    | No                              // P_ASK: 行わない

  // ---- カードから決まる値 ----
  pure def lesser(a: int, b: int): int = if (a < b) a else b
  pure def bit(b: bool): int = if (b) 1 else 0

  // 効果の処理の番号 (カードナンバーで決める。効果の文は bs/cards/<カードナンバー>.qnt と、先頭の注記の「カードの効果」)
  pure val FX_NONE = 0
  pure val FX_RARAIA = 1      // 26RSD09-001 ラライア
  pure val FX_FALTEX = 2      // 26RSD09-004 ファルテックス
  pure val FX_RITENIA = 3     // 26RBS03-X01 真紅の刀華リテニア
  pure val FX_VALDI = 4       // 26RBS01-X03 轟風ヴァルディガイヤー
  pure val FX_ZEKU = 5        // 26RBS03-X03 煉凰ゼクーガ
  pure val FX_LEON = 6        // RPX26-01 獅龍王レオン・ハウル
  pure val FX_RIPPER = 7      // 26RBS02-089 ラピッドリッパー
  pure val FX_CLAW = 8        // 26RSD01-012 ブレイククロー
  pure val FX_ARROW = 9       // 26RDB01-055 ハートアロー
  pure val FX_BLAZE = 10      // 26RSD09-012 ブレイズドロー
  pure val FX_GATE = 11       // 26RBS02-CP01 ゲートオープン、界放
  pure val FX_STORM = 12      // 26RBS03-087 フレイムストーム
  pure val FX_HURRICANE = 13  // 26RSD01-014 フレイムハリケーン

  // 効果を持たない 26RBS02-002 ロップ＝ヤーラ と 26RBS01-003 スカッドビースト、処理を書いていないカードは FX_NONE
  pure def fxOf(number: str): int =
    if (number == "26RSD09-001") FX_RARAIA
    else if (number == "26RSD09-004") FX_FALTEX
    else if (number == "26RBS03-X01") FX_RITENIA
    else if (number == "26RBS01-X03") FX_VALDI
    else if (number == "26RBS03-X03") FX_ZEKU
    else if (number == "RPX26-01") FX_LEON
    else if (number == "26RBS02-089") FX_RIPPER
    else if (number == "26RSD01-012") FX_CLAW
    else if (number == "26RDB01-055") FX_ARROW
    else if (number == "26RSD09-012") FX_BLAZE
    else if (number == "26RBS02-CP01") FX_GATE
    else if (number == "26RBS03-087") FX_STORM
    else if (number == "26RSD01-014") FX_HURRICANE
    else FX_NONE

  // [フラッシュ]「自分のスピリット1体を指定する。このターン中、それをBP+Nする。」の N (この効果を持たなければ 0)
  // ブレイククロー・ハートアロー は +3000、ブレイズドロー・ゲートオープン、界放 は +2000
  pure def bpUpOf(fx: int): int =
    if (fx == FX_CLAW or fx == FX_ARROW) 3000
    else if (fx == FX_BLAZE or fx == FX_GATE) 2000
    else 0

  // 進行で使う、カードの種類ごとの値
  type CardInfo = {
    spirit: bool, nexus: bool, magic: bool,
    cost: int,                // コスト [S 2-2]
    lv1: int,                 // 最低の Lv の Lv コスト [S 11-1-1-6] (Lv の無いカードは 0)
    top: int,                 // 一番上の Lv の Lv コスト (Lv の無いカードは 0)
    symbols: int,             // シンボルの数 [S 2-10]
    symColors: List[int],     // シンボルごとの色の番号 (色のシンボルと EX シンボル。それ以外は -1)
    cutColors: List[int],     // 軽減シンボルごとの色の番号 [S 2-3-2] (色以外は -1)
    exColors: List[int],      // EX シンボルごとの色の番号
    keisho: bool,             // 《継召》を持つか
    soulColors: List[int],    // 《ソウルマジック》で指定されたシンボルの色の番号 (持たなければ空)
    hasMain: bool,            // [メイン] の効果を持つマジックか [S 9-1-7-1-1]
    hasFlash: bool,           // [フラッシュ] の効果を持つマジックか [S 9-1-7-1-2]
    red: bool,                // 属性に赤を含むか
    kumoRen: bool,            // 系統に「紅雲」か「煉翼」を含むか (リテニアの『召喚時』)
    fx: int                   // 効果の処理の番号 (上の FX_*)
  }

  // EX シンボルも、その色のシンボルとして数える
  // ([SM page12 用語集] EXシンボル: 「シンボルの扱いに加えて、トラッシュから除外することで《継召》のコストを軽減できる」)
  pure def symbolColor(x: Symbol): int = match x {
    | Sym(c) => colorIndex(c)
    | ExSym(c) => colorIndex(c)
    | _ => -1
  }

  pure def cutColor(r: Reduction): int = match r {
    | Reduce(c) => colorIndex(c)
    | _ => -1
  }

  pure def infoOf(c: Card): CardInfo = {
    val f = c.face
    val t = typeIndex(f.cardType)
    val lowest = f.levels.foldl({ lv: 99, cost: 0 }, (m, l) => if (l.lv < m.lv) { lv: l.lv, cost: l.cost } else m)
    val isMagic = t == typeIndex(Magic)
    val flash = f.effects.select(e => hasTiming(e, FlashTiming)).length() > 0
    val mainT = f.effects.select(e => hasTiming(e, MainTiming)).length() > 0
    {
      spirit: t == typeIndex(Spirit), nexus: t == typeIndex(Nexus), magic: isMagic,
      cost: f.cost,
      lv1: lowest.cost,
      top: f.levels.foldl(0, (m, l) => if (l.cost > m) l.cost else m),
      symbols: f.symbols.length(),
      symColors: f.symbols.foldl([], (acc, x) => acc.append(symbolColor(x))),
      cutColors: f.reductions.foldl([], (acc, r) => acc.append(cutColor(r))),
      exColors: f.symbols.foldl([], (acc, x) => match x { | ExSym(col) => acc.append(colorIndex(col)) | _ => acc }),
      keisho: f.commons.foldl(false, (a, x) => match x { | Keisho => true | _ => a }),
      soulColors: f.commons.foldl([], (acc, x) => match x {
        | SoulMagic(syms) => syms.foldl(acc, (b, y) => b.append(symbolColor(y)))
        | _ => acc
      }),
      hasMain: isMagic and mainT,
      hasFlash: isMagic and flash,
      red: f.colors.select(x => x == Red).length() > 0,
      kumoRen: f.families.select(x => x == "紅雲" or x == "煉翼").length() > 0,
      fx: fxOf(c.number)
    }
  }

  // 種類ごとの値 (種類の番号 - 1 の位置)
  pure val cardInfos: List[CardInfo] = entries.foldl([], (acc, e) => acc.append(infoOf(e.card)))
  pure def info(c: DeckCard): CardInfo = cardInfos[c.kind - 1]

  pure def faceOf(c: DeckCard): Face = cardOf(c.kind).face
  // フィールドのカードの上のコア (ソウルコアを含む)
  pure def unitCores(u: Unit): int = u.cores + bit(u.soul)
  // Lv [S 2-8-3]。《真界放》はソウルコア 1 個で Lv2 [S 12-2-1-1-2] (bs/card.qnt の levelOf)。
  // 《真界放》を持つカードが Lv2 のとき真界放状態で、Lv2 の効果 (真界放効果) を発揮できる [S 12-2-1-1-3]
  pure def unitLevel(u: Unit): int = levelOf(faceOf(u.card), u.cores, u.soul)

  // フィールドのカード id が受けている「このターン中、それをBP+Nする」の合計
  pure def effectBp(s: State, id: int): int =
    s.players.foldl(0, (a, p) => p.effects.foldl(a, (b, e) => if (e.unit == id) b + e.bp else b))

  // BP。その Lv の BP [S 2-8-4] に、BP を増やす効果を足した数 [SM page11 BP Q1]。
  //   「このターン中、それをBP+Nする」(effectBp)
  //   ファルテックス [Lv1-2]『アタック中』「このスピリットをBP+2000する。」
  //   獅龍王レオン・ハウル [Lv2]《真界放》『アタック中』「このスピリットをBP+4000する。」
  // 『アタック中』の効果は、アタックの宣言からバトル終了まで発揮する [S 8-1-1-2、8-1-7-2]
  pure def unitBp(s: State, u: Unit): int = {
    val k = info(u.card)
    val lv = unitLevel(u)
    val attacking = s.attacker == u.card.id
    bpAt(faceOf(u.card), lv) + effectBp(s, u.card.id)
      + (if (attacking and k.fx == FX_FALTEX) 2000 else 0)
      + (if (attacking and k.fx == FX_LEON and lv == 2) 4000 else 0)
  }

  pure def withPlayer(s: State, seat: int, p: Player): State = { ...s, players: s.players.replaceAt(seat, p) }
  // 出来事を 1 つ足す
  pure def say(s: State, t: Text): State = { ...s, notes: s.notes.append(t) }
  // フィールドのカード id (あれば 1 枚、無ければ空)
  pure def findUnit(p: Player, id: int): List[Unit] = p.units.select(u => u.card.id == id)
  // フィールドのカードを、同じカードの nu に置き換えた Player
  pure def setUnit(p: Player, nu: Unit): Player =
    { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == nu.card.id) nu else u)) }
  // フィールドのカードの上のコアの合計 (ソウルコアを含む)
  pure def fieldCores(p: Player): int = p.units.foldl(0, (a, u) => a + unitCores(u))
  // 支払いと乗せるコアに使えるコアの合計 (リザーブとフィールド。ソウルコアを含む) [bs: フィールドとリザーブから移動する]
  pure def totalCores(p: Player): int = p.reserve + bit(p.reserveSoul) + fieldCores(p)
  // フィールドのシンボルの色の番号の一覧
  pure def fieldColors(p: Player): List[int] = p.units.foldl([], (acc, u) => acc.concat(info(u.card).symColors))
  // BP が limit 以下のスピリット
  pure def spiritsUpTo(s: State, p: Player, limit: int): List[Unit] =
    p.units.select(u => info(u.card).spirit and unitBp(s, u) <= limit)

  // n 枚ドロー: デッキの一番上から手札に加える [S 5-6-2、5-6-3]。デッキが足りなければ、ある分だけ [S 1-4-2]。
  // 引いたカードは手札の末尾に置き、fresh に数える
  pure def drawCards(p: Player, n: int): Player = {
    val m = lesser(n, p.deck.length())
    { ...p, deck: p.deck.slice(m, p.deck.length()), hand: p.hand.concat(p.deck.slice(0, m)), fresh: p.fresh + m }
  }

  // ---- コストの軽減 ----
  // [bs] 支払うコストはフィールドのシンボル数だけ軽減する。軽減数はカードごとの最大軽減数まで、属性ごと。
  // 軽減シンボルの数まで、軽減シンボルと同じ色のシンボル 1 つにつき 1 減る [S 2-3-3、11-1-1-4-1]。軽減できる時は必ず軽減する [SM page07]。
  // ex は《継召》で除外したカード。そのシンボルは、フィールドのシンボルと同じように軽減に使える [S 12-2-1-3-1、SM page09]
  pure def costWith(p: Player, c: DeckCard, ex: List[DeckCard]): int = {
    val k = info(c)
    val have = fieldColors(p).concat(ex.foldl([], (acc, x) => acc.concat(info(x).exColors)))
    val cut = range(0, COLOR_COUNT).foldl(0, (a, col) =>
      a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))
    if (cut >= k.cost) 0 else k.cost - cut
  }

  // 《継召》で除外できるトラッシュのカード: EX シンボルを持ち、その色が使うカードの軽減シンボルの色と合うもの [SM page09]
  pure def keishoPool(p: Player, c: DeckCard): List[DeckCard] = {
    val k = info(c)
    if (not(k.keisho)) []
    else p.trash.select(x => info(x).exColors.select(col => k.cutColors.select(y => y == col).length() > 0).length() > 0)
  }

  // 《継召》を使い切った時 (除外できるだけ除外した時) のコスト。除外は軽減シンボルの数まで [S 12-2-1-3-2-1]
  pure def bestCost(p: Player, c: DeckCard): int = {
    val pool = keishoPool(p, c)
    costWith(p, c, pool.slice(0, lesser(pool.length(), info(c).cutColors.length())))
  }

  // 手札のスピリット (ネクサス) c を、メインステップで召喚 (配置) できるか。
  // コストに加えて最低の Lv コストぶんのコアが要る [bs: 配置の場合、最低維持コア数以上を乗せなければならない]
  pure def canSummon(p: Player, c: DeckCard): bool = {
    val k = info(c)
    (k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c) + k.lv1
  }

  // 手札のマジック c のコストを、コアで支払えるか
  pure def canUse(p: Player, c: DeckCard): bool = info(c).magic and totalCores(p) >= bestCost(p, c)

  // 手札のマジック c を《ソウルマジック》で使えるか: 指定されたシンボルが自分のフィールドにあり [S 12-2-1-2-1]、
  // ソウルコアがリザーブかフィールドのカードの上にある [SM page09]
  pure def canSoul(p: Player, c: DeckCard): bool = {
    val k = info(c)
    val have = fieldColors(p)
    and {
      k.magic,
      k.soulColors.length() > 0,
      k.soulColors.foldl(true, (ok, col) => ok and have.select(x => x == col).length() > 0),
      p.reserveSoul or p.units.select(u => u.soul).length() > 0,
    }
  }

  // 《継召》の途中で、今の除外のままコストを支払えるか (スピリットは最低の Lv コストぶんも要る)
  pure def payable(p: Player, c: DeckCard, ex: List[DeckCard]): bool =
    totalCores(p) >= costWith(p, c, ex) + (if (info(c).magic) 0 else info(c).lv1)

  // 同じ種類のカードは最初の 1 枚だけ残す (どれを使っても結果が同じため、選択肢を 1 つにまとめる)
  pure def firstOfKinds(l: List[DeckCard]): List[DeckCard] =
    l.foldl([], (acc, c) => if (acc.select(x => x.kind == c.kind).length() > 0) acc else acc.append(c))

  // 《継召》で次に除外できるカード (種類ごとに 1 枚)。ex は除外済みのカード
  pure def keishoCands(p: Player, c: DeckCard, ex: List[DeckCard]): List[DeckCard] =
    if (ex.length() >= info(c).cutColors.length()) [] else firstOfKinds(keishoPool(p, c))

  // バトルしているスピリットか
  pure def inBattleUnit(s: State, u: Unit): bool = u.card.id == s.attacker or u.card.id == s.blocker

  // 種類・コア・ソウルコア・疲労・BP+ が同じスピリットは最初の 1 体だけ残す。バトルしているスピリットはまとめない
  pure def distinctUnits(s: State, l: List[Unit]): List[Unit] =
    l.foldl([], (acc, u) =>
      if (not(inBattleUnit(s, u)) and acc.select(x => and {
            not(inBattleUnit(s, x)), x.card.kind == u.card.kind, x.cores == u.cores, x.soul == u.soul,
            x.tired == u.tired, effectBp(s, x.card.id) == effectBp(s, u.card.id),
          }).length() > 0) acc
      else acc.append(u))

  pure def unitPicks(l: List[Unit]): List[Choice] = l.foldl([], (acc, u) => acc.append(Pick(u.card.id)))
  pure def cardPicks(l: List[DeckCard]): List[Choice] = l.foldl([], (acc, c) => acc.append(Pick(c.id)))

  // ---- 選択肢 ----
  // 席の Player p が手札のカード c を使う選択肢。main はメインステップか (フラッシュタイミングなら false)。
  //   スピリット (ネクサス): メインステップで召喚 (配置)
  //   マジック: [メイン] の効果は自分のメインステップ、[フラッシュ] の効果はメインステップとフラッシュタイミング [S 9-1-7-1-1、9-1-7-1-2]。
  //             両方を持つカードをメインステップで使う時は、どちらか 1 つ [S 9-1-7-1-3]。
  //             《ソウルマジック》は、コアで支払う使い方とは別の選択肢にする (「使用できる」[S 12-2-1-2-1])
  pure def useChoices(p: Player, c: DeckCard, main: bool): List[Choice] = {
    val k = info(c)
    if (not(k.magic)) (if (main and canSummon(p, c)) [Play(c.id)] else [])
    else {
      val normal = canUse(p, c)
      val soul = canSoul(p, c)
      (if (main and k.hasMain) [0] else []).concat(if (k.hasFlash) [1] else []).foldl([], (acc, e) =>
        (if (normal) acc.append(Use({ id: c.id, eff: e, soul: false })) else acc)
          .concat(if (soul) [Use({ id: c.id, eff: e, soul: true })] else []))
    }
  }

  // [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する。
  // [S 7-6-1-2-2]「フィールドとリザーブに置かれているコアを自由に置き換えることができます。リザーブに置かれているコアをフィールドの
  //   スピリットやネクサスに置くこと、フィールドのコアをリザーブに置くことが可能です。フィールドのスピリットやネクサスに置かれているコアを
  //   別のスピリットやネクサスへ移動することも可能です。また、フィールドやリザーブのソウルコアとコアの場所を交換することも可能です。」
  // [SM page06]「ソウルコアも通常のコアと同様に置き直せます（通常のコアと入れ替えることも可能です）。」
  // 選択肢 (同じ内容のスピリットは 1 つにまとめる):
  //   降ろす  MoveDown / MoveDownSoul: カードの上のコア 1 個 / ソウルコアをリザーブへ。コアを乗せる移動をした後は選べない
  //   乗せる  MoveUp / MoveUpSoul: リザーブのコア 1 個 / ソウルコアをカードへ。一番上の Lv コストまで
  //   交換    Swap: ソウルコアと、別の場所のコア 1 個を入れ替える。メインステップごとに 1 回
  //   (回数と順の決まりは、先頭の注記の「AI が決めた点」。カードからカードへの移動は、降ろしてから乗せる)
  pure def moveChoices(s: State): List[Choice] = {
    val p = s.players[s.turn]
    val us = distinctUnits(s, p.units)
    val soulOnField = p.units.select(u => u.soul).length() > 0
    val down = if (s.movedUp) [] else us.foldl([], (acc, u) => {
      val a = if (u.cores > 0) acc.append(MoveDown(u.card.id)) else acc
      if (u.soul) a.append(MoveDownSoul(u.card.id)) else a
    })
    val up = us.foldl(down, (acc, u) => {
      val room = unitCores(u) < info(u.card).top
      val a = if (room and p.reserve > 0) acc.append(MoveUp(u.card.id)) else acc
      if (room and p.reserveSoul) a.append(MoveUpSoul(u.card.id)) else a
    })
    if (s.swapped or not(p.reserveSoul or soulOnField)) up
    else {
      val sw = us.foldl(up, (acc, u) => if (not(u.soul) and u.cores > 0) acc.append(Swap(u.card.id)) else acc)
      if (soulOnField and p.reserve > 0) sw.append(Swap(-1)) else sw
    }
  }

  // [bs] MAIN: 手札のカードをフィールドに配置または使用する / リザーブ・フィールド上のコアを移動・交換する
  pure def mainChoices(s: State): List[Choice] = {
    val p = s.players[s.turn]
    firstOfKinds(p.hand).foldl([], (acc, c) => acc.concat(useChoices(p, c, true))).concat(moveChoices(s)).append(EndStep)
  }

  // [bs] ATTACK 宣言。アタックできるのは回復状態のスピリット [S 3-2-3、8-1-1-1]。置いたターンでもアタックできる [S 3-2-4]。
  // ラライア [Lv1-2]「（ソウルコア）が置かれていないこのスピリットはアタックできない。」
  pure def attackChoices(s: State): List[Choice] =
    distinctUnits(s, s.players[s.turn].units.select(u =>
        not(u.tired) and info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul)))
      .foldl([], (acc, u) => acc.append(Attack(u.card.id))).append(EndStep)

  // [bs] フラッシュ宣言 (パスしないなら)。使えるのは [フラッシュ] を持つ手札のマジック [S 12-2-1-5-1]
  pure def flashChoices(s: State): List[Choice] = {
    val p = s.players[s.flashSeat]
    firstOfKinds(p.hand).foldl([], (acc, c) => acc.concat(useChoices(p, c, false))).append(PassFlash)
  }

  // [bs] BLOCK 宣言 (ブロックする場合)。ブロックできるのは、アタックされている側の回復状態のスピリット 1 体 [S 8-1-3-1]。
  // 轟風ヴァルディガイヤー [Lv1-2]【激突】『アタック中』「相手のスピリットすべては、可能ならブロックする。」:
  // ブロックできるスピリットがいる間は「ブロックしない」を選べない
  pure def blockChoices(s: State): List[Choice] = {
    val bl = distinctUnits(s, s.players[1 - s.turn].units.select(u => not(u.tired) and info(u.card).spirit))
      .foldl([], (acc, u) => acc.append(BlockWith(u.card.id)))
    val clash = findUnit(s.players[s.turn], s.attacker).foldl(false, (a, u) => info(u.card).fx == FX_VALDI)
    if (clash and bl.length() > 0) bl else bl.append(TakeLife)
  }

  // [bs] 支払いコストと維持コアはフィールドとリザーブから移動する。
  // need 個までのコアの取り方: リザーブのコア n 個 / リザーブのソウルコア / フィールドのカードの上のコア n 個 / その上のソウルコア
  // (ソウルコアも、コストの支払いと乗せるコアに使える [SM page07])
  pure def coreChoices(p: Player, need: int): List[Choice] = {
    val r1 = range(1, lesser(p.reserve, need) + 1).foldl([], (acc, n) => acc.append(CoreReserve(n)))
    val r2 = if (p.reserveSoul and need > 0) r1.append(SoulReserve) else r1
    p.units.foldl(r2, (acc, u) => {
      val a = range(1, lesser(u.cores, need) + 1).foldl(acc, (b, n) => b.append(CoreCard({ id: u.card.id, n: n })))
      if (u.soul and need > 0) a.append(SoulCard(u.card.id)) else a
    })
  }

  // [bs] 配置の場合、最低維持コア数 (Lv1 維持コア数) 以上を乗せなければならない。
  // 最低の Lv コストに届いたら PutDone を選べる [S 11-1-1-6]。乗せられるのは一番上の Lv コストまで (先頭の注記の「AI が決めた点」)
  pure def placeChoices(s: State): List[Choice] = {
    val k = s.pending.foldl({ lv1: 0, top: 0 }, (a, c) => { lv1: info(c).lv1, top: info(c).top })
    val have = s.placed + bit(s.placedSoul)
    val cs = coreChoices(s.players[s.user], k.top - have)
    if (have >= k.lv1) cs.append(PutDone) else cs
  }

  // P_ASK の選択肢
  pure def askChoices(s: State): List[Choice] = {
    val me = s.players[s.askSeat]
    val op = s.players[1 - s.askSeat]
    if (s.ask == A_MULLIGAN or s.ask == A_AWAKE or s.ask == A_RITENIA) [Yes, No]
    else if (s.ask == A_KEISHO) {
      // 「好きなだけ除外して」[S 12-2-1-3-2]。今の除外のままでは支払えない間は、PickDone を選べない
      val picks = cardPicks(s.pending.foldl([], (acc, c) => keishoCands(me, c, s.exList)))
      if (s.pending.foldl(false, (a, c) => payable(me, c, s.exList))) picks.append(PickDone) else picks
    }
    // 「自分のスピリット1体を指定する」
    else if (s.ask == A_BPUP) unitPicks(distinctUnits(s, me.units.select(u => info(u.card).spirit)))
    // 「BP N 以下の相手のスピリット1体を指定する」
    else if (s.ask == A_DESTROY) unitPicks(distinctUnits(s, spiritsUpTo(s, op, s.askN)))
    else if (s.ask == A_STORM) {
      // 「BP合計 N まで相手のスピリット3体までを指定する」。「まで」なので 0 体でもよい [S 9-3-2-1]
      val used = op.units.foldl(0, (a, u) => if (s.picked.select(x => x == u.card.id).length() > 0) a + unitBp(s, u) else a)
      val cands = if (s.picked.length() >= 3) []
                  else op.units.select(u => and {
                    info(u.card).spirit, s.picked.select(x => x == u.card.id).length() == 0, unitBp(s, u) <= s.askN - used,
                  })
      unitPicks(distinctUnits(s, cands)).append(PickDone)
    }
    // 「BP N 以下の自分と相手のスピリット合計5体を指定する」(6 体以上いる時だけ、ここで選ぶ)
    else if (s.ask == A_LEON)
      unitPicks(distinctUnits(s, spiritsUpTo(s, me, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0)))
        .concat(unitPicks(distinctUnits(s, spiritsUpTo(s, op, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0))))
    // 「回復状態の相手のスピリット1体を、相手が指定する」(選ぶ席は、マジックを使った席の相手)
    else if (s.ask == A_TIRE) unitPicks(distinctUnits(s, me.units.select(u => info(u.card).spirit and not(u.tired))))
    // 「その中の継召を持つスピリットカード2枚までを手札に加える」
    else if (s.ask == A_GATE_PICK)
      (if (s.picked.length() >= 2) [] else cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho and info(x).spirit))))
        .append(PickDone)
    // 「残りは好きな順でデッキの下に戻す」
    else if (s.ask == A_GATE_BOTTOM) cardPicks(firstOfKinds(s.opened))
    else []
  }

  // 局面 s で選べる選択肢の一覧 (終了後は空)
  pure def choices(s: State): List[Choice] =
    if (s.phase == P_MAIN1 or s.phase == P_MAIN2) mainChoices(s)
    else if (s.phase == P_ATTACK) attackChoices(s)
    else if (s.phase == P_PAY) coreChoices(s.players[s.user], s.payLeft)
    else if (s.phase == P_PLACE) placeChoices(s)
    else if (s.phase == P_FLASH1 or s.phase == P_FLASH2) flashChoices(s)
    else if (s.phase == P_BLOCK) blockChoices(s)
    else if (s.phase == P_ASK) askChoices(s)
    else []

  // 選ぶ番の席 (終了後は -1)
  pure def actor(s: State): int =
    if (s.phase == P_MAIN1 or s.phase == P_ATTACK or s.phase == P_MAIN2) s.turn
    else if (s.phase == P_PAY or s.phase == P_PLACE) s.user
    else if (s.phase == P_FLASH1 or s.phase == P_FLASH2) s.flashSeat
    else if (s.phase == P_BLOCK) 1 - s.turn
    else if (s.phase == P_ASK) s.askSeat
    else -1

  // 勝った席 (未決着は -1)
  pure def winner(s: State): int = s.winner

  // ---- 選ばずに進む所: ターンの進行 ----
  // [bs] START: デッキが 0 枚ならば敗北 ([S 1-3-2-2、7-2-1] 相手の勝ち)
  pure def startStep(s: State): State =
    if (s.players[s.turn].deck.length() == 0)
      say({ ...s, phase: P_OVER, winner: 1 - s.turn },
          { text: "P{0} のデッキが 0 枚。P{1} の勝ち", nums: [playerNo(s.turn), playerNo(1 - s.turn)] })
    else say({ ...s, phase: P_CORE }, { text: "ターン {0}: P{1} の番", nums: [s.turnNo, playerNo(s.turn)] })

  // [bs] [第1ターンを除く] CORE: ボイドからコアを 1 個、リザーブに移動。ターン 1 (先攻の最初のターン) には行わない [S 7-3-3]
  pure def coreStep(s: State): State =
    if (s.turnNo == 1) { ...s, phase: P_DRAW }
    else {
      val p = s.players[s.turn]
      { ...withPlayer(s, s.turn, { ...p, reserve: p.reserve + 1, fromVoid: p.fromVoid + 1 }), phase: P_DRAW }
    }

  // [bs] DRAW: デッキから 1 枚ドロー (デッキの一番上を手札に加える [S 5-6-2])
  pure def drawStep(s: State): State = { ...withPlayer(s, s.turn, drawCards(s.players[s.turn], 1)), phase: P_REFRESH }

  // [bs] REFRESH: 全 UNIT を回復状態にする / トラッシュのコアをすべてリザーブに置く。
  // ターンを進めている席のフィールドのカードすべてと、その席のトラッシュのコア (ソウルコアを含む) [S 7-1-1、7-5-2]
  pure def refreshStep(s: State): State = {
    val p = s.players[s.turn]
    val p2 = {
      ...p,
      units: p.units.foldl([], (acc, u) => acc.append({ ...u, tired: false })),
      reserve: p.reserve + p.trashCores, trashCores: 0,
      reserveSoul: p.reserveSoul or p.trashSoul, trashSoul: false
    }
    { ...withPlayer(s, s.turn, p2), phase: P_MAIN1 }
  }

  // [bs] END。「このターン中」を期限とする効果が無効になり、その後で『エンドステップ』の効果が発揮する [S 7-9-1-1]
  pure def endStep(s: State): State =
    { ...s, players: [{ ...s.players[0], effects: [] }, { ...s.players[1], effects: [] }], scan: 0, phase: P_END_FX }

  // 『エンドステップ』の効果。
  // 真紅の刀華リテニア [Lv2]《真界放》『自分のエンドステップ』「自分のトラッシュの（ソウルコア）以外のコア1個をこのスピリットに置ける。」
  // 「置ける」なので、置くかを選ぶ [S 9-1-2]。フィールドに置いた順に 1 体ずつ確かめる (先頭の注記の「AI が決めた点」)
  pure def endFxStep(s: State): State = {
    val p = s.players[s.turn]
    val i = range(s.scan, p.units.length()).foldl(-1, (found, j) =>
      if (found < 0 and info(p.units[j].card).fx == FX_RITENIA and unitLevel(p.units[j]) == 2) j else found)
    if (i < 0 or p.trashCores == 0) { ...s, phase: P_TURN_END }
    else { ...s, scan: i + 1, phase: P_ASK, ask: A_RITENIA, askSeat: s.turn, askUnit: p.units[i].card.id, askN: 0, picked: [] }
  }

  pure def resetTurn(p: Player): Player = { ...p, lifeLost: false, awake: false, zeku: false }

  // ターンを終え、相手のターンをスタートステップから始める [S 7-9-1-3]。ターンごとの記録 (ライフが減ったか、ターンに 1 回の効果) を戻す
  pure def turnEndStep(s: State): State = {
    ...s,
    players: [resetTurn(s.players[0]), resetTurn(s.players[1])],
    turn: 1 - s.turn, turnNo: s.turnNo + 1, scan: 0, askUnit: -1, phase: P_START
  }

  // フィールドを離れたカード id が受けていた効果を除く: 領域を移ったカードは新しいカードとみなされ、
  // 「前の領域で適用されていた効果がそのまま適用されることはありません」[S 4-1-4]
  pure def withoutUnit(l: List[Lasting], id: int): List[Lasting] = l.select(e => e.unit != id)

  // ---- カードを使う ----
  // フィールドのカード id の上から、コア n 個 (soul が true ならソウルコア) を取り除いた Player。
  // 残りが最低の Lv コストより少なくなったカードは消滅する: トラッシュに置き、残っていたコアはリザーブに置く [S 3-2-5-4、5-11-1、10-2-2-5]。
  // ネクサスは最低の Lv コストが 0 なので、コアが無くても消滅しない [S 3-3-3-3]
  pure def takeFromCard(p: Player, id: int, n: int, soul: bool): Player =
    p.units.foldl({ ...p, units: [] }, (acc, u) =>
      if (u.card.id != id) { ...acc, units: acc.units.append(u) }
      else {
        val u2 = { ...u, cores: u.cores - n, soul: u.soul and not(soul) }
        if (unitCores(u2) < info(u.card).lv1)
          { ...acc, trash: acc.trash.append(u.card), reserve: acc.reserve + u2.cores, reserveSoul: acc.reserveSoul or u2.soul,
                    effects: withoutUnit(acc.effects, id) }
        else { ...acc, units: acc.units.append(u2) }
      })

  // ---- [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する [S 7-6-1-2-2、SM page06「コアの移動」] ----
  // 降ろす: フィールドのカード id の上のコア 1 個 (soul が true ならソウルコア) をリザーブに置く。
  // 「スピリットの上にあるコアを減らし、Lv1を維持できなくなった場合、スピリットは消滅します。」[SM page06]
  // 消滅したカードはトラッシュに置き、残っていたコアはリザーブに置く [SM page07、S 10-2-2-5] (takeFromCard)
  pure def moveDownCore(s: State, id: int, soul: bool): State = {
    val seat = s.turn
    val p = s.players[seat]
    val n = if (soul) 0 else 1
    val p2 = takeFromCard(p, id, n, soul)
    val s2 = say(withPlayer(s, seat, { ...p2, reserve: p2.reserve + n, reserveSoul: p2.reserveSoul or soul }),
                 { text: if (soul) "P{0}: コアの移動 フィールドのカードの上のソウルコアをリザーブに置いた"
                         else "P{0}: コアの移動 フィールドのカードの上のコア 1 個をリザーブに置いた", nums: [playerNo(seat)] })
    if (p2.units.length() < p.units.length())
      say(s2, { text: "P{0}: コアが最低の Lv コストより少なくなったカードが消滅", nums: [playerNo(seat)] })
    else s2
  }

  // 乗せる: リザーブのコア 1 個 (soul が true ならソウルコア) を、フィールドのカード id に置く
  pure def moveUpCore(s: State, id: int, soul: bool): State = {
    val seat = s.turn
    val p = s.players[seat]
    val n = if (soul) 0 else 1
    val p2 = {
      ...p, reserve: p.reserve - n, reserveSoul: p.reserveSoul and not(soul),
      units: p.units.foldl([], (acc, u) =>
        acc.append(if (u.card.id == id) { ...u, cores: u.cores + n, soul: u.soul or soul } else u))
    }
    val shown = findUnit(p2, id).foldl([0, 0, 0], (acc, u) => [unitCores(u), unitLevel(u), unitBp(s, u)])
    say({ ...withPlayer(s, seat, p2), movedUp: true },
        { text: if (soul) "P{0}: コアの移動 リザーブのソウルコアをフィールドのカードに置いた (コア {1} 個、Lv{2}、BP {3})"
                else "P{0}: コアの移動 リザーブのコア 1 個をフィールドのカードに置いた (コア {1} 個、Lv{2}、BP {3})",
          nums: [playerNo(seat), shown[0], shown[1], shown[2]] })
  }

  // 交換: ソウルコアと、コア 1 個の場所を入れ替える。dst はコアのある場所 (フィールドのカードの id。リザーブは -1)。
  // ソウルコアは、今ある場所 (リザーブか、フィールドのカードの上) から dst へ移り、dst のコア 1 個がソウルコアのあった場所へ移る。
  // どちらの場所もコアの数は変わらないので、消滅しない
  // ([SM page11 ソウルコア Q1]「ソウルコア1個のスピリットと、コア1個のスピリットのコアを入れ替えてもいいの？」
  //  →「はい、自分のメインステップなら、「コアの移動」で消滅せずに入れ替えることができます。」)
  pure def swapSoul(s: State, dst: int): State = {
    val seat = s.turn
    val p = s.players[seat]
    val p1 = if (p.reserveSoul) { ...p, reserveSoul: false, reserve: p.reserve + 1 }
             else { ...p, units: p.units.foldl([], (acc, u) =>
                      acc.append(if (u.soul) { ...u, soul: false, cores: u.cores + 1 } else u)) }
    val p2 = if (dst < 0) { ...p1, reserve: p1.reserve - 1, reserveSoul: true }
             else { ...p1, units: p1.units.foldl([], (acc, u) =>
                      acc.append(if (u.card.id == dst) { ...u, cores: u.cores - 1, soul: true } else u)) }
    say({ ...withPlayer(s, seat, p2), swapped: true },
        { text: if (dst < 0) "P{0}: コアの交換 フィールドのカードの上のソウルコアと、リザーブのコア 1 個を入れ替えた"
                else "P{0}: コアの交換 ソウルコアと、フィールドのカードの上のコア 1 個を入れ替えた", nums: [playerNo(seat)] })
  }

  // 破壊: [bs] 破壊されたカードはトラッシュに置かれる。上のコアは持ち主のリザーブに置く [S 4-5-4、5-10-1、10-2-2-5]
  pure def destroyUnit(p: Player, id: int): Player =
    p.units.foldl({ ...p, units: [] }, (acc, u) =>
      if (u.card.id != id) { ...acc, units: acc.units.append(u) }
      else { ...acc, trash: acc.trash.append(u.card), reserve: acc.reserve + u.cores, reserveSoul: acc.reserveSoul or u.soul,
                     effects: withoutUnit(acc.effects, id) })

  // idList のうち、p のフィールドにあるカードをすべて破壊する
  pure def destroyMany(p: Player, idList: List[int]): Player = idList.foldl(p, (a, id) => destroyUnit(a, id))

  // 手札のカード id を使い始める: カードを示し、コストと軽減を確かめる [S 11-1-1-1〜11-1-1-3、11-3-1-1〜11-3-1-3]。
  // 《継召》を発揮できる時は、軽減の前に除外するカードを選ぶ [S 11-1-1-4、11-3-1-4、12-2-1-3-2]。
  // eff は使うマジックの効果 (0 [メイン] / 1 [フラッシュ]。スピリットは -1)
  pure def startUse(s: State, seat: int, id: int, eff: int): State = {
    val p = s.players[seat]
    val c = p.hand.select(x => x.id == id)
    val s2 = {
      ...withPlayer(s, seat, { ...p, hand: p.hand.select(x => x.id != id) }),
      user: seat, pending: c, useEff: eff, exList: [], vanRed: false,
      payLeft: 0, placed: 0, placedSoul: false, back: s.phase
    }
    if (c.foldl(false, (a, x) => keishoCands(p, x, []).length() > 0))
      { ...s2, phase: P_ASK, ask: A_KEISHO, askSeat: seat, askN: 0, picked: [] }
    else { ...s2, phase: P_COST }
  }

  // 手札のマジック id を《ソウルマジック》で使い始める: ソウルコア 1 個で使用コストすべてを支払う [S 12-2-1-2-1、L フレイムハリケーン Q31417]。
  // ソウルコアは、リザーブか、フィールドのカードの上から取る [SM page09]。取った結果そのカードが消滅してもよい [SM page11 コスト Q4]
  pure def startSoulUse(s: State, seat: int, id: int, eff: int): State = {
    val p = s.players[seat]
    val p1 = { ...p, hand: p.hand.select(x => x.id != id) }
    val p2 = if (p1.reserveSoul) { ...p1, reserveSoul: false }
             else p1.units.select(u => u.soul).foldl(p1, (a, u) => takeFromCard(a, u.card.id, 0, true))
    val s2 = {
      ...withPlayer(s, seat, { ...p2, trashSoul: true }),
      user: seat, pending: p.hand.select(x => x.id == id), useEff: eff, exList: [], vanRed: false,
      payLeft: 0, placed: 0, placedSoul: false, back: s.phase, phase: P_EFFECT
    }
    say(s2, { text: "P{0}: 《ソウルマジック》 ソウルコア 1 個で支払った", nums: [playerNo(seat)] })
  }

  // 支払うコストを決める。軽減後の数が 0 なら、支払いは無い。決めた後は、支払いでシンボルが減っても変わらない [SM page11 コスト Q1]
  pure def costStep(s: State): State = {
    val cost = s.pending.foldl(0, (a, c) => costWith(s.players[s.user], c, s.exList))
    { ...s, payLeft: cost, phase: if (cost == 0) P_PAID else P_PAY }
  }

  // 取ったコア (n 個と、soul が true ならソウルコア) の行き先。p は取った後の Player。
  // 支払い: トラッシュに移動する [S 11-1-1-5]。乗せるコア: 置くカードの上 [S 11-1-1-6]
  pure def moved(s: State, p: Player, n: int, soul: bool): State =
    if (s.phase == P_PAY) {
      val left = s.payLeft - n - bit(soul)
      {
        ...withPlayer(s, s.user, { ...p, trashCores: p.trashCores + n, trashSoul: p.trashSoul or soul }),
        payLeft: left, phase: if (left == 0) P_PAID else P_PAY
      }
    } else { ...withPlayer(s, s.user, p), placed: s.placed + n, placedSoul: s.placedSoul or soul }

  // フィールドのカード id の上のコアを使う。
  // 支払いで疲労状態の赤のスピリットが消滅したら vanRed に残す (ブレイククローの [メイン] が参照できる [L ブレイククロー Q31547])
  pure def takeCard(s: State, id: int, n: int, soul: bool): State = {
    val p = s.players[s.user]
    val p2 = takeFromCard(p, id, n, soul)
    val s2 = moved(s, p2, n, soul)
    if (p2.units.length() < p.units.length())
      say({ ...s2, vanRed: s2.vanRed or (s.phase == P_PAY and
              findUnit(p, id).foldl(false, (a, u) => u.tired and info(u.card).spirit and info(u.card).red)) },
          { text: "P{0}: コアが最低の Lv コストより少なくなったカードが消滅", nums: [playerNo(s.user)] })
    else s2
  }

  // コストを支払い終えた所。マジックは効果を発揮する。スピリットとネクサスはフィールドに置き、コアを乗せる [S 11-1-1-6、11-2-1-6]
  pure def paidStep(s: State): State =
    { ...s, phase: if (s.pending.foldl(false, (a, c) => info(c).magic)) P_EFFECT else P_PLACE }

  // 乗せるコアを終え、カードをフィールドに置く (回復状態で置く [S 4-5-3])。置いたカードの id は askUnit に残す
  pure def putDone(s: State): State = {
    val seat = s.user
    val p = s.players[seat]
    val us = s.pending.foldl([], (acc, c) => acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: false }))
    val shown = us.foldl([0, 0], (acc, u) => [unitLevel(u), unitBp(s, u)])
    say({
          ...withPlayer(s, seat, { ...p, units: p.units.concat(us) }),
          askUnit: s.pending.foldl(-1, (a, c) => c.id), pending: [], placed: 0, placedSoul: false, phase: P_SUMMONED
        },
        { text: "P{0}: フィールドに置いた (コア {1} 個、Lv{2}、BP {3})",
          nums: [playerNo(seat), s.placed + bit(s.placedSoul), shown[0], shown[1]] })
  }

  // P_ASK を終えて、位置 ph へ進む
  pure def endAsk(s: State, ph: int): State = { ...s, ask: A_NONE, askSeat: -1, askN: 0, picked: [], phase: ph }

  // 獅龍王レオン・ハウル の『召喚時』の後半: 指定したスピリット (idList) を破壊し、破壊した 1 体につき 1 枚ドローする
  pure def leonResolve(s: State, idList: List[int]): State = {
    val seat = s.user
    val me = destroyMany(s.players[seat], idList)
    val n = idList.length()
    say(endAsk(withPlayer(withPlayer(s, seat, drawCards(me, n)), 1 - seat, destroyMany(s.players[1 - seat], idList)), P_USED),
        { text: "P{0}: 『召喚時』 スピリット {1} 体を破壊し、{2} 枚ドロー", nums: [playerNo(seat), n, lesser(n, me.deck.length())] })
  }

  // カードのリスト l のうち、系統「紅雲」/「煉翼」を持つカードの EX シンボルの数の合計
  pure def kumoRenEx(l: List[DeckCard]): int =
    l.foldl(0, (a, x) => if (info(x).kumoRen) a + info(x).exColors.length() else a)

  // 『召喚時』: この効果を持つスピリットを召喚したときに発揮する [S 12-2-1-6-1]
  //   真紅の刀華リテニア [Lv1-2]「BP4000以下の相手のスピリット1体を指定する。それを破壊する。
  //       この継召で除外した系統：「紅雲」/「煉翼」を持つカードのEXシンボル1つにつき、指定するBPを+2000する。」
  //   獅龍王レオン・ハウル [Lv1-2]「BP4000以下の自分と相手のスピリット合計5体を指定する。それらを破壊する。
  //       破壊したスピリット1体につき、1枚ドローする。」
  //       数が指定されているので、可能なかぎり 5 体になるまで指定する [S 9-3-2-1]。自分のスピリットも指定する [L レオン・ハウル Q31889]。
  //       5 体以下しかいなければ、その全部
  pure def summonedStep(s: State): State = {
    val seat = s.user
    val me = s.players[seat]
    val op = s.players[1 - seat]
    val fx = findUnit(me, s.askUnit).foldl(FX_NONE, (a, u) => info(u.card).fx)
    if (fx == FX_RITENIA) {
      val limit = 4000 + 2000 * kumoRenEx(s.exList)
      if (spiritsUpTo(s, op, limit).length() == 0)
        say({ ...s, phase: P_USED }, { text: "P{0}: 『召喚時』 BP {1} 以下の相手のスピリットがいない", nums: [playerNo(seat), limit] })
      else { ...s, phase: P_ASK, ask: A_DESTROY, askSeat: seat, askN: limit, picked: [] }
    } else if (fx == FX_LEON) {
      val targets = spiritsUpTo(s, me, 4000).concat(spiritsUpTo(s, op, 4000))
      if (targets.length() <= 5) leonResolve(s, targets.foldl([], (acc, u) => acc.append(u.card.id)))
      else { ...s, phase: P_ASK, ask: A_LEON, askSeat: seat, askN: 4000, picked: [] }
    } else { ...s, phase: P_USED }
  }

  // マジックの効果を発揮する (使うカードは pending、使う効果は useEff)。指定できるものが無い時は、その部分を行わない [S 1-4-2]
  pure def effectStep(s: State): State = {
    val seat = s.user
    val me = s.players[seat]
    val op = s.players[1 - seat]
    val fx = s.pending.foldl(FX_NONE, (a, c) => info(c).fx)
    val done = { ...s, phase: P_USED }
    if (s.useEff == 1) {
      if (fx == FX_RIPPER) {
        // ラピッドリッパー [フラッシュ]「回復状態の相手のスピリット1体を、相手が指定する。それを疲労させる。」
        if (op.units.select(u => info(u.card).spirit and not(u.tired)).length() == 0)
          say(done, { text: "P{0}: 回復状態の相手のスピリットがいない", nums: [playerNo(seat)] })
        else { ...s, phase: P_ASK, ask: A_TIRE, askSeat: 1 - seat, askN: 0, picked: [] }
      } else if (bpUpOf(fx) > 0) {
        // ブレイククロー・ハートアロー・ブレイズドロー・ゲートオープン、界放 [フラッシュ]
        // 「自分のスピリット1体を指定する。このターン中、それをBP+Nする。」
        if (me.units.select(u => info(u.card).spirit).length() == 0)
          say(done, { text: "P{0}: 指定できる自分のスピリットがいない", nums: [playerNo(seat)] })
        else { ...s, phase: P_ASK, ask: A_BPUP, askSeat: seat, askN: bpUpOf(fx), picked: [] }
      } else if (fx == FX_STORM) {
        // フレイムストーム [フラッシュ]「BP合計7000まで相手のスピリット3体までを指定する。それらを破壊する。
        //   このターンに自分のライフが減っていたなら、かわりに指定するBPを合計10000までにする。」
        { ...s, phase: P_ASK, ask: A_STORM, askSeat: seat, askN: if (me.lifeLost) 10000 else 7000, picked: [] }
      } else if (fx == FX_HURRICANE) {
        // フレイムハリケーン [フラッシュ]「BP7000以下の相手のスピリット1体を指定する。それを破壊する。
        //   このターンに自分のライフが減っていたなら、かわりに指定するBPを10000以下にする。」
        val limit = if (me.lifeLost) 10000 else 7000
        if (spiritsUpTo(s, op, limit).length() == 0)
          say(done, { text: "P{0}: BP {1} 以下の相手のスピリットがいない", nums: [playerNo(seat), limit] })
        else { ...s, phase: P_ASK, ask: A_DESTROY, askSeat: seat, askN: limit, picked: [] }
      } else done
    } else if (fx == FX_CLAW) {
      // ブレイククロー [メイン]「真界放していない相手のネクサス1つを指定する。それを破壊する。
      //   その後、疲労状態の自分の赤のスピリットがいるなら、自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。」
      // 前半: このデッキにネクサスが無いので、指定できるものが無い (先頭の注記の「入っていないもの」)。
      // 「その後」の後ろは、前半を解決できなくても解決する [S 5-19-1、SM page11 効果 Q4]。
      // この支払いで消滅した疲労状態の赤のスピリットも参照できる [L ブレイククロー Q31547]
      val tiredRed = s.vanRed or me.units.select(u => u.tired and info(u.card).spirit and info(u.card).red).length() > 0
      if (tiredRed and me.trashCores > 0)
        say(withPlayer(done, seat, { ...me, trashCores: me.trashCores - 1, reserve: me.reserve + 1 }),
            { text: "P{0}: トラッシュのコア 1 個をリザーブに置いた", nums: [playerNo(seat)] })
      else say(done, { text: "P{0}: 指定できるネクサスが無く、コアも動かない", nums: [playerNo(seat)] })
    } else if (fx == FX_BLAZE) {
      // ブレイズドロー [メイン]「2枚ドローする。」
      say(withPlayer(done, seat, drawCards(me, 2)), { text: "P{0}: {1} 枚ドロー", nums: [playerNo(seat), lesser(2, me.deck.length())] })
    } else if (fx == FX_GATE) {
      // ゲートオープン、界放 [メイン]「自分のデッキの上から4枚をオープンする。その中の継召を持つスピリットカード2枚までを手札に加える。
      //   残りは好きな順でデッキの下に戻す。」オープンは、内容を自分と相手に公開すること [SM page12 用語集]
      val n = lesser(4, me.deck.length())
      say({
            ...withPlayer(s, seat, { ...me, deck: me.deck.slice(n, me.deck.length()) }),
            opened: me.deck.slice(0, n), openFresh: true,
            phase: P_ASK, ask: A_GATE_PICK, askSeat: seat, askN: 0, picked: []
          },
          { text: "P{0}: デッキの上から {1} 枚をオープン", nums: [playerNo(seat), n] })
    } else {
      // ハートアロー [メイン]「疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト4以下の相手のネクサス1つを指定する。
      //   それを破壊する。」このデッキにネクサスが無いので、指定できるものが無い (先頭の注記の「入っていないもの」)
      say(done, { text: "P{0}: 指定できるネクサスが無い", nums: [playerNo(seat)] })
    }
  }

  // カードを使い終えた所。[bs] 使用の場合、カードはトラッシュに置かれる (マジック [S 4-4-1、SM page06])。
  // フラッシュタイミングで使った時は、もう一方の席に権利が移る [S 8-1-2-1、8-1-4-1]
  pure def usedStep(s: State): State = {
    val seat = s.user
    val p = s.players[seat]
    val s2 = {
      ...withPlayer(s, seat, { ...p, trash: p.trash.concat(s.pending) }),
      user: -1, pending: [], useEff: -1, exList: [], vanRed: false, askUnit: -1, phase: s.back
    }
    if (s.back == P_FLASH1 or s.back == P_FLASH2) { ...s2, flashSeat: 1 - seat, passes: 0 } else s2
  }

  // ---- バトル ----
  // ATTACK_FLASH タイミングを始める。フラッシュの権利は、アタックされている側から [S 8-1-2-1]
  pure def toFlash1(s: State): State = { ...s, flashSeat: 1 - s.turn, passes: 0, phase: P_FLASH1 }

  // [bs] ATTACK 宣言。スピリット 1 体を疲労させる [S 8-1-1-1]
  pure def declareAttack(s: State, id: int): State = {
    val p = s.players[s.turn]
    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
    val s2 = { ...withPlayer(s, s.turn, p2), attacker: id, blocker: -1, phase: P_ATTACKED }
    say(s2, { text: "P{0}: アタック (BP {1})", nums: [playerNo(s.turn), findUnit(p2, id).foldl(0, (a, u) => unitBp(s2, u))] })
  }

  // 【ソウル覚醒】を使う: ソウルコアを、自分のフィールドのほかのカードの上かトラッシュから、アタックしているスピリットに置き、回復させる。
  // ソウルコアが離れたカードは、コアが最低の Lv コストより少なくなれば消滅する [S 5-11-1]
  pure def useAwake(s: State): State = {
    val seat = s.askSeat
    val p = s.players[seat]
    val p1 = if (p.trashSoul) { ...p, trashSoul: false }
             else p.units.select(u => u.soul and u.card.id != s.askUnit).foldl(p, (a, u) => takeFromCard(a, u.card.id, 0, true))
    val p2 = {
      ...p1, awake: true,
      units: p1.units.foldl([], (acc, u) => acc.append(if (u.card.id == s.askUnit) { ...u, soul: true, tired: false } else u))
    }
    say(withPlayer(s, seat, p2), { text: "P{0}: 【ソウル覚醒】 ソウルコアを置き、回復させた", nums: [playerNo(seat)] })
  }

  // 『アタック時』の効果が発揮する [S 8-1-1-2]。その後、ATTACK_FLASH タイミングへ
  //   ファルテックス [Lv2]《真界放》『アタック時』「自分の手札が5枚以下なら、1枚ドローする。」
  //   煉凰ゼクーガ [Lv1-2]【ソウル覚醒】『アタック時』「自分のフィールド/トラッシュの（ソウルコア）を、このスピリットに置ける。
  //       そうしたなら、このスピリットを回復させる。自身は【ソウル覚醒】をターンに1回しか使えない。」
  //       「置ける」なので、使うかを選ぶ [S 9-1-2]。「自身」はプレイヤー [SM page12 用語集 自分]。
  //       ソウルコアがすでにこのスピリットの上にある時は、同じカードへの移動は行われず [S 1-4-2-2]、
  //       「そうしたなら」の後ろも発揮できない [S 5-19-2-2] ので、選ぶ所を出さない。
  //       リザーブのソウルコアは対象外 (効果の文は「フィールド/トラッシュ」。リザーブはフィールドと別の領域 [S 4-1-1])
  pure def attackedStep(s: State): State = {
    val p = s.players[s.turn]
    val a = findUnit(p, s.attacker)
    val fx = a.foldl(FX_NONE, (x, u) => info(u.card).fx)
    if (fx == FX_FALTEX and a.foldl(0, (x, u) => unitLevel(u)) == 2 and p.hand.length() <= 5 and p.deck.length() > 0)
      toFlash1(say(withPlayer(s, s.turn, drawCards(p, 1)), { text: "P{0}: 『アタック時』 1 枚ドロー", nums: [playerNo(s.turn)] }))
    else if (fx == FX_ZEKU and not(p.awake)
             and (p.trashSoul or p.units.select(u => u.soul and u.card.id != s.attacker).length() > 0))
      { ...s, phase: P_ASK, ask: A_AWAKE, askSeat: s.turn, askUnit: s.attacker, askN: 0, picked: [] }
    else toFlash1(s)
  }

  // [bs] BLOCK 宣言。スピリット 1 体を疲労させる [S 8-1-3-1]
  pure def declareBlock(s: State, id: int): State = {
    val seat = 1 - s.turn
    val p = s.players[seat]
    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
    say({ ...withPlayer(s, seat, p2), blocker: id, phase: P_BLOCKED },
        { text: "P{0}: ブロック (BP {1})", nums: [playerNo(seat), findUnit(p2, id).foldl(0, (a, u) => unitBp(s, u))] })
  }

  // ブロックした時の効果が発揮する [S 8-1-3-2]。その後、BLOCK_FLASH タイミングへ (権利は、アタックされている側から [S 8-1-4-1])
  //   轟風ヴァルディガイヤー [Lv2]《真界放》『アタック中』「BP5000以下の相手のスピリットにブロックされた時、このスピリットを回復させる。」
  pure def blockedStep(s: State): State = {
    val pa = s.players[s.turn]
    val a = findUnit(pa, s.attacker).select(u => info(u.card).fx == FX_VALDI and unitLevel(u) == 2 and u.tired)
    val low = findUnit(s.players[1 - s.turn], s.blocker).foldl(false, (x, u) => unitBp(s, u) <= 5000)
    val s2 = { ...s, flashSeat: 1 - s.turn, passes: 0, phase: P_FLASH2 }
    if (low and a.length() > 0)
      say(withPlayer(s2, s.turn, a.foldl(pa, (x, u) => setUnit(x, { ...u, tired: false }))),
          { text: "P{0}: BP 5000 以下にブロックされたので回復", nums: [playerNo(s.turn)] })
    else s2
  }

  // バトルの解決 [S 8-1-5]。解決の後は、バトル終了へ
  pure def resolveStep(s: State): State = {
    val atk = s.turn
    val dfn = 1 - s.turn
    val pa = s.players[atk]
    val pd = s.players[dfn]
    val a = findUnit(pa, s.attacker)
    val b = findUnit(pd, s.blocker)
    val base = { ...s, phase: P_BATTLE_END }
    if (s.blocker < 0) {
      // [bs] ブロックしない場合、ライフ減少。アタックしているスピリットのシンボルと同じ数 [S 8-1-5-1]。
      // 減ったライフのコアはリザーブに移動 [bs、SM page08]。ライフが 0 になったら相手の勝ち [bs、S 1-3-2-1]
      // アタックしているスピリットがフィールドにいなければ、減らない (先頭の注記の「AI が決めた点」)
      val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)
      val left = pd.life - hit
      val s2 = withPlayer(base, dfn, { ...pd, life: left, reserve: pd.reserve + hit, lifeLost: pd.lifeLost or hit > 0 })
      if (a.length() == 0) say(s2, txt("アタックしたスピリットがフィールドにいない (ライフは減らない)"))
      else if (left == 0)
        say({ ...s2, phase: P_OVER, winner: atk, attacker: -1, blocker: -1 },
            { text: "P{0} のライフが 0。P{1} の勝ち", nums: [playerNo(dfn), playerNo(atk)] })
      else say(s2, { text: "P{0} のライフ: {1} → {2}", nums: [playerNo(dfn), pd.life, left] })
    } else if (a.length() == 0 or b.length() == 0) {
      // どちらかがフィールドからいなくなっていた場合は、何もしない [S 8-1-5-2-1]
      say(base, txt("バトルするスピリットがフィールドにいない (何もしない)"))
    } else {
      // [bs] バトル解決。BP を比較し、相手の BP 以下であれば破壊される (低い方を破壊。同じなら両方 [S 8-1-6-1])
      val ba = unitBp(s, a[0])
      val bb = unitBp(s, b[0])
      say(withPlayer(withPlayer(base, atk, if (ba <= bb) destroyUnit(pa, s.attacker) else pa),
                     dfn, if (bb <= ba) destroyUnit(pd, s.blocker) else pd),
          {
            text: if (ba < bb) "BP {0} 対 {1}: アタックしたスピリットを破壊"
                  else if (ba > bb) "BP {0} 対 {1}: ブロックしたスピリットを破壊"
                  else "BP {0} 対 {1}: 両方を破壊",
            nums: [ba, bb]
          })
    }
  }

  // バトル終了 [S 8-1-7]。バトル終了時の効果が発揮し [S 8-1-7-1]、『アタック中』の効果が無効になり [S 8-1-7-2]、
  // ターンを進めている席が次のアタックを選べる [S 8-1-7-3]
  //   煉凰ゼクーガ [Lv2]《真界放》『アタック中』「バトル終了時、相手のライフのコア1個をリザーブに置く。
  //       自身は同じカード名のこの効果をターンに1回しか使えない。」
  //       別のカードでも、同じカード名のこの効果は合わせてターンに 1 回 [SM page11 効果 Q9]。
  //       相手のコアは相手のリザーブに置く [SM page11 効果 Q10]。
  //       アタックしているスピリットがフィールドにいなければ発揮しない [S 9-1-5-5]
  pure def battleEndStep(s: State): State = {
    val atk = s.turn
    val dfn = 1 - s.turn
    val pa = s.players[atk]
    val pd = s.players[dfn]
    val base = { ...s, attacker: -1, blocker: -1, phase: P_ATTACK }
    if (findUnit(pa, s.attacker).foldl(false, (x, u) => info(u.card).fx == FX_ZEKU and unitLevel(u) == 2)
        and not(pa.zeku) and pd.life > 0) {
      val left = pd.life - 1
      val s2 = withPlayer(withPlayer(base, atk, { ...pa, zeku: true }),
                          dfn, { ...pd, life: left, reserve: pd.reserve + 1, lifeLost: true })
      if (left == 0)
        say({ ...s2, phase: P_OVER, winner: atk }, { text: "バトル終了時の効果で P{0} のライフが 0。P{1} の勝ち", nums: [playerNo(dfn), playerNo(atk)] })
      else say(s2, { text: "バトル終了時の効果で P{0} のライフ: {1} → {2}", nums: [playerNo(dfn), pd.life, left] })
    } else base
  }

  // ---- マリガン ----
  // [bs] 先攻後攻の順でマリガン (再初期化)。手札すべてをデッキに戻して並べ替え、デッキの上から 4 枚ドローする [S 6-2-1-7]
  pure def redraw(s: State, seat: int): State = {
    val p = s.players[seat]
    val d = shuffle(p.hand.concat(p.deck), s.rng)
    {
      ...withPlayer(s, seat, {
        ...p, hand: d.out.slice(0, OPENING_HAND), deck: d.out.slice(OPENING_HAND, d.out.length()), fresh: OPENING_HAND
      }),
      rng: d.rng
    }
  }

  // 先攻が選び終えたら後攻が選ぶ [S 6-2-1-6]。後攻が選び終えたら、先攻のターンからゲームを始める [S 6-2-1-8]
  pure def mulliganNext(s: State): State =
    if (s.askSeat == s.first) { ...s, askSeat: 1 - s.first }
    else endAsk(s, P_START)

  // ---- 選択肢を選んだ結果 ----
  // オープンしたカードのうち手札に加えなかった残りを、デッキの下に戻す所へ進む (残りが無ければ使い終わり)
  pure def gateRest(s: State): State =
    if (s.opened.length() == 0) endAsk(s, P_USED) else { ...s, ask: A_GATE_BOTTOM, picked: [] }

  // P_ASK で、カード id を選んだ
  pure def pickChoice(s: State, id: int): State = {
    val seat = s.askSeat
    val me = s.players[seat]
    val op = s.players[1 - seat]
    if (s.ask == A_KEISHO) {
      // トラッシュのカードをゲームから除外する [S 12-2-1-3-1]
      val x = me.trash.select(c => c.id == id)
      say({ ...withPlayer(s, seat, { ...me, trash: me.trash.select(c => c.id != id), removed: me.removed.concat(x) }),
            exList: s.exList.concat(x) },
          { text: "P{0}: 《継召》 トラッシュのカード 1 枚を除外", nums: [playerNo(seat)] })
    } else if (s.ask == A_BPUP) {
      // [bs] EFFECTS に、使っているマジックの効果を足す
      val p2 = { ...me, effects: s.pending.foldl(me.effects, (acc, c) => acc.append({ card: c, unit: id, bp: s.askN })) }
      say(endAsk(withPlayer(s, seat, p2), P_USED), { text: "P{0}: スピリット 1 体を、このターン中 BP+{1}", nums: [playerNo(seat), s.askN] })
    } else if (s.ask == A_DESTROY) {
      say(endAsk(withPlayer(s, 1 - seat, destroyUnit(op, id)), P_USED), { text: "P{0}: 相手のスピリット 1 体を破壊", nums: [playerNo(seat)] })
    } else if (s.ask == A_STORM) {
      { ...s, picked: s.picked.append(id) }
    } else if (s.ask == A_LEON) {
      val pk = s.picked.append(id)
      if (pk.length() >= 5) leonResolve(s, pk) else { ...s, picked: pk }
    } else if (s.ask == A_TIRE) {
      val p2 = { ...me, units: me.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
      say(endAsk(withPlayer(s, seat, p2), P_USED), { text: "P{0}: 自分のスピリット 1 体を疲労させた", nums: [playerNo(seat)] })
    } else if (s.ask == A_GATE_PICK) {
      val s2 = {
        ...withPlayer(s, seat, { ...me, hand: me.hand.concat(s.opened.select(c => c.id == id)) }),
        opened: s.opened.select(c => c.id != id), picked: s.picked.append(id)
      }
      say(if (s2.picked.length() >= 2) gateRest(s2) else s2, { text: "P{0}: オープンしたカード 1 枚を手札に加えた", nums: [playerNo(seat)] })
    } else if (s.ask == A_GATE_BOTTOM) {
      val s2 = {
        ...withPlayer(s, seat, { ...me, deck: me.deck.concat(s.opened.select(c => c.id == id)) }),
        opened: s.opened.select(c => c.id != id)
      }
      if (s2.opened.length() == 0) say(endAsk(s2, P_USED), { text: "P{0}: 残りをデッキの下に戻した", nums: [playerNo(seat)] }) else s2
    } else s
  }

  // P_ASK で、選ぶのを終えた
  pure def pickDone(s: State): State =
    if (s.ask == A_KEISHO) endAsk(s, P_COST)
    else if (s.ask == A_STORM)
      say(endAsk(withPlayer(s, 1 - s.askSeat, destroyMany(s.players[1 - s.askSeat], s.picked)), P_USED),
          { text: "P{0}: 相手のスピリット {1} 体を破壊", nums: [playerNo(s.askSeat), s.picked.length()] })
    else if (s.ask == A_GATE_PICK) gateRest(s)
    else s

  // P_ASK で、行う (yes) / 行わない を選んだ
  pure def answer(s: State, yes: bool): State =
    if (s.ask == A_MULLIGAN)
      mulliganNext(if (yes) say(redraw(s, s.askSeat), { text: "P{0}: 手札を引き直した", nums: [playerNo(s.askSeat)] })
                   else say(s, { text: "P{0}: 手札を引き直さない", nums: [playerNo(s.askSeat)] }))
    else if (s.ask == A_AWAKE) { ...toFlash1(endAsk(if (yes) useAwake(s) else s, P_FLASH1)), askUnit: -1 }
    else if (s.ask == A_RITENIA) {
      val p = s.players[s.askSeat]
      val s2 = if (yes)
                 say(withPlayer(s, s.askSeat, {
                       ...p, trashCores: p.trashCores - 1,
                       units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == s.askUnit) { ...u, cores: u.cores + 1 } else u))
                     }),
                     { text: "P{0}: 『エンドステップ』 トラッシュのコア 1 個をスピリットに置いた", nums: [playerNo(s.askSeat)] })
               else s
      { ...endAsk(s2, P_END_FX), askUnit: -1 }
    } else s

  // 選択肢 c を選んだ直後の局面 (選ばずに進む所は、まだ進めていない)
  pure def applyChoice(s: State, c: Choice): State = match c {
    | Play(id) => startUse(s, s.turn, id, -1)
    | Use(r) => {
        val seat = if (s.phase == P_FLASH1 or s.phase == P_FLASH2) s.flashSeat else s.turn
        if (r.soul) startSoulUse(s, seat, r.id, r.eff) else startUse(s, seat, r.id, r.eff)
      }
    | EndStep =>
        // [bs] MAIN → [第 1 ターンを除く] ATTACK → [第 1 ターンを除く] MAIN → END ([S 7-7-2、7-8-2] も同じ)
        // メインステップを終える時に、コアの移動・交換の記録を戻す
        if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }
        else if (s.phase == P_ATTACK) { ...s, phase: P_MAIN2 }
        else { ...s, movedUp: false, swapped: false, phase: P_END }
    | Attack(id) => declareAttack(s, id)
    | PassFlash =>
        if (s.phase == P_FLASH1) {
          // [bs] ATTACK_FLASH: 2 回続けてパスするまで loop。終えたら BLOCK 宣言へ [S 8-1-2-1]
          if (s.passes >= 1) { ...s, passes: 0, phase: P_BLOCK }
          else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }
        } else {
          // [bs] BLOCK_FLASH: 両方パスするまで loop (相手のフラッシュ宣言 → 自分のフラッシュ宣言 の 1 巡)。
          // 相手 (アタックされている側) がパスし、続けて自分 (ターンを進めている席) もパスした巡で終え、バトルの解決へ。
          // 相手が使って自分がパスした巡では終わらず、次の巡の相手から続ける
          if (s.flashSeat != s.turn) { ...s, passes: 1, flashSeat: s.turn }
          else if (s.passes >= 1) { ...s, passes: 0, phase: P_RESOLVE }
          else { ...s, passes: 0, flashSeat: 1 - s.turn }
        }
    | BlockWith(id) => declareBlock(s, id)
    // ブロックを宣言しなかった場合、BLOCK_FLASH タイミングを行わずバトルの解決へ進む [bs、S 8-1-3-1]
    | TakeLife => { ...s, phase: P_RESOLVE }
    | CoreReserve(n) => {
        val p = s.players[s.user]
        moved(s, { ...p, reserve: p.reserve - n }, n, false)
      }
    | SoulReserve => {
        val p = s.players[s.user]
        moved(s, { ...p, reserveSoul: false }, 0, true)
      }
    | CoreCard(r) => takeCard(s, r.id, r.n, false)
    | SoulCard(id) => takeCard(s, id, 0, true)
    | PutDone => putDone(s)
    | MoveDown(id) => moveDownCore(s, id, false)
    | MoveDownSoul(id) => moveDownCore(s, id, true)
    | MoveUp(id) => moveUpCore(s, id, false)
    | MoveUpSoul(id) => moveUpCore(s, id, true)
    | Swap(id) => swapSoul(s, id)
    | Pick(id) => pickChoice(s, id)
    | PickDone => pickDone(s)
    | Yes => answer(s, true)
    | No => answer(s, false)
  }

  // 選ばずに進む所を 1 つ進める。done は「誰かが選ぶ所、または終了」に着いたか。
  // 選べるものが 1 つしか無い所も選ばずに進める (メインステップを除く。先頭の注記の「AI が決めた点」)
  pure def auto1(s: State): { s: State, done: bool } =
    if (s.phase == P_OVER or s.phase == P_MAIN1 or s.phase == P_MAIN2) { s: s, done: true }
    else if (s.phase == P_START) { s: startStep(s), done: false }
    else if (s.phase == P_CORE) { s: coreStep(s), done: false }
    else if (s.phase == P_DRAW) { s: drawStep(s), done: false }
    else if (s.phase == P_REFRESH) { s: refreshStep(s), done: false }
    else if (s.phase == P_END) { s: endStep(s), done: false }
    else if (s.phase == P_END_FX) { s: endFxStep(s), done: false }
    else if (s.phase == P_TURN_END) { s: turnEndStep(s), done: false }
    else if (s.phase == P_COST) { s: costStep(s), done: false }
    else if (s.phase == P_PAID) { s: paidStep(s), done: false }
    else if (s.phase == P_EFFECT) { s: effectStep(s), done: false }
    else if (s.phase == P_SUMMONED) { s: summonedStep(s), done: false }
    else if (s.phase == P_USED) { s: usedStep(s), done: false }
    else if (s.phase == P_ATTACKED) { s: attackedStep(s), done: false }
    else if (s.phase == P_BLOCKED) { s: blockedStep(s), done: false }
    else if (s.phase == P_RESOLVE) { s: resolveStep(s), done: false }
    else if (s.phase == P_BATTLE_END) { s: battleEndStep(s), done: false }
    else {
      val cs = choices(s)
      if (cs.length() == 1) { s: applyChoice(s, cs[0]), done: false } else { s: s, done: true }
    }

  // 続けて進める回数の上限。足りているかは、inv の「誰かが選ぶ所まで進んでいる」が確認する
  // (フラッシュで使ったマジックの支払いから、効果・パス・ブロック・解決・バトル終了・ステップの終わりまで続く時が長い)
  pure val MAX_AUTO = 48

  // 誰かが選ぶ所 (または終了) まで進める
  pure def advance(s0: State): State =
    range(0, MAX_AUTO).foldl({ s: s0, done: false }, (acc, _) => if (acc.done) acc else auto1(acc.s)).s

  // [bs] 初期状態: デッキから 4 枚ドロー、ライフのコア 5 個、リザーブのコア 4 個 (うち 1 個はソウルコア)
  pure def newPlayer(cards: List[DeckCard]): Player = {
    deck: cards.slice(OPENING_HAND, cards.length()), hand: cards.slice(0, OPENING_HAND), units: [], trash: [], removed: [],
    life: LIFE, reserve: RESERVE_CORES, reserveSoul: true, trashCores: 0, trashSoul: false, effects: [], fromVoid: 0,
    fresh: 0, lifeLost: false, awake: false, zeku: false
  }

  // 最初の局面: それぞれのデッキを並べ替え [bs、S 6-2-1-2]、先攻を seed から決め [bs]、先攻がマリガンを選ぶ所から始める [bs、S 6-2-1-6]
  pure def initial(seed: int): State = {
    val d0 = shuffle(deckCards(0), normSeed(seed))
    val d1 = shuffle(deckCards(1), d0.rng)
    val r = nextRng(d1.rng)
    val first = rngBelow(r, 2)
    advance({
      players: [newPlayer(d0.out), newPlayer(d1.out)],
      first: first, turn: first, turnNo: 1, phase: P_ASK, rng: r,
      user: -1, pending: [], useEff: -1, exList: [], vanRed: false,
      payLeft: 0, placed: 0, placedSoul: false, back: P_MAIN1,
      ask: A_MULLIGAN, askSeat: first, askN: 0, askUnit: -1, picked: [], opened: [], openFresh: false, scan: 0,
      movedUp: false, swapped: false,
      attacker: -1, blocker: -1, flashSeat: -1, passes: 0, winner: -1,
      notes: [{ text: "先攻は P{0}", nums: [playerNo(first)] }]
    })
  }

  // 選ぶ直前の局面にする: 出来事を空にし、選ぶ席が持っている手札と、オープンしているカードを「見た」ことにする
  pure def seen(s: State): State = {
    val a = actor(s)
    val s1 = { ...s, notes: [], openFresh: false }
    if (a < 0) s1 else withPlayer(s1, a, { ...s1.players[a], fresh: 0 })
  }

  // 選択肢 c を選んだ次の局面 (次に誰かが選ぶ所まで進めた結果)
  pure def nextState(s: State, c: Choice): State = advance(applyChoice(seen(s), c))

  // ---- 先読み用 ----
  // 席 seat から見えない部分を、seed から決まる順に並べ直した局面。
  // 自分のデッキの並びと、相手の手札 + デッキ (どちらにあるかが seat に分からないので、合わせて並べ直してから同じ枚数に分け直す)。
  // マリガンの並べ替えに使う乱数の状態も変える
  pure def determinize(s: State, seat: int, seed: int): State = {
    val opp = 1 - seat
    val me = s.players[seat]
    val op = s.players[opp]
    val mine = shuffle(me.deck, normSeed(seed))
    val pool = shuffle(op.hand.concat(op.deck), mine.rng)
    val n = op.hand.length()
    {
      ...s,
      rng: pool.rng,
      players: s.players.replaceAt(seat, { ...me, deck: mine.out })
        .replaceAt(opp, { ...op, hand: pool.out.slice(0, n), deck: pool.out.slice(n, pool.out.length()) })
    }
  }

  // ---- 評価値の入力 (席 seat から見える情報だけ) ----
  // 置き場: 0 自分の手札 / 1 自分のフィールド / 2 相手のフィールド /
  //         3 使っている途中のカード (エンドステップの効果で選んでいる間は、そのスピリット) / 4 オープンしているカード /
  //         5 自分のトラッシュ / 6 相手のトラッシュ / 7 自分の除外エリア / 8 相手の除外エリア /
  //         9 アタックしているスピリット / 10 ブロックしているスピリット (9 と 10 のカードは、フィールド (1 か 2) にも入る) /
  //         11 自分に続いている効果 / 12 相手に続いている効果
  pure val ZONES = 13
  // カード以外の数値の個数 (encode の globals の個数)
  pure val GLOBALS = 75
  pure val encodeShape: { zones: int, cats: List[int], sets: List[int], nums: int, globals: int } = {
    val t = tokenShape(vocab)
    { zones: ZONES, cats: t.cats, sets: t.sets, nums: t.nums, globals: GLOBALS }
  }

  // フィールドのカードの Token を、種類と Lv ごとに作っておく ([種類の番号 - 1][Lv] の位置。そのカードに無い Lv の所は使わない)。
  // その Lv の Lv コストちょうどのコアを乗せた状態で作る
  pure val levelTokens: List[List[Token]] =
    entries.foldl([], (acc, e) => {
      val kind = acc.length() + 1
      acc.append(range(0, MAX_LV + 1).foldl([], (row, lv) => {
        val need = e.card.face.levels.foldl(0, (m, l) => if (l.lv == lv) l.cost else m)
        row.append(fieldToken(0, kind, {
          card: e.card, cores: need, soul: false, display: Refreshed, faceUp: true, backSide: false, braves: []
        }, vocab))
      }))
    })

  // フィールドのカード u の Token。bs/card.qnt の fieldToken の内容 (inv の stateOk が確認する) を、上の表から作る。
  // Lv で決まらないのは 表示形式 (cats の 2 番目)・コアの数・ソウルコア (nums の後ろから 6 番目と 5 番目)。
  // 現在の BP (nums の後ろから 3 番目) は、BP を増やす効果を足した数 (unitBp) にする
  pure def unitToken(s: State, zone: int, u: Unit): Token = {
    val t = levelTokens[u.card.kind - 1][unitLevel(u)]
    {
      zone: zone,
      cats: t.cats.replaceAt(1, if (u.tired) displayIndex(Exhausted) else displayIndex(Refreshed)),
      sets: t.sets,
      nums: t.nums.slice(0, NUM_COUNT - 6)
        .concat([u.cores, bit(u.soul), t.nums[NUM_COUNT - 4], unitBp(s, u)])
        .concat(t.nums.slice(NUM_COUNT - 2, NUM_COUNT))
    }
  }

  // [bs] EFFECTS の効果 1 つずつの Token (zone は置き場の番号): 指定したスピリットの Token の「現在の BP」の所を、その効果の BP+N の N にしたもの
  pure def effectTokens(s: State, zone: int, p: Player): List[Token] =
    p.effects.foldl([], (acc, e) => findUnit(p, e.unit).foldl(acc, (a, u) => {
      val t = unitToken(s, zone, u)
      a.append({ ...t, nums: t.nums.replaceAt(NUM_COUNT - 3, e.bp) })
    }))

  // フィールドのカード u を、bs/card.qnt の FieldCard の形にしたもの (確認用)
  pure def asFieldCard(u: Unit): FieldCard = {
    card: cardOf(u.card.kind), cores: u.cores, soul: u.soul, display: if (u.tired) Exhausted else Refreshed,
    faceUp: true, backSide: false, braves: []
  }

  // 内容を伏せたカードの Token (自分の手札、オープンしているカード)
  pure val hiddenHand: Token = hiddenToken(0)
  pure val hiddenOpen: Token = hiddenToken(4)

  // トラッシュにある、EX シンボルを持つカードの枚数 (《継召》で除外できるカードの目安)
  pure def exInTrash(p: Player): int = p.trash.select(x => info(x).exColors.length() > 0).length()

  // 複数のスピリットを 1 体ずつ指定する効果 (A_STORM、A_LEON) の途中は、指定し終えたスピリットを破壊した後の形にして入力にする。
  // 指定したスピリットは選び終えた時に必ず破壊されるので、先の進み方は同じ。こうすると、どれを指定したかが評価値に出る
  pure def settled(s: State): State =
    if (s.ask == A_STORM or s.ask == A_LEON)
      { ...s, players: s.players.foldl([], (acc, p) => acc.append(destroyMany(p, s.picked))) }
    else s

  // globals の並び (me は seat、op は相手):
  //   ライフ (me, op) / デッキの枚数 (me, op) / 手札の枚数 (me, op) / リザーブのコア (me, op) / リザーブにソウルコアがあるか (me, op) /
  //   トラッシュのコア (me, op) / トラッシュにソウルコアがあるか (me, op) / トラッシュのカードの枚数 (me, op) /
  //   フィールドのコアの合計 (me, op) / トラッシュの EX シンボルを持つカードの枚数 (me, op) / 除外したカードの枚数 (me, op) /
  //   このターンにライフが減ったか (me, op) / 【ソウル覚醒】を使ったか (me, op) / ゼクーガのバトル終了時の効果を使ったか (me, op) /
  //   ターンの番号 / 自分のターンか / 自分が選ぶ番か / 自分が先攻か /
  //   位置が P_MAIN1 / P_ATTACK / P_MAIN2 / P_PAY / P_PLACE / P_FLASH1 / P_BLOCK / P_FLASH2 / P_ASK か (9 個) /
  //   ask が A_MULLIGAN 〜 A_RITENIA のそれぞれか (11 個) /
  //   自分がカードを使っている途中か / 相手が途中か / 残りの支払い / 乗せたコア / passes /
  //   使っている効果が [メイン] か / [フラッシュ] か / askN / 選び終えた数 / この継召で除外した枚数 /
  //   バトル中か / アタックしているスピリットの BP / そのシンボルの数 / ブロックされたか / ブロックしているスピリットの BP /
  //   伏せている自分の手札の枚数 / オープンしているカードの枚数 /
  //   このメインステップで、コアを乗せる移動をしたか / ソウルコアとコアを交換したか /
  //   使っているカードは、1 回目のメインステップで使ったものか / 2 回目のメインステップか /
  //   支払いで疲労状態の赤のスピリットが消滅したか (ブレイククロー) / この継召で除外した、紅雲・煉翼を持つカードの EX シンボルの数 (リテニア)
  // tokens: 自分の手札 (末尾の fresh 枚は伏せる) / 自分のフィールド / 相手のフィールド /
  //         使っている途中のカード (A_RITENIA の間は、コアを置くかを選んでいるスピリット) /
  //         オープンしているカード (openFresh の間は伏せる) / トラッシュ (自分、相手) / 除外エリア (自分、相手) /
  //         アタックしているスピリット / ブロックしているスピリット / 続いている効果 (自分、相手)
  pure def encode(s0: State, seat: int): Encoding = {
    val s = settled(s0)
    val opp = 1 - seat
    val me = s.players[seat]
    val op = s.players[opp]
    val shown = me.hand.length() - me.fresh
    val t0 = range(0, me.hand.length()).foldl([], (acc, i) =>
      acc.append(if (i < shown) deckCardToken(0, me.hand[i]) else hiddenHand))
    val t1 = me.units.foldl(t0, (acc, u) => acc.append(unitToken(s, 1, u)))
    val t2 = op.units.foldl(t1, (acc, u) => acc.append(unitToken(s, 2, u)))
    val asked = if (s.ask == A_RITENIA) findUnit(s.players[s.askSeat], s.askUnit) else []
    val t3 = asked.foldl(s.pending.foldl(t2, (acc, c) => acc.append(deckCardToken(3, c))), (acc, u) => acc.append(unitToken(s, 3, u)))
    val t4 = s.opened.foldl(t3, (acc, c) => acc.append(if (s.openFresh) hiddenOpen else deckCardToken(4, c)))
    val t5 = me.trash.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))
    val t6 = op.trash.foldl(t5, (acc, c) => acc.append(deckCardToken(6, c)))
    val t7 = me.removed.foldl(t6, (acc, c) => acc.append(deckCardToken(7, c)))
    val t8 = op.removed.foldl(t7, (acc, c) => acc.append(deckCardToken(8, c)))
    val atk = findUnit(s.players[s.turn], s.attacker)
    val blk = findUnit(s.players[1 - s.turn], s.blocker)
    val t9 = atk.foldl(t8, (acc, u) => acc.append(unitToken(s, 9, u)))
    val t10 = blk.foldl(t9, (acc, u) => acc.append(unitToken(s, 10, u)))
    {
      globals: [
        me.life, op.life, me.deck.length(), op.deck.length(), me.hand.length(), op.hand.length(),
        me.reserve, op.reserve, bit(me.reserveSoul), bit(op.reserveSoul),
        me.trashCores, op.trashCores, bit(me.trashSoul), bit(op.trashSoul),
        me.trash.length(), op.trash.length(), fieldCores(me), fieldCores(op),
        exInTrash(me), exInTrash(op), me.removed.length(), op.removed.length(),
        bit(me.lifeLost), bit(op.lifeLost), bit(me.awake), bit(op.awake), bit(me.zeku), bit(op.zeku),
        s.turnNo, bit(s.turn == seat), bit(actor(s) == seat), bit(s.first == seat),
        bit(s.phase == P_MAIN1), bit(s.phase == P_ATTACK), bit(s.phase == P_MAIN2), bit(s.phase == P_PAY),
        bit(s.phase == P_PLACE), bit(s.phase == P_FLASH1), bit(s.phase == P_BLOCK), bit(s.phase == P_FLASH2),
        bit(s.phase == P_ASK)
      ].concat(range(1, ASK_COUNT + 1).foldl([], (acc, a) => acc.append(bit(s.ask == a)))).concat([
        bit(s.user == seat), bit(s.user == opp), s.payLeft, s.placed + bit(s.placedSoul), s.passes,
        bit(s.useEff == 0), bit(s.useEff == 1), s.askN, s.picked.length(), s.exList.length(),
        bit(s.attacker >= 0), atk.foldl(0, (a, u) => unitBp(s, u)), atk.foldl(0, (a, u) => info(u.card).symbols),
        bit(s.blocker >= 0), blk.foldl(0, (a, u) => unitBp(s, u)),
        me.fresh, s.opened.length(),
        bit(s.movedUp), bit(s.swapped),
        bit(s.user >= 0 and s.back == P_MAIN1), bit(s.user >= 0 and s.back == P_MAIN2),
        bit(s.vanRed), kumoRenEx(s.exList)
      ]),
      tokens: t10.concat(effectTokens(s, 11, me)).concat(effectTokens(s, 12, op))
    }
  }

  // ---- 画面表示 ----
  // フィールドのカード 1 枚の表示
  pure def unitItem(s: State, u: Unit): Item = {
    val f = faceOf(u.card)
    val up = effectBp(s, u.card.id)
    {
      id: u.card.id, face: true, label: txt(f.name),
      detail: { text: if (up > 0) "コスト {0} / コア {1} / Lv{2} / BP {3} (うち {4} はこのターン中)" else "コスト {0} / コア {1} / Lv{2} / BP {3}",
                nums: [f.cost, unitCores(u), unitLevel(u), unitBp(s, u), up] },
      tags: (if (u.tired) ["疲労"] else []).concat(if (u.soul) ["ソウルコア"] else [])
        .concat(if (u.card.id == s.attacker) ["アタック中"] else [])
        .concat(if (u.card.id == s.blocker) ["ブロック中"] else [])
        .concat(if ((s.ask == A_STORM or s.ask == A_LEON) and s.picked.select(x => x == u.card.id).length() > 0) ["指定済み"] else [])
    }
  }

  // 使っている途中のカードの印: 使ったステップと、マジックの使う効果
  pure def useTags(s: State): List[str] =
    [if (s.back == P_MAIN1) "メイン" else if (s.back == P_MAIN2) "メイン 2 回目" else if (s.back == P_FLASH1) "ブロック前" else "ブロック後"]
      .concat(if (s.useEff == 0) ["[メイン]"] else if (s.useEff == 1) ["[フラッシュ]"] else [])

  // [bs] EFFECTS の効果 1 つの表示: 発揮したカードの名前、BP+N、期限、指定したスピリットの名前。
  // カードそのものは別の置き場 (トラッシュなど) にも出ているので、カードを区別する番号は付けない (-1)
  pure def effectItem(p: Player, e: Lasting): Item = {
    id: -1, face: true, label: txt(faceOf(e.card).name), detail: { text: "BP+{0}", nums: [e.bp] },
    tags: ["このターン中", "指定したスピリット:"].concat(findUnit(p, e.unit).foldl([], (acc, u) => acc.append(faceOf(u.card).name)))
  }

  // 席 seat の側の表示。手札は、席 viewer が持ち主でなければ裏向き。
  // 置き場の並び: フィールド / 手札 / 使っているカード / トラッシュ / 除外 / オープン / 続いている効果
  pure def sideView(s: State, seat: int, viewer: int): Side = {
    val p = s.players[seat]
    {
      name: if (seat == 0) (if (s.first == 0) "P1 (先攻)" else "P1 (後攻)")
            else (if (s.first == 1) "P2 (先攻)" else "P2 (後攻)"),
      counters: [
        { name: "ライフ", value: p.life },
        { name: "リザーブ", value: p.reserve },
        { name: "リザーブのソウルコア", value: bit(p.reserveSoul) },
        { name: "トラッシュのコア", value: p.trashCores },
        { name: "トラッシュのソウルコア", value: bit(p.trashSoul) },
        { name: "デッキ", value: p.deck.length() },
        { name: "手札", value: p.hand.length() }
      ]
        // ターンごとの記録は、ある時だけ出す (盤面だけで状況が分かるように。経過を見なくてよい)
        .concat(if (p.lifeLost) [{ name: "このターンにライフ減少", value: 1 }] else [])
        .concat(if (p.awake) [{ name: "【ソウル覚醒】使用済み", value: 1 }] else [])
        .concat(if (p.zeku) [{ name: "煉凰ゼクーガの終了時の効果 使用済み", value: 1 }] else [])
        .concat(if (s.turn == seat and s.movedUp) [{ name: "コアを乗せる移動をした", value: 1 }] else [])
        .concat(if (s.turn == seat and s.swapped) [{ name: "ソウルコアを交換した", value: 1 }] else []),
      zones: [
        { name: "フィールド", items: p.units.foldl([], (acc, u) => acc.append(unitItem(s, u))) },
        { name: "手札", items: p.hand.foldl([], (acc, c) => acc.append(if (seat == viewer) cardItem(c, []) else backItem)) },
        { name: "使っているカード",
          items: if (s.user == seat) s.pending.foldl([], (acc, c) => acc.append(cardItem(c, useTags(s)))) else [] },
        { name: "トラッシュ", items: p.trash.foldl([], (acc, c) => acc.append(cardItem(c, []))) },
        { name: "除外", items: p.removed.foldl([], (acc, c) => acc.append(cardItem(c, []))) },
        { name: "オープン",
          items: if (s.user == seat) s.opened.foldl([], (acc, c) => acc.append(cardItem(c, []))) else [] },
        { name: "続いている効果", items: p.effects.foldl([], (acc, e) => acc.append(effectItem(p, e))) }
      ]
    }
  }

  // P_ASK の時の、今の状況の文
  pure def askMessage(s: State): Text =
    if (s.ask == A_MULLIGAN) { text: "P{0} が、最初の手札を引き直すかを選ぶ", nums: [playerNo(s.askSeat)] }
    else if (s.ask == A_KEISHO)
      { text: "ターン {0}: P{1} が《継召》で除外するカードを選ぶ (今 {2} 枚)", nums: [s.turnNo, playerNo(s.askSeat), s.exList.length()] }
    else if (s.ask == A_BPUP)
      { text: "ターン {0}: P{1} が、BP+{2} する自分のスピリットを指定する", nums: [s.turnNo, playerNo(s.askSeat), s.askN] }
    else if (s.ask == A_DESTROY)
      { text: "ターン {0}: P{1} が、破壊する BP {2} 以下の相手のスピリットを指定する", nums: [s.turnNo, playerNo(s.askSeat), s.askN] }
    else if (s.ask == A_STORM)
      { text: "ターン {0}: P{1} が、破壊する相手のスピリットを指定する (BP 合計 {2} まで、3 体まで。今 {3} 体)",
        nums: [s.turnNo, playerNo(s.askSeat), s.askN, s.picked.length()] }
    else if (s.ask == A_LEON)
      { text: "ターン {0}: P{1} が、破壊する BP {2} 以下のスピリット 5 体を指定する (今 {3} 体)",
        nums: [s.turnNo, playerNo(s.askSeat), s.askN, s.picked.length()] }
    else if (s.ask == A_TIRE)
      { text: "ターン {0}: P{1} が、疲労させる自分のスピリットを指定する", nums: [s.turnNo, playerNo(s.askSeat)] }
    else if (s.ask == A_GATE_PICK)
      { text: "ターン {0}: P{1} が、オープンした中から手札に加えるカードを選ぶ (2 枚まで。今 {2} 枚)",
        nums: [s.turnNo, playerNo(s.askSeat), s.picked.length()] }
    else if (s.ask == A_GATE_BOTTOM)
      { text: "ターン {0}: P{1} が、デッキの下に戻すカードを順に選ぶ (残り {2} 枚)", nums: [s.turnNo, playerNo(s.askSeat), s.opened.length()] }
    else if (s.ask == A_AWAKE) { text: "ターン {0}: P{1} が【ソウル覚醒】を使うかを選ぶ", nums: [s.turnNo, playerNo(s.askSeat)] }
    else if (s.ask == A_RITENIA)
      { text: "ターン {0}: P{1} が、トラッシュのコア 1 個をスピリットに置くかを選ぶ", nums: [s.turnNo, playerNo(s.askSeat)] }
    else txt("")

  // 今の状況の文
  pure def messageOf(s: State): Text =
    if (s.phase == P_OVER) { text: "P{0} の勝ち (ターン {1})", nums: [playerNo(s.winner), s.turnNo] }
    else if (s.phase == P_MAIN1) { text: "ターン {0} (P{1}): メインステップ", nums: [s.turnNo, playerNo(s.turn)] }
    else if (s.phase == P_ATTACK) { text: "ターン {0} (P{1}): アタックステップ", nums: [s.turnNo, playerNo(s.turn)] }
    else if (s.phase == P_MAIN2) { text: "ターン {0} (P{1}): メインステップ (2 回目)", nums: [s.turnNo, playerNo(s.turn)] }
    else if (s.phase == P_PAY) { text: "ターン {0}: P{1} がコストを支払う (残り {2})", nums: [s.turnNo, playerNo(s.user), s.payLeft] }
    else if (s.phase == P_PLACE)
      { text: "ターン {0}: P{1} が、置くカードに乗せるコアを選ぶ (今 {2} 個)", nums: [s.turnNo, playerNo(s.user), s.placed + bit(s.placedSoul)] }
    else if (s.phase == P_FLASH1)
      { text: "ターン {0}: フラッシュタイミング (ブロックの前)。P{1} の番", nums: [s.turnNo, playerNo(s.flashSeat)] }
    else if (s.phase == P_BLOCK) { text: "ターン {0}: P{1} がブロックするかを選ぶ", nums: [s.turnNo, playerNo(1 - s.turn)] }
    else if (s.phase == P_FLASH2)
      { text: "ターン {0}: フラッシュタイミング (ブロックの後)。P{1} の番", nums: [s.turnNo, playerNo(s.flashSeat)] }
    else if (s.phase == P_ASK) askMessage(s)
    else txt("")

  // sides は席の順に並べる (PC 同士の自動進行の表示は、席 1 の側を view(s, 1) から、それ以外を view(s, 0) から取る)
  pure def view(s: State, viewer: int): View = {
    title: "bs.md の STANDARD rule (評価専用)",
    message: messageOf(s),
    note: if (s.notes.length() == 0) txt("") else s.notes[s.notes.length() - 1],
    notes: s.notes,
    sides: [sideView(s, 0, viewer), sideView(s, 1, viewer)]
  }

  // P_ASK の選択肢の表示名
  pure def askLabel(s: State, c: Choice): Desc = match c {
    | Pick(id) =>
        if (s.ask == A_KEISHO) { label: txt("継召: トラッシュの {card} を除外"), item: id }
        else if (s.ask == A_BPUP) { label: { text: "指定: {card} を BP+{0}", nums: [s.askN] }, item: id }
        else if (s.ask == A_TIRE) { label: txt("指定: {card} を疲労させる"), item: id }
        else if (s.ask == A_GATE_PICK) { label: txt("手札に加える: {card}"), item: id }
        else if (s.ask == A_GATE_BOTTOM) { label: txt("デッキの下に戻す: {card}"), item: id }
        else {
          label: {
            text: "指定: {card} (BP {0}) を破壊",
            nums: [s.players[0].units.concat(s.players[1].units).select(u => u.card.id == id).foldl(0, (a, u) => unitBp(s, u))]
          },
          item: id
        }
    | PickDone =>
        if (s.ask == A_KEISHO)
          { label: { text: "継召: 除外はここまで (支払うコスト {0})",
                     nums: [s.pending.foldl(0, (a, x) => costWith(s.players[s.askSeat], x, s.exList))] }, item: -1 }
        else if (s.ask == A_GATE_PICK) { label: txt("手札に加えるのはここまで"), item: -1 }
        else { label: { text: "指定はここまで ({0} 体を破壊)", nums: [s.picked.length()] }, item: -1 }
    | Yes =>
        if (s.ask == A_MULLIGAN) { label: txt("手札を引き直す"), item: -1 }
        else if (s.ask == A_AWAKE) { label: txt("【ソウル覚醒】: ソウルコアを {card} に置いて回復させる"), item: s.askUnit }
        else { label: txt("トラッシュのコア 1 個を {card} に置く"), item: s.askUnit }
    | No =>
        if (s.ask == A_MULLIGAN) { label: txt("手札を引き直さない"), item: -1 }
        else if (s.ask == A_AWAKE) { label: txt("【ソウル覚醒】を使わない"), item: -1 }
        else { label: txt("コアを置かない"), item: -1 }
    | _ => { label: txt(""), item: -1 }
  }

  // 選択肢の表示名と、対応するカードの id (無ければ -1)。{card} は、配信の時にサーバーが item のカードの名前に置き換える
  pure def describe(s: State, c: Choice): Desc = match c {
    | Play(id) => {
        val p = s.players[s.turn]
        val cs = p.hand.select(x => x.id == id)
        val keisho = cs.foldl(false, (a, x) => keishoCands(p, x, []).length() > 0)
        val nexus = cs.foldl(false, (a, x) => info(x).nexus)
        {
          label: {
            text: if (nexus) "配置: {card} (支払うコスト {0})"
                  else if (keisho) "召喚: {card} (継召の前のコスト {0})"
                  else "召喚: {card} (支払うコスト {0})",
            nums: [cs.foldl(0, (a, x) => costWith(p, x, []))]
          },
          item: id
        }
      }
    | Use(r) => {
        val p = s.players[if (s.phase == P_FLASH1 or s.phase == P_FLASH2) s.flashSeat else s.turn]
        val cs = p.hand.select(x => x.id == r.id)
        val keisho = cs.foldl(false, (a, x) => keishoCands(p, x, []).length() > 0)
        {
          label: {
            text: if (r.soul) (if (r.eff == 0) "使用 [メイン]: {card} (ソウルマジック。ソウルコア 1 個)"
                               else "使用 [フラッシュ]: {card} (ソウルマジック。ソウルコア 1 個)")
                  else if (keisho) (if (r.eff == 0) "使用 [メイン]: {card} (継召の前のコスト {0})"
                                    else "使用 [フラッシュ]: {card} (継召の前のコスト {0})")
                  else (if (r.eff == 0) "使用 [メイン]: {card} (支払うコスト {0})"
                        else "使用 [フラッシュ]: {card} (支払うコスト {0})"),
            nums: [cs.foldl(0, (a, x) => costWith(p, x, []))]
          },
          item: r.id
        }
      }
    | EndStep =>
        if (s.phase == P_MAIN1) { label: txt("メインステップを終える"), item: -1 }
        else if (s.phase == P_ATTACK) { label: txt("アタックステップを終える"), item: -1 }
        else { label: txt("メインステップ (2 回目) を終える"), item: -1 }
    | Attack(id) => {
        // 表示する BP は、アタックしている間の数 (『アタック中』の BP+ を含む)
        label: { text: "アタック: {card} (BP {0})",
                 nums: [findUnit(s.players[s.turn], id).foldl(0, (a, u) => unitBp({ ...s, attacker: id }, u))] },
        item: id
      }
    | PassFlash => { label: txt("フラッシュ: パス"), item: -1 }
    | BlockWith(id) => {
        label: { text: "ブロック: {card} (BP {0})", nums: [findUnit(s.players[1 - s.turn], id).foldl(0, (a, u) => unitBp(s, u))] },
        item: id
      }
    | TakeLife => { label: txt("ブロックしない"), item: -1 }
    | CoreReserve(n) => {
        label: { text: if (s.phase == P_PAY) "支払い: リザーブのコア {0} 個" else "乗せる: リザーブのコア {0} 個", nums: [n] },
        item: -1
      }
    | SoulReserve =>
        { label: txt(if (s.phase == P_PAY) "支払い: リザーブのソウルコア" else "乗せる: リザーブのソウルコア"), item: -1 }
    | CoreCard(r) => {
        label: { text: if (s.phase == P_PAY) "支払い: {card} の上のコア {0} 個" else "乗せる: {card} の上のコア {0} 個", nums: [r.n] },
        item: r.id
      }
    | SoulCard(id) =>
        { label: txt(if (s.phase == P_PAY) "支払い: {card} の上のソウルコア" else "乗せる: {card} の上のソウルコア"), item: id }
    | PutDone => { label: txt("乗せるコアはここまで"), item: -1 }
    | MoveDown(id) => { label: txt("移動: {card} の上のコア 1 個をリザーブへ"), item: id }
    | MoveDownSoul(id) => { label: txt("移動: {card} の上のソウルコアをリザーブへ"), item: id }
    | MoveUp(id) => { label: txt("移動: リザーブのコア 1 個を {card} へ"), item: id }
    | MoveUpSoul(id) => { label: txt("移動: リザーブのソウルコアを {card} へ"), item: id }
    | Swap(id) =>
        // リザーブのコアと入れ替える時は、ソウルコアが乗っているカードを示す
        if (id < 0) { label: txt("交換: {card} の上のソウルコアと、リザーブのコア 1 個"),
                      item: s.players[s.turn].units.select(u => u.soul).foldl(-1, (a, u) => u.card.id) }
        else { label: txt("交換: ソウルコアと、{card} の上のコア 1 個"), item: id }
    | _ => askLabel(s, c)
  }

  // ---- この進行で常に成り立つ条件 (確認用) ----
  // 席 seat のターンが始まった回数 (今のターンを含む)
  pure def turnsOf(s: State, seat: int): int = if (seat == s.first) (s.turnNo + 1) / 2 else s.turnNo / 2

  // カードを使っている途中に出る P_ASK か (A_KEISHO 〜 A_GATE_BOTTOM)
  pure def isUseAsk(a: int): bool = a >= A_KEISHO and a <= A_GATE_BOTTOM

  pure def playerOk(s: State, seat: int): bool = {
    val p = s.players[seat]
    val using = if (s.user == seat) s.pending.concat(s.opened) else []
    val onField = p.units.foldl([], (acc, u) => acc.append(u.card))
    and {
      // カードは、デッキ・手札・フィールド・トラッシュ・除外・使っている途中・オープン のどこかに 1 枚ずつある
      sameCards(p.deck.concat(p.hand).concat(onField).concat(p.trash).concat(p.removed).concat(using), seat),
      // コアの数は、最初の ライフ 5 + リザーブ 3 と、ボイドから置いた数の合計
      p.life + p.reserve + p.trashCores + p.units.foldl(0, (a, u) => a + u.cores) + (if (s.user == seat) s.placed else 0)
        == LIFE + RESERVE_CORES + p.fromVoid,
      // ソウルコアは 1 個 [S 5-7-3]
      bit(p.reserveSoul) + bit(p.trashSoul) + p.units.foldl(0, (a, u) => a + bit(u.soul))
        + bit(s.user == seat and s.placedSoul) == 1,
      p.life >= 0, p.reserve >= 0, p.trashCores >= 0, p.life <= LIFE,
      // 伏せる手札の枚数は、手札の枚数まで
      p.fresh >= 0, p.fresh <= p.hand.length(),
      // 除外したカードは、EX シンボルを持つ
      p.removed.foldl(true, (ok, c) => ok and info(c).exColors.length() > 0),
      // フィールドのカードは、最低の Lv コスト以上のコアを持つ
      p.units.foldl(true, (ok, u) => ok and u.cores >= 0 and unitCores(u) >= info(u.card).lv1),
      // 続いている効果: 指定したスピリットはフィールドにいる [S 4-1-4]。発揮したカードは、トラッシュか除外エリアにある
      p.effects.foldl(true, (ok, e) => ok and e.bp > 0 and findUnit(p, e.unit).length() == 1
                                        and p.trash.concat(p.removed).select(c => c == e.card).length() == 1),
      // フィールドのカードの Token は、bs/card.qnt の fieldToken の現在の BP を unitBp に替えたものと同じ
      p.units.foldl(true, (ok, u) => {
        val t = fieldToken(1, u.card.kind, asFieldCard(u), vocab)
        ok and unitToken(s, 1, u) == { ...t, nums: t.nums.replaceAt(NUM_COUNT - 3, unitBp(s, u)) }
      }),
      // 終了していなければ: ボイドから置いたコアは、ターンの回数で決まる (ターン 1 はコアステップなし)
      (s.phase != P_OVER) implies (p.fromVoid == turnsOf(s, seat) - (if (seat == s.first) 1 else 0)),
    }
  }

  pure def stateOk(s: State): bool = and {
    s.players.length() == 2,
    playerOk(s, 0),
    playerOk(s, 1),
    s.turn == 0 or s.turn == 1,
    s.first == 0 or s.first == 1,
    s.turnNo >= 1,
    // カードを使っている途中なのは、支払い・乗せるコア・使っている途中の P_ASK の間だけ
    (s.user >= 0) iff (s.phase == P_PAY or s.phase == P_PLACE or (s.phase == P_ASK and isUseAsk(s.ask))),
    s.pending.length() <= 1,
    (s.pending.length() == 1) implies (s.user >= 0),
    (s.phase == P_PAY or s.phase == P_PLACE) implies (s.pending.length() == 1),
    (s.user < 0) implies (s.useEff == -1 and s.exList.length() == 0 and s.opened.length() == 0 and not(s.vanRed)),
    s.payLeft >= 0,
    s.placed >= 0,
    (s.phase == P_PAY) implies (s.payLeft > 0),
    // P_ASK の時だけ、選ぶ内容と選ぶ席がある
    (s.phase == P_ASK) iff (s.ask != A_NONE),
    (s.ask != A_NONE) iff (s.askSeat == 0 or s.askSeat == 1),
    (s.ask == A_NONE) implies (s.askSeat == -1 and s.picked.length() == 0 and s.askN == 0),
    s.ask >= A_NONE, s.ask <= ASK_COUNT,
    s.picked.length() <= 5,
    (s.opened.length() > 0) implies (s.ask == A_GATE_PICK or s.ask == A_GATE_BOTTOM),
    // 『エンドステップ』の効果で選ぶ時には、「このターン中」の効果は終わっている [S 7-9-1-1]
    (s.ask == A_RITENIA) implies (s.players[0].effects == [] and s.players[1].effects == []),
    // マリガンは最初のターンが始まる前だけ
    (s.ask == A_MULLIGAN) implies (s.turnNo == 1 and s.players[s.first].fromVoid == 0),
    // [bs] ターン 1 には ATTACK と 2 回目の MAIN が無い
    (s.turnNo == 1) implies (s.attacker < 0 and s.phase != P_ATTACK and s.phase != P_MAIN2 and s.phase != P_FLASH1
                               and s.phase != P_BLOCK and s.phase != P_FLASH2),
    // コアの移動・交換の記録が残るのは、メインステップと、そこでカードを使っている途中だけ
    (s.movedUp or s.swapped) implies (s.phase == P_MAIN1 or s.phase == P_MAIN2
                                        or (s.user >= 0 and (s.back == P_MAIN1 or s.back == P_MAIN2))),
    // アタックしているスピリットがあるのは、バトルの間だけ
    (s.attacker >= 0) iff (s.phase == P_FLASH1 or s.phase == P_BLOCK or s.phase == P_FLASH2
                             or (s.user >= 0 and (s.back == P_FLASH1 or s.back == P_FLASH2))
                             or s.ask == A_AWAKE),
    (s.blocker >= 0) implies (s.attacker >= 0),
    // 終了するのは勝敗が付いた時だけ。負けた席は、ライフが 0 か、デッキが 0 枚
    (s.phase == P_OVER) iff (s.winner >= 0),
    (s.winner >= 0) implies (s.players[1 - s.winner].life == 0 or s.players[1 - s.winner].deck.length() == 0),
    // 誰かが選ぶ所 (または終了) まで進んでいる
    auto1(s).done,
    // 選べるものが 1 つだけの局面は、メインステップだけ
    (choices(s).length() == 1) implies (s.phase == P_MAIN1 or s.phase == P_MAIN2),
    // 相手の手札は裏向きでしか見えない
    allHidden(view(s, 0).sides[1].zones[1].items),
    allHidden(view(s, 1).sides[0].zones[1].items),
  }

  // ================= 確認用 (不変条件の確認と、サーバー側の評価器との突き合わせ。mise run bscheck) =================
  // quint compile は init のあるモジュールを求めるので、init と step は消さない

  type Obs = {
    actor: int, winner: int, encs: List[Encoding], views: List[View], descs: List[Desc], dets: List[State]
  }

  pure def observe(s: State): Obs = {
    actor: actor(s),
    winner: winner(s),
    encs: [encode(s, 0), encode(s, 1)],
    views: [view(s, 0), view(s, 1)],
    descs: choices(s).foldl([], (acc, c) => acc.append(describe(s, c))),
    dets: [determinize(s, 0, 1), determinize(s, 1, 2)]
  }

  var st: State
  var obs: Obs

  action init = {
    nondet seed = oneOf(0.to(9999))
    val s = initial(seed)
    all { st' = s, obs' = observe(s) }
  }

  action step = any {
    all { choices(st).length() == 0, st' = st, obs' = obs },
    {
      nondet i = oneOf(choices(st).indices())
      val n = nextState(st, choices(st)[i])
      all { st' = n, obs' = observe(n) }
    },
  }

  // 評価値の入力が encodeShape の大きさに収まる
  pure def encodingOk(e: Encoding): bool = and {
    e.globals.length() == encodeShape.globals,
    e.tokens.foldl(true, (ok, t) => ok and t.zone >= 0 and t.zone < encodeShape.zones and tokenFits(t, vocab)),
  }

  // 並べ直した局面は、席 seat から見える内容 (画面・評価値の入力・選ぶ番・勝敗・seat の選択肢) が元と同じ
  pure def determinizeOk(s: State, seat: int, seed: int): bool = {
    val d = determinize(s, seat, seed)
    and {
      view(d, seat) == view(s, seat),
      encode(d, seat) == encode(s, seat),
      actor(d) == actor(s),
      winner(d) == winner(s),
      (actor(s) == seat) implies (choices(d) == choices(s)),
    }
  }

  // サーバーとの約束 (どの進行でも成り立たせる条件) と、上の stateOk
  val inv = and {
    actor(st) >= -1, actor(st) <= 1,
    winner(st) >= -1, winner(st) <= 1,
    (choices(st).length() == 0) iff (actor(st) == -1),
    (winner(st) >= 0) implies (actor(st) == -1),
    view(st, 0).sides.length() == 2,
    view(st, 1).sides.length() == 2,
    encodingOk(encode(st, 0)),
    encodingOk(encode(st, 1)),
    determinizeOk(st, 0, 1),
    determinizeOk(st, 1, 2),
    stateOk(st),
  }
}
