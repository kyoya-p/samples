// 🤖 AI 生成: MarkDraw のアプリモデル。画面の本文・取り消し履歴・開いたファイル・保存の許可・競合・状態表示の関係を表す
// markdraw.html の syncOnce / pullFile / writeHandle / saveFileNow / syncState / 履歴 (hist) に対応
// 省いたもの: 行の追加と削除 (行数は固定)、入力待ちの時間、別のファイルへの切り替え、読み込みの失敗、Undo 以外の編集の詳細 (リストは outline.qnt)
module markdraw {
  // 書き込みを確定する直前に、外部で変わっていないかを確かめる
  const RECHECK: bool
  // 競合で優先する側を選んだ後に内容が変わったら、選び直してもらう
  const RECHOOSE: bool

  pure val LINES = Set(1, 2)
  pure val MAX_VAL = 6      // 編集 1 回ごとに新しい値を使う。その上限 (= 検査で行う編集の回数を決める)

  type Doc = int -> int                       // 行 → 内容
  type File = { body: Doc, ok: bool }         // ok = 内容を壊さず書き戻せる (UTF-8 のテキスト、または MarkDraw で書き出した HTML)

  var mode: str             // "edit" 編集 / "view" 表示
  var linked: bool          // ファイルと結び付いている
  var perm: bool            // 保存の許可がある
  var known: bool           // アプリが、書き戻せるファイルだと判断している
  var screen: Doc           // 画面の本文
  var base: Doc             // 最後に同期した本文
  var disk: File            // 実際のファイル
  var hist: List[Doc]       // 取り消し履歴
  var at: int               // 履歴の現在位置
  var phase: str            // "idle" → "read" 読んだ → "ready" 合成した → "writing" 書き込み中
  var manual: bool          // Ctrl+S による保存か
  var snap: File            // 読み込んだファイル
  var out: Doc              // 書き込む本文
  var conflict: bool        // 同じ行がぶつかって止まっている
  var favor: str            // 競合で選んだ側 "" / "mine" / "theirs"
  var shown: { mine: Doc, theirs: Doc }   // 選んだ時に見えていた内容
  var failed: bool          // 保存に失敗したまま
  // 検証用 (アプリにはない)
  var fresh: int            // 次の編集で使う値
  var read: Set[int]        // アプリが読み込んで、合成や選択の対象にした外部の値
  var lostExt: bool         // 外部の変更を、知らせずに消した
  var lostMine: bool        // 画面の編集を、知らせずに消した
  var badWrite: bool        // 書き込んではいけない時に書き込んだ

  pure def vals(d: Doc): Set[int] = LINES.map(l => d.get(l))
  // 同じ行が、画面と外部で別々に変わった
  pure def clash(b: Doc, m: Doc, t: Doc): bool =
    LINES.exists(l => m.get(l) != b.get(l) and t.get(l) != b.get(l) and m.get(l) != t.get(l))
  // 行単位の合成。side = ぶつかった行で優先する側
  pure def merge(b: Doc, m: Doc, t: Doc, side: str): Doc =
    LINES.mapBy(l =>
      if (m.get(l) == b.get(l)) t.get(l)
      else if (t.get(l) == b.get(l) or m.get(l) == t.get(l)) m.get(l)
      else if (side == "theirs") t.get(l)
      else m.get(l))

  val syncOn = mode == "edit" and linked and perm and known
  // 上のバーの状態表示
  val badge =
    if (not(linked) or not(known)) "none"
    else if (not(perm)) "off"
    else if (conflict) "conflict"
    else if (failed) "failed"
    else if (screen != base) "busy"
    else "synced"

  action init = {
    pure val d = LINES.mapBy(_ => 0)
    nondet l = Set(true, false).oneOf()
    nondet p = Set(true, false).oneOf()
    all {
      mode' = "edit", linked' = l, perm' = (l and p), known' = true,
      screen' = d, base' = d, disk' = { body: d, ok: true },
      hist' = List(d), at' = 0,
      phase' = "idle", manual' = false, snap' = { body: d, ok: true }, out' = d,
      conflict' = false, favor' = "", shown' = { mine: d, theirs: d }, failed' = false,
      fresh' = 1, read' = Set(0), lostExt' = false, lostMine' = false, badWrite' = false,
    }
  }

  // ---- 変えない変数のまとめ ----
  action sameFile = all { linked' = linked, perm' = perm, known' = known, base' = base }
  action sameText = all { screen' = screen, hist' = hist, at' = at }
  action sameSync = all { phase' = phase, manual' = manual, snap' = snap, out' = out, failed' = failed }
  action sameConf = all { conflict' = conflict, favor' = favor, shown' = shown }
  action sameLost = all { read' = read, lostExt' = lostExt, lostMine' = lostMine, badWrite' = badWrite }

  // 画面の本文を d にして履歴に積む (やり直し分は捨てる)
  action pushText(d: Doc): bool = all {
    screen' = d,
    hist' = if (d == screen) hist else hist.slice(0, at + 1).append(d),
    at' = if (d == screen) at else at + 1,
  }

  // ---- 利用者の操作 ----
  action userEdit(l: int): bool = all {
    mode == "edit", fresh <= MAX_VAL,
    pushText(screen.set(l, fresh)), fresh' = fresh + 1,
    mode' = mode, disk' = disk, sameFile, sameSync, sameConf, sameLost,
  }
  action undo = all {
    mode == "edit", at > 0,
    screen' = hist[at - 1], at' = at - 1, hist' = hist,
    mode' = mode, disk' = disk, fresh' = fresh, sameFile, sameSync, sameConf, sameLost,
  }
  action redo = all {
    mode == "edit", at + 1 < hist.length(),
    screen' = hist[at + 1], at' = at + 1, hist' = hist,
    mode' = mode, disk' = disk, fresh' = fresh, sameFile, sameSync, sameConf, sameLost,
  }
  // 状態表示をクリックして優先する側を選ぶ
  action choose(side: str): bool = all {
    conflict, phase == "idle", mode == "edit",
    favor' = side, shown' = { mine: screen, theirs: shown.theirs }, conflict' = conflict,
    mode' = mode, disk' = disk, fresh' = fresh, sameFile, sameText, sameSync, sameLost,
  }
  action allow(p: bool): bool = all {
    linked, perm' = p, linked' = linked, known' = known, base' = base,
    mode' = mode, disk' = disk, fresh' = fresh, sameText, sameSync, sameConf, sameLost,
  }
  action switchMode = all {
    phase == "idle", mode' = if (mode == "edit") "view" else "edit",
    disk' = disk, fresh' = fresh, sameFile, sameText, sameSync, sameConf, sameLost,
  }
  // 初めての保存: 名前を付けて新しいファイルを作る
  action saveAs = all {
    not(linked), mode == "edit",
    linked' = true, perm' = true, known' = true, base' = screen, disk' = { body: screen, ok: true },
    mode' = mode, fresh' = fresh, sameText, sameSync, sameConf, sameLost,
  }

  // ---- 外部のアプリ ----
  action extEdit(l: int): bool = all {
    linked, fresh <= MAX_VAL,
    disk' = disk.with("body", disk.body.set(l, fresh)), fresh' = fresh + 1,
    mode' = mode, sameFile, sameText, sameSync, sameConf, sameLost,
  }
  // 書き戻せない内容 (UTF-8 以外など) に置き換わる
  action extBreak = all {
    linked, disk.ok, disk' = disk.with("ok", false), fresh' = fresh,
    mode' = mode, sameFile, sameText, sameSync, sameConf, sameLost,
  }

  // ---- 同期 (1 回の同期は read → merge → write → commit に分かれ、間に他の操作が入り得る) ----
  // m = Ctrl+S。許可がなければその場で求める
  action startRead(m: bool): bool = all {
    phase == "idle", mode == "edit", linked, known, perm or m,
    perm' = true, linked' = linked, known' = known, base' = base,
    phase' = "read", manual' = m, snap' = disk, out' = out, failed' = failed,
    mode' = mode, disk' = disk, fresh' = fresh, sameText, sameConf, sameLost,
  }
  // yes = Ctrl+S で「画面の内容を優先して保存しますか」に OK と答えた
  action mergeIn(yes: bool): bool = {
    val hit = clash(base, screen, snap.body)
    val valid = favor != "" and (not(RECHOOSE) or (shown.mine == screen and shown.theirs == snap.body))
    val side = if (manual) (if (yes) "mine" else "") else if (valid) favor else ""
    val text = merge(base, screen, snap.body, side)
    all {
      phase == "read",
      mode' = mode, disk' = disk, fresh' = fresh, manual' = manual, snap' = snap, out' = out, failed' = failed,
      linked' = linked, perm' = perm, badWrite' = badWrite,
      if (not(perm)) all { phase' = "idle", known' = known, base' = base, sameText, sameConf, read' = read, lostExt' = lostExt, lostMine' = lostMine }
      else if (not(snap.ok)) all {
        // 書き戻せない内容になっていた: 同期の対象から外す
        phase' = "idle", known' = false, base' = base, sameText,
        conflict' = false, favor' = "", shown' = shown, read' = read, lostExt' = lostExt, lostMine' = lostMine,
      }
      else if (hit and side == "") all {
        phase' = "idle", known' = known, base' = base, sameText,
        conflict' = true, favor' = "", shown' = { mine: screen, theirs: snap.body },
        read' = read, lostExt' = lostExt, lostMine' = lostMine,
      }
      else all {
        phase' = if (text != snap.body or manual) "ready" else "idle",
        known' = known, base' = snap.body, pushText(text),
        conflict' = false, favor' = "", shown' = shown,
        read' = read.union(vals(snap.body)),
        // 選んだ時に見えていなかった内容を捨てたら、知らせずに消したことになる
        lostExt' = (lostExt or (hit and not(manual) and side == "mine" and shown.theirs != snap.body)),
        lostMine' = (lostMine or LINES.exists(l =>
          screen.get(l) != base.get(l) and text.get(l) != screen.get(l) and not(side == "theirs" and shown.mine.get(l) == screen.get(l)))),
      },
    }
  }
  action startWrite = all {
    phase == "ready",
    phase' = if (syncOn) "writing" else "idle",
    out' = screen, badWrite' = (badWrite or (syncOn and conflict)),
    manual' = manual, snap' = snap, failed' = failed,
    mode' = mode, disk' = disk, fresh' = fresh, sameFile, sameText, sameConf, read' = read, lostExt' = lostExt, lostMine' = lostMine,
  }
  // bad = ディスクの都合などで失敗する
  action commit(bad: bool): bool = {
    val skip = bad or not(perm) or (RECHECK and disk != snap)
    all {
      phase == "writing", phase' = "idle", manual' = manual, snap' = snap, out' = out,
      failed' = if (bad or not(perm)) true else if (skip) failed else false,
      disk' = if (skip) disk else { body: out, ok: true },
      base' = if (skip) base else out,
      lostExt' = (lostExt or (not(skip) and (not(disk.ok) or LINES.exists(l => disk.body.get(l) != out.get(l) and not(disk.body.get(l).in(read)))))),
      badWrite' = (badWrite or (not(skip) and not(mode == "edit" and linked and known))),
      linked' = linked, perm' = perm, known' = known,
      mode' = mode, fresh' = fresh, sameText, sameConf, read' = read, lostMine' = lostMine,
    }
  }

  action step = {
    nondet l = LINES.oneOf()
    nondet b = Set(true, false).oneOf()
    nondet side = Set("mine", "theirs").oneOf()
    any {
      userEdit(l), undo, redo, choose(side), allow(b), switchMode, saveAs,
      extEdit(l), extBreak,
      startRead(b), mergeIn(b), startWrite, commit(b),
    }
  }

  // ---- 満たすべき性質 ----
  // S1 外部の変更を、知らせずに消さない
  val extKept = not(lostExt)
  // S2 画面の編集を、知らせずに消さない
  val mineKept = not(lostMine)
  // S3 表示モード・対象外・競合中は書き込まない
  val writeOnlyWhenAllowed = not(badWrite)
  // S4 「同期済み」と出るのは、許可があり、競合も失敗もなく、画面が最後に同期した内容と同じ時だけ
  val badgeTrue = (badge == "synced") implies (linked and known and perm and not(conflict) and not(failed) and screen == base)
  // S5 保存できない時は、同期中・同期済みと出さない
  val badgeOff = (not(linked) or not(known) or not(perm) or conflict) implies (badge != "synced" and badge != "busy")
  // S6 取り消し履歴の現在位置は、常に画面と一致する
  val histTrue = at >= 0 and at < hist.length() and hist[at] == screen
  val inv = and { extKept, mineKept, writeOnlyWhenAllowed, badgeTrue, badgeOff, histTrue }

  // ---- 動作例 ----
  action start = all {
    mode' = "edit", linked' = true, perm' = true, known' = true,
    screen' = LINES.mapBy(_ => 0), base' = LINES.mapBy(_ => 0), disk' = { body: LINES.mapBy(_ => 0), ok: true },
    hist' = List(LINES.mapBy(_ => 0)), at' = 0,
    phase' = "idle", manual' = false, snap' = { body: LINES.mapBy(_ => 0), ok: true }, out' = LINES.mapBy(_ => 0),
    conflict' = false, favor' = "", shown' = { mine: LINES.mapBy(_ => 0), theirs: LINES.mapBy(_ => 0) }, failed' = false,
    fresh' = 1, read' = Set(0), lostExt' = false, lostMine' = false, badWrite' = false,
  }
  // 別々の行の変更は、両方とも残って同期済みになる
  run mergeTest = start.then(userEdit(1)).then(extEdit(2)).then(startRead(false)).then(mergeIn(false)).then(startWrite).then(commit(false))
    .expect(screen == Map(1 -> 1, 2 -> 2) and disk.body == screen and badge == "synced" and inv)
  // 同じ行の変更は止まり、選ぶと再開する
  run conflictTest = start.then(userEdit(1)).then(extEdit(1)).then(startRead(false)).then(mergeIn(false))
    .expect(badge == "conflict" and disk.body.get(1) == 2 and screen.get(1) == 1)
    .then(choose("theirs")).then(startRead(false)).then(mergeIn(false)).expect(screen.get(1) == 2 and badge == "synced" and inv)
  // 許可がない間は書き込みも取り込みもしない。許可すると両方の変更が合わさる
  run permissionTest = start.then(allow(false)).then(userEdit(1)).then(extEdit(2)).expect(badge == "off" and disk.body.get(1) == 0 and screen.get(2) == 0)
    .then(allow(true)).then(startRead(false)).then(mergeIn(false)).then(startWrite).then(commit(false)).expect(disk.body == Map(1 -> 1, 2 -> 2) and badge == "synced")
  // 書き戻せない内容に変わったら、同期を止めて上書きしない
  run unsafeTest = start.then(userEdit(1)).then(extBreak).then(startRead(false)).then(mergeIn(false)).expect(badge == "none" and not(disk.ok) and screen.get(1) == 1)
  // 取り込んだ外部の変更も取り消せる
  run undoTest = start.then(extEdit(1)).then(startRead(false)).then(mergeIn(false)).expect(screen.get(1) == 1).then(undo).expect(screen.get(1) == 0 and badge == "busy" and histTrue)
}

// 今の実装
module app_now { import markdraw(RECHECK = true, RECHOOSE = true).* }
// 直前の確認がない場合 (extKept に違反する)
module app_norecheck { import markdraw(RECHECK = false, RECHOOSE = true).* }
// 選び直しがない場合 (extKept・mineKept に違反する)
module app_norechoose { import markdraw(RECHECK = true, RECHOOSE = false).* }
