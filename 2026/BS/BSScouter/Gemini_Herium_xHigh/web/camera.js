(() => {
  const $ = (id) => document.getElementById(id);
  const video = $("cam-video");
  const overlay = $("cam-overlay");
  const capCanvas = document.createElement("canvas");
  const capCtx = capCanvas.getContext("2d");
  const diffCanvas = document.createElement("canvas");
  diffCanvas.width = 48;
  diffCanvas.height = 48;
  const diffCtx = diffCanvas.getContext("2d", { willReadFrequently: true });

  let stream = null;
  let running = false;
  let sending = false;
  let wakeLock = null;
  let prevSample = null;
  let batteryEco = false;
  let sentCount = 0;
  let skipCount = 0;
  let stillPaused = false; // 🤖 スチル表示中はライブ送信を一時保持
  let imageCapture = null; // 🤖 ImageCapture.takePhoto() 用

  const isUnk = (no) => !no || no === "UNK" || no === "UNKNOWN"; // 🤖 UNK判定統一

  // Auto-load token from query param or localStorage
  const params = new URLSearchParams(location.search);
  const qTok = params.get("token");
  if (qTok) {
    localStorage.setItem("bscs_cam_token", qTok);
    $("inp-token").value = qTok;
  } else {
    $("inp-token").value = localStorage.getItem("bscs_cam_token") || "";
  }
  $("inp-token").addEventListener("change", () => localStorage.setItem("bscs_cam_token", $("inp-token").value.trim()));
  $("rng-fps").addEventListener("input", () => { $("lbl-fps").textContent = $("rng-fps").value; });

  // Battery awareness (adaptive FPS on low battery)
  if (navigator.getBattery) {
    navigator.getBattery().then((bat) => {
      const check = () => {
        batteryEco = (!bat.charging && bat.level < 0.25);
        if (batteryEco) $("cam-status").textContent = `低バッテリー検知 (${Math.round(bat.level * 100)}%) → 省電力FPS制限中`;
      };
      check();
      bat.addEventListener("levelchange", check);
      bat.addEventListener("chargingchange", check);
    }).catch(() => {});
  }

  // Pause automatically when tab is hidden to prevent runaway heat/battery drain
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && running) {
      releaseWakeLock();
      $("cam-status").textContent = "バックグラウンドのため送信一時停止";
    } else if (!document.hidden && running) {
      requestWakeLock();
    }
  });

  async function requestWakeLock() {
    if ("wakeLock" in navigator) {
      try { wakeLock = await navigator.wakeLock.request("screen"); } catch (_) {}
    }
  }
  function releaseWakeLock() {
    if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  }

  function frameDiff() {
    diffCtx.drawImage(video, 0, 0, 48, 48);
    const data = diffCtx.getImageData(0, 0, 48, 48).data;
    if (!prevSample) {
      prevSample = new Uint8Array(data.length / 4);
      for (let i = 0; i < prevSample.length; i++) prevSample[i] = data[i * 4 + 1];
      return 999;
    }
    let sum = 0;
    for (let i = 0; i < prevSample.length; i++) {
      const g = data[i * 4 + 1];
      sum += Math.abs(g - prevSample[i]);
      prevSample[i] = g;
    }
    return sum / prevSample.length;
  }

  function drawOverlay(res) {
    const rect = video.getBoundingClientRect();
    overlay.width = Math.round(rect.width);
    overlay.height = Math.round(rect.height);
    const ctx = overlay.getContext("2d");
    ctx.clearRect(0, 0, overlay.width, overlay.height);
    if (!res || !res.cards) return;
    const sx = overlay.width / Math.max(1, res.image_width);
    const sy = overlay.height / Math.max(1, res.image_height);
    for (const c of res.cards) {
      const unk = isUnk(c.card_no); // 🤖 UNK統一
      const col = unk ? "#f59e0b" : "#22c55e";
      if (c.quad && c.quad.length === 4) {
        ctx.beginPath();
        ctx.moveTo(c.quad[0][0] * sx, c.quad[0][1] * sy);
        for (let i = 1; i < 4; i++) ctx.lineTo(c.quad[i][0] * sx, c.quad[i][1] * sy);
        ctx.closePath();
        ctx.strokeStyle = col;
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }
      const lx = Math.max(4, c.bbox[0] * sx);
      const ly = Math.max(4, c.bbox[1] * sy);
      const top = `#${c.index} ${c.card_no}`;
      // 🤖 スマホオーバーレイにも cardName（未登録OCRタイトル含む）を表示
      const sub = c.card_name ? `${c.card_name}${unk ? "" : " " + Math.round(c.confidence * 100) + "%"}` : "";
      ctx.font = "bold 13px system-ui, Meiryo, sans-serif";
      const tw1 = ctx.measureText(top).width;
      ctx.font = "11px system-ui, Meiryo, sans-serif";
      const tw2 = sub ? ctx.measureText(sub).width : 0;
      const w = Math.max(tw1, tw2) + 12;
      const h = sub ? 36 : 22;
      ctx.fillStyle = "rgba(15,23,42,0.88)";
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.2;
      ctx.fillRect(lx, ly, w, h);
      ctx.strokeRect(lx, ly, w, h);
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 13px system-ui, Meiryo, sans-serif";
      ctx.fillText(top, lx + 6, ly + 15);
      if (sub) {
        ctx.fillStyle = col;
        ctx.font = "11px system-ui, Meiryo, sans-serif";
        ctx.fillText(sub, lx + 6, ly + 30);
      }
    }
    $("hud-mode").textContent = res.mode === "still" ? "STILL" : "LIVE";
    $("cam-cards").innerHTML = res.cards.map((c) =>
      `<div><b>#${c.index}</b> <span class="mono">${c.card_no}</span> ${c.card_name || ""} (${Math.round(c.confidence * 100)}%)</div>`
    ).join("") || "未検出";
  }

  function authHeaders() {
    const tok = $("inp-token").value.trim();
    return tok ? { Authorization: `Bearer ${tok}` } : {};
  }

  async function loop() {
    while (running) {
      const baseFps = Number($("rng-fps").value || 10);
      const targetFps = batteryEco ? Math.min(3, baseFps) : baseFps;
      const t0 = performance.now();

      if (!document.hidden && !stillPaused && !sending && video.videoWidth > 0) {
        const diff = $("chk-diff-gate").checked ? frameDiff() : 999;
        if (diff < 2.2 && sentCount > 0) {
          skipCount++;
          $("hud-info").textContent = `省電力スキップ sent=${sentCount} skip=${skipCount}`;
        } else {
          sending = true;
          try {
            capCanvas.width = video.videoWidth;
            capCanvas.height = video.videoHeight;
            capCtx.drawImage(video, 0, 0);
            const blob = await new Promise((r) => capCanvas.toBlob(r, "image/jpeg", batteryEco ? 0.62 : 0.74));
            const fd = new FormData();
            fd.append("file", blob, "cam.jpg");
            const resp = await fetch("/api/recognize/frame?include_overlay=false&from_camera=true", {
              method: "POST",
              headers: authHeaders(),
              body: fd,
            });
            if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
            const remoteStill = resp.headers.get("X-Request-Still") === "1"; // 🤖 PC確認UIからのリモートスチル要求
            const res = await resp.json();
            sentCount++;
            $("cam-dot").style.background = "#22c55e";
            $("hud-fps").textContent = `FPS: ${res.estimated_fps.toFixed(1)}`;
            $("hud-info").textContent = `${res.card_count}枚 det=${res.detect_ms}ms inf=${res.infer_ms_per_card}ms`;
            drawOverlay(res);
            if (remoteStill) {
              sending = false;
              await captureStillHighRes();
            }
          } catch (err) {
            $("cam-dot").style.background = "#ef4444";
            $("cam-status").textContent = "送信エラー: " + err.message;
          } finally {
            sending = false;
          }
        }
      }
      const spent = performance.now() - t0;
      const wait = Math.max(20, (1000 / targetFps) - spent);
      await new Promise((r) => setTimeout(r, wait));
    }
  }

  $("btn-start").addEventListener("click", async () => {
    try {
      const [w, h] = $("sel-res").value.split("x").map(Number);
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: w }, height: { ideal: h } },
        audio: false,
      });
      video.srcObject = stream;
      // 🤖 対応ブラウザでは ImageCapture.takePhoto() で高解像度スチル撮影を可能にする
      const vTrack = stream.getVideoTracks()[0];
      imageCapture = (typeof ImageCapture !== "undefined" && vTrack) ? new ImageCapture(vTrack) : null;
      running = true;
      stillPaused = false;
      prevSample = null;
      await requestWakeLock();
      $("btn-start").disabled = true;
      $("btn-stop").disabled = false;
      $("btn-snap").disabled = false;
      $("btn-resume-live").style.display = "none";
      $("hud-mode").textContent = "LIVE";
      $("cam-status").textContent = `配信開始 (${w}x${h}${imageCapture ? ", ImageCapture対応" : ""})`;
      loop();
    } catch (err) {
      $("cam-status").textContent = "カメラ起動失敗: " + err.message + " (HTTPS 8503 で開いてください)";
    }
  });

  $("btn-stop").addEventListener("click", () => {
    running = false;
    releaseWakeLock();
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
    $("btn-start").disabled = false;
    $("btn-stop").disabled = true;
    $("btn-snap").disabled = true;
    $("cam-dot").style.background = "#f59e0b";
    $("cam-status").textContent = "停止しました";
  });

  async function captureStillHighRes() {
    if (!video.videoWidth && !imageCapture) return;
    let blob = null;
    // 🤖 ImageCapture.takePhoto() 優先、未対応/失敗時はCanvasフォールバック
    if (imageCapture && typeof imageCapture.takePhoto === "function") {
      try {
        blob = await imageCapture.takePhoto();
      } catch (_) {
        blob = null;
      }
    }
    if (!blob && video.videoWidth > 0) {
      capCanvas.width = video.videoWidth;
      capCanvas.height = video.videoHeight;
      capCtx.drawImage(video, 0, 0);
      blob = await new Promise((r) => capCanvas.toBlob(r, "image/jpeg", 0.92));
    }
    if (!blob) return;

    const fd = new FormData();
    fd.append("file", blob, "still.jpg");
    try {
      $("hud-mode").textContent = "STILL";
      const resp = await fetch("/api/recognize/image?include_overlay=false", {
        method: "POST",
        headers: authHeaders(),
        body: fd,
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const res = await resp.json();
      stillPaused = true;
      $("btn-resume-live").style.display = "inline-flex";
      drawOverlay(res);
      $("hud-info").textContent = `STILL ${res.card_count}枚 det=${res.detect_ms}ms`;
      $("cam-status").textContent = res.capture_id
        ? `スチル完了 (未認識あり・自動採取 ${res.capture_id})`
        : `スチル認識完了: ${res.card_count}枚`;
    } catch (err) {
      $("cam-status").textContent = "スチル認識失敗: " + err.message;
    }
  }

  $("btn-snap").addEventListener("click", captureStillHighRes);
  $("btn-resume-live").addEventListener("click", () => {
    stillPaused = false;
    $("btn-resume-live").style.display = "none";
    $("hud-mode").textContent = "LIVE";
    $("cam-status").textContent = "ライブ配信を再開しました";
  });
})();
