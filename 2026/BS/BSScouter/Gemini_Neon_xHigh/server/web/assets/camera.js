(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    running: false,
    stream: null,
    ws: null,
    wakeLock: null,
    timer: null,
    telemetryTimer: null,
    targetFps: 10,
    jpegQuality: 0.72, // 🤖 AI 修正 (2026-12-29): ライブ10fps/低RTT維持のため既定JPEG品質を0.72(約45-70KB)へ最適化
    prevDiffData: null,
    sentCount: 0,
    skippedCount: 0,
    inFlight: false,
    lastSendTs: 0,
    fpsWindow: [],
    lastRttMs: 0,
    batteryPct: null,
    isCharging: null,
    needKeyframeNext: false,
    lastPhotoKfTs: 0,
    lastKfHintTs: 0, // 🤖 AI 追記 (2026-12-29): ライブ中スチル撮影促進ログの間引きタイムスタンプ
    captureMode: "live", // 🤖 AI 追記 (2026-12-28): ライブ / スチル撮影モード
  };

  function log(msg) {
    const el = $("camLog");
    const ts = new Date().toLocaleTimeString();
    el.textContent = `[${ts}] ${msg}\n` + el.textContent.slice(0, 3000);
  }

  // Extract token from ?token=... or localStorage or local bootstrap
  const urlParams = new URLSearchParams(location.search);
  const initialTok = urlParams.get("token") || localStorage.getItem("bs_camera_token") || "";
  if (initialTok) {
    $("camToken").value = initialTok;
    localStorage.setItem("bs_camera_token", initialTok);
  } else {
    fetch("/api/v1/auth/local-bootstrap")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.tokens && d.tokens.camera) {
          $("camToken").value = d.tokens.camera;
          localStorage.setItem("bs_camera_token", d.tokens.camera);
        }
      })
      .catch(() => {});
  }

  // Monitor Battery API when available (Android Chrome)
  if (navigator.getBattery) {
    navigator.getBattery().then((bat) => {
      const updateBat = () => {
        state.batteryPct = Math.round(bat.level * 100);
        state.isCharging = bat.charging;
        $("batBadge").textContent = `BAT: ${state.batteryPct}%${bat.charging ? " ⚡" : ""}`;
        if (!bat.charging && state.batteryPct <= 20) {
          state.targetFps = Math.min(state.targetFps, 4);
          $("batBadge").className = "badge warn";
        }
      };
      updateBat();
      bat.addEventListener("levelchange", updateBat);
      bat.addEventListener("chargingchange", updateBat);
    }).catch(() => {});
  }

  function frameChangedSignificantly(video) {
    if ($("camMotionSkip").value !== "on") return true;
    const dc = $("diffCanvas");
    const ctx = dc.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(video, 0, 0, dc.width, dc.height);
    const cur = ctx.getImageData(0, 0, dc.width, dc.height).data;
    if (!state.prevDiffData) {
      state.prevDiffData = new Uint8ClampedArray(cur);
      return true;
    }
    let sum = 0;
    for (let i = 0; i < cur.length; i += 4) {
      sum += Math.abs(cur[i] - state.prevDiffData[i]) + Math.abs(cur[i + 1] - state.prevDiffData[i + 1]);
    }
    const meanDiff = sum / (dc.width * dc.height * 2);
    state.prevDiffData.set(cur);
    return meanDiff >= 4.2;
  }

  // 🤖 AI 追記 (2026-12-28): スマホ側UIの認識カード一覧 (cardNo/UNK + カード名) およびスチル/ライブ切替表示
  function renderCamCards(cards) {
    const el = $("camCardsList");
    if (!el) return;
    if (!cards || !cards.length) {
      el.innerHTML = `<div class="bs-card-meta">検出カードなし</div>`;
      return;
    }
    el.innerHTML = cards
      .map((c) => {
        const no = c.cardNo || c.card_no || "UNK";
        const name = c.cardName || c.card_name || "";
        const ok = no !== "UNK";
        return `<div class="history-item">
          <span class="badge ${ok ? "ok" : "err"}">#${c.index} ${no}</span>
          <strong>${name || "(カード名未取得)"}</strong>
          <span class="bs-card-meta">${Math.round((c.confidence || 0) * 100)}%</span>
        </div>`;
      })
      .join("");
  }

  function setCamModeUI(mode, overlayUrl = null) {
    state.captureMode = mode === "still" ? "still" : "live";
    const badge = $("camModeBadge");
    const vid = $("camVideo");
    const ov = $("stillOverlayImg");
    if (state.captureMode === "still") {
      if (badge) {
        badge.textContent = "MODE: STILL";
        badge.className = "badge warn";
      }
      if ($("btnResumeLiveCam")) $("btnResumeLiveCam").disabled = false;
      if (overlayUrl && ov) {
        const tok = $("camToken").value.trim();
        const q = tok ? `?token=${encodeURIComponent(tok)}&t=${Date.now()}` : `?t=${Date.now()}`;
        ov.src = `${overlayUrl}${q}`;
        ov.style.display = "block";
        if (vid) vid.style.display = "none";
      }
    } else {
      if (badge) {
        badge.textContent = "MODE: LIVE";
        badge.className = "badge ok";
      }
      if ($("btnResumeLiveCam")) $("btnResumeLiveCam").disabled = true;
      if (ov) ov.style.display = "none";
      if (vid && (state.stream || vid.src)) vid.style.display = "block";
    }
  }

  function openSocket() {
    const tok = $("camToken").value.trim();
    if (tok) localStorage.setItem("bs_camera_token", tok);
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const q = tok ? `?token=${encodeURIComponent(tok)}` : "";
    const ws = new WebSocket(`${proto}//${location.host}/ws/camera${q}`);
    ws.binaryType = "arraybuffer";
    state.ws = ws;

    ws.onopen = () => {
      $("camStatusBadge").textContent = "共有中 (WS)";
      $("camStatusBadge").className = "badge ok";
      log("認識サーバ /ws/camera へ接続しました。");
    };
    ws.onclose = (ev) => {
      $("camStatusBadge").textContent = `切断 (${ev.code})`;
      $("camStatusBadge").className = "badge err";
      log(`WebSocket切断 code=${ev.code} reason=${ev.reason || "-"}`);
      state.inFlight = false;
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        // 🤖 AI 追記 (2026-12-28): PC確認UIからのリモートスチル撮影コマンド & モード変更通知を処理
        if (msg.type === "capture_still") {
          log(`PC側からスチル撮影指示を受信 (req=${msg.request_id || "-"})`);
          takeStillPhoto(msg.request_id || null);
          return;
        }
        if (msg.type === "mode_changed") {
          if (msg.mode === "live") {
            setCamModeUI("live");
            log("ライブモードへ復帰しました。");
          }
          return;
        }
        if (msg.type === "ack" || msg.type === "still_ack") {
          state.inFlight = false;
          const rtt = performance.now() - state.lastSendTs;
          state.lastRttMs = Math.round(rtt);
          $("cmRtt").textContent = state.lastRttMs;
          $("cmCards").textContent = `${msg.recognized_count}/${msg.detected_count}`;
          const now = performance.now();
          state.fpsWindow.push(now);
          while (state.fpsWindow.length > 20 || (state.fpsWindow.length > 1 && now - state.fpsWindow[0] > 3000)) {
            state.fpsWindow.shift();
          }
          const fps =
            state.fpsWindow.length > 1
              ? ((state.fpsWindow.length - 1) * 1000) / (state.fpsWindow[state.fpsWindow.length - 1] - state.fpsWindow[0])
              : 0;
          $("cmFps").textContent = fps.toFixed(1);
          $("oledStats").textContent = `FPS: ${fps.toFixed(1)} | Cards: ${msg.recognized_count}/${msg.detected_count} | RTT: ${state.lastRttMs}ms`;

          const hints = msg.client_hints || {};
          if (hints.recommended_fps) {
            const userMax = parseFloat($("camFps").value) || 10;
            state.targetFps = Math.max(1, Math.min(userMax, hints.recommended_fps));
          }
          if (hints.recommended_quality) {
            state.jpegQuality = Math.max(0.55, Math.min(0.92, hints.recommended_quality / 100));
          }
          if (msg.type === "still_ack") {
            // 🤖 AI 追記 (2026-12-28): スチル結果をスマホ側オーバーレイ表示へ反映
            setCamModeUI("still", msg.overlay_url || "/api/v1/still/overlay.jpg");
          } else if (hints.request_keyframe && state.captureMode === "live") {
            // 🤖 AI 修正 (2026-12-29): ライブ中に自動takePhoto()を発火するとRTT=8秒・FPS=0.87へ劣化する原因になるため廃止。
            // ライブは非ブロッキング10fpsを維持し、高精度認識は明示的「スチル撮影」または「キーフレーム送信」で実行する。
            const nowHint = Date.now();
            if (nowHint - state.lastKfHintTs >= 15000) {
              state.lastKfHintTs = nowHint;
              log("未学習カードを検出中:「スチル撮影」を押すと高解像度認識＆ライブ追従学習を行います。");
            }
          }
          renderCamCards(msg.cards || []);
          // 🤖 AI 修正 (2026-12-28): 識別不可時は UNK 表記へ統一 + カード名出力
          const labels = (msg.cards || [])
            .map((c) => {
              const no = c.cardNo || c.card_no || "UNK";
              const nm = c.cardName || c.card_name || "";
              return nm ? `#${c.index}:${no}(${nm})` : `#${c.index}:${no}`;
            })
            .join(" ");
          const tag = msg.type === "still_ack" ? "STILL" : "ACK";
          if (labels) log(`${tag} ${msg.frame_id} [${msg.timings_ms.detect}ms det] -> ${labels}`);
        }
      } catch (_) {}
    };
  }

  function sendTelemetry() {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) return;
    const payload = {
      type: "telemetry",
      device_id: "web-camera-" + (navigator.platform || "mobile").replace(/\s+/g, "_"),
      platform: /Android/i.test(navigator.userAgent) ? "android-browser" : "desktop-browser",
      battery_pct: state.batteryPct,
      is_charging: state.isCharging,
      thermal_status: "NONE",
      camera_fps: parseFloat($("cmFps").textContent) || 0,
      rtt_ms: state.lastRttMs,
      motion_skipped_frames: state.skippedCount,
      resolution: `${$("camVideo").videoWidth}x${$("camVideo").videoHeight}`,
    };
    state.ws.send(JSON.stringify(payload));
  }

  function captureAndSend(forceKeyframe = false) {
    const video = $("camVideo");
    if (!state.running || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
    if (video.readyState < 2 || state.inFlight) return;

    const isKf = forceKeyframe || state.needKeyframeNext;
    if (!isKf && !frameChangedSignificantly(video) && state.sentCount % 5 !== 0) {
      state.skippedCount++;
      $("cmSkipped").textContent = state.skippedCount;
      return;
    }

    const canvas = $("workCanvas");
    const vw = video.videoWidth || 1280;
    const vh = video.videoHeight || 720;
    // 🤖 AI 修正 (2026-12-27/29): 1080p時は長辺1920維持、720p既定時は軽量960px(540p時は720px)に抑えライブ10fps/低RTTを実現
    const camShort = parseInt($("camRes").value, 10) || 720;
    const streamMaxLong = camShort >= 1080 ? Math.round((camShort * 16) / 9) : Math.round((camShort * 4) / 3);
    const maxLong = isKf ? Math.max(vw, vh, 1920) : streamMaxLong;
    const sc = Math.min(1.0, maxLong / Math.max(vw, vh));
    canvas.width = Math.max(1, Math.round(vw * sc));
    canvas.height = Math.max(1, Math.round(vh * sc));

    if (isKf) {
      state.needKeyframeNext = false;
      // 🤖 AI 追記 (2026-12-27): Android Chrome等でImageCapture対応時はフル解像度静止画キーフレームを優先送信(4秒クールダウン)
      const nowMs = Date.now();
      const track = state.stream && state.stream.getVideoTracks ? state.stream.getVideoTracks()[0] : null;
      if (track && typeof ImageCapture !== "undefined" && (forceKeyframe || nowMs - state.lastPhotoKfTs >= 4000)) {
        state.lastPhotoKfTs = nowMs;
        state.inFlight = true;
        state.lastSendTs = performance.now();
        try {
          const ic = new ImageCapture(track);
          ic.takePhoto()
            .then((blob) => {
              if (!blob || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
                state.inFlight = false;
                return;
              }
              state.ws.send(JSON.stringify({ type: "keyframe_next" }));
              return blob.arrayBuffer().then((buf) => {
                state.ws.send(buf);
                state.sentCount++;
                log(`フル解像度キーフレーム送信 (${Math.round(buf.byteLength / 1024)} KB)`);
              });
            })
            .catch(() => {
              state.inFlight = false;
              captureCanvasFrame(video, canvas, true);
            });
          return;
        } catch (_) {
          state.inFlight = false;
        }
      }
    }

    captureCanvasFrame(video, canvas, isKf);
  }

  function captureCanvasFrame(video, canvas, isKf) {
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    if (isKf && state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "keyframe_next" }));
    }
    state.inFlight = true;
    state.lastSendTs = performance.now();
    canvas.toBlob(
      (blob) => {
        if (!blob || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
          state.inFlight = false;
          return;
        }
        blob.arrayBuffer().then((buf) => {
          state.ws.send(buf);
          state.sentCount++;
        });
      },
      "image/jpeg",
      isKf ? 0.92 : state.jpegQuality
    );
  }

  // 🤖 AI 追記 (2026-12-28): スチルボタン押下時の高解像度撮影 (ImageCapture.takePhoto 優先 + Canvasフォールバック)
  function takeStillPhoto(requestId = null) {
    const video = $("camVideo");
    if (!state.running || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
      log("スチル撮影にはカメラ接続が必要です。");
      return;
    }
    setCamModeUI("still");
    const track = state.stream && state.stream.getVideoTracks ? state.stream.getVideoTracks()[0] : null;
    const sendBlob = (blob, label) => {
      if (!blob || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
        state.inFlight = false;
        return;
      }
      state.inFlight = true;
      state.lastSendTs = performance.now();
      state.ws.send(JSON.stringify({ type: "still_next", request_id: requestId }));
      blob.arrayBuffer().then((buf) => {
        state.ws.send(buf);
        state.sentCount++;
        log(`スチル高解像度送信 (${label}, ${Math.round(buf.byteLength / 1024)} KB)`);
      });
    };

    if (track && typeof ImageCapture !== "undefined") {
      try {
        const ic = new ImageCapture(track);
        ic.takePhoto()
          .then((blob) => sendBlob(blob, "ImageCapture.takePhoto"))
          .catch(() => captureStillCanvas(video, sendBlob));
        return;
      } catch (_) {}
    }
    captureStillCanvas(video, sendBlob);
  }

  function captureStillCanvas(video, sendBlob) {
    const canvas = $("workCanvas");
    const vw = video.videoWidth || 1280;
    const vh = video.videoHeight || 720;
    canvas.width = vw;
    canvas.height = vh;
    canvas.getContext("2d").drawImage(video, 0, 0, vw, vh);
    canvas.toBlob((blob) => sendBlob(blob, `Canvas ${vw}x${vh}`), "image/jpeg", 0.94);
  }

  function resumeLiveMode() {
    setCamModeUI("live");
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "resume_live" }));
    }
    log("ライブストリーミングへ復帰しました。");
  }

  function scheduleLoop() {
    if (!state.running) return;
    // 🤖 AI 修正 (2026-12-28): スチル確認モード中はライブフレーム送信を一時停止して省電力＆スチル結果保持
    if (state.captureMode === "live") {
      captureAndSend(false);
    }
    const delayMs = Math.max(66, Math.round(1000 / Math.max(1, state.targetFps)));
    state.timer = setTimeout(scheduleLoop, delayMs);
  }

  // 🤖 AI 追記 (2026-12-28): スマホ側のカメラ起動失敗を画面上部へ即時表示し、サーバ診断APIへも送信
  function reportCameraError(msg) {
    log(msg);
    const badge = $("camStatusBadge");
    if (badge) {
      badge.textContent = "カメラエラー";
      badge.className = "badge err";
    }
    const ph = $("camPlaceholder");
    if (ph) {
      ph.style.display = "block";
      ph.style.color = "#f87171";
      ph.textContent = msg;
    }
    const tok = $("camToken") ? $("camToken").value.trim() : "";
    if (tok) {
      fetch("/api/v1/diag/client-telemetry", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          device_id: "web-camera-" + (navigator.platform || "mobile").replace(/\s+/g, "_"),
          platform: /Android/i.test(navigator.userAgent) ? "android-browser" : "desktop-browser",
          notes: msg.slice(0, 300),
        }),
      }).catch(() => {});
    }
  }

  async function startCamera() {
    state.targetFps = parseFloat($("camFps").value) || 10;
    const res = parseInt($("camRes").value, 10) || 1080;
    // 🤖 AI 修正 (2026-12-28): HTTP接続時のmediaDevices未定義チェック + getUserMedia段階フォールバック + エラー可視化
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      reportCameraError(
        `カメラAPIが利用できません (現在: ${location.protocol}//${location.host})。スマホLAN接続時は HTTPS (ポート8504) で開いてください。`
      );
      return;
    }
    try {
      let stream = null;
      const attempts = [
        {
          audio: false,
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: res >= 1080 ? 1920 : 1280 },
            height: { ideal: res },
            frameRate: { ideal: 15, max: 30 },
          },
        },
        { audio: false, video: { facingMode: "environment" } },
        { audio: false, video: true },
      ];
      let lastErr = null;
      for (const constraints of attempts) {
        try {
          stream = await navigator.mediaDevices.getUserMedia(constraints);
          break;
        } catch (err) {
          lastErr = err;
          if (err && (err.name === "NotAllowedError" || err.name === "NotReadableError")) {
            break;
          }
        }
      }
      if (!stream) throw lastErr || new Error("getUserMedia failed");

      state.stream = stream;
      const video = $("camVideo");
      video.srcObject = stream;
      video.style.display = "block";
      $("camPlaceholder").style.display = "none";
      await video.play();

      if (navigator.wakeLock) {
        try { state.wakeLock = await navigator.wakeLock.request("screen"); } catch (_) {}
      }

      openSocket();
      state.running = true;
      setCamModeUI("live");
      $("btnStartCam").disabled = true;
      $("btnStopCam").disabled = false;
      if ($("btnStillShot")) $("btnStillShot").disabled = false;
      $("btnSendKeyframe").disabled = false;
      scheduleLoop();
      state.telemetryTimer = setInterval(sendTelemetry, 5000);
      log(`定点カメラ起動完了 (${video.videoWidth}x${video.videoHeight})`);
    } catch (e) {
      const hint =
        e && e.name === "NotReadableError"
          ? " (別タブ・別アプリがカメラを使用中です。Opus等のカメラタブを閉じて再試行してください)"
          : e && e.name === "NotAllowedError"
          ? " (ブラウザのカメラ権限を許可してください)"
          : " (スマホLAN接続時はHTTPS 8504を使用してください)";
      reportCameraError(`カメラ起動失敗 [${e?.name || "Error"}]: ${e?.message || e}${hint}`);
    }
  }

  function stopCamera() {
    state.running = false;
    if (state.timer) clearTimeout(state.timer);
    if (state.telemetryTimer) clearInterval(state.telemetryTimer);
    if (state.stream) {
      state.stream.getTracks().forEach((t) => t.stop());
      state.stream = null;
    }
    if (state.ws) {
      try { state.ws.close(); } catch (_) {}
      state.ws = null;
    }
    if (state.wakeLock) {
      try { state.wakeLock.release(); } catch (_) {}
      state.wakeLock = null;
    }
    $("btnStartCam").disabled = false;
    $("btnStopCam").disabled = true;
    if ($("btnStillShot")) $("btnStillShot").disabled = true;
    if ($("btnResumeLiveCam")) $("btnResumeLiveCam").disabled = true;
    $("btnSendKeyframe").disabled = true;
    setCamModeUI("live");
    $("camStatusBadge").textContent = "停止";
    $("camStatusBadge").className = "badge warn";
    log("定点カメラを停止しました。");
  }

  // Local video / still simulator for testing without an Android device
  $("simVideoInput").addEventListener("change", async (ev) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    stopCamera();
    if (file.type.startsWith("image/")) {
      const tok = $("camToken").value.trim();
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/v1/frames?is_keyframe=true", {
        method: "POST",
        headers: tok ? { Authorization: `Bearer ${tok}` } : {},
        body: fd,
      });
      const data = await r.json();
      log(`静止画キーフレーム送信完了: ${data.recognized_count}/${data.detected_count} 枚識別`);
    } else {
      const video = $("camVideo");
      video.srcObject = null;
      video.src = URL.createObjectURL(file);
      video.loop = true;
      video.style.display = "block";
      $("camPlaceholder").style.display = "none";
      await video.play();
      state.targetFps = parseFloat($("camFps").value) || 10;
      openSocket();
      state.running = true;
      setCamModeUI("live");
      $("btnStartCam").disabled = true;
      $("btnStopCam").disabled = false;
      if ($("btnStillShot")) $("btnStillShot").disabled = false;
      $("btnSendKeyframe").disabled = false;
      scheduleLoop();
      state.telemetryTimer = setInterval(sendTelemetry, 5000);
      log(`ローカル動画シミュレーション開始: ${file.name}`);
    }
    ev.target.value = "";
  });

  $("btnStartCam").addEventListener("click", startCamera);
  $("btnStopCam").addEventListener("click", stopCamera);
  // 🤖 AI 追記 (2026-12-28): スチル撮影・ライブ復帰ボタンのイベント結線
  if ($("btnStillShot")) $("btnStillShot").addEventListener("click", () => takeStillPhoto(null));
  if ($("btnResumeLiveCam")) $("btnResumeLiveCam").addEventListener("click", resumeLiveMode);
  $("btnSendKeyframe").addEventListener("click", () => captureAndSend(true));
  $("btnOledDim").addEventListener("click", () => $("oledOverlay").classList.add("active"));
  $("btnWakeOled").addEventListener("click", () => $("oledOverlay").classList.remove("active"));
})();
