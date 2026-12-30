# 🤖[AI 生成 (Claude)]
"""開発補助の診断情報。実機の動作を LLM が把握して改善案を出せる形にまとめる。"""

from __future__ import annotations

import platform
import sys
import time
from dataclasses import asdict

from . import __version__
from .pipeline import Scout

TARGET_FPS = 10.0
TARGET_MS = 100.0

ENDPOINTS = [
    {"method": "GET", "path": "/api/v1/diag", "desc": "この一覧"},
    {"method": "GET", "path": "/api/v1/diag/report.md", "desc": "状況の要約 (Markdown)。最初に読む"},
    {"method": "GET", "path": "/api/v1/diag/summary", "desc": "状況の要約 (JSON)"},
    {"method": "GET", "path": "/api/v1/diag/events?since=<id>&limit=<n>", "desc": "識別・読み取り・エラーの履歴"},
    {"method": "GET", "path": "/api/v1/diag/frames?camera=<id>", "desc": "保持中の受信フレーム一覧 (結果と処理時間)"},
    {"method": "GET", "path": "/api/v1/diag/frames/<camera>/<seq>.jpg?overlay=1", "desc": "そのフレームの画像"},
    {"method": "GET", "path": "/api/v1/cameras/<camera>/tracks/<id>/crop.jpg", "desc": "矯正後のカード画像"},
    {"method": "POST", "path": "/api/v1/diag/replay?camera=<id>&seq=<n>&engine=<e>",
     "desc": "保持フレームを別エンジンで再解析 (状態は変えない)"},
    {"method": "POST", "path": "/api/v1/analyze?engine=<e>", "desc": "本文の画像 1 枚を同期で解析"},
    {"method": "GET", "path": "/api/v1/config", "desc": "設定と利用可能なエンジン / モデル"},
    {"method": "POST", "path": "/api/v1/config", "desc": "設定変更 (JSON)"},
    {"method": "POST", "path": "/api/v1/diag/client", "desc": "カメラ端末の状態通知 (電池・温度・送信 fps・エラー)"},
]


def _memory_mb() -> float | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak", "current", "qpp", "qp", "qnpp", "qnp", "pf", "ppf")]

    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
        return None
    return round(c.current / 1048576, 1)


def _hints(scout: Scout, cameras: dict) -> list[str]:
    hints = []
    for cid, c in cameras.items():
        cards = c["cards"]
        total = c["timing"].get("total_ms", {})
        if total.get("p50", 0) > TARGET_MS:
            hints.append(f"{cid}: フレーム処理の中央値 {total['p50']}ms が目標 {TARGET_MS:.0f}ms を超過。送信画像を小さくする")
        if c["server_fps"] and c["server_fps"] < TARGET_FPS * 0.9:
            hints.append(f"{cid}: 受信 {c['server_fps']}fps。静止時の間引きか、端末・回線の遅延を確認する")
        low = [x["index"] for x in cards if x.get("needs_hires")]
        if low:
            hints.append(f"{cid}: カード {low} は解像度不足で番号を読めない。高解像度写真 (kind=hires) か手入力で登録する")
        unsure = [f"{x['index']}:{x['card_no']}" for x in cards if x["status"] == "tentative"]
        if unsure:
            hints.append(f"{cid}: 要確認 {unsure}。利用者確認画面で確定する")
        if c["count_changes"] > 0.1:
            hints.append(f"{cid}: 検出枚数の変動が大きい ({c['count_changes']:.0%})。照明・背景・重なりを確認する")
        if not cards:
            hints.append(f"{cid}: カード未検出。机を単色にする、全体を映す、反射を避ける")
        battery = c["client"].get("battery")
        if isinstance(battery, (int, float)) and battery < 20 and not c["client"].get("charging"):
            hints.append(f"{cid}: 端末の電池残量 {battery}%。給電するか送信間隔を延ばす")
        if str(c["client"].get("thermal", "")).lower() in ("severe", "critical", "emergency"):
            hints.append(f"{cid}: 端末が高温。送信間隔と解像度を下げる")
    if not cameras:
        hints.append("カメラ未接続")
    hires = [e for e in scout.events if e["type"] == "hires"]
    if hires and hires[-1].get("low_res"):
        hints.append(f"直近の写真は {hires[-1]['low_res']} 枚が解像度不足 "
                     f"({hires[-1]['width']}x{hires[-1]['height']})。近づけるか静止画撮影の解像度を上げる")
    if hires and hires[-1].get("dropped"):
        hints.append(f"読取待ちが満杯で {hires[-1]['dropped']} 枚を読み飛ばした。写真を再送する")
    errors = [e for e in scout.events if e["type"] == "error" or e.get("errors")]
    if errors:
        hints.append(f"読み取りエラー {len(errors)} 件。events を確認する")
    return hints


def summary(scout: Scout) -> dict:
    cameras = {}
    for cid, cam in list(scout.cameras.items()):
        state = scout.state(cid)
        counts = [len(r["cards"]) for _, _, r in list(cam.history)]
        changes = sum(a != b for a, b in zip(counts, counts[1:])) / max(1, len(counts) - 1)
        cameras[cid] = {"frames": cam.seq, "server_fps": scout.fps(cam), "size": list(cam.image_size),
                        "idle_s": round(time.time() - cam.last_seen, 1), "timing": scout.timing_stats(cam),
                        "cards": state["cards"], "count_changes": round(changes, 3), "client": cam.client}
    return {"version": __version__, "uptime_s": round(time.time() - scout.started, 1), "streams": scout.streams,
            "host": {"os": platform.platform(), "python": platform.python_version(), "memory_mb": _memory_mb()},
            "targets": {"fps": TARGET_FPS, "ms_per_frame": TARGET_MS},
            "config": asdict(scout.config), "chain": list(scout.chain()),
            "llm": {"available": scout.llm.available(), "models": scout.llm.models()},
            "gallery": scout.gallery.summary(), "cameras": cameras, "hints": _hints(scout, cameras)}


def report(scout: Scout) -> str:
    s = summary(scout)
    lines = ["# BSCardScouter 診断", "",
             f"- 版 {s['version']} / 稼働 {s['uptime_s']}s / メモリ {s['host']['memory_mb']}MB",
             f"- 目標: {TARGET_FPS:.0f}fps, {TARGET_MS:.0f}ms/フレーム",
             f"- エンジン: {s['config']['engine']} (順序 {' → '.join(s['chain'])}) / OCR {s['config']['ocr_model']}",
             f"- 登録カード: {', '.join(g['card_no'] + ('✔' if g['confirmed'] else '') for g in s['gallery']) or 'なし'}",
             "", "## 気づき", ""]
    lines += [f"- {h}" for h in s["hints"]] or ["- 特になし"]
    for cid, c in s["cameras"].items():
        lines += ["", f"## カメラ {cid}", "",
                  f"- {c['frames']} フレーム, {c['server_fps']}fps, {c['size']}, 無通信 {c['idle_s']}s",
                  f"- 端末: {c['client'] or '通知なし'}", "",
                  "| 処理 | p50 ms | p95 ms | 最大 |", "|---|---|---|---|"]
        lines += [f"| {k} | {v.get('p50')} | {v.get('p95')} | {v.get('max')} |" for k, v in c["timing"].items()]
        lines += ["", "| # | track | 番号 | 状態 | 信頼度 | 根拠 |", "|---|---|---|---|---|---|"]
        lines += [f"| {x['index']} | {x['track_id']} | {x['card_no'] or '-'} | {x['status']} | "
                  f"{x['confidence']} | {x['source'] or '-'} |" for x in c["cards"]]
    lines += ["", "## 直近の出来事", ""]
    for e in list(scout.events)[-30:]:
        detail = {k: v for k, v in e.items() if k not in ("id", "t", "type")}
        lines.append(f"- [{e['id']}] {time.strftime('%H:%M:%S', time.localtime(e['t']))} {e['type']} {detail}")
    lines += ["", "## 使える API", ""] + [f"- `{e['method']} {e['path']}` — {e['desc']}" for e in ENDPOINTS]
    return "\n".join(lines) + "\n"
