# 🤖[AI 生成 (Claude)]
"""sample_still.jpg / sample_video.mp4 を HTTP で流して実測する。

    .venv/Scripts/python.exe tools/evaluate.py [--llm] [--ocr-model medium]
結果は docs/measurement.json と docs/overlay_*.jpg に保存する。
"""

from __future__ import annotations

import argparse
import json
import time

import cv2
import httpx
import numpy as np
from common import (BASE, ROOT, TRUTH, CpuMeter, jpeg, server, still_bytes, video_frames, wait_readers)

DOCS = ROOT / "docs"


def stats(values) -> dict:
    a = np.asarray(values, float)
    return {"p50": round(float(np.percentile(a, 50)), 1), "p95": round(float(np.percentile(a, 95)), 1),
            "mean": round(float(a.mean()), 1), "max": round(float(a.max()), 1)}


def analyze(client: httpx.Client, engine: str, image: bytes, enroll: int = 0) -> dict:
    start = time.perf_counter()
    r = client.post(f"/api/v1/analyze?engine={engine}&enroll={enroll}", content=image, timeout=900)
    r.raise_for_status()
    body = r.json()
    cards = body["cards"]
    return {"detected": len(cards), "detect_ms": body["timing"]["detect_ms"],
            "total_s": round(time.perf_counter() - start, 1),
            "per_card_ms": stats([c["ms"] for c in cards]) if cards else {},
            "correct": sum(c["card_no"] == t for c, t in zip(cards, TRUTH)),
            "correct_and_sure": sum(c["card_no"] == t and c["status"] != "tentative" for c, t in zip(cards, TRUTH)),
            "wrong_but_sure": sum(c["card_no"] not in (t, None) and c["status"] != "tentative"
                                  for c, t in zip(cards, TRUTH)),
            "cards": [{"truth": t, "read": c["card_no"], "status": c["status"], "confidence": c["confidence"],
                       "ms": c["ms"]} for c, t in zip(cards, TRUTH)]}


def stream(client: httpx.Client, camera: str, frames: list[bytes], rate: float | None) -> dict:
    """rate (fps) で送る。None は待たずに連続送信。"""
    detect, identify, total, rtt, counts = [], [], [], [], {}
    detect_run = []
    ok = wrong = unknown = tentative = 0
    need_hires = 0
    start = time.perf_counter()
    for i, data in enumerate(frames):
        if rate:
            delay = start + i / rate - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
        t = time.perf_counter()
        body = client.post(f"/api/v1/frames?camera={camera}", content=data).json()
        rtt.append((time.perf_counter() - t) * 1000)
        detect.append(body["timing"]["detect_ms"])
        if not body["timing"]["reused"]:
            detect_run.append(body["timing"]["detect_ms"])
        identify.append(body["timing"]["identify_ms"])
        total.append(body["timing"]["total_ms"])
        need_hires += body["need_hires"]
        counts[len(body["cards"])] = counts.get(len(body["cards"]), 0) + 1
        for card, truth in zip(body["cards"], TRUTH):
            if card["card_no"] is None:
                unknown += 1
            elif card["status"] == "tentative":
                tentative += 1
            elif card["card_no"] == truth:
                ok += 1
            else:
                wrong += 1
    elapsed = time.perf_counter() - start
    return {"frames": len(frames), "achieved_fps": round(len(frames) / elapsed, 1), "detected_counts": counts,
            "card_results": {"correct": ok, "wrong": wrong, "tentative": tentative, "unknown": unknown},
            "detect_ms": stats(detect), "detect_ms_when_run": stats(detect_run), "detect_runs": len(detect_run),
            "identify_ms": stats(identify), "server_total_ms": stats(total),
            "round_trip_ms": stats(rtt), "need_hires": need_hires,
            "final": [c["card_no"] for c in body["cards"]]}


def save_overlay(client: httpx.Client, camera: str, name: str, height: int = 960) -> None:
    data = client.get(f"/api/v1/cameras/{camera}/frame.jpg").content
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image.shape[0] > height:
        image = cv2.resize(image, None, fx=height / image.shape[0], fy=height / image.shape[0])
    (DOCS / name).write_bytes(jpeg(image, 85))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true", help="LLM 単体の静止画解析も測る")
    parser.add_argument("--ocr-model", default="small")
    parser.add_argument("--out", default="measurement.json")
    args = parser.parse_args()
    DOCS.mkdir(exist_ok=True)

    still = still_bytes()
    frames, source_fps = video_frames()
    all_frames = [jpeg(f) for f in frames]
    # 動画 (15fps) から目標の 10fps 相当を抜き出して実時間で送る
    step = source_fps / 10
    paced = [all_frames[int(i * step)] for i in range(int(len(all_frames) / step))]
    result = {"measured_at": time.strftime("%Y-%m-%d %H:%M"), "ocr_model": args.ocr_model,
              "video": {"size": [frames[0].shape[1], frames[0].shape[0]], "fps": source_fps,
                        "frames": len(frames)}}
    meter = CpuMeter()

    with server("eval", "--ocr-model", args.ocr_model, "--no-llm-fallback"), \
            httpx.Client(base_url=BASE, timeout=120) as client:
        print("A 静止画 OCR")
        result["still_ocr"] = analyze(client, "ocr", still)
        r = client.post("/api/v1/analyze?engine=ocr&enroll=0&format=jpeg", content=still, timeout=600)
        image = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
        (DOCS / "overlay_still.jpg").write_bytes(jpeg(cv2.resize(image, None, fx=0.3, fy=0.3), 85))

        print("B 動画のみ (未登録)")
        result["video_unregistered"] = stream(client, "cold", paced, 10)

        print("C 静止画を高解像度写真として登録 → 動画 10fps")
        t = time.perf_counter()
        hires = client.post("/api/v1/frames?camera=warm&kind=hires", content=still).json()
        wait = wait_readers(client, "warm")
        result["hires_registration"] = {**hires, "request_ms": round((time.perf_counter() - t - wait) * 1000),
                                        "reading_s": round(wait, 1),
                                        "gallery": client.get("/api/v1/gallery").json()["cards"]}
        result["video_after_still"] = stream(client, "warm", paced, 10)
        save_overlay(client, "warm", "overlay_video_auto.jpg")

        print("D 要確認カードを利用者が確定 → 動画 10fps")
        state = client.get("/api/v1/cameras/warm/state").json()
        confirmed = []
        for card, truth in zip(state["cards"], TRUTH):
            if card["status"] != "recognized":
                client.post("/api/v1/confirm", json={"camera": "warm", "track_id": card["track_id"],
                                                     "card_no": truth}).raise_for_status()
                confirmed.append({"index": card["index"], "was": card["card_no"], "now": truth})
        result["user_confirmed"] = confirmed
        result["video_after_confirm"] = stream(client, "warm", paced, 10)
        save_overlay(client, "warm", "overlay_video_confirmed.jpg")

        print("E 最大処理速度 (全フレーム連続送信)")
        result["video_max_rate"] = stream(client, "burst", all_frames, None)

        print("F 静止画 1280px を送った場合の処理時間")
        image = cv2.imdecode(np.frombuffer(still, np.uint8), cv2.IMREAD_COLOR)
        small = jpeg(cv2.resize(image, (962, 1280), interpolation=cv2.INTER_AREA))
        result["live_1280"] = stream(client, "big", [small] * 30, 10)

    if args.llm:
        print("G 静止画 LLM 単体")
        with server("eval-llm") as data, httpx.Client(base_url=BASE, timeout=900) as client:
            result["llm_model"] = client.get("/api/v1/config").json()["llm_model"]
            result["still_llm"] = analyze(client, "llm", still)

    result["cpu_percent_during_run"] = meter.percent()
    (DOCS / args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    brief = {k: ({x: y for x, y in v.items() if x not in ("cards", "gallery")} if isinstance(v, dict) else v)
             for k, v in result.items()}
    print(json.dumps(brief, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
