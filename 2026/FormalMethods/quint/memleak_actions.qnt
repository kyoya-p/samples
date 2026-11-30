// 🤖 AI生成: ../Spec_MemoryLeak.md のrequest関数に対応する遷移(アクション)。バグ(規則C5)を意図的に残している。
module memleak_actions {
  import memleak.* from "./memleak"
  export memleak.*

  // request(req): C2で検索し、ヒットなら先頭へ移動、ミスなら計算してC4で追加
  action request = {
    nondet req = KEYS.oneOf()
    if (hasKey(req)) {
      // C2.1: ヒット。テーブルから削除して返し、C3/C4で先頭へ追加し直す(確保・解放なし)
      val e = entryOf(req)
      commit(heap, List(e).concat(without(req)), nid, Set(), not(Set(e.ptr).intersect(freed) == Set()))
    } else {
      // C2.2: ミス → H1でvalue確保、C1.1で構造体確保し、先頭に追加(C4)
      val v = nid
      val s = nid + 1
      val h1 = heap.union(Set(v, s))
      val t1 = List({ key: req, ent: s, ptr: v }).concat(table)
      if (t1.length() > CACHE_MAX) {
        // C5: テーブル末尾のキャッシュを削除する
        // [バグ] 構造体(ent)だけfreeし、value(ptr)のfreeを忘れている
        val last = t1[t1.length() - 1]
        commit(h1.exclude(Set(last.ent)), t1.slice(0, t1.length() - 1), nid + 2, Set(last.ent), false)
      } else {
        commit(h1, t1, nid + 2, Set(), false)
      }
    }
  }

  action step = request
}
