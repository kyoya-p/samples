// 🤖 AI 生成: プレビュー (GUI) でのリスト編集のモデル。markdraw.html の indentLis / outdentLi / unlist / splitLi / edgeDelete / listMd に対応
// 使い方は mise.toml のタスクを参照 (mise run test / check / verify)
module outline {
  // true = 以前の動作 (Chrome の indent に任せる)。リスト直下にリストができ、書き戻しで読み飛ばされる
  const LEGACY: bool
  // 検査で作る項目の上限
  pure val MAX = 5

  // 上から順に並んだブロック。depth = リストの深さ (0 = 最上位)。para = リストの外の段落
  // direct = 親が項目ではなくリスト (<ul><ul>…) になっている状態
  type Item = { txt: List[int], depth: int, para: bool, direct: bool }

  var items: List[Item]
  // 検証用: これまでに入力した文字を、画面での並び順で記録
  var typed: List[int]
  var nextCh: int

  pure def noItem: Item = { txt: List(), depth: 0, para: true, direct: false }
  pure def before(s: List[Item], i: int): List[Item] = s.slice(0, i)
  pure def after(s: List[Item], i: int): List[Item] = s.slice(i + 1, s.length())

  // i の子孫が続く範囲の終わり (その次の番号)
  pure def subEnd(s: List[Item], i: int): int =
    s.foldl({ k: 0, end: i + 1, go: true }, (a, x) =>
      if (a.k <= i or not(a.go)) a.with("k", a.k + 1)
      else if (not(x.para) and x.depth > s[i].depth) { k: a.k + 1, end: a.k + 1, go: true }
      else a.with("k", a.k + 1).with("go", false)).end

  // 直前の兄弟 (同じ親の項目) があるか。上へたどり、最初に出会う「深さが同じか浅い項目」が同じ深さなら兄弟
  pure def hasPrev(s: List[Item], i: int): bool =
    before(s, i).foldl(false, (r, x) =>
      if (x.para or x.depth < s[i].depth) false
      else if (x.depth == s[i].depth) true
      else r)

  // a から b の手前までの深さを d だけ変える
  pure def shift(s: List[Item], a: int, b: int, d: int): List[Item] =
    s.foldl(List(), (l, x) =>
      if (l.length() >= a and l.length() < b and not(x.para)) l.append(x.with("depth", x.depth + d))
      else l.append(x))

  // Tab: 直前の兄弟の子にする (子孫も一緒に)。先頭の項目は動かさない
  pure def indentOf(s: List[Item], i: int): List[Item] =
    if (s[i].para) s
    else if (LEGACY) { val t = shift(s, i, subEnd(s, i), 1) t.replaceAt(i, t[i].with("direct", true)) }
    else if (hasPrev(s, i)) shift(s, i, subEnd(s, i), 1)
    else s

  // Shift+Tab: 1 段上へ (後ろの兄弟は自分の子になる)。最上位の項目は段落にする
  pure def outdentOf(s: List[Item], i: int): List[Item] =
    if (s[i].para) s
    else {
      val t = shift(s, i, subEnd(s, i), -1)
      if (s[i].depth > 0) t.replaceAt(i, t[i].with("direct", false))
      else t.replaceAt(i, { txt: s[i].txt, depth: 0, para: true, direct: false })
    }

  // Enter: 空の項目は 1 段上へ、それ以外はカーソル位置 c で分割。子は新しい項目に付く
  pure def enterOf(s: List[Item], i: int, c: int): List[Item] =
    if (not(s[i].para) and s[i].txt.length() == 0 and subEnd(s, i) == i + 1) outdentOf(s, i)
    else before(s, i)
      .append(s[i].with("txt", s[i].txt.slice(0, c)))
      .append({ txt: s[i].txt.slice(c, s[i].txt.length()), depth: s[i].depth, para: s[i].para, direct: false })
      .concat(after(s, i))

  // 書き戻し (画面 → Markdown)。以前は、リスト直下のリストとその子孫を読み飛ばしていた
  pure def writeBack(s: List[Item]): List[Item] =
    s.foldl({ out: List(), skip: -1 }, (a, x) =>
      if (LEGACY and a.skip >= 0 and not(x.para) and x.depth > a.skip) a
      else if (LEGACY and x.direct) a.with("skip", x.depth)
      else { out: a.out.append(x), skip: -1 }).out

  pure def textOf(s: List[Item]): List[int] = s.foldl(List(), (l, x) => l.concat(x.txt))

  action init = all {
    items' = List({ txt: List(1), depth: 0, para: false, direct: false }, { txt: List(2, 3), depth: 0, para: false, direct: false }, { txt: List(4), depth: 0, para: false, direct: false }),
    typed' = List(1, 2, 3, 4),
    nextCh' = 5,
  }

  // 文字を変えない操作
  action keep(s: List[Item]): bool = all { items' = s, typed' = typed, nextCh' = nextCh }

  action tab(i: int): bool = keep(indentOf(items, i))
  action shiftTab(i: int): bool = keep(outdentOf(items, i))
  action enter(i: int, c: int): bool = all { items.length() < MAX, keep(enterOf(items, i, c)) }
  // 項目の先頭で Backspace: Shift+Tab と同じ動き
  action backspaceAtHead(i: int): bool = all { not(items[i].para), keep(outdentOf(items, i)) }
  // i 番目の項目の末尾に 1 文字入力
  action typeCh(i: int): bool = {
    val at = textOf(before(items, i + 1)).length()
    all {
      nextCh <= 6,
      items' = items.replaceAt(i, items[i].with("txt", items[i].txt.append(nextCh))),
      typed' = typed.slice(0, at).append(nextCh).concat(typed.slice(at, typed.length())),
      nextCh' = nextCh + 1,
    }
  }

  action step = {
    nondet i = items.indices().oneOf()
    nondet c = 0.to(items[i].txt.length()).oneOf()
    any { tab(i), shiftTab(i), enter(i, c), backspaceAtHead(i), typeCh(i) }
  }

  // O1 画面の文字は、入力したものがすべて、入力した並びで残る
  val textKept = textOf(items) == typed
  // O2 書き戻した Markdown にも、画面の文字がすべて残る (Tab で行が消える不具合の検出)
  val sourceKept = textOf(writeBack(items)) == typed
  // O3 リストの形が正しい: 先頭と段落の直後は最上位、深くなるのは 1 段ずつ
  val wellFormed = items.indices().forall(i =>
    if (items[i].para) items[i].depth == 0
    else if (i == 0) items[i].depth == 0
    else if (items[i - 1].para) items[i].depth == 0
    else items[i].depth >= 0 and items[i].depth <= items[i - 1].depth + 1)
  val inv = textKept and sourceKept and wellFormed

  // Tab → Shift+Tab で元に戻る (後ろに兄弟がいない場合)
  run tabRoundTripTest = init.then(tab(2)).expect(items[2].depth == 1).then(shiftTab(2)).expect(items[2].depth == 0 and inv)
  // 2 番目で Tab しても、3 番目はそのまま
  run tabKeepsOthersTest = init.then(tab(1)).expect(items[1].depth == 1 and items[2].depth == 0 and inv)
  // 先頭の項目は下げられない
  run tabFirstTest = init.then(tab(0)).expect(items[0].depth == 0 and inv)
  // 行の途中で Enter → 分割、空の項目で Enter → リストから出る
  run enterTest = init.then(enter(1, 1)).expect(items.length() == 4 and items[1].txt == List(2) and items[2].txt == List(3))
    .then(enter(3, 1)).expect(items[4].txt == List()).then(keep(enterOf(items, 4, 0))).expect(items[4].para and inv)
}

// 今の実装
module outline_now { import outline(LEGACY = false).* }
// 以前の実装 (不具合の再現用。sourceKept に違反する)
module outline_legacy { import outline(LEGACY = true).* }
