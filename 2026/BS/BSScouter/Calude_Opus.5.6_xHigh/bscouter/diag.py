# 🤖 AI生成 (Claude Opus 5.6): 計測・ログ・自己診断 (LLM が実機の状態を把握するための基盤)
from __future__ import annotations

import json
import threading
import time
import zipfile
from collections import defaultdict, deque
from pathlib import Path

import cv2
import numpy as np
import psutil

from . import overlay
from .detect import Detector, crop_quad, order_quad


class Metrics:
    """処理段階ごとの所要時間 (直近ウィンドウ) と回数。"""

    def __init__(self, n=600):
        self.lock = threading.Lock()
        self.ms = defaultdict(lambda: deque(maxlen=n))
        self.counts = defaultdict(int)

    def add(self, stage: str, ms: float):
        with self.lock:
            self.ms[stage].append((time.time(), float(ms)))
            self.counts[stage] += 1

    def inc(self, key: str, n=1):
        with self.lock:
            self.counts[key] += n

    def rate(self, stage: str, window=5.0) -> float:
        now = time.time()
        with self.lock:
            ts = [t for t, _ in self.ms[stage] if now - t <= window] if stage in self.ms else []
        return round((len(ts) - 1) / max(ts[-1] - ts[0], 1e-3), 2) if len(ts) >= 2 else 0.0

    def summary(self, window=60.0) -> dict:
        now = time.time()
        with self.lock:
            data = {k: [m for t, m in v if now - t <= window] for k, v in self.ms.items()}
            counts = dict(self.counts)
        return {"window_s": window, "counts": counts, "stages_ms": {
            k: {"n": len(v), "p50": round(float(np.percentile(v, 50)), 1), "p95": round(float(np.percentile(v, 95)), 1),
                "max": round(max(v), 1)} for k, v in data.items() if v}}

    def reset(self):
        with self.lock:
            self.ms.clear(); self.counts.clear()


class EventLog:
    """メモリ上のリング + data/logs/events.jsonl。画像や秘密情報は記録しない。"""

    def __init__(self, path: Path, n=800, max_bytes=3_000_000):
        self.path, self.max = path, max_bytes
        path.parent.mkdir(parents=True, exist_ok=True)
        self.buf = deque(maxlen=n)
        self.seq = 0
        self.lock = threading.Lock()

    def __call__(self, level: str, event: str, **kw):
        with self.lock:
            self.seq += 1
            e = {"seq": self.seq, "t": round(time.time(), 3), "level": level, "event": event, **kw}
            self.buf.append(e)
            try:
                if self.path.exists() and self.path.stat().st_size > self.max:
                    self.path.replace(self.path.with_suffix(".1.jsonl"))
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
            except OSError:
                pass

    def query(self, since=0, level=None, event=None, limit=200):
        with self.lock:
            r = [e for e in self.buf if e["seq"] > since and (not level or e["level"] == level) and (not event or e["event"] == event)]
        return r[-limit:]


_PROC = psutil.Process()      # 🤖 AI 修正 (2026-12-31): 毎回作り直すと前回との差が取れず、CPU 使用率が常に 0.0 だった


def resources() -> dict:
    p = _PROC
    vm = psutil.virtual_memory()
    return {"rss_mb": round(p.memory_info().rss / 1e6), "threads": p.num_threads(),
            "proc_cpu_pct_of_core": p.cpu_percent(None), "host_cpu_pct": psutil.cpu_percent(None),
            "host_free_mb": round(vm.available / 1e6), "host_cores": psutil.cpu_count(False)}


def findings(st: dict) -> list[dict]:
    """数値から機械的に導ける所見のみ。原因の推測は書かず、確認先を示す。"""
    out = []
    tg = st["targets"]

    def add(sev, code, msg, check):
        out.append({"severity": sev, "code": code, "message": msg, "check": check})
    sm = st["metrics"]["stages_ms"]
    for cid, c in st["cameras"].items():
        if c["age_s"] > 5:
            add("warn", "camera_silent", f"カメラ {cid} から {c['age_s']:.0f}s 受信なし", "/api/diag/events?event=camera_error")
            continue
        if c["fps_in"] and c["fps_in"] < tg["fps"] * 0.9:
            add("warn", "fps_low", f"カメラ {cid} 受信 {c['fps_in']}fps < 目標 {tg['fps']}fps",
                "telemetry.capture_ms / rtt_ms / encode_ms と stages_ms.frame_total を比較")
        small = [x for x in c["cards"] if x["card_px"] < 260]
        if small:
            # 🤖 AI 修正 (2026-12-30): 文言の下限を実装の既定値 (config/models.json の ocr.min_card_px = 450) に合わせた
            add("info", "cards_small", f"カード高さ {min(x['card_px'] for x in small)}px (No 印字の OCR には 450px 以上が必要)",
                "POST /api/diag/camera {\"width\":1280} または still 要求")      # 🤖 AI 修正 (2026-12-31): 1920 → 1280。映像は受信時に 1280 へ縮小するため、それ以上は効かない
        un = [x["slot"] for x in c["cards"] if x["status"] == "unknown"]
        if un:
            add("warn", "unidentified", f"未識別カード 画像{un}", "/api/diag/tracks で候補と棄却理由、/api/diag/card.jpg で切り出しを確認")
        # 🤖 AI 追記 (2026-12-28)
        nn = [x["slot"] for x in c["cards"] if x["no"] and not x.get("name")]
        if nn:
            add("info", "name_missing", f"カード名が未取得 画像{nn}", "python tools/fetch_catalog.py --names で公式名を取得、または訂正画面で入力")
        t = c.get("telemetry") or {}
        if (t.get("thermal") or 0) >= 3:
            add("warn", "device_hot", f"端末の熱状態 {t['thermal']} (3=severe 以上)", "fps と解像度を下げる")
        if t.get("battery") is not None and t["battery"] <= 15 and not t.get("charging"):
            add("warn", "battery_low", f"端末の電池 {t['battery']}%", "給電")
    for k, lim in (("detect", 100.0), ("identify", tg["infer_ms"])):
        if k in sm and sm[k]["p95"] > lim:
            add("warn", f"{k}_slow", f"{k} p95 {sm[k]['p95']}ms > {lim:.0f}ms", "resources.host_cpu_pct (他プロセスの負荷) とモデル構成")
    if st["resources"]["host_free_mb"] < 600:
        add("warn", "low_memory", f"PC 空きメモリ {st['resources']['host_free_mb']}MB", "LLM は自動で終了される")
    if st["catalog"]["cards"] == 0:
        add("error", "catalog_empty", "カタログ未作成", "python tools/fetch_catalog.py <収録弾>")
    # 🤖 AI 追記 (2026-12-31)
    if st["catalog"].get("broken"):
        add("error", "catalog_broken", f"読めないカタログ {'、'.join(st['catalog']['broken'])}", "data/catalog の該当ファイル。公式分は python tools/fetch_catalog.py <収録弾> で作り直し")
    if st["catalog"].get("save_error"):
        add("warn", "learn_not_saved", f"学習内容を保存できない ({st['catalog']['save_error']})", "空き容量と、data/catalog/learned.npz を開いているソフト")
    return out


# 🤖 AI 修正 (2026-12-31): engine.py から移動
def save_snapshot(eng, cid: str, note: str = "") -> Path:
    """再現用の一式 (原画像・重ね画像・マスク・最新静止画・両向き番号ROI・判断内訳) を zip に保存。"""
    from .ocr import number_strip
    cam = eng.cams[cid]
    with cam.lock:
        img = cam.frame.copy() if cam.frame is not None else None
        cards = list(cam.cards)
        dec = json.loads(json.dumps(cam.decisions, default=str))
        s_img = cam.still_img.copy() if cam.still_img is not None else None
        s_res = json.loads(json.dumps(cam.still_res, default=str)) if cam.still_res is not None else None
        s_ts = cam.still_ts
    if img is None and s_img is None:
        raise ValueError("スナップショット対象の画像が未受信")
    out = eng.root / "data" / "snapshots"
    out.mkdir(parents=True, exist_ok=True)
    # 🤖 AI 修正 (2026-12-28): 複数カメラ同時採取時のファイル名衝突防止のため cid を含める
    # 🤖 AI 修正 (2026-12-31): 自動採取 (1 時間に 60 件以上) が、合否判定の「不合格」や手動の保存を押し出して消していたため、名前と件数を分ける
    auto = "" if note.startswith("auto_") else "-user"
    p = out / (time.strftime("%Y%m%d-%H%M%S") + f"-{cid}-{cam.frame_id}{auto}.zip")
    enc = lambda x, e: cv2.imencode(e, x)[1].tobytes()  # noqa: E731
    with zipfile.ZipFile(p, "w", zipfile.ZIP_STORED) as z:
        if img is not None:
            d = Detector(eng.det_params); d.detect(img, debug=True)
            z.writestr("frame.jpg", enc(img, ".jpg"))
            z.writestr("overlay.jpg", enc(overlay.draw(img, cards), ".jpg"))
            if d.last.get("mask") is not None:
                z.writestr("mask.png", enc(d.last["mask"], ".png"))
            # 🤖 AI 追記 (2026-12-28): ライブ枠の両向きカード切出・番号ROIを自動保存
            for c in cards[:6]:
                q0 = order_quad(np.float32(c["quad"]))
                q180 = np.roll(q0, 2, 0)
                sl = c.get("slot", 0)
                z.writestr(f"cards/live_s{sl}_0.jpg", enc(crop_quad(img, q0, 400, 560)[0], ".jpg"))
                z.writestr(f"cards/live_s{sl}_180.jpg", enc(crop_quad(img, q180, 400, 560)[0], ".jpg"))
                z.writestr(f"cards/live_s{sl}_num0.jpg", enc(number_strip(img, q0, False), ".jpg"))
                z.writestr(f"cards/live_s{sl}_num180.jpg", enc(number_strip(img, q180, False), ".jpg"))
        if s_img is not None:
            # 🤖 AI 追記 (2026-12-28): 最新12MP静止画の原画像・マスク・重ね画像・番号ROIを自動保存
            ds = Detector(eng.det_params); ds.detect(s_img, debug=True)
            z.writestr("still.jpg", enc(s_img, ".jpg"))
            if ds.last.get("mask") is not None:
                z.writestr("still_mask.png", enc(ds.last["mask"], ".png"))
            s_cards = (s_res or {}).get("cards") or []
            z.writestr("still_overlay.jpg", enc(overlay.draw(s_img, s_cards, 1600), ".jpg"))
            for c in s_cards[:6]:
                q0 = order_quad(np.float32(c["quad"]))
                q180 = np.roll(q0, 2, 0)
                sl = c.get("slot", 0)
                z.writestr(f"cards/still_s{sl}_num0.jpg", enc(number_strip(s_img, q0, False), ".jpg"))
                z.writestr(f"cards/still_s{sl}_num180.jpg", enc(number_strip(s_img, q180, False), ".jpg"))
        z.writestr("state.json", json.dumps({
            "note": note, "cards": cards, "decisions": dec,
            "still_ts": s_ts, "still_result": s_res,
            "recent_events": eng.log.query(limit=60),
            "diagnosis": eng.diagnosis(), "params": eng.params, "det_params": eng.det_params,
        }, ensure_ascii=False, indent=1, default=str))
    for old in sorted(x for x in out.glob("*.zip") if x.stem.endswith("-user") == bool(auto))[:-20]:
        old.unlink(missing_ok=True)
    eng.log("info", "snapshot", file=p.name, note=note)
    return p
