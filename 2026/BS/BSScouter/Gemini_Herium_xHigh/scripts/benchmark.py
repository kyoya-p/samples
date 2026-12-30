from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.catalog import CardCatalog
from server.config import RuntimeConfig, load_raw_config
from server.pipeline import RecognitionPipeline
from server.telemetry import TelemetryStore

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
SAMPLE_VIDEO = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_video.mp4")

GROUND_TRUTH = {
    "26RBS01-116": "ダブルヴォーテックス",
    "BS72-063": "弓魔神",
    "26RBS01-039": "ハンマーグラウ",
    "BS72-CX03": "月光の契約神アルテミス",
    "26RSD03-002": "バッファー",
    "BS72-084": "キズナフィールド",
}


def run_benchmark() -> dict:
    raw = load_raw_config()
    cfg = RuntimeConfig.from_raw(raw)
    catalog = CardCatalog()
    telemetry = TelemetryStore()
    pipe = RecognitionPipeline(cfg, catalog, telemetry)

    out_dir = ROOT / "data" / "bench_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    results: dict = {"ground_truth": GROUND_TRUTH, "models": {}}

    still = cv2.imread(str(SAMPLE_STILL))
    if still is None:
        raise FileNotFoundError(SAMPLE_STILL)

    # 1. Benchmark STILL across available models (fresh cache per model)
    for model_name in ("hybrid", "ocr_win", "ocr_onnx", "fast_feature"):
        pipe.reset_state(clear_enrolled=True)
        pipe.registry.switch(model_name)
        resp = pipe.process_frame(
            image_bgr=still,
            is_still=True,
            include_overlay_b64=False,
            save_snapshot=False,
            force_ocr=(model_name != "fast_feature"),
            allow_skip=False,
        )
        found_codes = [c.card_no for c in resp.cards]
        correct = sum(1 for code in found_codes if code in GROUND_TRUTH)
        results["models"][f"still_{model_name}"] = {
            "card_count": resp.card_count,
            "correct_vs_gt": correct,
            "detect_ms": resp.detect_ms,
            "infer_ms_per_card": resp.infer_ms_per_card,
            "infer_ms_total": resp.infer_ms_total,
            "overlay_ms": resp.overlay_ms,
            "total_ms": resp.total_ms,
            "cards": [
                {
                    "index": c.index,
                    "card_no": c.card_no,
                    "card_name": c.card_name,
                    "confidence": c.confidence,
                    "method": c.method,
                    "match_source": c.match_source,
                    "infer_ms": c.infer_ms,
                    "ocr_raw": c.ocr_raw[:90],
                }
                for c in resp.cards
            ],
        }
        if model_name == "hybrid":
            _, ov = pipe.get_latest()
            if ov:
                (out_dir / "still_hybrid_overlay.jpg").write_bytes(ov)

    # 2. Benchmark VIDEO (171 frames) in TWO modes:
    #    (a) Cold hybrid (no prior still enrollment!)
    #    (b) Warm hybrid (after 1 high-res still enroll — realistic定点カメラ workflow!)
    for scenario in ("video_hybrid_warm_allow_noskip", "video_hybrid_warm_with_skip", "video_hybrid_cold"):
        pipe.reset_state(clear_enrolled=True)
        pipe.registry.switch("hybrid")
        if "warm" in scenario:
            # Enroll from 1 still image first
            pipe.process_frame(still, is_still=True, include_overlay_b64=False, save_snapshot=False, allow_skip=False)
            pipe.tracker.reset()
            pipe.differ.reset()

        allow_skip = "with_skip" in scenario
        cap = cv2.VideoCapture(str(SAMPLE_VIDEO))
        det_list, inf_list, tot_list, cnt_list, unk_list, skip_cnt = [], [], [], [], [], 0
        matched_gt_frames = 0
        first_ov_saved = False
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            r = pipe.process_frame(
                image_bgr=frame,
                is_still=False,
                include_overlay_b64=False,
                save_snapshot=False,
                allow_skip=allow_skip,
            )
            if r.skipped:
                skip_cnt += 1
            else:
                det_list.append(r.detect_ms)
                if r.card_count > 0:
                    inf_list.append(r.infer_ms_per_card)
                tot_list.append(r.detect_ms + r.track_ms + r.infer_ms_total)
            cnt_list.append(r.card_count)
            unk = sum(1 for c in r.cards if c.card_no in ("UNK", "UNKNOWN"))  # 🤖 UNK統一
            unk_list.append(unk)
            if sum(1 for c in r.cards if c.card_no in GROUND_TRUTH) == 6:
                matched_gt_frames += 1
            if not first_ov_saved and idx == 15:
                r_ov = pipe.process_frame(frame, is_still=False, include_overlay_b64=False, save_snapshot=True, allow_skip=False)
                _, ov = pipe.get_latest()
                if ov:
                    (out_dir / f"{scenario}_f15_overlay.jpg").write_bytes(ov)
                first_ov_saved = True
            idx += 1
        cap.release()

        mean_core = float(np.mean(tot_list)) if tot_list else 0.0
        mean_det = float(np.mean(det_list)) if det_list else 0.0
        mean_inf = float(np.mean(inf_list)) if inf_list else 0.0
        eff_total_frames = max(1, idx)
        # Effective FPS across all frames (skipped frames take <2ms)
        eff_mean = (sum(tot_list) + skip_cnt * 1.5) / eff_total_frames
        results["models"][scenario] = {
            "frames": idx,
            "skipped_frames": skip_cnt,
            "skip_rate_pct": round(skip_cnt / eff_total_frames * 100.0, 1),
            "min_cards": int(min(cnt_list)) if cnt_list else 0,
            "median_cards": float(np.median(cnt_list)) if cnt_list else 0.0,
            "max_cards": int(max(cnt_list)) if cnt_list else 0,
            "mean_unknown_per_frame": round(float(np.mean(unk_list)), 2),
            "all_6_gt_correct_frames": matched_gt_frames,
            "detect_ms_mean": round(mean_det, 2),
            "detect_ms_p95": round(float(np.percentile(det_list, 95)), 2) if det_list else 0.0,
            "infer_ms_per_card_mean": round(mean_inf, 2),
            "infer_ms_per_card_p95": round(float(np.percentile(inf_list, 95)), 2) if inf_list else 0.0,
            "core_frame_ms_mean": round(mean_core, 2),
            "active_fps": round(1000.0 / mean_core, 2) if mean_core > 0 else 0.0,
            "effective_fps": round(1000.0 / eff_mean, 2) if eff_mean > 0 else 0.0,
        }

    # Check local VLM availability honestly
    results["models"]["local_vlm_status"] = pipe.registry.local_vlm.status()
    results["memory_rss_mb"] = telemetry.memory_stats()["rss_mb"]

    out_json = out_dir / "benchmark_results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return results


if __name__ == "__main__":
    run_benchmark()
