(() => {
  const state = {
    token: localStorage.getItem("bs_api_token") || "",
    models: [],
    lastFrameId: null,
    mjpegActive: false,
    captureMode: "live", // 🤖 AI 追記 (2026-12-28): ライブ / スチル撮影モード状態
    ws: null,
  };

  const $ = (id) => document.getElementById(id);

  function authHeaders(extra = {}) {
    const h = { ...extra };
    if (state.token) h["Authorization"] = `Bearer ${state.token}`;
    return h;
  }

  function tokenQuery() {
    return state.token ? `?token=${encodeURIComponent(state.token)}` : "";
  }

  async function apiFetch(path, opts = {}) {
    const resp = await fetch(path, {
      ...opts,
      headers: authHeaders(opts.headers || {}),
    });
    if (!resp.ok) {
      const txt = await resp.text();
      throw new Error(`HTTP ${resp.status}: ${txt}`);
    }
    const ct = resp.headers.get("content-type") || "";
    return ct.includes("application/json") ? resp.json() : resp.text();
  }

  // 🤖 AI 追記 (2026-12-29): adminトークン認証付きでスマホカメラ接続QR画像を取得して表示
  let pairingQrBlobUrl = null;
  async function loadPairingQr() {
    const img = $("pairingQrImg");
    const st = $("pairingQrStatus");
    if (!img) return;
    if (!state.token) {
      if (st) st.textContent = "QR表示には admin トークンが必要です。";
      return;
    }
    try {
      const resp = await fetch("/api/v1/pairing/qr.png", { headers: authHeaders() });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      if (pairingQrBlobUrl) URL.revokeObjectURL(pairingQrBlobUrl);
      pairingQrBlobUrl = URL.createObjectURL(blob);
      img.src = pairingQrBlobUrl;
      img.style.display = "block";
      if (st) st.textContent = "スマホのカメラで読み取ると接続URL（トークン付）が開きます。";
    } catch (e) {
      img.style.display = "none";
      if (st) st.textContent = `QR取得失敗: ${e.message}`;
    }
  }

  async function bootstrapLocal() {
    try {
      const data = await fetch("/api/v1/auth/local-bootstrap").then((r) => (r.ok ? r.json() : null));
      if (data && data.tokens) {
        if (!state.token) {
          state.token = data.tokens.admin;
          localStorage.setItem("bs_api_token", state.token);
        }
        $("tokenInput").value = state.token;
        $("pairingUrlInput").value = data.camera_pairing_url || "";
      }
    } catch (_) {}
    if (state.token) $("tokenInput").value = state.token;
    $("btnExportEval").href = `/api/v1/eval/export.md${tokenQuery()}`;
    loadPairingQr();
  }

  // 🤖 AI 追記 (2026-12-28): 撮影モードバッジ・ボタン状態同期
  function applyCaptureModeUI(mode) {
    state.captureMode = mode === "still" ? "still" : "live";
    const badge = $("hdrModeBadge");
    if (state.captureMode === "still") {
      badge.textContent = "MODE: STILL (固定表示)";
      badge.className = "badge warn";
      $("btnResumeLive").disabled = false;
      state.mjpegActive = false;
      $("btnToggleMjpeg").textContent = "ライブMJPEG開始";
    } else {
      badge.textContent = "MODE: LIVE";
      badge.className = "badge ok";
      $("btnResumeLive").disabled = true;
    }
  }

  function renderResult(res, isStillEvent = false) {
    if (!res) return;
    // 🤖 AI 追記 (2026-12-28): スチル確認中はライブ映像フレームで上書きしない
    if (!isStillEvent && state.captureMode === "still" && res.source !== "still" && res.source !== "still_capture") {
      return;
    }
    if (isStillEvent || res.source === "still_capture") {
      applyCaptureModeUI("still");
    }
    state.lastFrameId = res.frame_id;
    $("frameIdLabel").textContent = `frame: ${res.frame_id} (${res.source})`;
    $("hdrModelBadge").textContent = res.model_id || "--";
    $("mDetected").textContent = res.detected_count ?? 0;
    $("mRecognized").textContent = res.recognized_count ?? 0;
    $("mFps").textContent = (res.rolling_live_fps ?? 0).toFixed(1);
    const t = res.timings_ms || {};
    $("mDetMs").textContent = (t.detect ?? 0).toFixed(1);
    $("mInfMs").textContent = (t.infer_per_card ?? 0).toFixed(1);
    if (res.memory) {
      $("hdrMemBadge").textContent = `RAM: ${res.memory.rss_mb}MB (${res.memory.pressure})`;
      $("hdrMemBadge").className = "badge " + (res.memory.pressure === "normal" ? "ok" : "warn");
    }
    $("keyframeAlert").style.display = res.needs_keyframe ? "inline-flex" : "none";

    // Update overlay image (unless live MJPEG stream is actively attached)
    const img = $("overlayImg");
    if (!state.mjpegActive) {
      if (res.overlay_jpeg_base64) {
        img.src = `data:image/jpeg;base64,${res.overlay_jpeg_base64}`;
      } else {
        const baseOv = res.overlay_url || (state.captureMode === "still" ? "/api/v1/still/overlay.jpg" : "/api/v1/latest/overlay.jpg");
        img.src = `${baseOv}${tokenQuery()}${state.token ? "&" : "?"}t=${Date.now()}`;
      }
      img.style.display = "block";
      $("stagePlaceholder").style.display = "none";
    }

    // Render per-card breakdown grid
    const grid = $("cardsGrid");
    const cards = res.cards || [];
    if (!cards.length) {
      grid.innerHTML = `<div class="bs-card-meta">カードが検出されませんでした。</div>`;
      return;
    }
    const q = tokenQuery();
    grid.innerHTML = cards
      .map((c) => {
        const hit = !!c.card_no;
        // 🤖 AI 修正 (2026-12-28): 識別不可時はすべて UNK へ統一し、カード名を明示表示
        const cardNoLabel = c.cardNo || (hit ? c.card_no : "UNK");
        const cardNameLabel = c.cardName || c.card_name || "";
        const pct = Math.round((c.confidence || 0) * 100);
        const cardUrl = `${c.card_crop_url}${q}`;
        const roiUrl = `${c.roi_crop_url}${q}`;
        const kfBadge = !hit && c.needs_keyframe ? ` <span class="badge warn">要キーフレーム</span>` : "";
        return `
          <div class="bs-card-item ${hit ? "hit" : "miss"}">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span class="badge ${hit ? "ok" : "err"}">#${c.index} ${c.engine_short || c.engine}</span>
              <span class="bs-card-meta">${c.infer_ms} ms | ${pct}%</span>
            </div>
            <div class="bs-card-no">${cardNoLabel}${kfBadge}</div>
            <div class="bs-card-meta" style="color:var(--text);font-weight:600">${cardNameLabel || "(カード名未取得)"}</div>
            <div class="crop-row">
              <img class="card-thumb" src="${cardUrl}" alt="card" onerror="this.style.display='none'" />
              <img class="roi-thumb" src="${roiUrl}" alt="roi" onerror="this.style.display='none'" />
            </div>
            <div class="bs-card-meta">raw: <code>${(c.raw_text || "-").slice(0, 28)}</code></div>
            <div class="bs-card-meta">${c.notes || ""}</div>
          </div>`;
      })
      .join("");
  }

  async function loadModels() {
    try {
      const data = await apiFetch("/api/v1/models");
      state.models = data.models || [];
      const sel = $("modelSelect");
      sel.innerHTML = state.models
        .map((m) => {
          const avail = m.health && m.health.available === false ? " [未起動]" : "";
          return `<option value="${m.id}" ${m.active ? "selected" : ""}>${m.id} — ${m.name}${avail}</option>`;
        })
        .join("");
      const cfg = data.config || {};
      $("cfgTargetFps").value = cfg.target_fps ?? 10;
      $("cfgConfThr").value = cfg.confidence_threshold ?? 0.45;
      $("cfgVlmUrl").value = cfg.vlm_base_url || "";
      $("cfgVlmModel").value = cfg.vlm_model || "";
      $("cfgTracker").checked = !!cfg.enable_tracker;
      $("cfgAutoLearn").checked = !!cfg.auto_learn_visual_index;
      $("cfgVlmFallback").checked = !!cfg.use_vlm_fallback;
      $("hdrModelBadge").textContent = data.active_model_id;
      updateModelDesc();
    } catch (e) {
      $("modelStatus").textContent = `モデル一覧取得失敗: ${e.message}`;
    }
  }

  function updateModelDesc() {
    const id = $("modelSelect").value;
    const m = state.models.find((x) => x.id === id);
    if (!m) return;
    const h = m.health || {};
    $("modelDesc").textContent = `${m.description} (状態: ${h.available === false ? h.detail : "ready"})`;
  }

  async function refreshIndexCount() {
    try {
      const idx = await apiFetch("/api/v1/index");
      $("mVisCount").textContent = idx.count ?? 0;
    } catch (_) {}
  }

  async function loadJudgments() {
    try {
      const data = await apiFetch("/api/v1/eval/judgments?limit=15");
      const list = data.judgments || [];
      $("evalHistory").innerHTML = list.length
        ? list
            .map((j) => {
              const cls = j.verdict === "pass" ? "ok" : "err";
              const lbl = j.verdict === "pass" ? "合格" : "不合格";
              return `<div class="history-item">
                <span class="badge ${cls}">#${j.id} ${lbl}</span>
                <strong>${j.model_id}</strong> (${j.recognized_cards.join(", ") || "none"})
                <div>${j.comment || "(コメントなし)"}</div>
              </div>`;
            })
            .join("")
        : `<div class="bs-card-meta">判定履歴はまだありません。</div>`;
    } catch (_) {}
  }

  async function loadDiagnostics() {
    try {
      const [summary, md, snapsData] = await Promise.all([
        apiFetch("/api/v1/diag/summary"),
        apiFetch("/api/v1/diag/report.md"),
        apiFetch("/api/v1/diag/snapshots?limit=12"),
      ]);
      const hints = (summary.llm_diagnostic_hints || []).map((h) => `• ${h}`).join("\n");
      $("diagHints").textContent = hints;
      $("diagReportPre").textContent = md;
      $("mVisCount").textContent = summary.visual_index_count ?? 0;
      // 🤖 AI 追記 (2026-12-28): 自動採取スナップショット一覧描画
      const snaps = snapsData.snapshots || [];
      const q = tokenQuery();
      $("snapshotsList").innerHTML = snaps.length
        ? snaps
            .map((s) => {
              const cls = s.trigger === "human_fail" ? "err" : (s.trigger === "still_unresolved" ? "warn" : "ok");
              const ovLink = s.overlay_url ? `<a href="${s.overlay_url}${q}" target="_blank" style="color:var(--accent)">overlay</a>` : "";
              const rawLink = s.raw_url ? `<a href="${s.raw_url}${q}" target="_blank" style="color:var(--accent)">raw</a>` : "";
              const jsonLink = `<a href="${s.detail_url}${q}" target="_blank" style="color:var(--accent)">analysis.json</a>`;
              return `<div class="history-item">
                <span class="badge ${cls}">${s.trigger}</span>
                <code>${s.snapshot_id}</code> (${s.recognized_count ?? 0}/${s.detected_count ?? 0})
                <div style="margin-top:3px">${jsonLink} ${ovLink} ${rawLink} ${s.comment ? `— ${s.comment}` : ""}</div>
              </div>`;
            })
            .join("")
        : `<div class="bs-card-meta">スナップショットはまだありません。</div>`;
    } catch (e) {
      $("diagReportPre").textContent = `診断取得失敗: ${e.message}`;
    }
  }

  function connectViewerWs() {
    if (state.ws) {
      try { state.ws.close(); } catch (_) {}
    }
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/viewer${tokenQuery()}`);
    state.ws = ws;
    ws.onopen = () => {
      $("hdrWsBadge").textContent = "WS: live";
      $("hdrWsBadge").className = "badge ok";
    };
    ws.onclose = () => {
      $("hdrWsBadge").textContent = "WS: closed";
      $("hdrWsBadge").className = "badge warn";
      setTimeout(connectViewerWs, 3000);
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "frame_result") {
          renderResult(msg.data, false);
          refreshIndexCount();
        } else if (msg.type === "still_result") {
          // 🤖 AI 追記 (2026-12-28): スマホ側/PC側スチル撮影結果を受信して固定表示
          renderResult(msg.data, true);
          refreshIndexCount();
          if (msg.data && msg.data.snapshot_id) loadDiagnostics();
        } else if (msg.type === "mode_changed") {
          applyCaptureModeUI(msg.data?.mode || "live");
          if (msg.data?.mode === "still" && msg.data.still_result) {
            renderResult(msg.data.still_result, true);
          }
        }
      } catch (_) {}
    };
  }

  // Event wiring
  $("btnSaveToken").addEventListener("click", async () => {
    state.token = $("tokenInput").value.trim();
    localStorage.setItem("bs_api_token", state.token);
    $("btnExportEval").href = `/api/v1/eval/export.md${tokenQuery()}`;
    await loadModels();
    await loadJudgments();
    await loadDiagnostics();
    connectViewerWs();
  });

  $("modelSelect").addEventListener("change", updateModelDesc);

  $("btnApplyModel").addEventListener("click", async () => {
    $("modelStatus").textContent = "適用中...";
    try {
      const model_id = $("modelSelect").value;
      const params = {
        target_fps: parseFloat($("cfgTargetFps").value) || 10,
        confidence_threshold: parseFloat($("cfgConfThr").value) || 0.45,
        enable_tracker: $("cfgTracker").checked,
        auto_learn_visual_index: $("cfgAutoLearn").checked,
        use_vlm_fallback: $("cfgVlmFallback").checked,
        vlm_base_url: $("cfgVlmUrl").value.trim() || undefined,
        vlm_model: $("cfgVlmModel").value.trim() || undefined,
      };
      const res = await apiFetch("/api/v1/models/select", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_id, params }),
      });
      $("hdrModelBadge").textContent = res.active_model_id;
      $("modelStatus").textContent = `モデルを ${res.active_model_id} に切り替えました。`;
      await loadModels();
    } catch (e) {
      $("modelStatus").textContent = `切替エラー: ${e.message}`;
    }
  });

  $("btnClearIndex").addEventListener("click", async () => {
    try {
      const r = await apiFetch("/api/v1/index", { method: "DELETE" });
      $("modelStatus").textContent = `視覚インデックスを初期化しました (${r.cleared}件削除)`;
      await refreshIndexCount();
    } catch (e) {
      $("modelStatus").textContent = `初期化失敗: ${e.message}`;
    }
  });

  $("stillFileInput").addEventListener("change", async (ev) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    $("uploadStatus").textContent = `静止画認識中 (${file.name})...`;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/v1/recognize?include_overlay_base64=true", {
        method: "POST",
        body: fd,
      });
      state.mjpegActive = false;
      $("btnToggleMjpeg").textContent = "ライブMJPEG開始";
      renderResult(res);
      await refreshIndexCount();
      $("uploadStatus").textContent = `完了: ${res.recognized_count}/${res.detected_count} 枚識別 (${res.timings_ms.detect}ms det / ${res.timings_ms.infer_per_card}ms/枚)`;
    } catch (e) {
      $("uploadStatus").textContent = `エラー: ${e.message}`;
    }
    ev.target.value = "";
  });

  $("videoFileInput").addEventListener("change", async (ev) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    $("uploadStatus").textContent = `動画解析中 (${file.name})...`;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/v1/video/analyze?max_frames=180", {
        method: "POST",
        body: fd,
      });
      if (res.last_frame) renderResult(res.last_frame);
      $("uploadStatus").textContent = `動画完了: ${res.frames_processed}f @ ${res.achieved_fps} FPS (det ${res.detect_ms_avg}ms, inf ${res.infer_ms_per_card_avg}ms/枚)`;
      await loadDiagnostics();
    } catch (e) {
      $("uploadStatus").textContent = `動画エラー: ${e.message}`;
    }
    ev.target.value = "";
  });

  $("btnToggleMjpeg").addEventListener("click", () => {
    state.mjpegActive = !state.mjpegActive;
    const img = $("overlayImg");
    if (state.mjpegActive) {
      img.src = `/stream/overlay.mjpeg${tokenQuery()}`;
      img.style.display = "block";
      $("stagePlaceholder").style.display = "none";
      $("btnToggleMjpeg").textContent = "MJPEG停止";
    } else {
      img.src = `/api/v1/latest/overlay.jpg${tokenQuery()}${state.token ? "&" : "?"}t=${Date.now()}`;
      $("btnToggleMjpeg").textContent = "ライブMJPEG開始";
    }
  });

  $("btnRefreshLatest").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/v1/latest/result");
      if (data.result) renderResult(data.result);
    } catch (_) {}
  });

  // 🤖 AI 追記 (2026-12-28): PC確認UI側からのスチル撮影トリガ・ライブ復帰・手動スナップショット採取
  $("btnCaptureStill").addEventListener("click", async () => {
    $("uploadStatus").textContent = "スチル撮影指示中...";
    try {
      const res = await apiFetch("/api/v1/capture/still?include_overlay_base64=true", {
        method: "POST",
      });
      renderResult(res, true);
      await refreshIndexCount();
      const snapNote = res.snapshot_id ? ` [自動採取: ${res.snapshot_id}]` : "";
      $("uploadStatus").textContent = `スチル完了: ${res.recognized_count}/${res.detected_count} 枚識別 (${res.timings_ms.detect}ms det / ${res.timings_ms.infer_per_card}ms/枚)${snapNote}`;
      if (res.snapshot_id) await loadDiagnostics();
    } catch (e) {
      $("uploadStatus").textContent = `スチル撮影失敗: ${e.message}`;
    }
  });

  $("btnResumeLive").addEventListener("click", async () => {
    try {
      await apiFetch("/api/v1/capture/mode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "live" }),
      });
      applyCaptureModeUI("live");
      $("uploadStatus").textContent = "ライブモードへ復帰しました。";
      const data = await apiFetch("/api/v1/latest/result");
      if (data.result) renderResult(data.result, false);
    } catch (e) {
      $("uploadStatus").textContent = `ライブ復帰失敗: ${e.message}`;
    }
  });

  $("btnSaveSnapshot").addEventListener("click", async () => {
    try {
      const snap = await apiFetch("/api/v1/diag/snapshots/capture", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ frame_id: state.lastFrameId, trigger: "manual", note: "PC UI manual capture" }),
      });
      $("diagHints").textContent = `診断スナップショットを保存しました: ${snap.snapshot_id}`;
      await loadDiagnostics();
    } catch (e) {
      $("diagHints").textContent = `スナップショット保存失敗: ${e.message}`;
    }
  });

  $("btnSubmitEval").addEventListener("click", async () => {
    const verdict = document.querySelector('input[name="verdict"]:checked')?.value || "pass";
    const comment = $("evalComment").value.trim();
    $("evalStatus").textContent = "送信中...";
    try {
      const saved = await apiFetch("/api/v1/eval/judgment", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ verdict, comment, frame_id: state.lastFrameId }),
      });
      const snapInfo = saved.snapshot_id ? ` / スナップショット自動採取: ${saved.snapshot_id}` : "";
      $("evalStatus").textContent = `記録しました (#${saved.id}${snapInfo})`;
      $("evalComment").value = "";
      await loadJudgments();
      if (saved.snapshot_id) await loadDiagnostics();
    } catch (e) {
      $("evalStatus").textContent = `送信失敗: ${e.message}`;
    }
  });

  $("btnLoadDiag").addEventListener("click", loadDiagnostics);
  // 🤖 AI 追記 (2026-12-29): QR更新ボタン結線
  if ($("btnRefreshQr")) $("btnRefreshQr").addEventListener("click", loadPairingQr);
  $("btnCopyReport").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("diagReportPre").textContent);
      $("diagHints").textContent = "LLM向け診断レポートをクリップボードにコピーしました。";
    } catch (_) {}
  });

  // Boot
  (async () => {
    await bootstrapLocal();
    await loadModels();
    await loadJudgments();
    await refreshIndexCount();
    try {
      const cm = await apiFetch("/api/v1/capture/mode");
      applyCaptureModeUI(cm.mode || "live");
      if (cm.mode === "still" && cm.still_result) renderResult(cm.still_result, true);
    } catch (_) {}
    await loadDiagnostics();
    connectViewerWs();
  })();
})();
