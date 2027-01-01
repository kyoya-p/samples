// 🤖 AI生成 (Claude Opus 5.6): URL の #t= (サーバへは送信されない部分) からトークンを受け取り Cookie に交換
async function login(t) {
  const r = await fetch('/api/login', { method: 'POST', body: JSON.stringify({ token: t }) });
  if (!r.ok) { document.getElementById('m').textContent = (await r.json().catch(() => ({}))).error || `接続失敗 (${r.status})`; return; }      // 🤖 AI 修正 (2026-12-31): 失敗が続いた制限中も「トークンが違う」と出ていた
  const { role } = await r.json();
  location.replace(role === 'camera' ? '/camera' : '/');
}
// 🤖 AI 修正 (2026-12-31): この画面を開いたまま同じタブで #t= 付きの URL を開くと、読み込み直されず何も起きなかった
function fromUrl() {
  const h = new URLSearchParams(location.hash.slice(1)).get('t');
  history.replaceState(null, '', location.pathname);
  if (h) login(h);
}
fromUrl();
addEventListener('hashchange', fromUrl);
document.getElementById('f').addEventListener('submit', (e) => { e.preventDefault(); login(document.getElementById('t').value.trim()); });
