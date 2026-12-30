# 🤖 AI生成 (Claude Opus 5.6): 計測・ログ・自己診断 (LLM が実機の状態を把握するための基盤)
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import psutil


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


def resources() -> dict:
    p = psutil.Process()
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
            add("info", "cards_small", f"カード高さ {min(x['card_px'] for x in small)}px (No 印字の OCR には 620px 以上が必要)",
                "POST /api/diag/camera {\"width\":1920} または still 要求")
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
    return out
