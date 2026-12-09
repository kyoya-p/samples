// 🤖 AI生成: perm.html の処理。ボタン(ユーザー操作)で chrome.permissions.request を呼び、接続先のホスト権限を得る
const origin = new URLSearchParams(location.search).get("origin") || "";
document.getElementById("o").textContent = origin;
document.getElementById("b").addEventListener("click", async () => {
  const r = document.getElementById("r");
  try {
    const ok = await chrome.permissions.request({ origins: [new URL(origin).origin + "/*"] });
    r.textContent = ok ? "許可しました。このウィンドウを閉じ、設定の「接続テスト」で確認してください。" : "許可されませんでした。";
    if (ok) setTimeout(() => window.close(), 1500);
  } catch (e) { r.textContent = "許可できません: " + e.message; }
});
