(() => {
  const $ = (id) => document.getElementById(id);

  let latestResult = null;
  let lastStillFile = null;
  let pollTimer = null;
  let videoLoopRunning = false;
  let videoRafHandle = null;
  let lastVideoSendTs = 0;
  let videoSending = false;
  let activeDisplayMode = "none"; // "still" | "video" | "live"
  let stillHold = false; // 🤖 スチル表示中はライブポーリングで上書きしない

  // 🤖 識別不可表記を UNK に統一
  const isUnk = (no) => !no || no === "UNK" || no === "UNKNOWN";
  const fmtMode = (m) => (m === "still" ? "STILL" : "LIVE");

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 2600);
  }

  async function apiJson(url, opts = {}) {
    const r = await fetch(url, opts);
    if (!r.ok) {
      const txt = await r.text().catch(() => "");
      throw new Error(`HTTP ${r.status}: ${txt.slice(0, 160)}`);
    }
    return r.json();
  }

  function updateKpis(res) {
    if (!res) return;
    const fpsEl = $("kpi-fps");
    fpsEl.textContent = res.estimated_fps.toFixed(1);
    fpsEl.className = "kpi-value " + (res.estimated_fps >= 10 ? "pass" : res.estimated_fps >= 6 ? "warn" : "fail");
    $("kpi-detect").textContent = res.detect_ms.toFixed(1);
    const infEl = $("kpi-infer");
    infEl.textContent = res.infer_ms_per_card.toFixed(1);
    infEl.className = "kpi-value " + (res.infer_ms_per_card <= 100 ? "pass" : res.infer_ms_per_card <= 300 ? "warn" : "fail");
    $("kpi-count").textContent = String(res.card_count);
    $("mode-badge").textContent = `mode: ${fmtMode(res.mode || activeDisplayMode)}`; // 🤖 モード表示更新
    $("frame-status").textContent = res.skipped
      ? `[${fmtMode(res.mode)}] Frame #${res.frame_id} [SKIP diff=${res.frame_diff}]`
      : `[${fmtMode(res.mode)}] Frame #${res.frame_id} (${res.image_width}x${res.image_height}) model=${res.active_model}`;
    $("frame-timing").textContent = `det=${res.detect_ms}ms | inf=${res.infer_ms_per_card}ms/card | tot=${res.total_ms}ms`;
  }

  function renderCardsTable(res) {
    const tb = $("cards-tbody");
    if (!res || !res.cards || res.cards.length === 0) {
      tb.innerHTML = '<tr><td colspan="8" style="color:var(--muted); text-align:center;">未検出</td></tr>';
      return;
    }
    tb.innerHTML = res.cards.map((c) => {
      const cls = isUnk(c.card_no) ? "badge-unk" : c.confidence >= 0.8 ? "badge-ok" : "badge-mid"; // 🤖 UNK判定統一
      const cropImg = c.crop_url
        ? `<img class="crop-thumb" src="${c.crop_url}?f=${res.frame_id}" alt="crop #${c.index}">`
        : "-";
      return `<tr>
        <td class="mono"><b>#${c.index}</b><div style="color:var(--muted);font-size:0.68rem;">T${c.track_id}</div></td>
        <td>${cropImg}</td>
        <td class="mono"><span class="badge ${cls}">${escapeHtml(c.card_no)}</span></td>
        <td>${escapeHtml(c.card_name || "-")}</td>
        <td class="mono">${(c.confidence * 100).toFixed(0)}%</td>
        <td><span class="badge">${escapeHtml(c.method)}</span><div style="color:var(--muted);font-size:0.66rem;">${escapeHtml(c.match_source || "")}</div></td>
        <td class="mono">${c.infer_ms.toFixed(1)}</td>
        <td><button class="btn btn-sm" data-correct-tid="${c.track_id}" data-cno="${escapeHtml(c.card_no)}" data-cname="${escapeHtml(c.card_name || "")}">修正</button></td>
      </tr>`;
    }).join("");

    tb.querySelectorAll("[data-correct-tid]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tid = Number(btn.getAttribute("data-correct-tid"));
        const curNo = btn.getAttribute("data-cno");
        const curName = btn.getAttribute("data-cname");
        const newNo = prompt(`Track #${tid} の正しいBSカードNoを入力:`, isUnk(curNo) ? "" : curNo);
        if (!newNo || !newNo.trim()) return;
        const newName = prompt("カード名（任意）:", curName || "") || "";
        try {
          await apiJson("/api/tracks/correct", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ track_id: tid, card_no: newNo.trim(), card_name: newName.trim(), enroll_feature: true }),
          });
          toast(`Track #${tid} を ${newNo.trim().toUpperCase()} に修正＆登録しました`);
          await refreshDiagnostics();
        } catch (err) {
          toast("修正失敗: " + err.message);
        }
      });
    });
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  }

  function drawOverlayCanvas(res) {
    const canvas = $("overlay-canvas");
    const useServerOv = $("chk-server-ov").checked && activeDisplayMode !== "video";
    const target = activeDisplayMode === "video" ? $("viewer-video") : $("viewer-img");

    if (!res || !target || target.style.display === "none" || useServerOv) {
      canvas.width = 0;
      canvas.height = 0;
      return;
    }
    const rect = target.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;

    canvas.width = Math.round(rect.width);
    canvas.height = Math.round(rect.height);
    canvas.style.width = rect.width + "px";
    canvas.style.height = rect.height + "px";

    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const sx = canvas.width / Math.max(1, res.image_width);
    const sy = canvas.height / Math.max(1, res.image_height);
    const showBox = $("chk-box").checked;
    const showLabel = $("chk-label").checked;
    const showMeta = $("chk-meta").checked;

    for (const c of res.cards || []) {
      const unk = isUnk(c.card_no); // 🤖 UNK判定統一
      const color = unk ? "#f59e0b" : c.confidence >= 0.8 ? "#22c55e" : "#38bdf8";
      if (showBox && c.quad && c.quad.length === 4) {
        ctx.beginPath();
        ctx.moveTo(c.quad[0][0] * sx, c.quad[0][1] * sy);
        for (let i = 1; i < 4; i++) ctx.lineTo(c.quad[i][0] * sx, c.quad[i][1] * sy);
        ctx.closePath();
        ctx.lineWidth = 2.5;
        ctx.strokeStyle = color;
        ctx.stroke();
      }
      if (showLabel) {
        const bx = c.bbox[0] * sx;
        const by = c.bbox[1] * sy;
        const top = `#${c.index} ${c.card_no}`;
        // 🤖 UNK時もOCRで得たカード名があればオーバーレイに必ず表示
        const sub = showMeta
          ? `${c.card_name ? c.card_name + " " : ""}${unk ? `[${c.method}]` : `${(c.confidence * 100).toFixed(0)}% [${c.method}]`}`
          : (c.card_name || "");
        ctx.font = "bold 13px system-ui, Meiryo, sans-serif";
        const tw1 = ctx.measureText(top).width;
        ctx.font = "11px system-ui, Meiryo, sans-serif";
        const tw2 = sub ? ctx.measureText(sub).width : 0;
        const bw = Math.max(tw1, tw2) + 14;
        const bh = sub ? 36 : 22;
        const lx = Math.max(2, Math.min(canvas.width - bw - 2, bx + 2));
        const ly = Math.max(2, by + 2);
        ctx.fillStyle = "rgba(15, 23, 42, 0.86)";
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.5;
        ctx.fillRect(lx, ly, bw, bh);
        ctx.strokeRect(lx, ly, bw, bh);
        ctx.fillStyle = "#f8fafc";
        ctx.font = "bold 13px system-ui, Meiryo, sans-serif";
        ctx.fillText(top, lx + 7, ly + 15);
        if (sub) {
          ctx.fillStyle = color;
          ctx.font = "11px system-ui, Meiryo, sans-serif";
          ctx.fillText(sub, lx + 7, ly + 30);
        }
      }
    }
  }

  function showStillResult(fileObj, res) {
    activeDisplayMode = "still";
    stillHold = true; // 🤖 スチル確認中はライブ監視で上書きしない
    $("btn-resume-live").style.display = "inline-flex";
    $("viewer-placeholder").style.display = "none";
    $("viewer-video").style.display = "none";
    const img = $("viewer-img");
    img.style.display = "block";
    if ($("chk-server-ov").checked && res.overlay_image_b64) {
      img.src = "data:image/jpeg;base64," + res.overlay_image_b64;
    } else if (fileObj) {
      if (img._objUrl) URL.revokeObjectURL(img._objUrl);
      img._objUrl = URL.createObjectURL(fileObj);
      img.src = img._objUrl;
    } else {
      img.src = "/api/latest/overlay.jpg?t=" + Date.now();
    }
    img.onload = () => drawOverlayCanvas(latestResult);
    latestResult = res;
    updateKpis(res);
    renderCardsTable(res);
  }

  async function sendStill(file, forceOcr = false) {
    if (!file) return;
    stopVideoLoop();
    const fd = new FormData();
    fd.append("file", file);
    $("frame-status").textContent = "[STILL] 認識処理中...";
    try {
      const url = `/api/recognize/image?include_overlay=true&force_ocr=${forceOcr ? "true" : "false"}`;
      const res = await apiJson(url, { method: "POST", body: fd });
      showStillResult(file, res);
      if (res.capture_id) {
        toast(`スチル認識完了 (未認識あり・自動採取: ${res.capture_id})`); // 🤖 自動採取通知
      } else if (res.warnings && res.warnings.length) {
        toast("警告: " + res.warnings[0]);
      } else {
        toast(`スチル認識完了: ${res.card_count}枚 (det ${res.detect_ms}ms / inf ${res.infer_ms_per_card}ms)`);
      }
      await refreshDiagnostics();
    } catch (err) {
      toast("認識エラー: " + err.message);
      $("frame-status").textContent = "エラー: " + err.message;
    }
  }

  // 🤖 スチル撮影ボタン: 動画再生中なら現フレームをスチル認識、それ以外はスマホへリモートスチル要求
  $("btn-capture-still").addEventListener("click", async () => {
    const vid = $("viewer-video");
    if (activeDisplayMode === "video" && vid.videoWidth > 0) {
      stopVideoLoop();
      offCanvas.width = vid.videoWidth;
      offCanvas.height = vid.videoHeight;
      offCtx.drawImage(vid, 0, 0, offCanvas.width, offCanvas.height);
      const blob = await new Promise((resolve) => offCanvas.toBlob(resolve, "image/jpeg", 0.92));
      if (blob) {
        const f = new File([blob], "video_still.jpg", { type: "image/jpeg" });
        lastStillFile = f;
        await sendStill(f, false);
      }
      return;
    }
    try {
      await apiJson("/api/still/request", { method: "POST" });
      toast("接続中スマホカメラへスチル撮影を指示しました（次のフレームで高解像度撮影）");
      stillHold = false;
    } catch (err) {
      toast("スチル要求エラー: " + err.message);
    }
  });

  $("btn-resume-live").addEventListener("click", () => {
    stillHold = false;
    $("btn-resume-live").style.display = "none";
    const vid = $("viewer-video");
    if (vid.src) {
      activeDisplayMode = "video";
      $("viewer-img").style.display = "none";
      vid.style.display = "block";
    } else {
      activeDisplayMode = "live";
    }
    toast("ライブ表示を再開しました");
  });

  $("input-still").addEventListener("change", (ev) => {
    const f = ev.target.files?.[0];
    if (!f) return;
    lastStillFile = f;
    sendStill(f, false);
  });

  $("btn-force-ocr").addEventListener("click", () => {
    if (lastStillFile) sendStill(lastStillFile, true);
    else toast("先に静止画をアップロードしてください");
  });

  // Video playback + live frame streaming to /api/recognize/frame
  const offCanvas = document.createElement("canvas");
  const offCtx = offCanvas.getContext("2d");

  $("input-video").addEventListener("change", (ev) => {
    const f = ev.target.files?.[0];
    if (!f) return;
    stopVideoLoop();
    activeDisplayMode = "video";
    $("viewer-placeholder").style.display = "none";
    $("viewer-img").style.display = "none";
    const vid = $("viewer-video");
    if (vid._objUrl) URL.revokeObjectURL(vid._objUrl);
    vid._objUrl = URL.createObjectURL(f);
    vid.src = vid._objUrl;
    vid.style.display = "block";
    vid.loop = true;
    vid.onloadedmetadata = () => {
      $("btn-video-play").disabled = false;
      $("btn-video-stop").disabled = false;
      $("frame-status").textContent = `動画読込完了: ${vid.videoWidth}x${vid.videoHeight} (${vid.duration.toFixed(1)}s)`;
    };
  });

  async function videoTick(now) {
    if (!videoLoopRunning) return;
    const vid = $("viewer-video");
    const targetFps = Number($("video-fps").value || 10);
    const interval = 1000 / Math.max(1, targetFps);
    if (!vid.paused && !vid.ended && !videoSending && now - lastVideoSendTs >= interval) {
      videoSending = true;
      lastVideoSendTs = now;
      try {
        const w = vid.videoWidth;
        const h = vid.videoHeight;
        if (w > 0 && h > 0) {
          const scale = Math.min(1, 720 / Math.max(w, h));
          offCanvas.width = Math.round(w * scale);
          offCanvas.height = Math.round(h * scale);
          offCtx.drawImage(vid, 0, 0, offCanvas.width, offCanvas.height);
          const blob = await new Promise((resolve) => offCanvas.toBlob(resolve, "image/jpeg", 0.78));
          if (blob) {
            const fd = new FormData();
            fd.append("file", blob, "frame.jpg");
            const res = await apiJson("/api/recognize/frame?include_overlay=false&from_camera=false&allow_skip=true", {
              method: "POST",
              body: fd,
            });
            latestResult = res;
            updateKpis(res);
            drawOverlayCanvas(res);
            if (!res.skipped) renderCardsTable(res);
          }
        }
      } catch (err) {
        console.warn(err);
      } finally {
        videoSending = false;
      }
    }
    videoRafHandle = requestAnimationFrame(videoTick);
  }

  function stopVideoLoop() {
    videoLoopRunning = false;
    if (videoRafHandle) cancelAnimationFrame(videoRafHandle);
    const vid = $("viewer-video");
    if (!vid.paused) vid.pause();
  }

  $("btn-video-play").addEventListener("click", async () => {
    const vid = $("viewer-video");
    activeDisplayMode = "video";
    videoLoopRunning = true;
    await vid.play();
    videoRafHandle = requestAnimationFrame(videoTick);
  });
  $("btn-video-stop").addEventListener("click", stopVideoLoop);

  ["chk-box", "chk-label", "chk-meta", "chk-server-ov"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (id === "chk-server-ov" && activeDisplayMode === "still" && latestResult) {
        showStillResult(lastStillFile, latestResult);
      } else {
        drawOverlayCanvas(latestResult);
      }
    });
  });

  window.addEventListener("resize", () => drawOverlayCanvas(latestResult));

  // Live polling for frames sent from smartphone /camera or Android app
  async function pollLatest() {
    if (stillHold) return; // 🤖 スチル確認中は上書きしない
    try {
      const data = await apiJson("/api/latest");
      if (data.has_frame && data.result) {
        if (activeDisplayMode !== "video") {
          activeDisplayMode = data.result.mode === "still" ? "still" : "live";
          $("viewer-placeholder").style.display = "none";
          $("viewer-video").style.display = "none";
          const img = $("viewer-img");
          img.style.display = "block";
          img.src = `/api/latest/overlay.jpg?t=${Date.now()}`;
        }
        latestResult = data.result;
        updateKpis(data.result);
        renderCardsTable(data.result);
      }
    } catch (e) {
      $("conn-dot").style.background = "#ef4444";
    }
  }

  $("btn-poll-toggle").addEventListener("click", () => {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
      $("btn-poll-toggle").textContent = "ライブ監視: OFF";
    } else {
      pollLatest();
      pollTimer = setInterval(pollLatest, 500);
      $("btn-poll-toggle").textContent = "ライブ監視: ON";
    }
  });

  // Config & model switching
  async function loadConfig() {
    try {
      const data = await apiJson("/api/config");
      const cfg = data.config;
      const sel = $("sel-model");
      sel.innerHTML = data.models.map((m) =>
        `<option value="${m.name}" ${m.active ? "selected" : ""}>${escapeHtml(m.display_name)}${m.available ? "" : " [未接続]"}</option>`
      ).join("");
      $("sel-power").value = cfg.power_mode;
      $("inp-vlm-url").value = cfg.local_vlm.endpoint;
      $("inp-vlm-model").value = cfg.local_vlm.model;
      $("chk-auto-enroll").checked = cfg.auto_enroll;
      $("chk-vlm-enable").checked = cfg.local_vlm.enabled;
      $("active-model-badge").textContent = `model: ${cfg.active_model}`;
      $("power-badge").textContent = `power: ${cfg.power_mode}`;
      $("kpi-enrolled").textContent = `登録特徴量: ${data.enrolled_cards.length} (catalog ${data.catalog_count})`;
      const cur = data.models.find((m) => m.active);
      $("model-status-note").textContent = cur ? cur.description : "";
    } catch (err) {
      $("model-status-note").textContent = "設定読込エラー: " + err.message;
    }
  }

  $("btn-apply-config").addEventListener("click", async () => {
    try {
      await apiJson("/api/config/model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: $("sel-model").value,
          power_mode: $("sel-power").value,
          vlm_endpoint: $("inp-vlm-url").value,
          vlm_model: $("inp-vlm-model").value,
          auto_enroll: $("chk-auto-enroll").checked,
          vlm_enabled: $("chk-vlm-enable").checked,
        }),
      });
      toast("モデル・省電力設定を更新しました");
      await loadConfig();
      await refreshDiagnostics();
    } catch (err) {
      toast("設定更新エラー: " + err.message);
    }
  });

  $("btn-clear-cache").addEventListener("click", async () => {
    await apiJson("/api/cache/clear?clear_enrolled=true", { method: "POST" });
    toast("トラッカー・特徴量キャッシュを消去しました");
    await loadConfig();
  });

  $("btn-run-bench").addEventListener("click", async () => {
    toast("ベンチマーク実行中...");
    try {
      const r = await apiJson("/api/diagnostics/benchmark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: "latest_frame", repeats: 5 }),
      });
      toast(`Bench (${r.model}): det ${r.mean_detect_ms}ms / tot ${r.mean_total_ms}ms / ${r.est_fps} fps`);
      await refreshDiagnostics();
    } catch (err) {
      toast("ベンチマーク失敗: " + err.message);
    }
  });

  // Human Verdict feedback
  $("btn-submit-verdict").addEventListener("click", async () => {
    const picked = document.querySelector('input[name="verdict"]:checked');
    if (!picked) {
      toast("合格 / 不合格 のどちらかを選択してください");
      return;
    }
    const exp = $("verdict-expected").value.split(",").map((s) => s.trim()).filter(Boolean);
    try {
      const saved = await apiJson("/api/diagnostics/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          verdict: picked.value,
          comment: $("verdict-comment").value,
          expected_cards: exp,
          source: "ui",
          mode: latestResult ? latestResult.mode : undefined, // 🤖 撮影モードも記録
        }),
      });
      $("verdict-comment").value = "";
      toast(
        saved.capture_id
          ? `不合格判定を保存＆診断バンドル採取 (${saved.capture_id})` // 🤖 自動採取通知
          : "合否判定を保存しました"
      );
      await refreshDiagnostics();
    } catch (err) {
      toast("保存失敗: " + err.message);
    }
  });

  // Diagnostics tabs & report
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(btn.getAttribute("data-tab")).classList.add("active");
    });
  });

  async function refreshDiagnostics() {
    try {
      const [summary, reportText, eventsData, snapsData, fbData, capsData] = await Promise.all([
        apiJson("/api/diagnostics/summary"),
        fetch("/api/diagnostics/report").then((r) => r.text()),
        apiJson("/api/diagnostics/events?limit=25"),
        apiJson("/api/diagnostics/snapshots"),
        apiJson("/api/diagnostics/feedback?limit=5"),
        apiJson("/api/diagnostics/captures?limit=12"), // 🤖 自動採取バンドル一覧
      ]);
      $("kpi-mem").textContent = `${summary.memory.rss_mb} MB`;
      $("kpi-mem-sub").textContent = `${summary.memory.budget_used_pct}% / ${summary.memory.rss_budget_mb} MB`;
      $("kpi-skip").textContent = `${summary.counters.skip_rate_pct}%`;
      $("kpi-cam").textContent = summary.camera.connected
        ? `カメラ: 接続中 (${summary.camera.last_client_ip})`
        : "カメラ: 未接続";
      $("kpi-enrolled").textContent = `登録特徴量: ${summary.config.enrolled_cards}`;
      $("diag-report").textContent = reportText;
      $("diag-events").textContent = eventsData.events
        .map((e) => `[${e.level}] ${e.timestamp.slice(11, 19)} ${e.type}: ${e.message}`)
        .join("\n") || "イベントなし";
      $("diag-snaps").innerHTML = snapsData.snapshots.slice(0, 8).map((s) =>
        `<div class="snap-card">
          <a href="${s.image_url}" target="_blank"><img src="${s.image_url}" alt="${s.snapshot_id}"></a>
          <div class="meta"><b>${s.card_count}枚</b> (unk:${s.unknown_count})<br>${s.active_model} / ${s.total_ms}ms</div>
        </div>`
      ).join("") || '<div style="color:var(--muted);">スナップショットなし</div>';
      // 🤖 自動採取バンドル一覧レンダリング
      $("diag-captures").innerHTML = capsData.captures.map((c) => {
        const links = [
          c.original_url ? `<a href="${c.original_url}" target="_blank">原画像</a>` : "",
          c.overlay_url ? `<a href="${c.overlay_url}" target="_blank">Overlay</a>` : "",
          `<a href="${c.detail_url}" target="_blank">解析JSON</a>`,
        ].filter(Boolean).join(" / ");
        return `<div style="padding:6px 0; border-bottom:1px solid var(--border);">
          <div><b class="${c.trigger === "fail_verdict" ? "fail" : "warn"}">${escapeHtml(c.trigger)}</b>
            <span class="mono">${escapeHtml(c.capture_id)}</span> (${c.card_count}枚 / UNK:${c.unk_count})</div>
          <div style="color:var(--muted);">${escapeHtml(c.comment || "")} ${links}</div>
        </div>`;
      }).join("") || "<div>まだ自動採取バンドルはありません</div>";
      $("feedback-list").innerHTML = fbData.feedback.map((f) =>
        `<div>• <b class="${f.verdict === "pass" ? "pass" : "fail"}">${f.verdict === "pass" ? "合格" : "不合格"}</b> [${escapeHtml(f.active_model)}] ${escapeHtml(f.comment || "")}</div>`
      ).join("") || "<div>まだ判定履歴はありません</div>";
    } catch (err) {
      console.warn(err);
    }
  }

  async function loadPairInfo() {
    try {
      const info = await apiJson("/api/auth/info");
      $("pair-info").innerHTML = `
        <div><b>スマホカメラ URL (HTTPS・LAN内):</b><br><code class="mono" style="word-break:break-all;">${escapeHtml(info.urls.camera_https)}</code></div>
        <div style="margin-top:8px;"><b>Viewer URL:</b><br><code class="mono">${escapeHtml(info.urls.ui_https)}</code></div>
        <div style="margin-top:8px;"><b>自己署名TLS SHA-256:</b><br><code class="mono" style="font-size:0.68rem;word-break:break-all;">${escapeHtml(info.tls_sha256)}</code></div>
        <div style="margin-top:8px;color:var(--muted);">※ スマホの初回HTTPSアクセスでは自己署名証明書の警告を許可してください。AndroidアプリからはSHA-256ピンニング可能です。</div>
      `;
    } catch (err) {
      $("pair-info").textContent = "接続情報取得には admin 権限が必要です。";
    }
  }

  $("btn-refresh-diag").addEventListener("click", refreshDiagnostics);
  $("btn-copy-report").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("diag-report").textContent);
    toast("LLM向け診断レポートをコピーしました");
  });

  loadConfig();
  refreshDiagnostics();
  loadPairInfo();
})();
