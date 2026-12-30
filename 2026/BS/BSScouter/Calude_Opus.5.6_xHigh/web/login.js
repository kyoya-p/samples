// 🤖 AI生成 (Claude Opus 5.6): URL の #t= (サーバへは送信されない部分) からトークンを受け取り Cookie に交換
async function login(t) {
  const r = await fetch('/api/login', { method: 'POST', body: JSON.stringify({ token: t }) });
  if (!r.ok) { document.getElementById('m').textContent = 'トークンが違う'; return; }
  const { role } = await r.json();
  location.replace(role === 'camera' ? '/camera' : '/');
}
const h = new URLSearchParams(location.hash.slice(1)).get('t');
history.replaceState(null, '', location.pathname);
if (h) login(h);
document.getElementById('f').addEventListener('submit', (e) => { e.preventDefault(); login(document.getElementById('t').value.trim()); });
