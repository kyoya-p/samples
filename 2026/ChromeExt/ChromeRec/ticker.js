// 🤖 AI: ファイル全体 AI 生成。一定間隔のタイマー (Worker)。録画ページが裏のタブでもページ側の setInterval のように 1 秒単位へ間引かれない
let t;
onmessage = (e) => { clearInterval(t); if (e.data > 0) t = setInterval(() => postMessage(0), e.data); };
