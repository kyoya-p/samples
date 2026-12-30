"""LLM-oriented real-device diagnostic telemetry store, failure crop ring buffer, and report generator."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .config import DATA_DIR, DIAG_EVENT_SIZE, DIAG_RING_SIZE  # 🤖 AI 追記 (2026-12-28): 自動スナップショット保存先 DATA_DIR 追加


def _pct(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(float(s[k]), 2)


def _encode_thumb(img: Optional[np.ndarray], max_side: int = 320, quality: int = 75) -> Optional[bytes]:
    if img is None or img.size == 0:
        return None
    h, w = img.shape[:2]
    sc = min(1.0, max_side / float(max(h, w)))
    rs = cv2.resize(img, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA) if sc < 1.0 else img
    ok, buf = cv2.imencode(".jpg", rs, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else None


@dataclass
class FrameTrace:
    frame_id: str
    ts: float
    source: str  # "still" | "ws_camera" | "http_frame" | "video"
    model_id: str
    image_size: List[int]  # [width, height]
    detected_count: int
    recognized_count: int
    tracked_cached_count: int
    needs_keyframe: bool
    decode_ms: float
    detect_ms: float
    warp_ms: float
    infer_ms_total: float
    infer_ms_per_card: float
    overlay_ms: float
    total_ms: float
    cards: List[Dict[str, Any]]
    card_thumbs: Dict[int, bytes] = field(default_factory=dict, repr=False)
    roi_thumbs: Dict[int, bytes] = field(default_factory=dict, repr=False)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "ts": self.ts,
            "source": self.source,
            "model_id": self.model_id,
            "image_size": self.image_size,
            "detected_count": self.detected_count,
            "recognized_count": self.recognized_count,
            "tracked_cached_count": self.tracked_cached_count,
            "needs_keyframe": self.needs_keyframe,
            "timings_ms": {
                "decode": self.decode_ms,
                "detect": self.detect_ms,
                "warp": self.warp_ms,
                "infer_total": self.infer_ms_total,
                "infer_per_card": self.infer_ms_per_card,
                "overlay": self.overlay_ms,
                "total": self.total_ms,
            },
            "cards": self.cards,
            "debug_crops_available": sorted(list(self.card_thumbs.keys())),
        }


class DiagnosticsStore:
    """
    Bounded-memory ring buffer capturing everything an LLM needs to diagnose
    real-device performance, recognition errors, thermal throttling, and human judgments.
    """

    def __init__(
        self,
        max_frames: int = DIAG_RING_SIZE,
        max_events: int = DIAG_EVENT_SIZE,
        snapshots_dir: Optional[Path] = None,  # 🤖 AI 追記 (2026-12-28): 自動情報採取先 data/snapshots/
        max_snapshots: int = 50,
    ):
        self.max_frames = max_frames
        self.max_events = max_events
        self.snapshots_dir = snapshots_dir or (DATA_DIR / "snapshots")
        self.max_snapshots = max_snapshots
        self._lock = threading.Lock()
        self._frames: Deque[FrameTrace] = deque(maxlen=max_frames)
        self._frame_map: Dict[str, FrameTrace] = {}
        # 🤖 AI 追記 (2026-12-28): 直近フレームの原画像・オーバーレイ・両向きカード/ROIキャッシュ (最大5件に制限し低メモリ維持)
        self._artifact_order: Deque[str] = deque(maxlen=5)
        self._artifact_cache: Dict[str, Dict[str, Any]] = {}
        self._events: Deque[Dict[str, Any]] = deque(maxlen=max_events)
        self._client_telemetry: Dict[str, Dict[str, Any]] = {}
        self._live_frame_ts: Deque[float] = deque(maxlen=60)
        self.total_frames_processed = 0
        self.total_live_dropped = 0
        self.started_at = time.time()

    def record_event(self, kind: str, message: str, detail: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            self._events.append(
                {
                    "ts": round(time.time(), 3),
                    "kind": kind,
                    "message": message,
                    "detail": detail or {},
                }
            )

    def record_live_drop(self) -> None:
        with self._lock:
            self.total_live_dropped += 1

    def record_client_telemetry(self, device_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        entry = dict(payload)
        entry["device_id"] = device_id
        entry["received_at"] = round(time.time(), 3)
        with self._lock:
            self._client_telemetry[device_id] = entry
            # Keep bounded to max 16 devices
            if len(self._client_telemetry) > 16:
                oldest_k = min(self._client_telemetry, key=lambda k: self._client_telemetry[k].get("received_at", 0))
                del self._client_telemetry[oldest_k]
        if entry.get("thermal_status") in ("MODERATE", "SEVERE", "CRITICAL") or (
            isinstance(entry.get("temperature_c"), (int, float)) and entry["temperature_c"] >= 42.0
        ):
            self.record_event("thermal_warn", f"Device {device_id} thermal alert", entry)
        return entry

    def record_frame(
        self,
        trace: FrameTrace,
        card_images: Optional[Dict[int, np.ndarray]] = None,
        roi_images: Optional[Dict[int, np.ndarray]] = None,
        store_crops: bool = True,
    ) -> None:
        if store_crops:
            if card_images:
                for idx, im in card_images.items():
                    b = _encode_thumb(im, max_side=280, quality=72)
                    if b:
                        trace.card_thumbs[idx] = b
            if roi_images:
                for idx, im in roi_images.items():
                    b = _encode_thumb(im, max_side=360, quality=84)
                    if b:
                        trace.roi_thumbs[idx] = b

        with self._lock:
            if len(self._frames) == self._frames.maxlen:
                evicted = self._frames[0]
                self._frame_map.pop(evicted.frame_id, None)
            self._frames.append(trace)
            self._frame_map[trace.frame_id] = trace
            self.total_frames_processed += 1
            if trace.source in ("ws_camera", "http_frame", "video"):
                self._live_frame_ts.append(trace.ts)

    def evict_under_memory_pressure(self, pressure: str) -> None:
        """Called by MemoryGuard when host/process RAM gets tight."""
        with self._lock:
            for tr in self._frames:
                tr.card_thumbs.clear()
                if pressure == "critical":
                    tr.roi_thumbs.clear()
            # 🤖 AI 追記 (2026-12-28): メモリ圧迫時はインメモリアーティファクトキャッシュも解放
            if pressure == "critical":
                self._artifact_cache.clear()
                self._artifact_order.clear()
                while len(self._frames) > 10:
                    old = self._frames.popleft()
                    self._frame_map.pop(old.frame_id, None)
            elif len(self._artifact_order) > 2:
                while len(self._artifact_order) > 2:
                    ev_id = self._artifact_order.popleft()
                    self._artifact_cache.pop(ev_id, None)
            self._events.append(
                {
                    "ts": round(time.time(), 3),
                    "kind": "memory_evict",
                    "message": f"Cleared debug crops due to {pressure} memory pressure",
                    "detail": {"remaining_frames": len(self._frames)},
                }
            )

    # 🤖 AI 追記 (2026-12-28): LLM解析向け自動情報採取キャッシュ & data/snapshots/ 永続化API
    def cache_frame_artifacts(
        self,
        frame_id: str,
        raw_jpg: Optional[bytes],
        overlay_jpg: Optional[bytes],
        card_artifacts: Dict[int, Dict[str, bytes]],
        analysis_log: Dict[str, Any],
    ) -> None:
        with self._lock:
            if len(self._artifact_order) == self._artifact_order.maxlen:
                oldest = self._artifact_order[0]
                self._artifact_cache.pop(oldest, None)
            self._artifact_order.append(frame_id)
            self._artifact_cache[frame_id] = {
                "frame_id": frame_id,
                "raw_jpg": raw_jpg,
                "overlay_jpg": overlay_jpg,
                "cards": card_artifacts,
                "analysis_log": analysis_log,
            }

    def save_snapshot(
        self,
        trigger: str,
        frame_id: Optional[str] = None,
        extra_meta: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        不合格(fail)判定時やスチル未認識時等に、原画像・オーバーレイ・両向きカード切出/番号ROI・解析ログを
        data/snapshots/<snapshot_id>/ へ自動採取して保存する。
        """
        with self._lock:
            art = None
            if frame_id and frame_id in self._artifact_cache:
                art = self._artifact_cache[frame_id]
            elif self._artifact_order:
                art = self._artifact_cache.get(self._artifact_order[-1])
            tr = self._frame_map.get(frame_id) if frame_id else (self._frames[-1] if self._frames else None)
            clients = list(self._client_telemetry.values())

        if art is None and tr is None:
            return None

        eff_fid = (art["frame_id"] if art else tr.frame_id) if (art or tr) else "unknown"
        safe_trig = re.sub(r"[^a-zA-Z0-9_-]", "_", trigger)[:24]
        ts_str = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        snap_id = f"{ts_str}_{safe_trig}_{eff_fid}"
        snap_dir = self.snapshots_dir / snap_id
        snap_dir.mkdir(parents=True, exist_ok=True)

        files: List[str] = []

        def _write(fname: str, data: Optional[bytes]) -> None:
            if data:
                (snap_dir / fname).write_bytes(data)
                files.append(fname)

        if art is not None:
            _write("raw.jpg", art.get("raw_jpg"))
            _write("overlay.jpg", art.get("overlay_jpg"))
            for idx, cdict in sorted((art.get("cards") or {}).items()):
                _write(f"card_{idx}_0deg.jpg", cdict.get("card_0deg"))
                _write(f"card_{idx}_180deg.jpg", cdict.get("card_180deg"))
                _write(f"roi_{idx}_0deg.jpg", cdict.get("roi_0deg"))
                _write(f"roi_{idx}_180deg.jpg", cdict.get("roi_180deg"))
                _write(f"title_{idx}_0deg.jpg", cdict.get("title_0deg"))
        elif tr is not None:
            for idx, b in sorted(tr.card_thumbs.items()):
                _write(f"card_{idx}_0deg.jpg", b)
            for idx, b in sorted(tr.roi_thumbs.items()):
                _write(f"roi_{idx}_0deg.jpg", b)

        analysis_base = dict(art["analysis_log"]) if art and art.get("analysis_log") else (tr.to_summary_dict() if tr else {})
        manifest = {
            "snapshot_id": snap_id,
            "created_at": round(time.time(), 3),
            "trigger": trigger,
            "frame_id": eff_fid,
            "files": files + ["analysis.json"],
            "file_urls": {
                fn: f"/api/v1/diag/snapshots/{snap_id}/files/{fn}"
                for fn in (files + ["analysis.json"])
            },
            "connected_devices": clients,
            "analysis": analysis_base,
            "extra": extra_meta or {},
        }
        (snap_dir / "analysis.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self._prune_snapshots()
        self.record_event(
            "snapshot_saved",
            f"Saved diagnostic snapshot '{snap_id}' (trigger={trigger})",
            {"snapshot_id": snap_id, "trigger": trigger, "frame_id": eff_fid, "file_count": len(manifest["files"])},
        )
        return manifest

    def _prune_snapshots(self) -> None:
        if not self.snapshots_dir.exists():
            return
        dirs = sorted(
            [p for p in self.snapshots_dir.iterdir() if p.is_dir()],
            key=lambda p: p.stat().st_mtime,
        )
        excess = len(dirs) - self.max_snapshots
        if excess > 0:
            for old_dir in dirs[:excess]:
                shutil.rmtree(old_dir, ignore_errors=True)

    def list_snapshots(self, limit: int = 30) -> List[Dict[str, Any]]:
        if not self.snapshots_dir.exists():
            return []
        dirs = sorted(
            [p for p in self.snapshots_dir.iterdir() if p.is_dir()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:limit]
        out: List[Dict[str, Any]] = []
        for d in dirs:
            meta_f = d / "analysis.json"
            if meta_f.exists():
                try:
                    data = json.loads(meta_f.read_text(encoding="utf-8"))
                    an = data.get("analysis") or {}
                    out.append(
                        {
                            "snapshot_id": data.get("snapshot_id", d.name),
                            "created_at": data.get("created_at", d.stat().st_mtime),
                            "trigger": data.get("trigger", "unknown"),
                            "frame_id": data.get("frame_id"),
                            "model_id": an.get("model_id"),
                            "detected_count": an.get("detected_count", 0),
                            "recognized_count": an.get("recognized_count", 0),
                            "files": data.get("files", []),
                            "detail_url": f"/api/v1/diag/snapshots/{d.name}",
                            "overlay_url": f"/api/v1/diag/snapshots/{d.name}/files/overlay.jpg"
                            if (d / "overlay.jpg").exists()
                            else None,
                            "raw_url": f"/api/v1/diag/snapshots/{d.name}/files/raw.jpg"
                            if (d / "raw.jpg").exists()
                            else None,
                            "comment": (data.get("extra") or {}).get("judgment", {}).get("comment", ""),
                        }
                    )
                    continue
                except Exception:
                    pass
            out.append(
                {
                    "snapshot_id": d.name,
                    "created_at": d.stat().st_mtime,
                    "trigger": "unknown",
                    "files": [f.name for f in d.iterdir() if f.is_file()],
                    "detail_url": f"/api/v1/diag/snapshots/{d.name}",
                }
            )
        return out

    def get_snapshot(self, snapshot_id: str) -> Optional[Dict[str, Any]]:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", snapshot_id):
            return None
        meta_f = self.snapshots_dir / snapshot_id / "analysis.json"
        if not meta_f.exists():
            return None
        return json.loads(meta_f.read_text(encoding="utf-8"))

    def get_snapshot_file_path(self, snapshot_id: str, filename: str) -> Optional[Path]:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", snapshot_id) or not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
            return None
        p = (self.snapshots_dir / snapshot_id / filename).resolve()
        base = self.snapshots_dir.resolve()
        if base not in p.parents or not p.is_file():
            return None
        return p

    def rolling_live_fps(self) -> float:
        with self._lock:
            ts = list(self._live_frame_ts)
        if len(ts) < 2:
            return 0.0
        dt = ts[-1] - ts[0]
        if dt <= 1e-4:
            return 0.0
        return round((len(ts) - 1) / dt, 2)

    def get_frame(self, frame_id: str) -> Optional[FrameTrace]:
        with self._lock:
            return self._frame_map.get(frame_id)

    def list_frames(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._frames)[-limit:]
        return [t.to_summary_dict() for t in reversed(items)]

    def list_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return list(reversed(list(self._events)[-limit:]))

    def build_summary(
        self,
        active_model: str,
        config_dict: Dict[str, Any],
        memory_dict: Dict[str, Any],
        engine_health: Dict[str, Any],
        tracker_stats: Dict[str, Any],
        visual_index_count: int,
        recent_judgments: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        with self._lock:
            frames = list(self._frames)
            clients = dict(self._client_telemetry)
            dropped = self.total_live_dropped
            total_proc = self.total_frames_processed

        detect_ms = [f.detect_ms for f in frames]
        infer_pc = [f.infer_ms_per_card for f in frames if f.detected_count > 0]
        total_ms = [f.total_ms for f in frames]
        det_counts = [f.detected_count for f in frames]
        rec_rates = [
            (f.recognized_count / float(f.detected_count))
            for f in frames
            if f.detected_count > 0
        ]

        # Breakdown of unresolved cards & failure reasons
        unresolved_reasons: Dict[str, int] = {}
        low_conf_cards: List[Dict[str, Any]] = []
        for f in frames[-15:]:
            for c in f.cards:
                if not c.get("card_no"):
                    reason = c.get("notes") or "unknown"
                    unresolved_reasons[reason] = unresolved_reasons.get(reason, 0) + 1
                elif float(c.get("confidence", 0.0)) < 0.65:
                    low_conf_cards.append(
                        {
                            "frame_id": f.frame_id,
                            "index": c.get("index"),
                            "card_no": c.get("card_no"),
                            "confidence": c.get("confidence"),
                            "raw_text": c.get("raw_text"),
                            "roi_url": f"/api/v1/diag/frames/{f.frame_id}/roi/{c.get('index')}.jpg",
                        }
                    )

        live_fps = self.rolling_live_fps()
        p50_det = _pct(detect_ms, 50)
        p95_det = _pct(detect_ms, 95)
        p50_inf = _pct(infer_pc, 50)
        p95_inf = _pct(infer_pc, 95)
        p50_tot = _pct(total_ms, 50)

        # Auto-generated LLM diagnostic hints
        hints: List[str] = []
        if frames and p95_det > 100.0:
            hints.append(f"Detection p95 ({p95_det}ms) exceeds 100ms budget (10fps). Lower detect_max_side from {config_dict.get('detect_max_side')}.")
        if frames and p95_inf > 100.0:
            hints.append(f"Inference p95 ({p95_inf}ms/card) exceeds 0.1s/card target. Consider hybrid_v2 with tracker enabled or visual_hash for live video.")
        if any(f.needs_keyframe for f in frames[-5:]):
            hints.append("Recent low-res frames triggered request_keyframe=true because card footer text is <6px tall; send 1 high-res (>=1080p) keyframe to populate VisualMemoryIndex.")
        if memory_dict.get("pressure") != "normal":
            hints.append(f"Memory pressure is '{memory_dict.get('pressure')}' (RSS={memory_dict.get('rss_mb')}MB, host_avail={memory_dict.get('sys_available_mb')}MB).")
        for did, tel in clients.items():
            if tel.get("thermal_status") in ("MODERATE", "SEVERE", "CRITICAL"):
                hints.append(f"Camera device '{did}' reports thermal_status={tel.get('thermal_status')} ({tel.get('temperature_c')}C); adaptive FPS throttle recommended.")
            if isinstance(tel.get("battery_pct"), (int, float)) and tel["battery_pct"] <= 20:
                hints.append(f"Camera device '{did}' battery low ({tel['battery_pct']}%); reduce stream FPS & enable OLED dim mode.")
        failed_judgments = [j for j in recent_judgments[:10] if j.get("verdict") == "fail"]
        if failed_judgments:
            hints.append(f"{len(failed_judgments)} recent human FAIL judgment(s) recorded. Inspect frame_id={failed_judgments[0].get('frame_id')} crops via /api/v1/diag/frames/{failed_judgments[0].get('frame_id')}.")
        if not hints:
            hints.append("All measured latency, memory, and recognition health metrics are within target bounds.")

        return {
            "schema_version": "bs-diag-v1",
            "generated_at": round(time.time(), 3),
            "uptime_sec": round(time.time() - self.started_at, 1),
            "active_model_id": active_model,
            "config": config_dict,
            "targets": {"live_fps_target": 10.0, "infer_ms_per_card_target": 100.0},
            "performance": {
                "total_frames_processed": total_proc,
                "total_live_frames_dropped": dropped,
                "buffered_traces": len(frames),
                "rolling_live_fps": live_fps,
                "detect_ms": {"p50": p50_det, "p95": p95_det, "max": _pct(detect_ms, 100)},
                "infer_ms_per_card": {"p50": p50_inf, "p95": p95_inf, "max": _pct(infer_pc, 100)},
                "total_frame_ms": {"p50": p50_tot, "p95": _pct(total_ms, 95), "max": _pct(total_ms, 100)},
                "avg_detected_cards": round(sum(det_counts) / len(det_counts), 2) if det_counts else 0.0,
                "avg_recognition_rate": round(sum(rec_rates) / len(rec_rates), 3) if rec_rates else 0.0,
            },
            "server_health": memory_dict,
            "engine_health": engine_health,
            "tracker": tracker_stats,
            "visual_index_count": visual_index_count,
            "connected_devices": list(clients.values()),
            "failure_analysis": {
                "unresolved_reasons": unresolved_reasons,
                "low_confidence_samples": low_conf_cards[-8:],
            },
            "recent_human_judgments": recent_judgments[:10],
            "recent_snapshots": self.list_snapshots(limit=10),  # 🤖 AI 追記 (2026-12-28): 自動採取スナップショット一覧
            "llm_diagnostic_hints": hints,
        }

    def render_markdown_report(self, summary: Dict[str, Any]) -> str:
        perf = summary["performance"]
        mem = summary["server_health"]
        lines = [
            "# BSCardScouter Real-Device Diagnostic Report (LLM-Ready)",
            "",
            f"- **Active Model**: `{summary['active_model_id']}`",
            f"- **Uptime**: {summary['uptime_sec']}s | **Processed Frames**: {perf['total_frames_processed']} (dropped: {perf['total_live_frames_dropped']})",
            f"- **Visual Reference Index**: {summary['visual_index_count']} cards learned",
            "",
            "## Performance vs Targets",
            "| Metric | p50 | p95 | Max | Target |",
            "|---|---:|---:|---:|---:|",
            f"| Detect Latency (ms) | {perf['detect_ms']['p50']} | {perf['detect_ms']['p95']} | {perf['detect_ms']['max']} | <= 100 ms (10 fps) |",
            f"| Inference / Card (ms) | {perf['infer_ms_per_card']['p50']} | {perf['infer_ms_per_card']['p95']} | {perf['infer_ms_per_card']['max']} | <= 100 ms (0.1 s) |",
            f"| End-to-End Frame (ms) | {perf['total_frame_ms']['p50']} | {perf['total_frame_ms']['p95']} | {perf['total_frame_ms']['max']} | <= 100 ms |",
            f"| Rolling Live FPS | {perf['rolling_live_fps']} | - | - | >= 10.0 fps |",
            f"| Recognition Rate | {perf['avg_recognition_rate']*100:.1f}% | - | - | 100% |",
            "",
            "## Server Resource Health",
            f"- RSS: **{mem['rss_mb']} MB** | CPU: **{mem['process_cpu_pct']}%** | Host Free RAM: **{mem['sys_available_mb']} MB** | Pressure: `{mem['pressure']}` (GC: {mem['gc_runs']}, Evictions: {mem['evictions']})",
            "",
            "## Connected Camera Devices",
        ]
        if summary["connected_devices"]:
            for d in summary["connected_devices"]:
                lines.append(
                    f"- `{d.get('device_id')}`: battery={d.get('battery_pct')}% temp={d.get('temperature_c')}C "
                    f"thermal={d.get('thermal_status')} cam_fps={d.get('camera_fps')} rtt={d.get('rtt_ms')}ms"
                )
        else:
            lines.append("- (No external device telemetry reported yet)")

        lines.append("")
        lines.append("## Automated Diagnostic Hints for LLM")
        for h in summary["llm_diagnostic_hints"]:
            lines.append(f"- {h}")

        lines.append("")
        lines.append("## Unresolved / Failure Reasons")
        reasons = summary["failure_analysis"]["unresolved_reasons"]
        if reasons:
            for k, v in reasons.items():
                lines.append(f"- `{k}`: {v}")
        else:
            lines.append("- None in recent window.")

        lines.append("")
        lines.append("## Recent Human Acceptance Judgments (合否判定)")
        if summary["recent_human_judgments"]:
            for j in summary["recent_human_judgments"]:
                mark = "合格 (PASS)" if j["verdict"] == "pass" else "不合格 (FAIL)"
                lines.append(
                    f"- #{j['id']} **{mark}** [model={j['model_id']}, frame={j['frame_id']}]: "
                    f"{j['comment'] or '(no comment)'} | recognized={j['recognized_cards']}"
                )
        else:
            lines.append("- None recorded yet.")

        lines.append("")
        lines.append("## Auto-Collected Diagnostic Snapshots (data/snapshots/)")
        snaps = summary.get("recent_snapshots") or []
        if snaps:
            for s in snaps[:8]:
                lines.append(
                    f"- `{s['snapshot_id']}` trigger=`{s.get('trigger')}` "
                    f"cards={s.get('recognized_count', 0)}/{s.get('detected_count', 0)} "
                    f"detail=`{s.get('detail_url')}`"
                )
        else:
            lines.append("- None collected yet.")

        return "\n".join(lines) + "\n"
