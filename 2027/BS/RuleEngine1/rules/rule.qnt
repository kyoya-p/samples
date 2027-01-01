// 🤖 AI 生成: bs.md の「STANDARD rule」の進行と、デッキ 15 種のカードの効果の処理。デッキ検討用 (PC 同士でルール通りに進めた時の評価)。人が操作する対戦には使わない (下の evaluationOnly)
//
// ---- 出典 ----
//   [bs]  ../bs.md の「STANDARD rule」(ユーザーの記述。2026-12-30 23:00 の版)。書いてある手順はすべて入れた
//   [U]   ユーザーの指示 (2026-12-30): 「同一局面が発生した場合は選択肢にその情報を追加。機械的には選択できないようにせよ(人間は選択可)」
//   [U2]  ユーザーが選んだ案 (2026-12-31): PC のコアの移動は「評価値が今の局面より上がる時だけ」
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
//   Player は 2 人                                                              Game.board (席 0 が P1、席 1 が P2)
//   初期状態 (ライフのコア 5 個 / リザーブのコア 4 個 (ソウルコア 1 個、普通コア 3 個) /
//             デッキをシャッフル / 4 枚ドロー)                                  initial、newBoard
//   Game   局面。この情報だけで状況を判断できる (過去の履歴は不要)              Game。選択肢・次の局面・評価値の入力・表示は、どれも Game だけから決まる
//     Board[Player]  FIELD (公開) / LIFE / DECK (非公開) / HAND (自分のみ公開)   Board の field / life / deck / hand
//                    TRUSH (公開) / CORE_RESERVE / CORE_TRASH                    Board の trush / coreReserve と coreReserveSoul / coreTrash と coreTrashSoul
//                    FIELD の UNIT                                               Unit。id (連番) は card.id。選択肢・効果・同一局面の判定は id で区別し、
//                                                                                選択肢の表示名とフィールドのカードに「#番号」と表示する (describe、unitItem)
//                      SPIRITS はアタック・ブロックできる / NEXUS はできない      attackChoices、blockChoices
//                      MAGIC は使用したらトラッシュに置かれる                     usedStep
//                    EFFECTS (期間中発揮し続ける効果)                            Board の effects
//                    公開・非公開は、表示と評価値の入力に出すかどうか            sideView、encode
//     Turn (最初は 1、ターンごとに +1) / Player (P1、P2)                        Game の turn / player (ターンを進めている席)
//     Steps  今いる所                                                          Game の steps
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
//          リザーブ・フィールド上のコアを移動・交換する                         moveChoices、moveDownCore、moveUpCore、moveOverCore、swapSoul
//   [第 1 ターンを除く] ATTACK                                                  applyChoice の EndStep (ターン 1 は MAIN の次が END)
//          [アタックする場合] ATTACK 宣言                                       attackChoices、declareAttack
//          1. ATTACK_FLASH (相手 → 自分。2 回続けてパスするまで)                flashChoices、applyChoice の PassFlash、usedStep
//          2. [ブロックする場合] BLOCK 宣言                                     blockChoices、declareBlock
//             1. BLOCK_FLASH (相手 → 自分。2 回続けてパスするまで)              applyChoice の PassFlash、usedStep
//             2. バトル解決。BP を比較し、相手の BP 以下であれば破壊            resolveStep (同じ BP なら両方)
//                破壊されたカードはトラッシュに置かれる                         destroyUnit
//          3. [ブロックしない場合] ライフ減少。減ったライフのコアはリザーブに移動   resolveStep
//   [第 1 ターンを除く] MAIN (2 回目。メインステップと同じことが行える [S 7-8-1])   STEP_MAIN2
//   END                                                                         endStep、endFxStep、turnEndStep
//
// ---- bs.md と違う所、bs.md に無く [S] [SM] で補った所 ----
//   マリガン            bs.md は「[必要なら] マリガン (再初期化)」。引き直すかを席ごとに 1 度だけ選ぶ [S 6-2-1-6]。
//                       引き直す時は、手札すべてをデッキに戻して並べ替え、4 枚ドロー [S 6-2-1-7] (ライフとコアは初期状態のままなので変わらない)
//   Game の項目         bs.md の Board に無いもの: 除外エリア (《継召》で使う [S 4-9])。ほかに、履歴なしで続きを決めるために、カードを使っている途中・
//                       効果の中で選んでいる途中・バトル中のスピリット・ターンごとの記録 (ライフが減ったか など) を Game と Board に持つ。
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
//   コアの移動・交換    bs.md は「リザーブ・フィールド上のコアを移動・交換する」。移動は、リザーブのコアをフィールドのカードに置くこと、
//                       フィールドのカードの上のコアをリザーブに置くこと、フィールドのカードの上のコアを別のカードに移すこと。
//                       交換は、ソウルコアとコア 1 個の場所の入れ替え [S 7-6-1-2-2、SM page06「コアの移動」、SM page11 ソウルコア Q1]。
//                       コアが減って最低の Lv を保てなくなったスピリットは消滅する [SM page06、page07]。
//                       回数と順の制限は無く、カードの上に置けるコアの数にも制限は無い [SM page07]
//   同一局面            [U] 選ぶと、すでに現れた局面と同じ局面に戻る選択肢も一覧に出し、印を付ける (repeated)。
//                       PC は印の付いた選択肢を選ばない (サーバーが除く)。人は選べる。
//                       同じ局面に戻れるのは、コアの移動・交換だけで進む間に限られる (カードを使うと手札とデッキの枚数の合計が減り、
//                       ステップを終えると位置が変わる)。その間に現れた局面の控え (trail) を Game に持つので、過去の履歴が無くても判定できる
//   PC のコアの移動     [U2] PC は、コアの移動・交換を、選んだ直後の局面の評価値が今の局面の評価値より上がる時だけ選ぶ
//                       (needsGain と seen。サーバーが除く)。選べることは変わらない (一覧には出し、人は選べる)
//   カードの効果        bs.md に記述なし。[L] の文と [S] [SM] のとおりに処理する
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
//   ブレイククロー      [メイン] 真界放していない相手のネクサス 1 つを破壊。その後、疲労状態の自分の赤のスピリットがいるなら、
//                       トラッシュのコア 1 個をリザーブに置く / [フラッシュ] BP+3000                         effectStep、A_NEXUS、clawRest、A_BPUP
//   ハートアロー        [メイン] 疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト 4 以下の
//                       相手のネクサス 1 つを破壊 / [フラッシュ] BP+3000                                    effectStep、A_NEXUS、A_BPUP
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
//   ネクサスのカードごとの効果: このデッキにネクサスが無い (どちらの席も同じデッキ) ので、処理を書いたものは無い。
//                 配置・指定・破壊・コアの移動は、ネクサスにも働く (確認用のネクサスを入れたデッキで確かめる。../tests/nexus_test.qnt)
//   スタンダードに無いカード種類 (アルティメット・ブレイヴ) は手札から使えない
//
// ---- AI が決めた点 (bs.md にも [S] [SM] [L] にも、そのままの記載が無い) ----
//   アタックしているスピリットがフィールドからいなくなっていたら、ブロックされなくてもライフは減らない (数えるシンボルが無いため)
//   選べるものが 1 つしか無い所 (パスしかできないフラッシュ、指定できるスピリットが 1 体だけの時 など) は、選ばずに進める。メインステップだけは必ず選ぶ
//   手札・トラッシュ・オープンしたカードは、同じ種類なら選択肢を 1 つにまとめる (どれを選んでも結果が同じため)。フィールドの UNIT は、id ごとに選択肢を出す
//   「このターンに自分のライフが減っていたなら」は、アタックで減った時と、効果でライフのコアがリザーブに置かれた時の両方を数える
//   複数を指定する効果 (レオン・ハウルの 5 体、フレイムストームの 3 体まで) は、1 体ずつ順に選ぶ。破壊は選び終えてからまとめて行う
//   エンドステップに Lv2 のリテニアが複数いる時は、フィールドに置いた順に 1 体ずつ、コアを置くかを選ぶ
//   マリガンの並べ替えは 1 回 ([S 6-2-1-7] は自分と相手が 1 回ずつ)
//   選んだ結果として引いたカード・オープンしたカードは、その選択の評価値の入力では伏せる (選ぶ時には分からない内容のため。Board.fresh、Game.openFresh)
//   determinize は、デッキの下に戻したカードの並び (戻した席は知っている) を使わずに並べ直す
//   コアの移動は 1 回にコア 1 個 (続けて何回でも選べる)
//   ハートアローは、この支払いで消滅した、疲労状態の【レッドステラ】を持つスピリットも参照できる。このカードの Q&A は無い。同じ「疲労状態の～」の条件を持つ
//                 8 種のカードの Q&A (Q31544〜Q31547、Q31549〜Q31551、Q31559) が、どれも「消滅したスピリットを参照して発揮できる」なので、同じ扱いにした
//   【チーム：A/B】のように 2 つ以上のチームを持つカードを足す時は、bs/cards/ のデータの keywords に 1 つずつ分けて書く (「レッドステラ」かどうかは param で決める)
//
// ---- サーバーが呼ぶ定義 (名前と引数は変えない) ----
//   initial(seed)        最初の局面 (先攻がマリガンを選ぶ所)。同じ seed からは同じ局面 (サーバーが自分で決める seed は 0 以上 1073741824 未満)
//   choices(s)           局面 s での選択肢の一覧。終了後は空
//   nextState(s, c)      選択肢 c を選んだ次の局面 (次に誰かが選ぶ所まで進めた結果)
//   repeated(s)          局面 s が、すでに現れた局面と同じか [U]。選択肢 c は、repeated(nextState(s, c)) が true なら、印を付けて出し、PC は選ばない
//   needsGain(c)         選択肢 c が、PC は評価値が今の局面より上がる時だけ選ぶものか [U2]
//   seen(s)              局面 s を、選ぶ番の席が見終えた形にしたもの (needsGain で比べる「今の局面」の評価値は、これから計算する)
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
//   mise run bsrules   型検査と変換 → build\rules\rule.json
//   mise run bscheck   確認: 場面ごとのテスト (../tests/rule_test.qnt。ネクサスは nexus_test.qnt)、不変条件 inv (選択肢を無作為に選んで進めて調べる)、
//                      公式の評価器が出した局面とサーバー側の評価器の結果の突き合わせ
//   mise run bstrain   学習 → build\params\rule.json
//   mise run bsduel    学習したパラメータで選ぶ側 対 パラメータなしで選ぶ側 の勝敗
//   mise run bssv      PC 同士の自動進行の表示 → http://127.0.0.1:8122/ (操作なし、手ごとの評価値つき)
//   後ろに「-- --games 800」の形で付けた指定は、サーバーのコマンドに渡る (同じ指定は後のものが使われる)
//
// ---- 書き換える時の注意 ----
//   bs/card.qnt・bs/deckstats.qnt・bs/deck.qnt にある名前と同じ名前は定義できない (QNT101。Draw など)。
//   リストに map は使えない (foldl と append で書く)。文字はつなげられない (表示は { text: "{0} 枚", nums: [n] } の形)。
//   自作の高階関数に渡す関数の中から、同じ高階関数を呼ばない。集合の fold は順が評価器で違うので、リストで書く。
//   encode の globals の個数 (GLOBALS) か置き場の数 (ZONES) を変えたら、学習し直す (mise run bstrain)
module rule {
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

  // [bs] Board: 席ごとの内容。field は FIELD (UNIT の一覧)、deck はデッキ (先頭が一番上)、trush はトラッシュのカード、removed は除外したカード、
  // coreReserve (CORE_RESERVE) と coreTrash (CORE_TRASH) はソウルコアを除いたコアの数、fromVoid はボイドからリザーブに置いたコアの数 (確認用)
  type Board = {
    deck: List[DeckCard],
    hand: List[DeckCard],
    field: List[Unit],
    trush: List[DeckCard],
    removed: List[DeckCard],
    life: int,
    coreReserve: int,
    coreReserveSoul: bool,
    coreTrash: int,
    coreTrashSoul: bool,
    effects: List[Lasting],   // 続いている効果 (発揮した順)
    fromVoid: int,
    fresh: int,         // 手札の末尾のうち、最後に自分が選んだ後に引いた枚数 (その選択の評価値の入力では伏せる)
    lifeLost: bool,     // このターンにライフが減ったか
    awake: bool,        // このターンに【ソウル覚醒】を使ったか
    zeku: bool          // このターンに 煉凰ゼクーガ の「バトル終了時」の効果を使ったか
  }

  // [bs] Steps: 進行の位置 (steps)。bs.md に名前がある所は、その名前 (MAIN は 2 回あるので MAIN1 と MAIN2)
  pure val STEP_OVER = 0      // 終了
  pure val STEP_MAIN1 = 1     // メインステップ
  pure val STEP_ATTACK = 2    // アタックステップ (アタックするかを選ぶ)
  pure val STEP_MAIN2 = 3     // 2 回目のメインステップ
  pure val STEP_PAY = 4       // コストの支払い (どのコアで支払うか)
  pure val STEP_PLACE = 5     // フィールドに置くカードの上に乗せるコア
  pure val STEP_ATTACK_FLASH = 6    // ATTACK_FLASH タイミング (ブロックの前)
  pure val STEP_BLOCK = 7     // ブロックするか
  pure val STEP_BLOCK_FLASH = 8    // BLOCK_FLASH タイミング (ブロックの後)
  pure val STEP_ASK = 9       // マリガンと、効果の中で選ぶ所 (何を選ぶかは ask)
  // ここから下は、選ばずに進む位置 (initial と nextState の結果には残らない)
  pure val STEP_START = 10    // スタートステップ
  pure val STEP_CORE = 11     // コアステップ
  pure val STEP_DRAW = 12     // ドローステップ
  pure val STEP_REFRESH = 13  // リフレッシュステップ
  pure val STEP_END = 14      // エンドステップ (「このターン中」の効果が終わる)
  pure val STEP_PAID = 15     // コストを支払い終えた
  pure val STEP_RESOLVE = 16  // バトルの解決
  pure val STEP_COST = 17     // 支払うコストを決める (《継召》の後)
  pure val STEP_EFFECT = 18   // マジックの効果を発揮する
  pure val STEP_USED = 19     // カードを使い終えた
  pure val STEP_SUMMONED = 20 // スピリットを置いた (『召喚時』)
  pure val STEP_ATTACKED = 21 // アタックを宣言した (『アタック時』)
  pure val STEP_BLOCKED = 22  // ブロックを宣言した (「ブロックされた時」)
  pure val STEP_BATTLE_END = 23 // バトル終了
  pure val STEP_END_FX = 24   // エンドステップ (『エンドステップ』の効果)
  pure val STEP_TURN_END = 25 // ターンを終える

  // STEP_ASK で選ぶ内容 (ask)。選ぶ席は askSeat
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
  pure val A_NEXUS = 12       // 破壊する相手のネクサス 1 つ (Pick。ブレイククロー・ハートアロー の [メイン])
  pure val ASK_COUNT = 12

  // [bs] Game: 局面
  type Game = {
    board: List[Board],        // [bs] Board[Player]。席の順
    first: int,                // 先攻の席
    player: int,               // [bs] Player: ターンを進めている席
    turn: int,                 // [bs] Turn: ターンの番号 (先攻の最初のターンが 1)
    steps: int,                 // [bs] Steps: 進行の位置 (上の STEP_*)
    rng: int,                  // 乱数の状態 (マリガンの並べ替えに使う)
    // カードを使っている途中 (継召 → コストの支払い → 乗せるコア / 効果)
    user: int,                 // 使っている席 (途中でなければ -1)
    pending: List[DeckCard],   // 使っている途中のカード (0 枚か 1 枚)。手札を出て、まだどこにも置かれていない [S 11-3-1-6]
    useEff: int,               // 使っているマジックの効果: 0 [メイン] / 1 [フラッシュ] (スピリット・途中でない時は -1)
    exList: List[DeckCard],    // この《継召》で除外したカード
    vanRed: bool,              // この支払いで、疲労状態の自分の赤のスピリットが消滅したか (ブレイククロー Q31547)
    vanStella: bool,           // この支払いで、疲労状態の【レッドステラ】を持つ自分のスピリットが消滅したか (ハートアロー。先頭の注記の「AI が決めた点」)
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
    // 同一局面 [U] (カードを使うか、メインステップを終えると、空に戻す)
    trail: List[List[int]],    // コアの移動・交換だけで進んだ間に現れた局面の控え (placeKey。古い順、重なりなし。移動・交換をしていなければ空)
    repeat: bool,              // この局面が、その間にすでに現れた局面と同じか
    // バトル
    attacker: int,             // アタックしているスピリットのカードの id (バトル中でなければ -1)
    blocker: int,              // ブロックしているスピリットのカードの id (無ければ -1)
    flashSeat: int,            // フラッシュの権利がある席
    passes: int,               // フラッシュタイミング (ATTACK_FLASH / BLOCK_FLASH) で、続けてパスした数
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
    | MoveOver({ src: int, dst: int })       // 同: フィールドのカード src の上のコア 1 個を、フィールドのカード dst に移す
    | MoveOverSoul({ src: int, dst: int })   // 同: フィールドのカード src の上のソウルコアを、フィールドのカード dst に移す
    | Swap(int)                       // メインステップのコアの交換: ソウルコアと、フィールドのカード id の上 (-1 はリザーブ) のコア 1 個の場所を入れ替える
    | Pick(int)                       // STEP_ASK: カード id を選ぶ
    | PickDone                        // STEP_ASK: 選ぶのはここまで
    | Yes                             // STEP_ASK: 行う
    | No                              // STEP_ASK: 行わない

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
    stella: bool,             // 【レッドステラ】を持つか (キーワード効果【チーム：レッドステラ】。ハートアローの [メイン])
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
      stella: f.effects.select(e => e.keywords.select(k => k.name == "チーム" and k.param == "レッドステラ").length() > 0).length() > 0,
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

  // 真界放状態か: 《真界放》を持つスピリットやネクサスが Lv2 の時 [S 3-3-3-4、12-2-1-1-3]。
  // 《真界放》を持たないカード (Lv2 でも) と、《真界放》を持つ Lv1 のカードは「真界放していない」[L Q31534、ブレイククロー Q31548]
  pure def released(u: Unit): bool = hasShinkaiho(faceOf(u.card)) and unitLevel(u) == 2

  // フィールドのカード id が受けている「このターン中、それをBP+Nする」の合計
  pure def effectBp(s: Game, id: int): int =
    s.board.foldl(0, (a, p) => p.effects.foldl(a, (b, e) => if (e.unit == id) b + e.bp else b))

  // フィールドのカード id がネクサスか。「Lv と BP はスピリットが持つ情報です。」[S 3-2-5]「Lv はネクサスが持つ情報です。」[S 3-3-3] なので、
  // ネクサスの出来事と画面の文には BP を出さない
  pure def isNexus(p: Board, id: int): bool = findUnit(p, id).foldl(false, (a, u) => info(u.card).nexus)

  // BP。その Lv の BP [S 2-8-4] に、BP を増やす効果を足した数 [SM page11 BP Q1]。
  //   「このターン中、それをBP+Nする」(effectBp)
  //   ファルテックス [Lv1-2]『アタック中』「このスピリットをBP+2000する。」
  //   獅龍王レオン・ハウル [Lv2]《真界放》『アタック中』「このスピリットをBP+4000する。」
  // 『アタック中』の効果は、アタックの宣言からバトル終了まで発揮する [S 8-1-1-2、8-1-7-2]
  pure def unitBp(s: Game, u: Unit): int = {
    val k = info(u.card)
    val lv = unitLevel(u)
    val attacking = s.attacker == u.card.id
    bpAt(faceOf(u.card), lv) + effectBp(s, u.card.id)
      + (if (attacking and k.fx == FX_FALTEX) 2000 else 0)
      + (if (attacking and k.fx == FX_LEON and lv == 2) 4000 else 0)
  }

  pure def withBoard(s: Game, seat: int, p: Board): Game = { ...s, board: s.board.replaceAt(seat, p) }
  // 出来事を 1 つ足す
  pure def say(s: Game, t: Text): Game = { ...s, notes: s.notes.append(t) }
  // フィールドのカード id (あれば 1 枚、無ければ空)
  pure def findUnit(p: Board, id: int): List[Unit] = p.field.select(u => u.card.id == id)
  // フィールドのカードを、同じカードの nu に置き換えた Board
  pure def setUnit(p: Board, nu: Unit): Board =
    { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == nu.card.id) nu else u)) }
  // フィールドのカードの上のコアの合計 (ソウルコアを含む)
  pure def fieldCores(p: Board): int = p.field.foldl(0, (a, u) => a + unitCores(u))
  // 支払いと乗せるコアに使えるコアの合計 (リザーブとフィールド。ソウルコアを含む) [bs: フィールドとリザーブから移動する]
  pure def totalCores(p: Board): int = p.coreReserve + bit(p.coreReserveSoul) + fieldCores(p)
  // フィールドのシンボルの色の番号の一覧
  pure def fieldColors(p: Board): List[int] = p.field.foldl([], (acc, u) => acc.concat(info(u.card).symColors))
  // BP が limit 以下のスピリット
  pure def spiritsUpTo(s: Game, p: Board, limit: int): List[Unit] =
    p.field.select(u => info(u.card).spirit and unitBp(s, u) <= limit)

  // 使っているカードの、効果の処理の番号 (途中でなければ FX_NONE)
  pure def usingFx(s: Game): int = s.pending.foldl(FX_NONE, (a, c) => info(c).fx)

  // ブレイククロー・ハートアロー の [メイン] で指定できる、相手 (op) のネクサス。fx は使っているマジックの、効果の処理の番号
  //   ブレイククロー「真界放していない相手のネクサス1つを指定する。」 / ハートアロー「コスト4以下の相手のネクサス1つを指定する。」
  pure def nexusTargets(op: Board, fx: int): List[Unit] =
    op.field.select(u => info(u.card).nexus and (if (fx == FX_CLAW) not(released(u)) else info(u.card).cost <= 4))

  // n 枚ドロー: デッキの一番上から手札に加える [S 5-6-2、5-6-3]。デッキが足りなければ、ある分だけ [S 1-4-2]。
  // 引いたカードは手札の末尾に置き、fresh に数える
  pure def drawCards(p: Board, n: int): Board = {
    val m = lesser(n, p.deck.length())
    { ...p, deck: p.deck.slice(m, p.deck.length()), hand: p.hand.concat(p.deck.slice(0, m)), fresh: p.fresh + m }
  }

  // ---- コストの軽減 ----
  // [bs] 支払うコストはフィールドのシンボル数だけ軽減する。軽減数はカードごとの最大軽減数まで、属性ごと。
  // 軽減シンボルの数まで、軽減シンボルと同じ色のシンボル 1 つにつき 1 減る [S 2-3-3、11-1-1-4-1]。軽減できる時は必ず軽減する [SM page07]。
  // ex は《継召》で除外したカード。そのシンボルは、フィールドのシンボルと同じように軽減に使える [S 12-2-1-3-1、SM page09]
  pure def costWith(p: Board, c: DeckCard, ex: List[DeckCard]): int = {
    val k = info(c)
    val have = fieldColors(p).concat(ex.foldl([], (acc, x) => acc.concat(info(x).exColors)))
    val cut = range(0, COLOR_COUNT).foldl(0, (a, col) =>
      a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))
    if (cut >= k.cost) 0 else k.cost - cut
  }

  // 《継召》で除外できるトラッシュのカード: EX シンボルを持ち、その色が使うカードの軽減シンボルの色と合うもの [SM page09]
  pure def keishoPool(p: Board, c: DeckCard): List[DeckCard] = {
    val k = info(c)
    if (not(k.keisho)) []
    else p.trush.select(x => info(x).exColors.select(col => k.cutColors.select(y => y == col).length() > 0).length() > 0)
  }

  // 《継召》を使い切った時 (除外できるだけ除外した時) のコスト。除外は軽減シンボルの数まで [S 12-2-1-3-2-1]
  pure def bestCost(p: Board, c: DeckCard): int = {
    val pool = keishoPool(p, c)
    costWith(p, c, pool.slice(0, lesser(pool.length(), info(c).cutColors.length())))
  }

  // 手札のスピリット (ネクサス) c を、メインステップで召喚 (配置) できるか。
  // コストに加えて最低の Lv コストぶんのコアが要る [bs: 配置の場合、最低維持コア数以上を乗せなければならない]
  pure def canSummon(p: Board, c: DeckCard): bool = {
    val k = info(c)
    (k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c) + k.lv1
  }

  // 手札のマジック c のコストを、コアで支払えるか
  pure def canUse(p: Board, c: DeckCard): bool = info(c).magic and totalCores(p) >= bestCost(p, c)

  // 手札のマジック c を《ソウルマジック》で使えるか: 指定されたシンボルが自分のフィールドにあり [S 12-2-1-2-1]、
  // ソウルコアがリザーブかフィールドのカードの上にある [SM page09]
  pure def canSoul(p: Board, c: DeckCard): bool = {
    val k = info(c)
    val have = fieldColors(p)
    and {
      k.magic,
      k.soulColors.length() > 0,
      k.soulColors.foldl(true, (ok, col) => ok and have.select(x => x == col).length() > 0),
      p.coreReserveSoul or p.field.select(u => u.soul).length() > 0,
    }
  }

  // 《継召》の途中で、今の除外のままコストを支払えるか (スピリットは最低の Lv コストぶんも要る)
  pure def payable(p: Board, c: DeckCard, ex: List[DeckCard]): bool =
    totalCores(p) >= costWith(p, c, ex) + (if (info(c).magic) 0 else info(c).lv1)

  // 同じ種類のカードは最初の 1 枚だけ残す (どれを使っても結果が同じため、選択肢を 1 つにまとめる)
  pure def firstOfKinds(l: List[DeckCard]): List[DeckCard] =
    l.foldl([], (acc, c) => if (acc.select(x => x.kind == c.kind).length() > 0) acc else acc.append(c))

  // 《継召》で次に除外できるカード (種類ごとに 1 枚)。ex は除外済みのカード
  pure def keishoCands(p: Board, c: DeckCard, ex: List[DeckCard]): List[DeckCard] =
    if (ex.length() >= info(c).cutColors.length()) [] else firstOfKinds(keishoPool(p, c))

  pure def unitPicks(l: List[Unit]): List[Choice] = l.foldl([], (acc, u) => acc.append(Pick(u.card.id)))
  pure def cardPicks(l: List[DeckCard]): List[Choice] = l.foldl([], (acc, c) => acc.append(Pick(c.id)))

  // ---- 選択肢 ----
  // 席の Board p が手札のカード c を使う選択肢。main はメインステップか (フラッシュタイミングなら false)。
  //   スピリット (ネクサス): メインステップで召喚 (配置)
  //   マジック: [メイン] の効果は自分のメインステップ、[フラッシュ] の効果はメインステップとフラッシュタイミング [S 9-1-7-1-1、9-1-7-1-2]。
  //             両方を持つカードをメインステップで使う時は、どちらか 1 つ [S 9-1-7-1-3]。
  //             《ソウルマジック》は、コアで支払う使い方とは別の選択肢にする (「使用できる」[S 12-2-1-2-1])
  pure def useChoices(p: Board, c: DeckCard, main: bool): List[Choice] = {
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
  // 選択肢 (UNIT ごと。id で区別する [bs]):
  //   降ろす  MoveDown / MoveDownSoul: カードの上のコア 1 個 / ソウルコアをリザーブへ
  //   乗せる  MoveUp / MoveUpSoul: リザーブのコア 1 個 / ソウルコアをカードへ。「カードの上に置けるコアの数に制限はありません。」[SM page07]
  //   移す    MoveOver / MoveOverSoul: カードの上のコア 1 個 / ソウルコアを、別のカードへ直接
  //           (降ろしてから乗せる 2 手だと、途中の局面がすでに現れたものの時に印が付き、PC が選べなくなるため、1 手で選べるようにする)
  //   交換    Swap: ソウルコアと、別の場所のコア 1 個を入れ替える
  // すでに現れた局面と同じ局面に戻るものも出す (印は、下の「同一局面」)
  pure def moveChoices(s: Game): List[Choice] = {
    val p = s.board[s.player]
    val soulOnField = p.field.select(u => u.soul).length() > 0
    val down = p.field.foldl([], (acc, u) => {
      val a = if (u.cores > 0) acc.append(MoveDown(u.card.id)) else acc
      if (u.soul) a.append(MoveDownSoul(u.card.id)) else a
    })
    val up = p.field.foldl(down, (acc, u) => {
      val a = if (p.coreReserve > 0) acc.append(MoveUp(u.card.id)) else acc
      if (p.coreReserveSoul) a.append(MoveUpSoul(u.card.id)) else a
    })
    val over = p.field.foldl(up, (acc, u) => p.field.foldl(acc, (b, v) =>
      if (v.card.id == u.card.id) b
      else {
        val c = if (u.cores > 0) b.append(MoveOver({ src: u.card.id, dst: v.card.id })) else b
        if (u.soul) c.append(MoveOverSoul({ src: u.card.id, dst: v.card.id })) else c
      }))
    if (not(p.coreReserveSoul or soulOnField)) over
    else {
      val sw = p.field.foldl(over, (acc, u) => if (not(u.soul) and u.cores > 0) acc.append(Swap(u.card.id)) else acc)
      if (soulOnField and p.coreReserve > 0) sw.append(Swap(-1)) else sw
    }
  }

  // [bs] MAIN: 手札のカードをフィールドに配置または使用する / リザーブ・フィールド上のコアを移動・交換する
  pure def mainChoices(s: Game): List[Choice] = {
    val p = s.board[s.player]
    firstOfKinds(p.hand).foldl([], (acc, c) => acc.concat(useChoices(p, c, true))).concat(moveChoices(s)).append(EndStep)
  }

  // [bs] ATTACK 宣言。アタックできるのは回復状態のスピリット [S 3-2-3、8-1-1-1]。置いたターンでもアタックできる [S 3-2-4]。
  // ラライア [Lv1-2]「（ソウルコア）が置かれていないこのスピリットはアタックできない。」
  pure def attackChoices(s: Game): List[Choice] =
    s.board[s.player].field.select(u =>
        not(u.tired) and info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul))
      .foldl([], (acc, u) => acc.append(Attack(u.card.id))).append(EndStep)

  // [bs] フラッシュ宣言 (パスしないなら)。使えるのは [フラッシュ] を持つ手札のマジック [S 12-2-1-5-1]
  pure def flashChoices(s: Game): List[Choice] = {
    val p = s.board[s.flashSeat]
    firstOfKinds(p.hand).foldl([], (acc, c) => acc.concat(useChoices(p, c, false))).append(PassFlash)
  }

  // [bs] BLOCK 宣言 (ブロックする場合)。ブロックできるのは、アタックされている側の回復状態のスピリット 1 体 [S 8-1-3-1]。
  // 轟風ヴァルディガイヤー [Lv1-2]【激突】『アタック中』「相手のスピリットすべては、可能ならブロックする。」:
  // ブロックできるスピリットがいる間は「ブロックしない」を選べない
  pure def blockChoices(s: Game): List[Choice] = {
    val bl = s.board[1 - s.player].field.select(u => not(u.tired) and info(u.card).spirit)
      .foldl([], (acc, u) => acc.append(BlockWith(u.card.id)))
    val clash = findUnit(s.board[s.player], s.attacker).foldl(false, (a, u) => info(u.card).fx == FX_VALDI)
    if (clash and bl.length() > 0) bl else bl.append(TakeLife)
  }

  // [bs] 支払いコストと維持コアはフィールドとリザーブから移動する。
  // need 個までのコアの取り方: リザーブのコア n 個 / リザーブのソウルコア / フィールドのカードの上のコア n 個 / その上のソウルコア
  // (ソウルコアも、コストの支払いと乗せるコアに使える [SM page07])
  pure def coreChoices(p: Board, need: int): List[Choice] = {
    val r1 = range(1, lesser(p.coreReserve, need) + 1).foldl([], (acc, n) => acc.append(CoreReserve(n)))
    val r2 = if (p.coreReserveSoul and need > 0) r1.append(SoulReserve) else r1
    p.field.foldl(r2, (acc, u) => {
      val a = range(1, lesser(u.cores, need) + 1).foldl(acc, (b, n) => b.append(CoreCard({ id: u.card.id, n: n })))
      if (u.soul and need > 0) a.append(SoulCard(u.card.id)) else a
    })
  }

  // [bs] 配置の場合、最低維持コア数 (Lv1 維持コア数) 以上を乗せなければならない。
  // 最低の Lv コストに届いたら PutDone を選べる [S 11-1-1-6]。「カードの上に置けるコアの数に制限はありません。」[SM page07]
  pure def placeChoices(s: Game): List[Choice] = {
    val p = s.board[s.user]
    // 席にあるコアの数より 1 大きい数を渡して、上限なしにする
    val cs = coreChoices(p, 1 + p.field.foldl(p.coreReserve, (a, u) => a + u.cores))
    if (s.placed + bit(s.placedSoul) >= s.pending.foldl(0, (a, c) => info(c).lv1)) cs.append(PutDone) else cs
  }

  // STEP_ASK の選択肢
  pure def askChoices(s: Game): List[Choice] = {
    val me = s.board[s.askSeat]
    val op = s.board[1 - s.askSeat]
    if (s.ask == A_MULLIGAN or s.ask == A_AWAKE or s.ask == A_RITENIA) [Yes, No]
    else if (s.ask == A_KEISHO) {
      // 「好きなだけ除外して」[S 12-2-1-3-2]。今の除外のままでは支払えない間は、PickDone を選べない
      val picks = cardPicks(s.pending.foldl([], (acc, c) => keishoCands(me, c, s.exList)))
      if (s.pending.foldl(false, (a, c) => payable(me, c, s.exList))) picks.append(PickDone) else picks
    }
    // 「自分のスピリット1体を指定する」
    else if (s.ask == A_BPUP) unitPicks(me.field.select(u => info(u.card).spirit))
    // 「BP N 以下の相手のスピリット1体を指定する」
    else if (s.ask == A_DESTROY) unitPicks(spiritsUpTo(s, op, s.askN))
    else if (s.ask == A_STORM) {
      // 「BP合計 N まで相手のスピリット3体までを指定する」。「まで」なので 0 体でもよい [S 9-3-2-1]
      val used = op.field.foldl(0, (a, u) => if (s.picked.select(x => x == u.card.id).length() > 0) a + unitBp(s, u) else a)
      val cands = if (s.picked.length() >= 3) []
                  else op.field.select(u => and {
                    info(u.card).spirit, s.picked.select(x => x == u.card.id).length() == 0, unitBp(s, u) <= s.askN - used,
                  })
      unitPicks(cands).append(PickDone)
    }
    // 「BP N 以下の自分と相手のスピリット合計5体を指定する」(6 体以上いる時だけ、ここで選ぶ)
    else if (s.ask == A_LEON)
      unitPicks(spiritsUpTo(s, me, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0))
        .concat(unitPicks(spiritsUpTo(s, op, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0)))
    // 「回復状態の相手のスピリット1体を、相手が指定する」(選ぶ席は、マジックを使った席の相手)
    else if (s.ask == A_TIRE) unitPicks(me.field.select(u => info(u.card).spirit and not(u.tired)))
    // 「その中の継召を持つスピリットカード2枚までを手札に加える」
    else if (s.ask == A_GATE_PICK)
      (if (s.picked.length() >= 2) [] else cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho and info(x).spirit))))
        .append(PickDone)
    // 「残りは好きな順でデッキの下に戻す」
    else if (s.ask == A_GATE_BOTTOM) cardPicks(firstOfKinds(s.opened))
    // 「真界放していない相手のネクサス1つを指定する」「コスト4以下の相手のネクサス1つを指定する」
    else if (s.ask == A_NEXUS) unitPicks(nexusTargets(op, usingFx(s)))
    else []
  }

  // 局面 s で選べる選択肢の一覧 (終了後は空)
  pure def choices(s: Game): List[Choice] =
    if (s.steps == STEP_MAIN1 or s.steps == STEP_MAIN2) mainChoices(s)
    else if (s.steps == STEP_ATTACK) attackChoices(s)
    else if (s.steps == STEP_PAY) coreChoices(s.board[s.user], s.payLeft)
    else if (s.steps == STEP_PLACE) placeChoices(s)
    else if (s.steps == STEP_ATTACK_FLASH or s.steps == STEP_BLOCK_FLASH) flashChoices(s)
    else if (s.steps == STEP_BLOCK) blockChoices(s)
    else if (s.steps == STEP_ASK) askChoices(s)
    else []

  // 選ぶ番の席 (終了後は -1)
  pure def actor(s: Game): int =
    if (s.steps == STEP_MAIN1 or s.steps == STEP_ATTACK or s.steps == STEP_MAIN2) s.player
    else if (s.steps == STEP_PAY or s.steps == STEP_PLACE) s.user
    else if (s.steps == STEP_ATTACK_FLASH or s.steps == STEP_BLOCK_FLASH) s.flashSeat
    else if (s.steps == STEP_BLOCK) 1 - s.player
    else if (s.steps == STEP_ASK) s.askSeat
    else -1

  // 勝った席 (未決着は -1)
  pure def winner(s: Game): int = s.winner

  // ---- 選ばずに進む所: ターンの進行 ----
  // [bs] START: デッキが 0 枚ならば敗北 ([S 1-3-2-2、7-2-1] 相手の勝ち)
  pure def startStep(s: Game): Game =
    if (s.board[s.player].deck.length() == 0)
      say({ ...s, steps: STEP_OVER, winner: 1 - s.player },
          { text: "P{0} のデッキが 0 枚。P{1} の勝ち", nums: [playerNo(s.player), playerNo(1 - s.player)] })
    else say({ ...s, steps: STEP_CORE }, { text: "ターン {0}: P{1} の番", nums: [s.turn, playerNo(s.player)] })

  // [bs] [第1ターンを除く] CORE: ボイドからコアを 1 個、リザーブに移動。ターン 1 (先攻の最初のターン) には行わない [S 7-3-3]
  pure def coreStep(s: Game): Game =
    if (s.turn == 1) { ...s, steps: STEP_DRAW }
    else {
      val p = s.board[s.player]
      { ...withBoard(s, s.player, { ...p, coreReserve: p.coreReserve + 1, fromVoid: p.fromVoid + 1 }), steps: STEP_DRAW }
    }

  // [bs] DRAW: デッキから 1 枚ドロー (デッキの一番上を手札に加える [S 5-6-2])
  pure def drawStep(s: Game): Game = { ...withBoard(s, s.player, drawCards(s.board[s.player], 1)), steps: STEP_REFRESH }

  // [bs] REFRESH: 全 UNIT を回復状態にする / トラッシュのコアをすべてリザーブに置く。
  // ターンを進めている席のフィールドのカードすべてと、その席のトラッシュのコア (ソウルコアを含む) [S 7-1-1、7-5-2]
  pure def refreshStep(s: Game): Game = {
    val p = s.board[s.player]
    val p2 = {
      ...p,
      field: p.field.foldl([], (acc, u) => acc.append({ ...u, tired: false })),
      coreReserve: p.coreReserve + p.coreTrash, coreTrash: 0,
      coreReserveSoul: p.coreReserveSoul or p.coreTrashSoul, coreTrashSoul: false
    }
    { ...withBoard(s, s.player, p2), steps: STEP_MAIN1 }
  }

  // [bs] END。「このターン中」を期限とする効果が無効になり、その後で『エンドステップ』の効果が発揮する [S 7-9-1-1]
  pure def endStep(s: Game): Game =
    { ...s, board: [{ ...s.board[0], effects: [] }, { ...s.board[1], effects: [] }], scan: 0, steps: STEP_END_FX }

  // 『エンドステップ』の効果。
  // 真紅の刀華リテニア [Lv2]《真界放》『自分のエンドステップ』「自分のトラッシュの（ソウルコア）以外のコア1個をこのスピリットに置ける。」
  // 「置ける」なので、置くかを選ぶ [S 9-1-2]。フィールドに置いた順に 1 体ずつ確かめる (先頭の注記の「AI が決めた点」)
  pure def endFxStep(s: Game): Game = {
    val p = s.board[s.player]
    val i = range(s.scan, p.field.length()).foldl(-1, (found, j) =>
      if (found < 0 and info(p.field[j].card).fx == FX_RITENIA and unitLevel(p.field[j]) == 2) j else found)
    if (i < 0 or p.coreTrash == 0) { ...s, steps: STEP_TURN_END }
    else { ...s, scan: i + 1, steps: STEP_ASK, ask: A_RITENIA, askSeat: s.player, askUnit: p.field[i].card.id, askN: 0, picked: [] }
  }

  pure def resetTurn(p: Board): Board = { ...p, lifeLost: false, awake: false, zeku: false }

  // ターンを終え、相手のターンをスタートステップから始める [S 7-9-1-3]。ターンごとの記録 (ライフが減ったか、ターンに 1 回の効果) を戻す
  pure def turnEndStep(s: Game): Game = {
    ...s,
    board: [resetTurn(s.board[0]), resetTurn(s.board[1])],
    player: 1 - s.player, turn: s.turn + 1, scan: 0, askUnit: -1, steps: STEP_START
  }

  // フィールドを離れたカード id が受けていた効果を除く: 領域を移ったカードは新しいカードとみなされ、
  // 「前の領域で適用されていた効果がそのまま適用されることはありません」[S 4-1-4]
  pure def withoutUnit(l: List[Lasting], id: int): List[Lasting] = l.select(e => e.unit != id)

  // ---- カードを使う ----
  // フィールドのカード id の上から、コア n 個 (soul が true ならソウルコア) を取り除いた Board。
  // 残りが最低の Lv コストより少なくなったカードは消滅する: トラッシュに置き、残っていたコアはリザーブに置く [S 3-2-5-4、5-11-1、10-2-2-5]。
  // ネクサスは最低の Lv コストが 0 なので、コアが無くても消滅しない [S 3-3-3-3]
  pure def takeFromCard(p: Board, id: int, n: int, soul: bool): Board =
    p.field.foldl({ ...p, field: [] }, (acc, u) =>
      if (u.card.id != id) { ...acc, field: acc.field.append(u) }
      else {
        val u2 = { ...u, cores: u.cores - n, soul: u.soul and not(soul) }
        if (unitCores(u2) < info(u.card).lv1)
          { ...acc, trush: acc.trush.append(u.card), coreReserve: acc.coreReserve + u2.cores, coreReserveSoul: acc.coreReserveSoul or u2.soul,
                    effects: withoutUnit(acc.effects, id) }
        else { ...acc, field: acc.field.append(u2) }
      })

  // フィールドのカード id の上に、コア n 個 (soul が true ならソウルコアも) を置いた Board
  pure def putOnCard(p: Board, id: int, n: int, soul: bool): Board = {
    ...p, field: p.field.foldl([], (acc, u) =>
      acc.append(if (u.card.id == id) { ...u, cores: u.cores + n, soul: u.soul or soul } else u))
  }

  // ---- [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する [S 7-6-1-2-2、SM page06「コアの移動」] ----
  // 降ろす: フィールドのカード id の上のコア 1 個 (soul が true ならソウルコア) をリザーブに置く。
  // 「スピリットの上にあるコアを減らし、Lv1を維持できなくなった場合、スピリットは消滅します。」[SM page06]
  // 消滅したカードはトラッシュに置き、残っていたコアはリザーブに置く [SM page07、S 10-2-2-5] (takeFromCard)
  pure def moveDownCore(s: Game, id: int, soul: bool): Game = {
    val seat = s.player
    val p = s.board[seat]
    val n = if (soul) 0 else 1
    val p2 = takeFromCard(p, id, n, soul)
    val s2 = say(withBoard(s, seat, { ...p2, coreReserve: p2.coreReserve + n, coreReserveSoul: p2.coreReserveSoul or soul }),
                 { text: if (soul) "P{0}: コアの移動 フィールドの #{1} の上のソウルコアをリザーブに置いた"
                         else "P{0}: コアの移動 フィールドの #{1} の上のコア 1 個をリザーブに置いた", nums: [playerNo(seat), id] })
    if (p2.field.length() < p.field.length())
      say(s2, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [playerNo(seat), id] })
    else s2
  }

  // 乗せる: リザーブのコア 1 個 (soul が true ならソウルコア) を、フィールドのカード id に置く
  pure def moveUpCore(s: Game, id: int, soul: bool): Game = {
    val seat = s.player
    val p = s.board[seat]
    val n = if (soul) 0 else 1
    val p2 = putOnCard({ ...p, coreReserve: p.coreReserve - n, coreReserveSoul: p.coreReserveSoul and not(soul) }, id, n, soul)
    val shown = findUnit(p2, id).foldl([0, 0, 0], (acc, u) => [unitCores(u), unitLevel(u), unitBp(s, u)])
    say(withBoard(s, seat, p2),
        { text: if (isNexus(p2, id)) (if (soul) "P{0}: コアの移動 リザーブのソウルコアをフィールドの #{4} に置いた (コア {1} 個、Lv{2})"
                                      else "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2})")
                else if (soul) "P{0}: コアの移動 リザーブのソウルコアをフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})"
                else "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})",
          nums: [playerNo(seat), shown[0], shown[1], shown[2], id] })
  }

  // 移す: フィールドのカード src の上のコア 1 個 (soul が true ならソウルコア) を、別のカード dst の上に直接置く
  // 「フィールドのスピリットやネクサスに置かれているコアを別のスピリットやネクサスへ移動することも可能です。」[S 7-6-1-2-2]
  // src が最低の Lv を保てなくなったら消滅する (降ろす時と同じ)
  pure def moveOverCore(s: Game, src: int, dst: int, soul: bool): Game = {
    val seat = s.player
    val p = s.board[seat]
    val n = if (soul) 0 else 1
    val p2 = putOnCard(takeFromCard(p, src, n, soul), dst, n, soul)
    val shown = findUnit(p2, dst).foldl([0, 0, 0], (acc, u) => [unitCores(u), unitLevel(u), unitBp(s, u)])
    val s2 = say(withBoard(s, seat, p2),
        { text: if (isNexus(p2, dst)) (if (soul) "P{0}: コアの移動 フィールドの #{4} の上のソウルコアを #{5} に置いた (コア {1} 個、Lv{2})"
                                       else "P{0}: コアの移動 フィールドの #{4} の上のコア 1 個を #{5} に置いた (コア {1} 個、Lv{2})")
                else if (soul) "P{0}: コアの移動 フィールドの #{4} の上のソウルコアを #{5} に置いた (コア {1} 個、Lv{2}、BP {3})"
                else "P{0}: コアの移動 フィールドの #{4} の上のコア 1 個を #{5} に置いた (コア {1} 個、Lv{2}、BP {3})",
          nums: [playerNo(seat), shown[0], shown[1], shown[2], src, dst] })
    if (p2.field.length() < p.field.length())
      say(s2, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [playerNo(seat), src] })
    else s2
  }

  // 交換: ソウルコアと、コア 1 個の場所を入れ替える。dst はコアのある場所 (フィールドのカードの id。リザーブは -1)。
  // ソウルコアは、今ある場所 (リザーブか、フィールドのカードの上) から dst へ移り、dst のコア 1 個がソウルコアのあった場所へ移る。
  // どちらの場所もコアの数は変わらないので、消滅しない
  // ([SM page11 ソウルコア Q1]「ソウルコア1個のスピリットと、コア1個のスピリットのコアを入れ替えてもいいの？」
  //  →「はい、自分のメインステップなら、「コアの移動」で消滅せずに入れ替えることができます。」)
  pure def swapSoul(s: Game, dst: int): Game = {
    val seat = s.player
    val p = s.board[seat]
    val p1 = if (p.coreReserveSoul) { ...p, coreReserveSoul: false, coreReserve: p.coreReserve + 1 }
             else { ...p, field: p.field.foldl([], (acc, u) =>
                      acc.append(if (u.soul) { ...u, soul: false, cores: u.cores + 1 } else u)) }
    val p2 = if (dst < 0) { ...p1, coreReserve: p1.coreReserve - 1, coreReserveSoul: true }
             else { ...p1, field: p1.field.foldl([], (acc, u) =>
                      acc.append(if (u.card.id == dst) { ...u, cores: u.cores - 1, soul: true } else u)) }
    // 出来事に出す番号: ソウルコアが乗っていたカード (リザーブのコアと入れ替えた時) か、コアが乗っていたカード
    val shown = if (dst < 0) p.field.select(u => u.soul).foldl(-1, (a, u) => u.card.id) else dst
    say(withBoard(s, seat, p2),
        { text: if (dst < 0) "P{0}: コアの交換 フィールドの #{1} の上のソウルコアと、リザーブのコア 1 個を入れ替えた"
                else "P{0}: コアの交換 ソウルコアと、フィールドの #{1} の上のコア 1 個を入れ替えた", nums: [playerNo(seat), shown] })
  }

  // 破壊: [bs] 破壊されたカードはトラッシュに置かれる。上のコアは持ち主のリザーブに置く [S 4-5-4、5-10-1、10-2-2-5]
  pure def destroyUnit(p: Board, id: int): Board =
    p.field.foldl({ ...p, field: [] }, (acc, u) =>
      if (u.card.id != id) { ...acc, field: acc.field.append(u) }
      else { ...acc, trush: acc.trush.append(u.card), coreReserve: acc.coreReserve + u.cores, coreReserveSoul: acc.coreReserveSoul or u.soul,
                     effects: withoutUnit(acc.effects, id) })

  // idList のうち、p のフィールドにあるカードをすべて破壊する
  pure def destroyMany(p: Board, idList: List[int]): Board = idList.foldl(p, (a, id) => destroyUnit(a, id))

  // 手札のカード id を使い始める: カードを示し、コストと軽減を確かめる [S 11-1-1-1〜11-1-1-3、11-3-1-1〜11-3-1-3]。
  // 《継召》を発揮できる時は、軽減の前に除外するカードを選ぶ [S 11-1-1-4、11-3-1-4、12-2-1-3-2]。
  // eff は使うマジックの効果 (0 [メイン] / 1 [フラッシュ]。スピリットは -1)
  pure def startUse(s: Game, seat: int, id: int, eff: int): Game = {
    val p = s.board[seat]
    val c = p.hand.select(x => x.id == id)
    val s2 = {
      ...withBoard(s, seat, { ...p, hand: p.hand.select(x => x.id != id) }),
      user: seat, pending: c, useEff: eff, exList: [], vanRed: false, vanStella: false,
      payLeft: 0, placed: 0, placedSoul: false, back: s.steps
    }
    if (c.foldl(false, (a, x) => keishoCands(p, x, []).length() > 0))
      { ...s2, steps: STEP_ASK, ask: A_KEISHO, askSeat: seat, askN: 0, picked: [] }
    else { ...s2, steps: STEP_COST }
  }

  // 手札のマジック id を《ソウルマジック》で使い始める: ソウルコア 1 個で使用コストすべてを支払う [S 12-2-1-2-1、L フレイムハリケーン Q31417]。
  // ソウルコアは、リザーブか、フィールドのカードの上から取る [SM page09]。取った結果そのカードが消滅してもよい [SM page11 コスト Q4]
  pure def startSoulUse(s: Game, seat: int, id: int, eff: int): Game = {
    val p = s.board[seat]
    val p1 = { ...p, hand: p.hand.select(x => x.id != id) }
    val p2 = if (p1.coreReserveSoul) { ...p1, coreReserveSoul: false }
             else p1.field.select(u => u.soul).foldl(p1, (a, u) => takeFromCard(a, u.card.id, 0, true))
    val s2 = {
      ...withBoard(s, seat, { ...p2, coreTrashSoul: true }),
      user: seat, pending: p.hand.select(x => x.id == id), useEff: eff, exList: [], vanRed: false, vanStella: false,
      payLeft: 0, placed: 0, placedSoul: false, back: s.steps, steps: STEP_EFFECT
    }
    say(s2, { text: "P{0}: 《ソウルマジック》 ソウルコア 1 個で支払った", nums: [playerNo(seat)] })
  }

  // 支払うコストを決める。軽減後の数が 0 なら、支払いは無い。決めた後は、支払いでシンボルが減っても変わらない [SM page11 コスト Q1]
  pure def costStep(s: Game): Game = {
    val cost = s.pending.foldl(0, (a, c) => costWith(s.board[s.user], c, s.exList))
    { ...s, payLeft: cost, steps: if (cost == 0) STEP_PAID else STEP_PAY }
  }

  // 取ったコア (n 個と、soul が true ならソウルコア) の行き先。p は取った後の Board。
  // 支払い: トラッシュに移動する [S 11-1-1-5]。乗せるコア: 置くカードの上 [S 11-1-1-6]
  pure def moved(s: Game, p: Board, n: int, soul: bool): Game =
    if (s.steps == STEP_PAY) {
      val left = s.payLeft - n - bit(soul)
      {
        ...withBoard(s, s.user, { ...p, coreTrash: p.coreTrash + n, coreTrashSoul: p.coreTrashSoul or soul }),
        payLeft: left, steps: if (left == 0) STEP_PAID else STEP_PAY
      }
    } else { ...withBoard(s, s.user, p), placed: s.placed + n, placedSoul: s.placedSoul or soul }

  // フィールドのカード id の上のコアを使う。
  // 支払いで、疲労状態の赤のスピリットが消滅したら vanRed に (ブレイククローの [メイン] が参照できる [L ブレイククロー Q31547])、
  // 【レッドステラ】を持つスピリットが消滅したら vanStella に残す (ハートアロー。先頭の注記の「AI が決めた点」)
  pure def takeCard(s: Game, id: int, n: int, soul: bool): Game = {
    val p = s.board[s.user]
    val p2 = takeFromCard(p, id, n, soul)
    val s2 = moved(s, p2, n, soul)
    val lost = if (s.steps == STEP_PAY) findUnit(p, id).select(u => u.tired and info(u.card).spirit) else []
    if (p2.field.length() < p.field.length())
      say({ ...s2, vanRed: s2.vanRed or lost.select(u => info(u.card).red).length() > 0,
                   vanStella: s2.vanStella or lost.select(u => info(u.card).stella).length() > 0 },
          { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [playerNo(s.user), id] })
    else s2
  }

  // コストを支払い終えた所。マジックは効果を発揮する。スピリットとネクサスはフィールドに置き、コアを乗せる [S 11-1-1-6、11-2-1-6]
  pure def paidStep(s: Game): Game =
    { ...s, steps: if (s.pending.foldl(false, (a, c) => info(c).magic)) STEP_EFFECT else STEP_PLACE }

  // 乗せるコアを終え、カードをフィールドに置く (回復状態で置く [S 4-5-3])。置いたカードの id は askUnit に残す
  pure def putDone(s: Game): Game = {
    val seat = s.user
    val p = s.board[seat]
    val us = s.pending.foldl([], (acc, c) => acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: false }))
    val shown = us.foldl([0, 0], (acc, u) => [unitLevel(u), unitBp(s, u)])
    say({
          ...withBoard(s, seat, { ...p, field: p.field.concat(us) }),
          askUnit: s.pending.foldl(-1, (a, c) => c.id), pending: [], placed: 0, placedSoul: false, steps: STEP_SUMMONED
        },
        { text: if (us.select(u => info(u.card).nexus).length() > 0) "P{0}: フィールドに #{4} を置いた (コア {1} 個、Lv{2})"
                else "P{0}: フィールドに #{4} を置いた (コア {1} 個、Lv{2}、BP {3})",
          nums: [playerNo(seat), s.placed + bit(s.placedSoul), shown[0], shown[1], s.pending.foldl(-1, (a, c) => c.id)] })
  }

  // STEP_ASK を終えて、位置 ph へ進む
  pure def endAsk(s: Game, ph: int): Game = { ...s, ask: A_NONE, askSeat: -1, askN: 0, picked: [], steps: ph }

  // 獅龍王レオン・ハウル の『召喚時』の後半: 指定したスピリット (idList) を破壊し、破壊した 1 体につき 1 枚ドローする
  pure def leonResolve(s: Game, idList: List[int]): Game = {
    val seat = s.user
    val me = destroyMany(s.board[seat], idList)
    val n = idList.length()
    say(endAsk(withBoard(withBoard(s, seat, drawCards(me, n)), 1 - seat, destroyMany(s.board[1 - seat], idList)), STEP_USED),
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
  pure def summonedStep(s: Game): Game = {
    val seat = s.user
    val me = s.board[seat]
    val op = s.board[1 - seat]
    val fx = findUnit(me, s.askUnit).foldl(FX_NONE, (a, u) => info(u.card).fx)
    if (fx == FX_RITENIA) {
      val limit = 4000 + 2000 * kumoRenEx(s.exList)
      if (spiritsUpTo(s, op, limit).length() == 0)
        say({ ...s, steps: STEP_USED }, { text: "P{0}: 『召喚時』 BP {1} 以下の相手のスピリットがいない", nums: [playerNo(seat), limit] })
      else { ...s, steps: STEP_ASK, ask: A_DESTROY, askSeat: seat, askN: limit, picked: [] }
    } else if (fx == FX_LEON) {
      val targets = spiritsUpTo(s, me, 4000).concat(spiritsUpTo(s, op, 4000))
      if (targets.length() <= 5) leonResolve(s, targets.foldl([], (acc, u) => acc.append(u.card.id)))
      else { ...s, steps: STEP_ASK, ask: A_LEON, askSeat: seat, askN: 4000, picked: [] }
    } else { ...s, steps: STEP_USED }
  }

  // ブレイククロー [メイン] の後半:「その後、疲労状態の自分の赤のスピリットがいるなら、自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。」
  // 「その後」の後ろは、前半を解決できなくても解決する [S 5-19-1、SM page11 効果 Q4]。
  // この支払いで消滅した疲労状態の赤のスピリットも参照できる [L ブレイククロー Q31547]。none は、前半で指定できるネクサスが無かったか (出来事の文に使う)
  pure def clawRest(s: Game, none: bool): Game = {
    val seat = s.user
    val me = s.board[seat]
    val done = { ...s, steps: STEP_USED }
    val tiredRed = s.vanRed or me.field.select(u => u.tired and info(u.card).spirit and info(u.card).red).length() > 0
    if (tiredRed and me.coreTrash > 0)
      say(withBoard(done, seat, { ...me, coreTrash: me.coreTrash - 1, coreReserve: me.coreReserve + 1 }),
          { text: "P{0}: トラッシュのコア 1 個をリザーブに置いた", nums: [playerNo(seat)] })
    else if (none) say(done, { text: "P{0}: 指定できるネクサスが無く、コアも動かない", nums: [playerNo(seat)] })
    else done
  }

  // マジックの効果を発揮する (使うカードは pending、使う効果は useEff)。指定できるものが無い時は、その部分を行わない [S 1-4-2]
  pure def effectStep(s: Game): Game = {
    val seat = s.user
    val me = s.board[seat]
    val op = s.board[1 - seat]
    val fx = usingFx(s)
    val done = { ...s, steps: STEP_USED }
    val askNexus = { ...s, steps: STEP_ASK, ask: A_NEXUS, askSeat: seat, askN: 0, picked: [] }
    if (s.useEff == 1) {
      if (fx == FX_RIPPER) {
        // ラピッドリッパー [フラッシュ]「回復状態の相手のスピリット1体を、相手が指定する。それを疲労させる。」
        if (op.field.select(u => info(u.card).spirit and not(u.tired)).length() == 0)
          say(done, { text: "P{0}: 回復状態の相手のスピリットがいない", nums: [playerNo(seat)] })
        else { ...s, steps: STEP_ASK, ask: A_TIRE, askSeat: 1 - seat, askN: 0, picked: [] }
      } else if (bpUpOf(fx) > 0) {
        // ブレイククロー・ハートアロー・ブレイズドロー・ゲートオープン、界放 [フラッシュ]
        // 「自分のスピリット1体を指定する。このターン中、それをBP+Nする。」
        if (me.field.select(u => info(u.card).spirit).length() == 0)
          say(done, { text: "P{0}: 指定できる自分のスピリットがいない", nums: [playerNo(seat)] })
        else { ...s, steps: STEP_ASK, ask: A_BPUP, askSeat: seat, askN: bpUpOf(fx), picked: [] }
      } else if (fx == FX_STORM) {
        // フレイムストーム [フラッシュ]「BP合計7000まで相手のスピリット3体までを指定する。それらを破壊する。
        //   このターンに自分のライフが減っていたなら、かわりに指定するBPを合計10000までにする。」
        { ...s, steps: STEP_ASK, ask: A_STORM, askSeat: seat, askN: if (me.lifeLost) 10000 else 7000, picked: [] }
      } else if (fx == FX_HURRICANE) {
        // フレイムハリケーン [フラッシュ]「BP7000以下の相手のスピリット1体を指定する。それを破壊する。
        //   このターンに自分のライフが減っていたなら、かわりに指定するBPを10000以下にする。」
        val limit = if (me.lifeLost) 10000 else 7000
        if (spiritsUpTo(s, op, limit).length() == 0)
          say(done, { text: "P{0}: BP {1} 以下の相手のスピリットがいない", nums: [playerNo(seat), limit] })
        else { ...s, steps: STEP_ASK, ask: A_DESTROY, askSeat: seat, askN: limit, picked: [] }
      } else done
    } else if (fx == FX_CLAW) {
      // ブレイククロー [メイン]「真界放していない相手のネクサス1つを指定する。それを破壊する。その後、…」。指定できるものが無ければ、後半だけ (clawRest)
      if (nexusTargets(op, fx).length() == 0) clawRest(s, true) else askNexus
    } else if (fx == FX_BLAZE) {
      // ブレイズドロー [メイン]「2枚ドローする。」
      say(withBoard(done, seat, drawCards(me, 2)), { text: "P{0}: {1} 枚ドロー", nums: [playerNo(seat), lesser(2, me.deck.length())] })
    } else if (fx == FX_GATE) {
      // ゲートオープン、界放 [メイン]「自分のデッキの上から4枚をオープンする。その中の継召を持つスピリットカード2枚までを手札に加える。
      //   残りは好きな順でデッキの下に戻す。」オープンは、内容を自分と相手に公開すること [SM page12 用語集]
      val n = lesser(4, me.deck.length())
      say({
            ...withBoard(s, seat, { ...me, deck: me.deck.slice(n, me.deck.length()) }),
            opened: me.deck.slice(0, n), openFresh: true,
            steps: STEP_ASK, ask: A_GATE_PICK, askSeat: seat, askN: 0, picked: []
          },
          { text: "P{0}: デッキの上から {1} 枚をオープン", nums: [playerNo(seat), n] })
    } else {
      // ハートアロー [メイン]「疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト4以下の相手のネクサス1つを指定する。それを破壊する。」
      // 条件を満たさなければ発揮しない [S 9-2-1]
      if (not(s.vanStella) and me.field.select(u => u.tired and info(u.card).spirit and info(u.card).stella).length() == 0)
        say(done, { text: "P{0}: 疲労状態の【レッドステラ】を持つ自分のスピリットがいない", nums: [playerNo(seat)] })
      else if (nexusTargets(op, fx).length() == 0) say(done, { text: "P{0}: 指定できるネクサスが無い", nums: [playerNo(seat)] })
      else askNexus
    }
  }

  // カードを使い終えた所。[bs] 使用の場合、カードはトラッシュに置かれる (マジック [S 4-4-1、SM page06])。
  // フラッシュタイミングで使った時は、もう一方の席に権利が移る [S 8-1-2-1、8-1-4-1]
  pure def usedStep(s: Game): Game = {
    val seat = s.user
    val p = s.board[seat]
    val s2 = {
      ...withBoard(s, seat, { ...p, trush: p.trush.concat(s.pending) }),
      user: -1, pending: [], useEff: -1, exList: [], vanRed: false, vanStella: false, askUnit: -1, steps: s.back
    }
    if (s.back == STEP_ATTACK_FLASH or s.back == STEP_BLOCK_FLASH) { ...s2, flashSeat: 1 - seat, passes: 0 } else s2
  }

  // ---- バトル ----
  // ATTACK_FLASH タイミングを始める。フラッシュの権利は、アタックされている側から [S 8-1-2-1]
  pure def toAttackFlash(s: Game): Game = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_ATTACK_FLASH }

  // [bs] ATTACK 宣言。スピリット 1 体を疲労させる [S 8-1-1-1]
  pure def declareAttack(s: Game, id: int): Game = {
    val p = s.board[s.player]
    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
    val s2 = { ...withBoard(s, s.player, p2), attacker: id, blocker: -1, steps: STEP_ATTACKED }
    say(s2, { text: "P{0}: #{2} でアタック (BP {1})", nums: [playerNo(s.player), findUnit(p2, id).foldl(0, (a, u) => unitBp(s2, u)), id] })
  }

  // 【ソウル覚醒】を使う: ソウルコアを、自分のフィールドのほかのカードの上かトラッシュから、アタックしているスピリットに置き、回復させる。
  // ソウルコアが離れたカードは、コアが最低の Lv コストより少なくなれば消滅する [S 5-11-1]
  pure def useAwake(s: Game): Game = {
    val seat = s.askSeat
    val p = s.board[seat]
    val p1 = if (p.coreTrashSoul) { ...p, coreTrashSoul: false }
             else p.field.select(u => u.soul and u.card.id != s.askUnit).foldl(p, (a, u) => takeFromCard(a, u.card.id, 0, true))
    val p2 = {
      ...p1, awake: true,
      field: p1.field.foldl([], (acc, u) => acc.append(if (u.card.id == s.askUnit) { ...u, soul: true, tired: false } else u))
    }
    say(withBoard(s, seat, p2), { text: "P{0}: 【ソウル覚醒】 ソウルコアを #{1} に置き、回復させた", nums: [playerNo(seat), s.askUnit] })
  }

  // 『アタック時』の効果が発揮する [S 8-1-1-2]。その後、ATTACK_FLASH タイミングへ
  //   ファルテックス [Lv2]《真界放》『アタック時』「自分の手札が5枚以下なら、1枚ドローする。」
  //   煉凰ゼクーガ [Lv1-2]【ソウル覚醒】『アタック時』「自分のフィールド/トラッシュの（ソウルコア）を、このスピリットに置ける。
  //       そうしたなら、このスピリットを回復させる。自身は【ソウル覚醒】をターンに1回しか使えない。」
  //       「置ける」なので、使うかを選ぶ [S 9-1-2]。「自身」はプレイヤー [SM page12 用語集 自分]。
  //       ソウルコアがすでにこのスピリットの上にある時は、同じカードへの移動は行われず [S 1-4-2-2]、
  //       「そうしたなら」の後ろも発揮できない [S 5-19-2-2] ので、選ぶ所を出さない。
  //       リザーブのソウルコアは対象外 (効果の文は「フィールド/トラッシュ」。リザーブはフィールドと別の領域 [S 4-1-1])
  pure def attackedStep(s: Game): Game = {
    val p = s.board[s.player]
    val a = findUnit(p, s.attacker)
    val fx = a.foldl(FX_NONE, (x, u) => info(u.card).fx)
    if (fx == FX_FALTEX and a.foldl(0, (x, u) => unitLevel(u)) == 2 and p.hand.length() <= 5 and p.deck.length() > 0)
      toAttackFlash(say(withBoard(s, s.player, drawCards(p, 1)), { text: "P{0}: 『アタック時』 1 枚ドロー", nums: [playerNo(s.player)] }))
    else if (fx == FX_ZEKU and not(p.awake)
             and (p.coreTrashSoul or p.field.select(u => u.soul and u.card.id != s.attacker).length() > 0))
      { ...s, steps: STEP_ASK, ask: A_AWAKE, askSeat: s.player, askUnit: s.attacker, askN: 0, picked: [] }
    else toAttackFlash(s)
  }

  // [bs] BLOCK 宣言。スピリット 1 体を疲労させる [S 8-1-3-1]
  pure def declareBlock(s: Game, id: int): Game = {
    val seat = 1 - s.player
    val p = s.board[seat]
    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
    say({ ...withBoard(s, seat, p2), blocker: id, steps: STEP_BLOCKED },
        { text: "P{0}: #{2} でブロック (BP {1})", nums: [playerNo(seat), findUnit(p2, id).foldl(0, (a, u) => unitBp(s, u)), id] })
  }

  // ブロックした時の効果が発揮する [S 8-1-3-2]。その後、BLOCK_FLASH タイミングへ (権利は、アタックされている側から [S 8-1-4-1])
  //   轟風ヴァルディガイヤー [Lv2]《真界放》『アタック中』「BP5000以下の相手のスピリットにブロックされた時、このスピリットを回復させる。」
  pure def blockedStep(s: Game): Game = {
    val pa = s.board[s.player]
    val a = findUnit(pa, s.attacker).select(u => info(u.card).fx == FX_VALDI and unitLevel(u) == 2 and u.tired)
    val low = findUnit(s.board[1 - s.player], s.blocker).foldl(false, (x, u) => unitBp(s, u) <= 5000)
    val s2 = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_BLOCK_FLASH }
    if (low and a.length() > 0)
      say(withBoard(s2, s.player, a.foldl(pa, (x, u) => setUnit(x, { ...u, tired: false }))),
          { text: "P{0}: BP 5000 以下にブロックされたので回復", nums: [playerNo(s.player)] })
    else s2
  }

  // バトルの解決 [S 8-1-5]。解決の後は、バトル終了へ
  pure def resolveStep(s: Game): Game = {
    val atk = s.player
    val dfn = 1 - s.player
    val pa = s.board[atk]
    val pd = s.board[dfn]
    val a = findUnit(pa, s.attacker)
    val b = findUnit(pd, s.blocker)
    val base = { ...s, steps: STEP_BATTLE_END }
    if (s.blocker < 0) {
      // [bs] ブロックしない場合、ライフ減少。アタックしているスピリットのシンボルと同じ数 [S 8-1-5-1]。
      // 減ったライフのコアはリザーブに移動 [bs、SM page08]。ライフが 0 になったら相手の勝ち [bs、S 1-3-2-1]
      // アタックしているスピリットがフィールドにいなければ、減らない (先頭の注記の「AI が決めた点」)
      val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)
      val left = pd.life - hit
      val s2 = withBoard(base, dfn, { ...pd, life: left, coreReserve: pd.coreReserve + hit, lifeLost: pd.lifeLost or hit > 0 })
      if (a.length() == 0) say(s2, txt("アタックしたスピリットがフィールドにいない (ライフは減らない)"))
      else if (left == 0)
        say({ ...s2, steps: STEP_OVER, winner: atk, attacker: -1, blocker: -1 },
            { text: "P{0} のライフが 0。P{1} の勝ち", nums: [playerNo(dfn), playerNo(atk)] })
      else say(s2, { text: "P{0} のライフ: {1} → {2}", nums: [playerNo(dfn), pd.life, left] })
    } else if (a.length() == 0 or b.length() == 0) {
      // どちらかがフィールドからいなくなっていた場合は、何もしない [S 8-1-5-2-1]
      say(base, txt("バトルするスピリットがフィールドにいない (何もしない)"))
    } else {
      // [bs] バトル解決。BP を比較し、相手の BP 以下であれば破壊される (低い方を破壊。同じなら両方 [S 8-1-6-1])
      val ba = unitBp(s, a[0])
      val bb = unitBp(s, b[0])
      say(withBoard(withBoard(base, atk, if (ba <= bb) destroyUnit(pa, s.attacker) else pa),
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
  pure def battleEndStep(s: Game): Game = {
    val atk = s.player
    val dfn = 1 - s.player
    val pa = s.board[atk]
    val pd = s.board[dfn]
    val base = { ...s, attacker: -1, blocker: -1, steps: STEP_ATTACK }
    if (findUnit(pa, s.attacker).foldl(false, (x, u) => info(u.card).fx == FX_ZEKU and unitLevel(u) == 2)
        and not(pa.zeku) and pd.life > 0) {
      val left = pd.life - 1
      val s2 = withBoard(withBoard(base, atk, { ...pa, zeku: true }),
                          dfn, { ...pd, life: left, coreReserve: pd.coreReserve + 1, lifeLost: true })
      if (left == 0)
        say({ ...s2, steps: STEP_OVER, winner: atk }, { text: "バトル終了時の効果で P{0} のライフが 0。P{1} の勝ち", nums: [playerNo(dfn), playerNo(atk)] })
      else say(s2, { text: "バトル終了時の効果で P{0} のライフ: {1} → {2}", nums: [playerNo(dfn), pd.life, left] })
    } else base
  }

  // ---- マリガン ----
  // [bs] 先攻後攻の順でマリガン (再初期化)。手札すべてをデッキに戻して並べ替え、デッキの上から 4 枚ドローする [S 6-2-1-7]
  pure def redraw(s: Game, seat: int): Game = {
    val p = s.board[seat]
    val d = shuffle(p.hand.concat(p.deck), s.rng)
    {
      ...withBoard(s, seat, {
        ...p, hand: d.out.slice(0, OPENING_HAND), deck: d.out.slice(OPENING_HAND, d.out.length()), fresh: OPENING_HAND
      }),
      rng: d.rng
    }
  }

  // 先攻が選び終えたら後攻が選ぶ [S 6-2-1-6]。後攻が選び終えたら、先攻のターンからゲームを始める [S 6-2-1-8]
  pure def mulliganNext(s: Game): Game =
    if (s.askSeat == s.first) { ...s, askSeat: 1 - s.first }
    else endAsk(s, STEP_START)

  // ---- 選択肢を選んだ結果 ----
  // オープンしたカードのうち手札に加えなかった残りを、デッキの下に戻す所へ進む (残りが無ければ使い終わり)
  pure def gateRest(s: Game): Game =
    if (s.opened.length() == 0) endAsk(s, STEP_USED) else { ...s, ask: A_GATE_BOTTOM, picked: [] }

  // STEP_ASK で、カード id を選んだ
  pure def pickChoice(s: Game, id: int): Game = {
    val seat = s.askSeat
    val me = s.board[seat]
    val op = s.board[1 - seat]
    if (s.ask == A_KEISHO) {
      // トラッシュのカードをゲームから除外する [S 12-2-1-3-1]
      val x = me.trush.select(c => c.id == id)
      say({ ...withBoard(s, seat, { ...me, trush: me.trush.select(c => c.id != id), removed: me.removed.concat(x) }),
            exList: s.exList.concat(x) },
          { text: "P{0}: 《継召》 トラッシュのカード 1 枚を除外", nums: [playerNo(seat)] })
    } else if (s.ask == A_BPUP) {
      // [bs] EFFECTS に、使っているマジックの効果を足す
      val p2 = { ...me, effects: s.pending.foldl(me.effects, (acc, c) => acc.append({ card: c, unit: id, bp: s.askN })) }
      say(endAsk(withBoard(s, seat, p2), STEP_USED), { text: "P{0}: #{2} を、このターン中 BP+{1}", nums: [playerNo(seat), s.askN, id] })
    } else if (s.ask == A_DESTROY) {
      say(endAsk(withBoard(s, 1 - seat, destroyUnit(op, id)), STEP_USED), { text: "P{0}: 相手の #{1} を破壊", nums: [playerNo(seat), id] })
    } else if (s.ask == A_STORM) {
      { ...s, picked: s.picked.append(id) }
    } else if (s.ask == A_LEON) {
      val pk = s.picked.append(id)
      if (pk.length() >= 5) leonResolve(s, pk) else { ...s, picked: pk }
    } else if (s.ask == A_TIRE) {
      val p2 = { ...me, field: me.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }
      say(endAsk(withBoard(s, seat, p2), STEP_USED), { text: "P{0}: 自分の #{1} を疲労させた", nums: [playerNo(seat), id] })
    } else if (s.ask == A_GATE_PICK) {
      val s2 = {
        ...withBoard(s, seat, { ...me, hand: me.hand.concat(s.opened.select(c => c.id == id)) }),
        opened: s.opened.select(c => c.id != id), picked: s.picked.append(id)
      }
      say(if (s2.picked.length() >= 2) gateRest(s2) else s2, { text: "P{0}: オープンしたカード 1 枚を手札に加えた", nums: [playerNo(seat)] })
    } else if (s.ask == A_GATE_BOTTOM) {
      val s2 = {
        ...withBoard(s, seat, { ...me, deck: me.deck.concat(s.opened.select(c => c.id == id)) }),
        opened: s.opened.select(c => c.id != id)
      }
      if (s2.opened.length() == 0) say(endAsk(s2, STEP_USED), { text: "P{0}: 残りをデッキの下に戻した", nums: [playerNo(seat)] }) else s2
    } else if (s.ask == A_NEXUS) {
      // ネクサスを破壊する (上のコアは、持ち主のリザーブへ)。ブレイククローは、続けて「その後」の後ろを解決する
      val s2 = say(endAsk(withBoard(s, 1 - seat, destroyUnit(op, id)), STEP_USED), { text: "P{0}: 相手のネクサス #{1} を破壊", nums: [playerNo(seat), id] })
      if (usingFx(s) == FX_CLAW) clawRest(s2, false) else s2
    } else s
  }

  // STEP_ASK で、選ぶのを終えた
  pure def pickDone(s: Game): Game =
    if (s.ask == A_KEISHO) endAsk(s, STEP_COST)
    else if (s.ask == A_STORM)
      say(endAsk(withBoard(s, 1 - s.askSeat, destroyMany(s.board[1 - s.askSeat], s.picked)), STEP_USED),
          { text: "P{0}: 相手のスピリット {1} 体を破壊", nums: [playerNo(s.askSeat), s.picked.length()] })
    else if (s.ask == A_GATE_PICK) gateRest(s)
    else s

  // STEP_ASK で、行う (yes) / 行わない を選んだ
  pure def answer(s: Game, yes: bool): Game =
    if (s.ask == A_MULLIGAN)
      mulliganNext(if (yes) say(redraw(s, s.askSeat), { text: "P{0}: 手札を引き直した", nums: [playerNo(s.askSeat)] })
                   else say(s, { text: "P{0}: 手札を引き直さない", nums: [playerNo(s.askSeat)] }))
    else if (s.ask == A_AWAKE) { ...toAttackFlash(endAsk(if (yes) useAwake(s) else s, STEP_ATTACK_FLASH)), askUnit: -1 }
    else if (s.ask == A_RITENIA) {
      val p = s.board[s.askSeat]
      val s2 = if (yes)
                 say(withBoard(s, s.askSeat, {
                       ...p, coreTrash: p.coreTrash - 1,
                       field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == s.askUnit) { ...u, cores: u.cores + 1 } else u))
                     }),
                     { text: "P{0}: 『エンドステップ』 トラッシュのコア 1 個を #{1} に置いた", nums: [playerNo(s.askSeat), s.askUnit] })
               else s
      { ...endAsk(s2, STEP_END_FX), askUnit: -1 }
    } else s

  // 選択肢 c を選んだ直後の局面 (選ばずに進む所は、まだ進めていない)
  pure def applyChoice(s: Game, c: Choice): Game = match c {
    | Play(id) => startUse(s, s.player, id, -1)
    | Use(r) => {
        val seat = if (s.steps == STEP_ATTACK_FLASH or s.steps == STEP_BLOCK_FLASH) s.flashSeat else s.player
        if (r.soul) startSoulUse(s, seat, r.id, r.eff) else startUse(s, seat, r.id, r.eff)
      }
    | EndStep =>
        // [bs] MAIN → [第 1 ターンを除く] ATTACK → [第 1 ターンを除く] MAIN → END ([S 7-7-2、7-8-2] も同じ)
        if (s.steps == STEP_MAIN1) { ...s, steps: if (s.turn == 1) STEP_END else STEP_ATTACK }
        else if (s.steps == STEP_ATTACK) { ...s, steps: STEP_MAIN2 }
        else { ...s, steps: STEP_END }
    | Attack(id) => declareAttack(s, id)
    | PassFlash =>
        // [bs] ATTACK_FLASH・BLOCK_FLASH: 2 回続けてパスするまで loop [S 8-1-2-1、8-1-4-1]。
        // 終えたら、ATTACK_FLASH は BLOCK 宣言へ、BLOCK_FLASH はバトルの解決へ。1 回目のパスなら、もう一方の席に権利が移る
        if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }
        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }
    | BlockWith(id) => declareBlock(s, id)
    // ブロックを宣言しなかった場合、BLOCK_FLASH タイミングを行わずバトルの解決へ進む [bs、S 8-1-3-1]
    | TakeLife => { ...s, steps: STEP_RESOLVE }
    | CoreReserve(n) => {
        val p = s.board[s.user]
        moved(s, { ...p, coreReserve: p.coreReserve - n }, n, false)
      }
    | SoulReserve => {
        val p = s.board[s.user]
        moved(s, { ...p, coreReserveSoul: false }, 0, true)
      }
    | CoreCard(r) => takeCard(s, r.id, r.n, false)
    | SoulCard(id) => takeCard(s, id, 0, true)
    | PutDone => putDone(s)
    | MoveDown(id) => moveDownCore(s, id, false)
    | MoveDownSoul(id) => moveDownCore(s, id, true)
    | MoveUp(id) => moveUpCore(s, id, false)
    | MoveUpSoul(id) => moveUpCore(s, id, true)
    | MoveOver(r) => moveOverCore(s, r.src, r.dst, false)
    | MoveOverSoul(r) => moveOverCore(s, r.src, r.dst, true)
    | Swap(id) => swapSoul(s, id)
    | Pick(id) => pickChoice(s, id)
    | PickDone => pickDone(s)
    | Yes => answer(s, true)
    | No => answer(s, false)
  }

  // 選ばずに進む所を 1 つ進める。done は「誰かが選ぶ所、または終了」に着いたか。
  // 選べるものが 1 つしか無い所も選ばずに進める (メインステップを除く。先頭の注記の「AI が決めた点」)
  pure def auto1(s: Game): { s: Game, done: bool } =
    if (s.steps == STEP_OVER or s.steps == STEP_MAIN1 or s.steps == STEP_MAIN2) { s: s, done: true }
    else if (s.steps == STEP_START) { s: startStep(s), done: false }
    else if (s.steps == STEP_CORE) { s: coreStep(s), done: false }
    else if (s.steps == STEP_DRAW) { s: drawStep(s), done: false }
    else if (s.steps == STEP_REFRESH) { s: refreshStep(s), done: false }
    else if (s.steps == STEP_END) { s: endStep(s), done: false }
    else if (s.steps == STEP_END_FX) { s: endFxStep(s), done: false }
    else if (s.steps == STEP_TURN_END) { s: turnEndStep(s), done: false }
    else if (s.steps == STEP_COST) { s: costStep(s), done: false }
    else if (s.steps == STEP_PAID) { s: paidStep(s), done: false }
    else if (s.steps == STEP_EFFECT) { s: effectStep(s), done: false }
    else if (s.steps == STEP_SUMMONED) { s: summonedStep(s), done: false }
    else if (s.steps == STEP_USED) { s: usedStep(s), done: false }
    else if (s.steps == STEP_ATTACKED) { s: attackedStep(s), done: false }
    else if (s.steps == STEP_BLOCKED) { s: blockedStep(s), done: false }
    else if (s.steps == STEP_RESOLVE) { s: resolveStep(s), done: false }
    else if (s.steps == STEP_BATTLE_END) { s: battleEndStep(s), done: false }
    else {
      val cs = choices(s)
      if (cs.length() == 1) { s: applyChoice(s, cs[0]), done: false } else { s: s, done: true }
    }

  // 続けて進める回数の上限。足りているかは、inv の「誰かが選ぶ所まで進んでいる」が確認する
  // (フラッシュで使ったマジックの支払いから、効果・パス・ブロック・解決・バトル終了・ステップの終わりまで続く時が長い)
  pure val MAX_AUTO = 48

  // 誰かが選ぶ所 (または終了) まで進める
  pure def advance(s0: Game): Game =
    range(0, MAX_AUTO).foldl({ s: s0, done: false }, (acc, _) => if (acc.done) acc else auto1(acc.s)).s

  // [bs] 初期状態: デッキから 4 枚ドロー、ライフのコア 5 個、リザーブのコア 4 個 (うち 1 個はソウルコア)
  pure def newBoard(cards: List[DeckCard]): Board = {
    deck: cards.slice(OPENING_HAND, cards.length()), hand: cards.slice(0, OPENING_HAND), field: [], trush: [], removed: [],
    life: LIFE, coreReserve: RESERVE_CORES, coreReserveSoul: true, coreTrash: 0, coreTrashSoul: false, effects: [], fromVoid: 0,
    fresh: 0, lifeLost: false, awake: false, zeku: false
  }

  // 最初の局面: それぞれのデッキを並べ替え [bs、S 6-2-1-2]、先攻を seed から決め [bs]、先攻がマリガンを選ぶ所から始める [bs、S 6-2-1-6]
  pure def initial(seed: int): Game = {
    val d0 = shuffle(deckCards(0), normSeed(seed))
    val d1 = shuffle(deckCards(1), d0.rng)
    val r = nextRng(d1.rng)
    val first = rngBelow(r, 2)
    advance({
      board: [newBoard(d0.out), newBoard(d1.out)],
      first: first, player: first, turn: 1, steps: STEP_ASK, rng: r,
      user: -1, pending: [], useEff: -1, exList: [], vanRed: false, vanStella: false,
      payLeft: 0, placed: 0, placedSoul: false, back: STEP_MAIN1,
      ask: A_MULLIGAN, askSeat: first, askN: 0, askUnit: -1, picked: [], opened: [], openFresh: false, scan: 0,
      trail: [], repeat: false,
      attacker: -1, blocker: -1, flashSeat: -1, passes: 0, winner: -1,
      notes: [{ text: "先攻は P{0}", nums: [playerNo(first)] }]
    })
  }

  // 選ぶ直前の局面にする: 出来事を空にし、選ぶ席が持っている手札と、オープンしているカードを「見た」ことにする
  pure def seen(s: Game): Game = {
    val a = actor(s)
    val s1 = { ...s, notes: [], openFresh: false }
    if (a < 0) s1 else withBoard(s1, a, { ...s1.board[a], fresh: 0 })
  }

  // ---- 同一局面 [U] ----
  // コアの移動・交換の選択肢か。前と同じ局面に戻れるのは、これだけを続けて選んでいる間
  pure def isCoreMove(c: Choice): bool = match c {
    | MoveDown(_) => true
    | MoveDownSoul(_) => true
    | MoveUp(_) => true
    | MoveUpSoul(_) => true
    | MoveOver(_) => true
    | MoveOverSoul(_) => true
    | Swap(_) => true
    | _ => false
  }

  // 局面の控え: ターンを進めている席のフィールドの UNIT ごとに、id・コアの数・ソウルコアの有無を 1 つの数にしたもの (UNIT は id で区別する [bs])。
  // コアの移動・交換だけで進む間は、これが同じなら局面が同じ (残った UNIT の並び順・疲労・受けている効果は変わらず、消滅した UNIT は
  // 受けていた効果ごと無くなって、カードを使うまで戻らない。カードとコアの合計も変わらず、動くのはその席のフィールド・リザーブ・
  // 消滅したカードが移るトラッシュだけなので、フィールドの内容から残りも決まる)。
  // コアは 1000 個未満 (ターンごとに 1 個しか増えず、デッキは 40 枚)
  pure def placeKey(s: Game): List[int] =
    s.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))

  // 局面 s でコアの移動・交換をした後の局面 n に、控え (trail) と印 (repeat) を付ける
  pure def markRepeat(s: Game, n: Game): Game = {
    val past = if (s.trail.length() == 0) [placeKey(s)] else s.trail
    val key = placeKey(n)
    val again = past.select(k => k == key).length() > 0
    { ...n, trail: if (again) past else past.append(key), repeat: again }
  }

  // 局面 s が、すでに現れた局面と同じか
  pure def repeated(s: Game): bool = s.repeat

  // 選択肢 c を選んだ次の局面 (次に誰かが選ぶ所まで進めた結果)。コアの移動・交換の後は、同じメインステップのまま (進める所は無い)
  pure def nextState(s: Game, c: Choice): Game =
    if (isCoreMove(c)) markRepeat(s, applyChoice(seen(s), c))
    else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))

  // ---- PC の選び方 [U2] ----
  // PC が、評価値が今の局面より上がる時だけ選ぶ選択肢か (コアの移動・交換)。上がるかどうかはサーバーが決める (server/src/Model.kt):
  // 選んだ直後の局面の評価値を、今の局面 (上の seen の形) の評価値と、選ぶ席から見た値で比べる
  pure def needsGain(c: Choice): bool = isCoreMove(c)

  // ---- 先読み用 ----
  // 席 seat から見えない部分を、seed から決まる順に並べ直した局面。
  // 自分のデッキの並びと、相手の手札 + デッキ (どちらにあるかが seat に分からないので、合わせて並べ直してから同じ枚数に分け直す)。
  // マリガンの並べ替えに使う乱数の状態も変える
  pure def determinize(s: Game, seat: int, seed: int): Game = {
    val opp = 1 - seat
    val me = s.board[seat]
    val op = s.board[opp]
    val mine = shuffle(me.deck, normSeed(seed))
    val pool = shuffle(op.hand.concat(op.deck), mine.rng)
    val n = op.hand.length()
    {
      ...s,
      rng: pool.rng,
      board: s.board.replaceAt(seat, { ...me, deck: mine.out })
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
  pure def unitToken(s: Game, zone: int, u: Unit): Token = {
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
  pure def effectTokens(s: Game, zone: int, p: Board): List[Token] =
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
  pure def exInTrush(p: Board): int = p.trush.select(x => info(x).exColors.length() > 0).length()

  // 複数のスピリットを 1 体ずつ指定する効果 (A_STORM、A_LEON) の途中は、指定し終えたスピリットを破壊した後の形にして入力にする。
  // 指定したスピリットは選び終えた時に必ず破壊されるので、先の進み方は同じ。こうすると、どれを指定したかが評価値に出る
  pure def settled(s: Game): Game =
    if (s.ask == A_STORM or s.ask == A_LEON)
      { ...s, board: s.board.foldl([], (acc, p) => acc.append(destroyMany(p, s.picked))) }
    else s

  // 同一局面の控えと印 (trail、repeat) は入れない (同じ局面なら、評価値も同じにする)。
  // globals の並び (me は seat、op は相手):
  //   ライフ (me, op) / デッキの枚数 (me, op) / 手札の枚数 (me, op) / リザーブのコア (me, op) / リザーブにソウルコアがあるか (me, op) /
  //   トラッシュのコア (me, op) / トラッシュにソウルコアがあるか (me, op) / トラッシュのカードの枚数 (me, op) /
  //   フィールドのコアの合計 (me, op) / トラッシュの EX シンボルを持つカードの枚数 (me, op) / 除外したカードの枚数 (me, op) /
  //   このターンにライフが減ったか (me, op) / 【ソウル覚醒】を使ったか (me, op) / ゼクーガのバトル終了時の効果を使ったか (me, op) /
  //   ターンの番号 / 自分のターンか / 自分が選ぶ番か / 自分が先攻か /
  //   位置が STEP_MAIN1 / STEP_ATTACK / STEP_MAIN2 / STEP_PAY / STEP_PLACE / STEP_ATTACK_FLASH / STEP_BLOCK / STEP_BLOCK_FLASH / STEP_ASK か (9 個) /
  //   ask が A_MULLIGAN 〜 A_NEXUS のそれぞれか (12 個) /
  //   自分がカードを使っている途中か / 相手が途中か / 残りの支払い / 乗せたコア / passes /
  //   使っている効果が [メイン] か / [フラッシュ] か / askN / 選び終えた数 / この継召で除外した枚数 /
  //   バトル中か / アタックしているスピリットの BP / そのシンボルの数 / ブロックされたか / ブロックしているスピリットの BP /
  //   伏せている自分の手札の枚数 / オープンしているカードの枚数 /
  //   使っているカードは、1 回目のメインステップで使ったものか / 2 回目のメインステップか /
  //   支払いで疲労状態の赤のスピリットが消滅したか (ブレイククロー) / 【レッドステラ】を持つスピリットが消滅したか (ハートアロー) /
  //   この継召で除外した、紅雲・煉翼を持つカードの EX シンボルの数 (リテニア)
  // tokens: 自分の手札 (末尾の fresh 枚は伏せる) / 自分のフィールド / 相手のフィールド /
  //         使っている途中のカード (A_RITENIA の間は、コアを置くかを選んでいるスピリット) /
  //         オープンしているカード (openFresh の間は伏せる) / トラッシュ (自分、相手) / 除外エリア (自分、相手) /
  //         アタックしているスピリット / ブロックしているスピリット / 続いている効果 (自分、相手)
  pure def encode(s0: Game, seat: int): Encoding = {
    val s = settled(s0)
    val opp = 1 - seat
    val me = s.board[seat]
    val op = s.board[opp]
    val shown = me.hand.length() - me.fresh
    val t0 = range(0, me.hand.length()).foldl([], (acc, i) =>
      acc.append(if (i < shown) deckCardToken(0, me.hand[i]) else hiddenHand))
    val t1 = me.field.foldl(t0, (acc, u) => acc.append(unitToken(s, 1, u)))
    val t2 = op.field.foldl(t1, (acc, u) => acc.append(unitToken(s, 2, u)))
    val asked = if (s.ask == A_RITENIA) findUnit(s.board[s.askSeat], s.askUnit) else []
    val t3 = asked.foldl(s.pending.foldl(t2, (acc, c) => acc.append(deckCardToken(3, c))), (acc, u) => acc.append(unitToken(s, 3, u)))
    val t4 = s.opened.foldl(t3, (acc, c) => acc.append(if (s.openFresh) hiddenOpen else deckCardToken(4, c)))
    val t5 = me.trush.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))
    val t6 = op.trush.foldl(t5, (acc, c) => acc.append(deckCardToken(6, c)))
    val t7 = me.removed.foldl(t6, (acc, c) => acc.append(deckCardToken(7, c)))
    val t8 = op.removed.foldl(t7, (acc, c) => acc.append(deckCardToken(8, c)))
    val atk = findUnit(s.board[s.player], s.attacker)
    val blk = findUnit(s.board[1 - s.player], s.blocker)
    val t9 = atk.foldl(t8, (acc, u) => acc.append(unitToken(s, 9, u)))
    val t10 = blk.foldl(t9, (acc, u) => acc.append(unitToken(s, 10, u)))
    {
      globals: [
        me.life, op.life, me.deck.length(), op.deck.length(), me.hand.length(), op.hand.length(),
        me.coreReserve, op.coreReserve, bit(me.coreReserveSoul), bit(op.coreReserveSoul),
        me.coreTrash, op.coreTrash, bit(me.coreTrashSoul), bit(op.coreTrashSoul),
        me.trush.length(), op.trush.length(), fieldCores(me), fieldCores(op),
        exInTrush(me), exInTrush(op), me.removed.length(), op.removed.length(),
        bit(me.lifeLost), bit(op.lifeLost), bit(me.awake), bit(op.awake), bit(me.zeku), bit(op.zeku),
        s.turn, bit(s.player == seat), bit(actor(s) == seat), bit(s.first == seat),
        bit(s.steps == STEP_MAIN1), bit(s.steps == STEP_ATTACK), bit(s.steps == STEP_MAIN2), bit(s.steps == STEP_PAY),
        bit(s.steps == STEP_PLACE), bit(s.steps == STEP_ATTACK_FLASH), bit(s.steps == STEP_BLOCK), bit(s.steps == STEP_BLOCK_FLASH),
        bit(s.steps == STEP_ASK)
      ].concat(range(1, ASK_COUNT + 1).foldl([], (acc, a) => acc.append(bit(s.ask == a)))).concat([
        bit(s.user == seat), bit(s.user == opp), s.payLeft, s.placed + bit(s.placedSoul), s.passes,
        bit(s.useEff == 0), bit(s.useEff == 1), s.askN, s.picked.length(), s.exList.length(),
        bit(s.attacker >= 0), atk.foldl(0, (a, u) => unitBp(s, u)), atk.foldl(0, (a, u) => info(u.card).symbols),
        bit(s.blocker >= 0), blk.foldl(0, (a, u) => unitBp(s, u)),
        me.fresh, s.opened.length(),
        bit(s.user >= 0 and s.back == STEP_MAIN1), bit(s.user >= 0 and s.back == STEP_MAIN2),
        bit(s.vanRed), bit(s.vanStella), kumoRenEx(s.exList)
      ]),
      tokens: t10.concat(effectTokens(s, 11, me)).concat(effectTokens(s, 12, op))
    }
  }

  // ---- 画面表示 ----
  // フィールドのカード (UNIT) 1 枚の表示。#番号 は UNIT の id [bs: カードNoや名前では区別がつかないので連番を振る]
  pure def unitItem(s: Game, u: Unit): Item = {
    val f = faceOf(u.card)
    val up = effectBp(s, u.card.id)
    {
      id: u.card.id, face: true, label: txt(f.name),
      detail: { text: if (info(u.card).nexus) "#{5} / コスト {0} / コア {1} / Lv{2}"
                      else if (up > 0) "#{5} / コスト {0} / コア {1} / Lv{2} / BP {3} (うち {4} はこのターン中)"
                      else "#{5} / コスト {0} / コア {1} / Lv{2} / BP {3}",
                nums: [f.cost, unitCores(u), unitLevel(u), unitBp(s, u), up, u.card.id] },
      tags: (if (u.tired) ["疲労"] else []).concat(if (u.soul) ["ソウルコア"] else [])
        .concat(if (u.card.id == s.attacker) ["アタック中"] else [])
        .concat(if (u.card.id == s.blocker) ["ブロック中"] else [])
        .concat(if ((s.ask == A_STORM or s.ask == A_LEON) and s.picked.select(x => x == u.card.id).length() > 0) ["指定済み"] else [])
    }
  }

  // 使っている途中のカードの印: 使ったステップと、マジックの使う効果
  pure def useTags(s: Game): List[str] =
    [if (s.back == STEP_MAIN1) "メイン" else if (s.back == STEP_MAIN2) "メイン 2 回目" else if (s.back == STEP_ATTACK_FLASH) "ブロック前" else "ブロック後"]
      .concat(if (s.useEff == 0) ["[メイン]"] else if (s.useEff == 1) ["[フラッシュ]"] else [])

  // [bs] EFFECTS の効果 1 つの表示: 発揮したカードの名前、指定したスピリットの番号と BP+N、期限、指定したスピリットの名前。
  // カードそのものは別の置き場 (トラッシュなど) にも出ているので、カードを区別する番号は付けない (-1)
  pure def effectItem(p: Board, e: Lasting): Item = {
    id: -1, face: true, label: txt(faceOf(e.card).name), detail: { text: "#{1} に BP+{0}", nums: [e.bp, e.unit] },
    tags: ["このターン中", "指定したスピリット:"].concat(findUnit(p, e.unit).foldl([], (acc, u) => acc.append(faceOf(u.card).name)))
  }

  // 席 seat の側の表示。手札は、席 viewer が持ち主でなければ裏向き。
  // 置き場の並び: フィールド / 手札 / 使っているカード / トラッシュ / 除外 / オープン / 続いている効果
  pure def sideView(s: Game, seat: int, viewer: int): Side = {
    val p = s.board[seat]
    {
      name: if (seat == 0) (if (s.first == 0) "P1 (先攻)" else "P1 (後攻)")
            else (if (s.first == 1) "P2 (先攻)" else "P2 (後攻)"),
      counters: [
        { name: "ライフ", value: p.life },
        { name: "リザーブ", value: p.coreReserve },
        { name: "リザーブのソウルコア", value: bit(p.coreReserveSoul) },
        { name: "トラッシュのコア", value: p.coreTrash },
        { name: "トラッシュのソウルコア", value: bit(p.coreTrashSoul) },
        { name: "デッキ", value: p.deck.length() },
        { name: "手札", value: p.hand.length() }
      ]
        // ターンごとの記録は、ある時だけ出す (盤面だけで状況が分かるように。経過を見なくてよい)
        .concat(if (p.lifeLost) [{ name: "このターンにライフ減少", value: 1 }] else [])
        .concat(if (p.awake) [{ name: "【ソウル覚醒】使用済み", value: 1 }] else [])
        .concat(if (p.zeku) [{ name: "煉凰ゼクーガの終了時の効果 使用済み", value: 1 }] else []),
      zones: [
        { name: "フィールド", items: p.field.foldl([], (acc, u) => acc.append(unitItem(s, u))) },
        { name: "手札", items: p.hand.foldl([], (acc, c) => acc.append(if (seat == viewer) cardItem(c, []) else backItem)) },
        { name: "使っているカード",
          items: if (s.user == seat) s.pending.foldl([], (acc, c) => acc.append(cardItem(c, useTags(s)))) else [] },
        { name: "トラッシュ", items: p.trush.foldl([], (acc, c) => acc.append(cardItem(c, []))) },
        { name: "除外", items: p.removed.foldl([], (acc, c) => acc.append(cardItem(c, []))) },
        { name: "オープン",
          items: if (s.user == seat) s.opened.foldl([], (acc, c) => acc.append(cardItem(c, []))) else [] },
        { name: "続いている効果", items: p.effects.foldl([], (acc, e) => acc.append(effectItem(p, e))) }
      ]
    }
  }

  // STEP_ASK の時の、今の状況の文
  pure def askMessage(s: Game): Text =
    if (s.ask == A_MULLIGAN) { text: "P{0} が、最初の手札を引き直すかを選ぶ", nums: [playerNo(s.askSeat)] }
    else if (s.ask == A_KEISHO)
      { text: "ターン {0}: P{1} が《継召》で除外するカードを選ぶ (今 {2} 枚)", nums: [s.turn, playerNo(s.askSeat), s.exList.length()] }
    else if (s.ask == A_BPUP)
      { text: "ターン {0}: P{1} が、BP+{2} する自分のスピリットを指定する", nums: [s.turn, playerNo(s.askSeat), s.askN] }
    else if (s.ask == A_DESTROY)
      { text: "ターン {0}: P{1} が、破壊する BP {2} 以下の相手のスピリットを指定する", nums: [s.turn, playerNo(s.askSeat), s.askN] }
    else if (s.ask == A_STORM)
      { text: "ターン {0}: P{1} が、破壊する相手のスピリットを指定する (BP 合計 {2} まで、3 体まで。今 {3} 体)",
        nums: [s.turn, playerNo(s.askSeat), s.askN, s.picked.length()] }
    else if (s.ask == A_LEON)
      { text: "ターン {0}: P{1} が、破壊する BP {2} 以下のスピリット 5 体を指定する (今 {3} 体)",
        nums: [s.turn, playerNo(s.askSeat), s.askN, s.picked.length()] }
    else if (s.ask == A_TIRE)
      { text: "ターン {0}: P{1} が、疲労させる自分のスピリットを指定する", nums: [s.turn, playerNo(s.askSeat)] }
    else if (s.ask == A_GATE_PICK)
      { text: "ターン {0}: P{1} が、オープンした中から手札に加えるカードを選ぶ (2 枚まで。今 {2} 枚)",
        nums: [s.turn, playerNo(s.askSeat), s.picked.length()] }
    else if (s.ask == A_GATE_BOTTOM)
      { text: "ターン {0}: P{1} が、デッキの下に戻すカードを順に選ぶ (残り {2} 枚)", nums: [s.turn, playerNo(s.askSeat), s.opened.length()] }
    else if (s.ask == A_NEXUS) { text: "ターン {0}: P{1} が、破壊する相手のネクサスを指定する", nums: [s.turn, playerNo(s.askSeat)] }
    else if (s.ask == A_AWAKE) { text: "ターン {0}: P{1} が【ソウル覚醒】を使うかを選ぶ", nums: [s.turn, playerNo(s.askSeat)] }
    else if (s.ask == A_RITENIA)
      { text: "ターン {0}: P{1} が、トラッシュのコア 1 個をスピリットに置くかを選ぶ", nums: [s.turn, playerNo(s.askSeat)] }
    else txt("")

  // 今の状況の文
  pure def messageOf(s: Game): Text =
    if (s.steps == STEP_OVER) { text: "P{0} の勝ち (ターン {1})", nums: [playerNo(s.winner), s.turn] }
    else if (s.steps == STEP_MAIN1) { text: "ターン {0} (P{1}): メインステップ", nums: [s.turn, playerNo(s.player)] }
    else if (s.steps == STEP_ATTACK) { text: "ターン {0} (P{1}): アタックステップ", nums: [s.turn, playerNo(s.player)] }
    else if (s.steps == STEP_MAIN2) { text: "ターン {0} (P{1}): メインステップ (2 回目)", nums: [s.turn, playerNo(s.player)] }
    else if (s.steps == STEP_PAY) { text: "ターン {0}: P{1} がコストを支払う (残り {2})", nums: [s.turn, playerNo(s.user), s.payLeft] }
    else if (s.steps == STEP_PLACE)
      { text: "ターン {0}: P{1} が、置くカードに乗せるコアを選ぶ (今 {2} 個)", nums: [s.turn, playerNo(s.user), s.placed + bit(s.placedSoul)] }
    else if (s.steps == STEP_ATTACK_FLASH)
      { text: "ターン {0}: フラッシュタイミング (ブロックの前)。P{1} の番", nums: [s.turn, playerNo(s.flashSeat)] }
    else if (s.steps == STEP_BLOCK) { text: "ターン {0}: P{1} がブロックするかを選ぶ", nums: [s.turn, playerNo(1 - s.player)] }
    else if (s.steps == STEP_BLOCK_FLASH)
      { text: "ターン {0}: フラッシュタイミング (ブロックの後)。P{1} の番", nums: [s.turn, playerNo(s.flashSeat)] }
    else if (s.steps == STEP_ASK) askMessage(s)
    else txt("")

  // sides は席の順に並べる (PC 同士の自動進行の表示は、席 1 の側を view(s, 1) から、それ以外を view(s, 0) から取る)
  pure def view(s: Game, viewer: int): View = {
    title: "bs.md の STANDARD rule (評価専用)",
    message: messageOf(s),
    note: if (s.notes.length() == 0) txt("") else s.notes[s.notes.length() - 1],
    notes: s.notes,
    sides: [sideView(s, 0, viewer), sideView(s, 1, viewer)]
  }

  // STEP_ASK の選択肢の表示名
  pure def askLabel(s: Game, c: Choice): Desc = match c {
    | Pick(id) =>
        if (s.ask == A_KEISHO) { label: txt("継召: トラッシュの {card} を除外"), item: id }
        else if (s.ask == A_BPUP) { label: { text: "指定: {card} #{1} を BP+{0}", nums: [s.askN, id] }, item: id }
        else if (s.ask == A_TIRE) { label: { text: "指定: {card} #{0} を疲労させる", nums: [id] }, item: id }
        else if (s.ask == A_GATE_PICK) { label: txt("手札に加える: {card}"), item: id }
        else if (s.ask == A_GATE_BOTTOM) { label: txt("デッキの下に戻す: {card}"), item: id }
        else if (s.ask == A_NEXUS) { label: { text: "指定: {card} #{0} を破壊", nums: [id] }, item: id }
        else {
          label: {
            text: "指定: {card} #{1} (BP {0}) を破壊",
            nums: [s.board[0].field.concat(s.board[1].field).select(u => u.card.id == id).foldl(0, (a, u) => unitBp(s, u)), id]
          },
          item: id
        }
    | PickDone =>
        if (s.ask == A_KEISHO)
          { label: { text: "継召: 除外はここまで (支払うコスト {0})",
                     nums: [s.pending.foldl(0, (a, x) => costWith(s.board[s.askSeat], x, s.exList))] }, item: -1 }
        else if (s.ask == A_GATE_PICK) { label: txt("手札に加えるのはここまで"), item: -1 }
        else { label: { text: "指定はここまで ({0} 体を破壊)", nums: [s.picked.length()] }, item: -1 }
    | Yes =>
        if (s.ask == A_MULLIGAN) { label: txt("手札を引き直す"), item: -1 }
        else if (s.ask == A_AWAKE) { label: { text: "【ソウル覚醒】: ソウルコアを {card} #{0} に置いて回復させる", nums: [s.askUnit] }, item: s.askUnit }
        else { label: { text: "トラッシュのコア 1 個を {card} #{0} に置く", nums: [s.askUnit] }, item: s.askUnit }
    | No =>
        if (s.ask == A_MULLIGAN) { label: txt("手札を引き直さない"), item: -1 }
        else if (s.ask == A_AWAKE) { label: txt("【ソウル覚醒】を使わない"), item: -1 }
        else { label: txt("コアを置かない"), item: -1 }
    | _ => { label: txt(""), item: -1 }
  }

  // 選択肢の表示名と、対応するカードの id (無ければ -1)。{card} は、配信の時にサーバーが item のカードの名前に置き換える
  pure def describe(s: Game, c: Choice): Desc = match c {
    | Play(id) => {
        val p = s.board[s.player]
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
        val p = s.board[if (s.steps == STEP_ATTACK_FLASH or s.steps == STEP_BLOCK_FLASH) s.flashSeat else s.player]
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
        if (s.steps == STEP_MAIN1) { label: txt("メインステップを終える"), item: -1 }
        else if (s.steps == STEP_ATTACK) { label: txt("アタックステップを終える"), item: -1 }
        else { label: txt("メインステップ (2 回目) を終える"), item: -1 }
    | Attack(id) => {
        // 表示する BP は、アタックしている間の数 (『アタック中』の BP+ を含む)
        label: { text: "アタック: {card} #{1} (BP {0})",
                 nums: [findUnit(s.board[s.player], id).foldl(0, (a, u) => unitBp({ ...s, attacker: id }, u)), id] },
        item: id
      }
    | PassFlash => { label: txt("フラッシュ: パス"), item: -1 }
    | BlockWith(id) => {
        label: { text: "ブロック: {card} #{1} (BP {0})", nums: [findUnit(s.board[1 - s.player], id).foldl(0, (a, u) => unitBp(s, u)), id] },
        item: id
      }
    | TakeLife => { label: txt("ブロックしない"), item: -1 }
    | CoreReserve(n) => {
        label: { text: if (s.steps == STEP_PAY) "支払い: リザーブのコア {0} 個" else "乗せる: リザーブのコア {0} 個", nums: [n] },
        item: -1
      }
    | SoulReserve =>
        { label: txt(if (s.steps == STEP_PAY) "支払い: リザーブのソウルコア" else "乗せる: リザーブのソウルコア"), item: -1 }
    | CoreCard(r) => {
        label: { text: if (s.steps == STEP_PAY) "支払い: {card} #{1} の上のコア {0} 個" else "乗せる: {card} #{1} の上のコア {0} 個", nums: [r.n, r.id] },
        item: r.id
      }
    | SoulCard(id) =>
        { label: { text: if (s.steps == STEP_PAY) "支払い: {card} #{0} の上のソウルコア" else "乗せる: {card} #{0} の上のソウルコア", nums: [id] }, item: id }
    | PutDone => { label: txt("乗せるコアはここまで"), item: -1 }
    | MoveDown(id) => { label: { text: "移動: {card} #{0} の上のコア 1 個をリザーブへ", nums: [id] }, item: id }
    | MoveDownSoul(id) => { label: { text: "移動: {card} #{0} の上のソウルコアをリザーブへ", nums: [id] }, item: id }
    | MoveUp(id) => { label: { text: "移動: リザーブのコア 1 個を {card} #{0} へ", nums: [id] }, item: id }
    | MoveUpSoul(id) => { label: { text: "移動: リザーブのソウルコアを {card} #{0} へ", nums: [id] }, item: id }
    // {card} に入るのは item のカード (移す元) の名前だけなので、移す先は番号で示す
    | MoveOver(r) => { label: { text: "移動: {card} #{0} の上のコア 1 個を #{1} へ", nums: [r.src, r.dst] }, item: r.src }
    | MoveOverSoul(r) => { label: { text: "移動: {card} #{0} の上のソウルコアを #{1} へ", nums: [r.src, r.dst] }, item: r.src }
    | Swap(id) =>
        // リザーブのコアと入れ替える時は、ソウルコアが乗っているカードを示す
        if (id < 0) {
          val holder = s.board[s.player].field.select(u => u.soul).foldl(-1, (a, u) => u.card.id)
          { label: { text: "交換: {card} #{0} の上のソウルコアと、リザーブのコア 1 個", nums: [holder] }, item: holder }
        } else { label: { text: "交換: ソウルコアと、{card} #{0} の上のコア 1 個", nums: [id] }, item: id }
    | _ => askLabel(s, c)
  }

  // ---- この進行で常に成り立つ条件 (確認用) ----
  // 席 seat のターンが始まった回数 (今のターンを含む)
  pure def turnsOf(s: Game, seat: int): int = if (seat == s.first) (s.turn + 1) / 2 else s.turn / 2

  // カードを使っている途中に出る STEP_ASK か (A_KEISHO 〜 A_GATE_BOTTOM と A_NEXUS)
  pure def isUseAsk(a: int): bool = (a >= A_KEISHO and a <= A_GATE_BOTTOM) or a == A_NEXUS

  pure def boardOk(s: Game, seat: int): bool = {
    val p = s.board[seat]
    val using = if (s.user == seat) s.pending.concat(s.opened) else []
    val onField = p.field.foldl([], (acc, u) => acc.append(u.card))
    and {
      // カードは、デッキ・手札・フィールド・トラッシュ・除外・使っている途中・オープン のどこかに 1 枚ずつある
      sameCards(p.deck.concat(p.hand).concat(onField).concat(p.trush).concat(p.removed).concat(using), seat),
      // コアの数は、最初の ライフ 5 + リザーブ 3 と、ボイドから置いた数の合計
      p.life + p.coreReserve + p.coreTrash + p.field.foldl(0, (a, u) => a + u.cores) + (if (s.user == seat) s.placed else 0)
        == LIFE + RESERVE_CORES + p.fromVoid,
      // ソウルコアは 1 個 [S 5-7-3]
      bit(p.coreReserveSoul) + bit(p.coreTrashSoul) + p.field.foldl(0, (a, u) => a + bit(u.soul))
        + bit(s.user == seat and s.placedSoul) == 1,
      p.life >= 0, p.coreReserve >= 0, p.coreTrash >= 0, p.life <= LIFE,
      // 伏せる手札の枚数は、手札の枚数まで
      p.fresh >= 0, p.fresh <= p.hand.length(),
      // 除外したカードは、EX シンボルを持つ
      p.removed.foldl(true, (ok, c) => ok and info(c).exColors.length() > 0),
      // フィールドのカードは、最低の Lv コスト以上のコアを持つ
      p.field.foldl(true, (ok, u) => ok and u.cores >= 0 and unitCores(u) >= info(u.card).lv1),
      // 続いている効果: 指定したスピリットはフィールドにいる [S 4-1-4]。発揮したカードは、トラッシュか除外エリアにある
      p.effects.foldl(true, (ok, e) => ok and e.bp > 0 and findUnit(p, e.unit).length() == 1
                                        and p.trush.concat(p.removed).select(c => c == e.card).length() == 1),
      // フィールドのカードの Token は、bs/card.qnt の fieldToken の現在の BP を unitBp に替えたものと同じ
      p.field.foldl(true, (ok, u) => {
        val t = fieldToken(1, u.card.kind, asFieldCard(u), vocab)
        ok and unitToken(s, 1, u) == { ...t, nums: t.nums.replaceAt(NUM_COUNT - 3, unitBp(s, u)) }
      }),
      // 終了していなければ: ボイドから置いたコアは、ターンの回数で決まる (ターン 1 はコアステップなし)
      (s.steps != STEP_OVER) implies (p.fromVoid == turnsOf(s, seat) - (if (seat == s.first) 1 else 0)),
    }
  }

  pure def stateOk(s: Game): bool = and {
    s.board.length() == 2,
    boardOk(s, 0),
    boardOk(s, 1),
    s.player == 0 or s.player == 1,
    s.first == 0 or s.first == 1,
    s.turn >= 1,
    // カードを使っている途中なのは、支払い・乗せるコア・使っている途中の STEP_ASK の間だけ
    (s.user >= 0) iff (s.steps == STEP_PAY or s.steps == STEP_PLACE or (s.steps == STEP_ASK and isUseAsk(s.ask))),
    s.pending.length() <= 1,
    (s.pending.length() == 1) implies (s.user >= 0),
    (s.steps == STEP_PAY or s.steps == STEP_PLACE) implies (s.pending.length() == 1),
    (s.user < 0) implies (s.useEff == -1 and s.exList.length() == 0 and s.opened.length() == 0 and not(s.vanRed) and not(s.vanStella)),
    s.payLeft >= 0,
    s.placed >= 0,
    (s.steps == STEP_PAY) implies (s.payLeft > 0),
    // STEP_ASK の時だけ、選ぶ内容と選ぶ席がある
    (s.steps == STEP_ASK) iff (s.ask != A_NONE),
    (s.ask != A_NONE) iff (s.askSeat == 0 or s.askSeat == 1),
    (s.ask == A_NONE) implies (s.askSeat == -1 and s.picked.length() == 0 and s.askN == 0),
    s.ask >= A_NONE, s.ask <= ASK_COUNT,
    s.picked.length() <= 5,
    (s.opened.length() > 0) implies (s.ask == A_GATE_PICK or s.ask == A_GATE_BOTTOM),
    // 『エンドステップ』の効果で選ぶ時には、「このターン中」の効果は終わっている [S 7-9-1-1]
    (s.ask == A_RITENIA) implies (s.board[0].effects == [] and s.board[1].effects == []),
    // マリガンは最初のターンが始まる前だけ
    (s.ask == A_MULLIGAN) implies (s.turn == 1 and s.board[s.first].fromVoid == 0),
    // [bs] ターン 1 には ATTACK と 2 回目の MAIN が無い
    (s.turn == 1) implies (s.attacker < 0 and s.steps != STEP_ATTACK and s.steps != STEP_MAIN2 and s.steps != STEP_ATTACK_FLASH
                               and s.steps != STEP_BLOCK and s.steps != STEP_BLOCK_FLASH),
    // 同一局面 [U]: 控えがあるのは、メインステップの間だけ。今の局面の控えは、その中に 1 つだけある
    (s.trail.length() > 0) implies ((s.steps == STEP_MAIN1 or s.steps == STEP_MAIN2)
                                      and s.trail.select(k => k == placeKey(s)).length() == 1),
    s.repeat implies (s.trail.length() > 0),
    // PC が選べる (同一局面にならない) 選択肢が必ずある: メインステップでは、ステップを終える選択肢。ほかの所には、同一局面になる選択肢が無い
    (s.steps == STEP_MAIN1 or s.steps == STEP_MAIN2) implies not(repeated(nextState(s, EndStep))),
    // 評価値が上がる時だけ PC が選ぶ選択肢 [U2] も、メインステップだけにある (ステップを終える選択肢は、いつでも選べる)
    (s.steps != STEP_MAIN1 and s.steps != STEP_MAIN2) implies (choices(s).select(c => needsGain(c)).length() == 0),
    // アタックしているスピリットがあるのは、バトルの間だけ
    (s.attacker >= 0) iff (s.steps == STEP_ATTACK_FLASH or s.steps == STEP_BLOCK or s.steps == STEP_BLOCK_FLASH
                             or (s.user >= 0 and (s.back == STEP_ATTACK_FLASH or s.back == STEP_BLOCK_FLASH))
                             or s.ask == A_AWAKE),
    (s.blocker >= 0) implies (s.attacker >= 0),
    // 終了するのは勝敗が付いた時だけ。負けた席は、ライフが 0 か、デッキが 0 枚
    (s.steps == STEP_OVER) iff (s.winner >= 0),
    (s.winner >= 0) implies (s.board[1 - s.winner].life == 0 or s.board[1 - s.winner].deck.length() == 0),
    // 誰かが選ぶ所 (または終了) まで進んでいる
    auto1(s).done,
    // 選べるものが 1 つだけの局面は、メインステップだけ
    (choices(s).length() == 1) implies (s.steps == STEP_MAIN1 or s.steps == STEP_MAIN2),
    // 相手の手札は裏向きでしか見えない
    allHidden(view(s, 0).sides[1].zones[1].items),
    allHidden(view(s, 1).sides[0].zones[1].items),
  }

  // ================= 確認用 (不変条件の確認と、サーバー側の評価器との突き合わせ。mise run bscheck) =================
  // quint compile は init のあるモジュールを求めるので、init と step は消さない

  type Obs = {
    actor: int, winner: int, encs: List[Encoding], views: List[View], descs: List[Desc], dets: List[Game]
  }

  pure def observe(s: Game): Obs = {
    actor: actor(s),
    winner: winner(s),
    encs: [encode(s, 0), encode(s, 1)],
    views: [view(s, 0), view(s, 1)],
    descs: choices(s).foldl([], (acc, c) => acc.append(describe(s, c))),
    dets: [determinize(s, 0, 1), determinize(s, 1, 2)]
  }

  var st: Game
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
  pure def determinizeOk(s: Game, seat: int, seed: int): bool = {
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
