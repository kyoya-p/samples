// 🤖 AI: ファイル全体 AI 生成 (2026-12-18 ユーザー指示「パフォーマンスが低い部分があれば改善」)。
// 画面の変化量の計算 (Worker)。録画ページ側で行うと 1 回 8〜20ms (1920x1080 の映像を縮小して画素を読むため) かかり、
// 画面の操作や録画の処理を止めるので、Worker に分けた。計算の内容は従来と同じ:
//   映像を 96x54 に縮小し、前回と比べて RGB の差の合計が 48 を超えた画素の割合を返す (前回が無ければ null)
// 受信: { id, frame } (frame = VideoFrame、受け取ったら必ず close する) / { drop: id } (前回の画素を捨てる)
// 送信: { id, frac }
const CW = 96, CH = 54;
const g = new OffscreenCanvas(CW, CH).getContext("2d", { willReadFrequently: true });
const prev = new Map(); // id → 前回の画素
onmessage = (e) => {
  const { id, frame, drop } = e.data;
  if (drop !== undefined) { prev.delete(drop); return; }
  let frac = null;
  try {
    g.drawImage(frame, 0, 0, CW, CH);
    const d = g.getImageData(0, 0, CW, CH).data, p = prev.get(id);
    if (p) {
      let n = 0;
      for (let i = 0; i < d.length; i += 4) if (Math.abs(d[i] - p[i]) + Math.abs(d[i + 1] - p[i + 1]) + Math.abs(d[i + 2] - p[i + 2]) > 48) n++;
      frac = n / (d.length / 4);
    }
    prev.set(id, d);
  } catch {} finally { frame.close(); }
  postMessage({ id, frac });
};
