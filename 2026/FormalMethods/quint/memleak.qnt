// 🤖 AI生成: ../Spec_MemoryLeak.md の仕様(バグ埋込版)をQuintに写したもの。バグ(規則C5)を意図的に残している。
// 仕様に検証性質の記載が無いため、M1〜M5は本モデル側でAIが定義した。
module memleak {
  // 対象: キャッシュは最大3件。
  // 注意: 仕様のC5は「5個より多くなった場合」と書いており、対象の「最大3件」と食い違う。ここでは対象の3件を採用。
  pure val CACHE_MAX = 3
  pure val KEYS = Set(1, 2, 3, 4, 5)

  // C1: キャッシュ = keyとvalueへのポインタからなる構造体。
  //   ent: 構造体自体のブロックID(C1.1: 作成時に16バイト確保)
  //   ptr: 処理結果のブロックID(H1: alloc)
  type Entry = { key: int, ent: int, ptr: int }

  var heap: Set[int]        // 確保済み・未解放のブロック(IDの集合)
  var table: List[Entry]    // キャッシュテーブル。先頭が最新(C3)
  var nid: int              // 次に確保するブロックのID

  // 検証用の履歴変数(仕様外)
  var freed: Set[int]       // 解放済みのブロック
  var dfree: bool           // 二重解放(heapにないブロックをfree)が起きたか
  var uaf: bool             // 解放後使用(freed済みのブロックを参照)が起きたか

  def hasKey(k: int): bool = table.foldl(false, (b, e) => if (b) true else e.key == k)
  def entryOf(k: int): Entry = table.foldl({ key: 0, ent: 0, ptr: 0 }, (a, e) => if (e.key == k) e else a)
  // C2.1: keyのエントリをテーブルから削除した残り
  def without(k: int): List[Entry] = table.foldl(List(), (l, e) => if (e.key == k) l else l.append(e))
  // テーブルが保持している(到達可能な)ブロック
  val reachable: Set[int] = table.foldl(Set(), (s, e) => s.union(Set(e.ent, e.ptr)))

  action init = all {
    heap' = Set(),
    table' = List(),
    nid' = 0,
    freed' = Set(),
    dfree' = false,
    uaf' = false,
  }

  // 状態更新の共通処理。fr: 今回freeしたブロック。u: 解放後使用の有無
  action commit(h: Set[int], t: List[Entry], n: int, fr: Set[int], u: bool): bool = all {
    heap' = h,
    table' = t,
    nid' = n,
    freed' = freed.union(fr),
    dfree' = if (dfree) true else not(fr.subseteq(heap)),
    uaf' = if (uaf) true else u,
  }

  // request・step は memleak_actions.qnt、検証性質(M1〜M5)は memleak_props.qnt に分離
}
