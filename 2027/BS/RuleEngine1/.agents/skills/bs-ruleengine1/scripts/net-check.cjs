// 🤖 AI 生成: サーバーの通信部分 (server/src/Net.kt と Server.kt の接続の扱い) の確認
// 使い方: node net-check.cjs <URL 例 http://127.0.0.1:8142> [<続けて送る要求の数 20000>] [<配信を読まずに待つ時間 ms 5000>]
//   (server.exe serve --rules … --mode watch --exit-after <秒> で起動した状態で。手順は ../SKILL.md)
// 調べること:
//   (1) 途中で切る接続   要求を送ってすぐ切る / 要求の途中まで送って切る、を 20 回ずつ。その後の要求に応答が返る
//   (2) 読むのが遅い相手 盤面の配信 (GET /api/events) を、途中で読むのを止めてから再開する。配信が途切れず、版が 1 つずつ進む
//                        (止めている間にサーバーが送れなくなる量の配信が出る進行で意味がある。手が進まない進行では配信が少ない)
//   (3) 続けて送る要求   POST /api/rule/initial を 1 つずつ続けて送る (やり直しなし)。応答が返らなかった回数と、その時の原因
// 終了コード: 応答が返らない要求・配信の途切れ・版の飛びがあれば 1
// サーバー側の回数 (受け付けた接続、送れずに待った回数、送信の失敗で閉じた接続) は、サーバーが --exit-after で終了する時に
// 「net: connections=… send-waits=… closed-on-send-failure=…」と出力する
const net = require('net');
const base = (process.argv[2] || '').replace(/\/+$/, '');
const count = Number(process.argv[3] || 20000);
const pauseMs = Number(process.argv[4] || 5000);
if (!base) {
  console.log('usage: node net-check.cjs <URL> [<続けて送る要求の数>] [<配信を読まずに待つ時間 ms>]');
  process.exit(2);
}
const url = new URL(base);
const host = url.hostname, port = Number(url.port);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let failed = false;

// 要求を 1 つ送る。応答が返らなければ、原因を付けた例外
async function initial(seed) {
  const res = await fetch(base + '/api/rule/initial', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ seed }) });
  const j = await res.json();
  if (!res.ok || !j.state) throw new Error('status ' + res.status);
  return j;
}

// 接続して text を送り、すぐ切る
const sendAndCut = text => new Promise(resolve => {
  const s = net.connect(port, host);
  s.on('error', () => resolve());
  s.on('connect', () => s.write(text, () => { s.destroy(); resolve(); }));
});

// 盤面の配信を読む。start ms 後に読むのを止め、pause ms 後に再開し、さらに after ms 読んで切る
const slowReader = (start, pause, after) => new Promise(resolve => {
  const s = net.connect(port, host);
  const chunks = [];
  let bytes = 0, atPause = -1, atResume = -1, ended = false, error = null;
  s.on('connect', () => s.write('GET /api/events HTTP/1.1\r\nHost: ' + host + ':' + port + '\r\nAccept: text/event-stream\r\n\r\n'));
  s.on('data', d => { chunks.push(d); bytes += d.length; });
  s.on('end', () => { ended = true; });
  s.on('error', e => { error = e.code || String(e); });
  setTimeout(() => { s.pause(); atPause = bytes; }, start);
  setTimeout(() => { atResume = bytes; s.resume(); }, start + pause);
  setTimeout(() => { s.destroy(); resolve({ text: Buffer.concat(chunks).toString('utf8'), atPause, atResume, bytes, ended, error }); }, start + pause + after);
});

(async () => {
  // (1) 途中で切る接続
  const body = JSON.stringify({ seed: 1 });
  const full = 'POST /api/rule/initial HTTP/1.1\r\nHost: ' + host + ':' + port + '\r\nContent-Type: application/json\r\nContent-Length: ' + body.length + '\r\n\r\n' + body;
  for (let i = 0; i < 20; i++) await sendAndCut(full);
  for (let i = 0; i < 20; i++) await sendAndCut(full.slice(0, 60));
  await sleep(300);
  let after = 0;
  for (let i = 0; i < 20; i++) {
    try { await initial(i); after++; } catch (e) { /* 下で数える */ }
  }
  if (after !== 20) failed = true;
  console.log('CHECK (1) 途中で切る接続: 40 回の後、要求 20 回のうち応答あり ' + after + ' 回');

  // (2) 読むのが遅い相手
  const r = await slowReader(800, pauseMs, 3000);
  const head = r.text.indexOf('\r\n\r\n');
  const status = r.text.slice(0, r.text.indexOf('\r\n'));
  if (head < 0 || !/ 200 /.test(status)) {
    console.log('CHECK (2) 読むのが遅い相手: 配信なし (' + status + ')。この確認は行わない');
  } else {
    // 最後の空行より後ろは、切った時点で途中の配信なので見ない
    const blocks = r.text.slice(head + 4).split('\n\n').slice(0, -1);
    const versions = [];
    let broken = 0;
    for (const b of blocks) {
      if (!b.startsWith('data: ')) continue;
      try { versions.push(JSON.parse(b.slice(6)).version); } catch (e) { broken++; }
    }
    let jumps = 0;
    for (let i = 1; i < versions.length; i++) if (versions[i] !== versions[i - 1] + 1) jumps++;
    const ok = !r.ended && !r.error && broken === 0 && jumps === 0 && versions.length > 0;
    if (!ok) failed = true;
    console.log('CHECK (2) 読むのが遅い相手: 配信 ' + versions.length + ' 件 (版 ' + versions[0] + '〜' + versions[versions.length - 1] + ') / 読めない配信 ' + broken +
      ' 件 / 版の飛び ' + jumps + ' か所 / 途中で切られた ' + (r.ended || r.error ? 'はい' + (r.error ? ' (' + r.error + ')' : '') : 'いいえ') +
      ' / 受け取ったバイト: 止める前 ' + r.atPause + '、再開の時 ' + r.atResume + '、最後 ' + r.bytes + ' (止めた時間 ' + pauseMs + ' ms)');
  }

  // (3) 続けて送る要求
  let ok = 0;
  const errs = {};
  const t0 = Date.now();
  for (let i = 0; i < count; i++) {
    try { await initial(i); ok++; } catch (e) {
      const c = e.cause || {};
      const key = (c.code || c.name || 'error') + ' ' + (c.message || e.message);
      errs[key] = (errs[key] || 0) + 1;
    }
  }
  if (ok !== count) failed = true;
  console.log('CHECK (3) 続けて送る要求: ' + count + ' 回のうち応答あり ' + ok + ' 回 (' + Math.round((Date.now() - t0) / 1000) + ' 秒)' +
    (ok !== count ? ' / 応答なしの原因 ' + JSON.stringify(errs) : ''));
  process.exit(failed ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e + (e.cause ? ' (' + (e.cause.code || e.cause) + ')' : '')); process.exit(1); });
