// 🤖 AI: ファイル全体 AI 生成 (2026-12-01 全面書き直し)。
// MediaRecorder の webm (ライブ形式: Segment / Cluster とも長さ不定) を要素単位で読み、映像キーフレームの位置で
// 「頭を切る (待機中の先読み)」「書き出し先を切り替える (分割)」を行う。1 本の MediaRecorder のまま複数ファイルに分けられる。
// 書き出す各ファイルは ヘッダー (EBML + Segment + Info + Tracks) + キーフレームから始まる Cluster 列。Cluster の時刻はファイル先頭が 0 付近になるよう詰め直す。
// 前提: TimecodeScale = 1ms (Chrome の既定)。Cluster 内は SimpleBlock / BlockGroup。
class WebmCutter {
  constructor() {
    this.buf = new Uint8Array(0); this.pos = 0;
    this.head = null; this.headParts = []; this.videoTrack = 1; this.ctc = 0;
    this.items = [];       // 書き出し先が無い間のブロック { bytes, video, key, t, ctc }
    this.keepMs = Infinity; // 書き出し先が無い間に残す長さ (待機中の先読み)。Infinity = すべて残す
    this.overlapMs = 0;   // 分割時に前ファイルの末尾から新ファイルの先頭へ重複させる長さ (0 = 重複なし)
    this.sink = null;      // 書き出し先 (Uint8Array を受け取る関数)
    this.next = null;      // 次の映像キーフレームから切り替える書き出し先 { sink, resolve }
    this.offset = 0; this.emittedCtc = null;
  }
  // 可変長整数。id=true なら先頭の印のビットを残す。データ不足なら null
  vint(p, id = false) {
    const b = this.buf; if (p >= b.length) return null;
    const f = b[p]; let len = 1; while (len <= 8 && !(f & (0x80 >> (len - 1)))) len++;
    if (len > 8 || p + len > b.length) return null;
    let v = id ? f : f & (0xff >> len), all1 = (f & (0xff >> len)) === (0xff >> len);
    for (let i = 1; i < len; i++) { v = v * 256 + b[p + i]; if (b[p + i] !== 0xff) all1 = false; }
    return { v, len, unknown: !id && all1 };
  }
  el(p) { // 要素ヘッダー { id, size, hl } (size=null は長さ不定)
    const i = this.vint(p, true); if (!i) return null;
    const s = this.vint(p + i.len); if (!s) return null;
    return { id: i.v, size: s.unknown ? null : s.v, hl: i.len + s.len };
  }
  uint(p, n) { let v = 0; for (let i = 0; i < n; i++) v = v * 256 + this.buf[p + i]; return v; }
  parseTracks(p, end) { // TrackEntry のうち TrackType=1 (映像) の TrackNumber
    while (p < end) {
      const e = this.el(p); if (!e) return;
      const s = p + e.hl;
      if (e.id === 0xae) {
        let q = s, num = 0, type = 0;
        while (q < s + e.size) { const c = this.el(q); if (!c) break; const d = q + c.hl;
          if (c.id === 0xd7) num = this.uint(d, c.size); else if (c.id === 0x83) type = this.uint(d, c.size); q = d + c.size; }
        if (type === 1 && num) this.videoTrack = num;
      }
      p = s + e.size;
    }
  }
  block(p) { // Block 本体: トラック番号 (vint)、相対時刻 (int16)、フラグ
    const t = this.vint(p); const rel = (this.buf[p + t.len] << 8 | this.buf[p + t.len + 1]) << 16 >> 16;
    return { track: t.v, rel, flags: this.buf[p + t.len + 2] };
  }
  push(chunk) {
    const nb = new Uint8Array(this.buf.length - this.pos + chunk.length);
    nb.set(this.buf.subarray(this.pos)); nb.set(chunk, this.buf.length - this.pos);
    this.buf = nb; this.pos = 0;
    for (;;) {
      const e = this.el(this.pos); if (!e) break;
      const s = this.pos + e.hl;
      if (!this.head) {
        if (e.id === 0x18538067) { this.pos = s; continue; } // Segment: 中へ (長さは不定として書き直す)
        if (e.id === 0x1f43b675) { // 最初の Cluster: ヘッダー確定
          const seg = [0x18, 0x53, 0x80, 0x67, 0x01, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff];
          this.head = concatBytes([this.headParts[0], new Uint8Array(seg), ...this.headParts.slice(1)]);
          continue;
        }
        if (e.size === null || s + e.size > this.buf.length) break;
        if (e.id === 0x1a45dfa3 || e.id === 0x1549a966 || e.id === 0x1654ae6b) { // EBML ヘッダー / Info / Tracks のみ残す
          this.headParts.push(this.buf.slice(this.pos, s + e.size));
          if (e.id === 0x1654ae6b) this.parseTracks(s, s + e.size);
        }
        this.pos = s + e.size; continue;
      }
      if (e.id === 0x1f43b675) { this.pos = s; continue; } // Cluster: 中へ
      if (e.size === null || s + e.size > this.buf.length) break;
      if (e.id === 0xe7) this.ctc = this.uint(s, e.size);
      else if (e.id === 0xa3 || e.id === 0xa0) {
        let b, key;
        if (e.id === 0xa3) { b = this.block(s); key = !!(b.flags & 0x80); }
        else { // BlockGroup: Block (A1) と ReferenceBlock (FB) の有無
          let q = s, hasRef = false;
          while (q < s + e.size) { const c = this.el(q); if (!c) break; if (c.id === 0xa1) b = this.block(q + c.hl); if (c.id === 0xfb) hasRef = true; q += c.hl + c.size; }
          key = !hasRef;
        }
        this.onBlock({ bytes: this.buf.slice(this.pos, s + e.size), video: !!b && b.track === this.videoTrack, key, t: this.ctc + (b ? b.rel : 0), ctc: this.ctc });
      }
      this.pos = s + e.size; // Cues などその他は捨てる
    }
  }
  onBlock(it) {
    if (this.next && it.video && it.key) { // 分割・書き出し開始: このキーフレームから新しい書き出し先へ
      const n = this.next; this.next = null;
      const old = this.sink; this.sink = n.sink;
      const k = old && this.overlapMs > 0 ? this.items.findIndex((x) => x.video && x.key) : -1;
      if (k >= 0) { // オーバーラップ: 直近 overlapMs 分 (先頭の映像キーフレームから) を新ファイルの先頭へ複製
        this.begin(this.items[k].ctc);
        for (let i = k; i < this.items.length; i++) this.sink(this.emit(this.items[i]));
      } else {
        this.begin(it.ctc);
      }
      n.resolve(old);
    }
    if (this.sink) {
      this.sink(this.emit(it));
      if (this.overlapMs > 0) { this.items.push(it); this.trim(this.overlapMs); }
      return;
    }
    this.items.push(it);
    if (this.keepMs !== Infinity) this.trim(this.keepMs);
  }
  begin(ctc) { this.offset = ctc; this.emittedCtc = null; this.sink(this.head); }
  emit(it) { // ブロック 1 つを書き出し用バイト列に (Cluster が変わるときは Cluster + Timecode を前に付ける)
    if (it.ctc === this.emittedCtc) return it.bytes;
    this.emittedCtc = it.ctc;
    const tc = Math.max(0, it.ctc - this.offset), h = new Uint8Array(22 + it.bytes.length);
    h.set([0x1f, 0x43, 0xb6, 0x75, 0x01, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xe7, 0x88]);
    for (let i = 0; i < 8; i++) h[14 + i] = Math.floor(tc / 2 ** (8 * (7 - i))) & 0xff;
    h.set(it.bytes, 22); return h;
  }
  // 末尾から keepMs 以上残し、その範囲で最も新しい映像キーフレームより前を捨てる
  trim(keepMs) {
    if (!this.items.length) return;
    const last = this.items[this.items.length - 1].t;
    let cut = -1;
    for (let i = 0; i < this.items.length; i++) { const it = this.items[i]; if (it.video && it.key && it.t <= last - keepMs) cut = i; }
    if (cut > 0) this.items.splice(0, cut);
  }
  span() { // ためているデータの長さ (ms、先頭の映像キーフレームから)
    const v = this.items.find((x) => x.video && x.key); return v ? this.items[this.items.length - 1].t - v.t : 0;
  }
  // 書き出し開始: ためていた分 (先頭の映像キーフレームから) を sink へ書き、以後のデータも sink へ。
  // キーフレームがまだ無ければ、次のキーフレームから書き始める
  open(sink) {
    const k = this.items.findIndex((x) => x.video && x.key);
    if (k < 0 || !this.head) { this.items = []; return this.cut(sink); }
    const items = this.items.slice(k);
    if (this.overlapMs > 0) { this.items = items; this.trim(this.overlapMs); }
    else this.items = [];
    this.sink = sink; this.begin(items[0].ctc);
    for (const it of items) sink(this.emit(it));
    return Promise.resolve(null);
  }
  // 次の映像キーフレームから書き出し先を sink に切り替える。切り替わると前の書き出し先 (無ければ null) で解決
  cut(sink) {
    if (this.next) this.next.resolve(undefined);
    return new Promise((resolve) => { this.next = { sink, resolve }; });
  }
  // 切り替え待ちを取り消す (停止時)。待っていた cut() は undefined で解決
  cancelCut() { if (this.next) { this.next.resolve(undefined); this.next = null; } }
}
function concatBytes(parts) {
  const n = parts.reduce((s, p) => s + p.length, 0), o = new Uint8Array(n); let i = 0;
  for (const p of parts) { o.set(p, i); i += p.length; } return o;
}
