// 🤖 AI生成: memleak.qnt(モデル)に対する検証性質。仕様(../Spec_MemoryLeak.md)には性質の記載が無いため、AIが定義した。
// 検査は本ファイルを対象に行う: quint verify memleak_props.qnt --init init --step step --invariant M1
module memleak_props {
  import memleak_actions.* from "./memleak_actions"
  export memleak_actions.*

  // M1 リークなし: heapの全ブロックがキャッシュテーブルから到達可能
  val M1 = heap == reachable
  // M2 テーブルの整合: 件数が上限以内、keyが重複しない
  val M2 = table.length() <= CACHE_MAX and table.foldl(Set(), (s, e) => s.union(Set(e.key))).size() == table.length()
  // M3 二重解放なし
  val M3 = not(dfree)
  // M4 解放後使用なし
  val M4 = not(uaf)
  // M5 上限: heapの大きさがキャッシュ件数の2倍(構造体+value)を超えない
  val M5 = heap.size() <= 2 * CACHE_MAX
}
