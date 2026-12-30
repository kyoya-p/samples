// 🤖[AI 生成 (Claude)]
// 認識結果の描画 (サーバの overlay.py と同じ配色・表記)
"use strict";

const STATUS_COLOR = {
  confirmed: "#50dc3c", recognized: "#28bee6", tentative: "#ffd200",
  pending: "#aaaaaa", unknown: "#eb3c3c", new: "#eb3c3c",
};
const STATUS_TEXT = {
  confirmed: "確認済み", recognized: "認識", tentative: "要確認",
  pending: "読取中", unknown: "未識別", new: "未識別",
};

function labelOf(card) {
  if (!card.card_no) return `${card.index} ${card.status === "pending" ? "..." : "?"}`;
  return `${card.index} ${card.card_no}${card.status === "tentative" ? "?" : ""}`;
}

function drawCards(canvas, cards, width, height) {
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, width, height);
  const line = Math.max(2, Math.round(Math.max(width, height) / 400));
  const size = Math.max(14, Math.round(Math.max(width, height) / 45));
  g.lineWidth = line;
  g.textAlign = "center";
  g.textBaseline = "middle";
  for (const card of cards) {
    const pts = card.quad.map(([x, y]) => [x * width, y * height]);
    const color = STATUS_COLOR[card.status] || STATUS_COLOR.unknown;
    g.strokeStyle = color;
    g.beginPath();
    pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    g.closePath();
    g.stroke();
    const cx = pts.reduce((s, p) => s + p[0], 0) / 4;
    const cy = pts.reduce((s, p) => s + p[1], 0) / 4;
    const boxWidth = Math.max(...pts.map(p => p[0])) - Math.min(...pts.map(p => p[0]));
    const text = labelOf(card);
    let font = size;
    g.font = `bold ${font}px system-ui, sans-serif`;
    const measured = g.measureText(text).width;
    if (measured > boxWidth * 0.95) {
      font = Math.max(9, Math.floor(font * boxWidth * 0.95 / measured));
      g.font = `bold ${font}px system-ui, sans-serif`;
    }
    const w = g.measureText(text).width + 8;
    g.fillStyle = "#000c";
    g.fillRect(cx - w / 2, cy - font * 0.7, w, font * 1.4);
    g.fillStyle = color;
    g.fillText(text, cx, cy);
  }
}
