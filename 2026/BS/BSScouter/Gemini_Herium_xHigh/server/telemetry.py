from __future__ import annotations

import datetime as dt
import gc
import json
import os
import platform
import re
import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional

import numpy as np
import psutil

from .config import CAPTURES_DIR, LOGS_DIR, ensure_dirs  # 🤖 自動採取ディレクトリを追加
from .recognizers.base import is_unknown_card_no  # 🤖 UNK判定統一

_SAFE_CAPTURE_ID_RE = re.compile(r"^[a-zA-Z0-9_\-]+$")


@dataclass
class SnapshotItem:
    snapshot_id: str
    timestamp: str
    active_model: str
    card_count: int
    unknown_count: int
    detect_ms: float
    infer_ms_per_card: float
    total_ms: float
    cards: List[Dict[str, Any]]
    overlay_jpeg: bytes


def _pct(values: List[float], q: float) -> float:
    if not values:
        return 0.0
    return float(np.percentile(np.array(values, dtype=np.float32), q))


def _mean(values: List[float]) -> float:
    if not values:
        return 0.0
    return float(np.mean(np.array(values, dtype=np.float32)))


class TelemetryStore:
    """
    Bounded in-memory telemetry & diagnostics store engineered for:
      1. Low-memory resilience (strict deque caps + RSS pressure monitoring + GC trigger).
      2. LLM-ready diagnostics (/api/diagnostics/summary & /api/diagnostics/report).
      3. Human verdict tracking (data/logs/feedback.jsonl).
    """

    def __init__(
        self,
        rss_budget_mb: float = 768.0,
        max_events: int = 400,
        max_metrics: int = 300,
        max_snapshots: int = 24,
        max_captures: int = 20,  # 🤖 自動採取バンドル保持上限
    ) -> None:
        ensure_dirs()
        self.started_at = time.time()
        self.rss_budget_mb = rss_budget_mb
        self.max_captures = max_captures
        self._lock = threading.Lock()
        self._proc = psutil.Process(os.getpid())

        self.events: Deque[Dict[str, Any]] = deque(maxlen=max_events)
        self.metrics: Deque[Dict[str, Any]] = deque(maxlen=max_metrics)
        self.snapshots: Deque[SnapshotItem] = deque(maxlen=max_snapshots)
        self.captures_dir = CAPTURES_DIR  # 🤖 自動採取ディレクトリ
        self.feedback_path = LOGS_DIR / "feedback.jsonl"
        self.events_path = LOGS_DIR / "events.jsonl"
        self.max_event_log_bytes = 2 * 1024 * 1024  # 2MB rotation cap

        self.total_frames = 0
        self.skipped_frames = 0
        self.total_errors = 0
        self.gc_triggers = 0
        self.last_camera_ts: Optional[float] = None
        self.last_client_ip: str = ""

    def log_event(
        self,
        event_type: str,
        message: str,
        level: str = "info",
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        evt = {
            "id": uuid.uuid4().hex[:10],
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "level": level,
            "type": event_type,
            "message": message,
            "data": data or {},
        }
        with self._lock:
            self.events.append(evt)
            if level in ("error", "critical"):
                self.total_errors += 1
        self._append_jsonl(self.events_path, evt, rotate_bytes=self.max_event_log_bytes)

    def _append_jsonl(self, path, obj: Dict[str, Any], rotate_bytes: int = 0) -> None:
        try:
            if rotate_bytes and path.exists() and path.stat().st_size > rotate_bytes:
                bak = path.with_suffix(".jsonl.1")
                if bak.exists():
                    bak.unlink()
                path.rename(bak)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def record_frame(
        self,
        active_model: str,
        power_mode: str,
        detect_ms: float,
        infer_ms_per_card: float,
        infer_ms_total: float,
        total_ms: float,
        card_count: int,
        unknown_count: int,
        skipped: bool,
        client_ip: str = "",
        from_camera: bool = False,
    ) -> None:
        now = time.time()
        with self._lock:
            self.total_frames += 1
            if skipped:
                self.skipped_frames += 1
            if from_camera:
                self.last_camera_ts = now
                self.last_client_ip = client_ip
            self.metrics.append(
                {
                    "ts": now,
                    "model": active_model,
                    "power_mode": power_mode,
                    "detect_ms": detect_ms,
                    "infer_ms_per_card": infer_ms_per_card,
                    "infer_ms_total": infer_ms_total,
                    "total_ms": total_ms,
                    "fps": (1000.0 / total_ms) if total_ms > 0.1 else 999.0,
                    "card_count": card_count,
                    "unknown_count": unknown_count,
                    "skipped": skipped,
                }
            )
        # Memory pressure guard
        rss_mb = self.memory_stats()["rss_mb"]
        if rss_mb > self.rss_budget_mb:
            gc.collect()
            with self._lock:
                self.gc_triggers += 1
                if len(self.snapshots) > 8:
                    self.snapshots.popleft()
            self.log_event(
                "memory_guard",
                f"RSS {rss_mb:.1f} MB exceeded budget {self.rss_budget_mb:.1f} MB; GC & snapshot trim triggered",
                level="warning",
                data={"rss_mb": round(rss_mb, 1)},
            )

    def add_snapshot(
        self,
        active_model: str,
        detect_ms: float,
        infer_ms_per_card: float,
        total_ms: float,
        cards: List[Dict[str, Any]],
        overlay_jpeg: bytes,
    ) -> str:
        sid = f"snap_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
        unknown_count = sum(1 for c in cards if is_unknown_card_no(c.get("card_no")))  # 🤖 UNK統一
        item = SnapshotItem(
            snapshot_id=sid,
            timestamp=dt.datetime.now(dt.timezone.utc).isoformat(),
            active_model=active_model,
            card_count=len(cards),
            unknown_count=unknown_count,
            detect_ms=round(detect_ms, 2),
            infer_ms_per_card=round(infer_ms_per_card, 2),
            total_ms=round(total_ms, 2),
            cards=cards,
            overlay_jpeg=overlay_jpeg,
        )
        with self._lock:
            self.snapshots.append(item)
        return sid

    def get_snapshot(self, snapshot_id: str) -> Optional[SnapshotItem]:
        with self._lock:
            for item in reversed(self.snapshots):
                if item.snapshot_id == snapshot_id:
                    return item
        return None

    def list_snapshots(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    "snapshot_id": s.snapshot_id,
                    "timestamp": s.timestamp,
                    "active_model": s.active_model,
                    "card_count": s.card_count,
                    "unknown_count": s.unknown_count,
                    "detect_ms": s.detect_ms,
                    "infer_ms_per_card": s.infer_ms_per_card,
                    "total_ms": s.total_ms,
                    "jpeg_bytes": len(s.overlay_jpeg),
                    "cards": s.cards,
                }
                for s in reversed(self.snapshots)
            ]

    def memory_stats(self) -> Dict[str, Any]:
        rss = self._proc.memory_info().rss / (1024 * 1024)
        vm = psutil.virtual_memory()
        with self._lock:
            snap_bytes = sum(len(s.overlay_jpeg) for s in self.snapshots)
            return {
                "rss_mb": round(rss, 1),
                "rss_budget_mb": self.rss_budget_mb,
                "budget_used_pct": round((rss / max(1.0, self.rss_budget_mb)) * 100.0, 1),
                "system_ram_used_pct": vm.percent,
                "system_ram_available_mb": round(vm.available / (1024 * 1024), 1),
                "events_buffer_len": len(self.events),
                "metrics_buffer_len": len(self.metrics),
                "snapshots_buffer_len": len(self.snapshots),
                "snapshots_bytes": snap_bytes,
                "gc_triggers": self.gc_triggers,
            }

    # 🤖 不合格判定・未認識スチル時の原画像/マスク/オーバーレイ/切出/番号ROI/解析ログ自動保存
    def save_capture_bundle(
        self,
        trigger: str,
        meta: Dict[str, Any],
        original_jpeg: Optional[bytes] = None,
        overlay_jpeg: Optional[bytes] = None,
        masks_png: Optional[Dict[str, bytes]] = None,
        card_artifacts: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        ensure_dirs()
        cid = f"cap_{int(time.time() * 1000)}_{trigger}_{uuid.uuid4().hex[:6]}"
        cdir = self.captures_dir / cid
        cdir.mkdir(parents=True, exist_ok=True)
        files_written: Dict[str, Any] = {"masks": [], "cards": []}

        if original_jpeg:
            (cdir / "original.jpg").write_bytes(original_jpeg)
            files_written["original"] = "original.jpg"
        if overlay_jpeg:
            (cdir / "overlay.jpg").write_bytes(overlay_jpeg)
            files_written["overlay"] = "overlay.jpg"
        if masks_png:
            for mname, mbytes in masks_png.items():
                safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", mname)
                rel = f"mask_{safe_name}.png"
                (cdir / rel).write_bytes(mbytes)
                files_written["masks"].append(rel)
        if card_artifacts:
            cards_dir = cdir / "cards"
            cards_dir.mkdir(exist_ok=True)
            for item in card_artifacts:
                idx = int(item.get("index", 0))
                entry: Dict[str, Any] = {"index": idx}
                for key, fname in (
                    ("crop_jpeg", f"card_{idx}_crop.jpg"),
                    ("code_roi_jpeg", f"card_{idx}_code_roi.jpg"),
                    ("title_roi_jpeg", f"card_{idx}_title_roi.jpg"),
                ):
                    b = item.get(key)
                    if b:
                        (cards_dir / fname).write_bytes(b)
                        entry[key.replace("_jpeg", "")] = f"cards/{fname}"
                files_written["cards"].append(entry)

        full_meta = {
            "capture_id": cid,
            "trigger": trigger,
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "files": files_written,
            **meta,
        }
        (cdir / "meta.json").write_text(json.dumps(full_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        self._prune_captures()
        self.log_event(
            "diagnostic_capture",
            f"Captured bundle {cid} (trigger={trigger}, cards={meta.get('card_count')}, unk={meta.get('unk_count')})",
            level="warning" if trigger in ("fail_verdict", "unrecognized_still") else "info",
            data={"capture_id": cid, "trigger": trigger},
        )
        return cid

    def _prune_captures(self) -> None:
        try:
            dirs = [d for d in self.captures_dir.iterdir() if d.is_dir() and d.name.startswith("cap_")]
            dirs.sort(key=lambda d: d.stat().st_mtime)
            while len(dirs) > self.max_captures:
                old = dirs.pop(0)
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass

    def list_captures(self, limit: int = 30) -> List[Dict[str, Any]]:
        if not self.captures_dir.exists():
            return []
        dirs = [d for d in self.captures_dir.iterdir() if d.is_dir() and d.name.startswith("cap_")]
        dirs.sort(key=lambda d: d.name, reverse=True)
        out: List[Dict[str, Any]] = []
        for d in dirs[:limit]:
            meta_p = d / "meta.json"
            if not meta_p.exists():
                continue
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                out.append(meta)
            except (OSError, json.JSONDecodeError):
                continue
        return out

    def get_capture(self, capture_id: str) -> Optional[Dict[str, Any]]:
        if not _SAFE_CAPTURE_ID_RE.match(capture_id):
            return None
        meta_p = (self.captures_dir / capture_id / "meta.json").resolve()
        if not str(meta_p).startswith(str(self.captures_dir.resolve())) or not meta_p.exists():
            return None
        try:
            return json.loads(meta_p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def resolve_capture_file(self, capture_id: str, rel_path: str):
        if not _SAFE_CAPTURE_ID_RE.match(capture_id):
            return None
        base = (self.captures_dir / capture_id).resolve()
        target = (base / rel_path).resolve()
        if not str(target).startswith(str(base)) or not target.is_file():
            return None
        return target

    def save_feedback(self, record: Dict[str, Any]) -> Dict[str, Any]:
        full = {
            "id": uuid.uuid4().hex[:10],
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            **record,
        }
        self._append_jsonl(self.feedback_path, full)
        self.log_event("human_verdict", f"Verdict recorded: {full.get('verdict')}", data={"verdict": full.get("verdict")})
        return full

    def list_feedback(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.feedback_path.exists():
            return []
        rows: List[Dict[str, Any]] = []
        try:
            for line in self.feedback_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        except (OSError, json.JSONDecodeError):
            pass
        return list(reversed(rows[-limit:]))

    def build_summary(
        self,
        active_model: str,
        power_mode: str,
        target_fps: float,
        target_infer_ms: float,
        models_status: List[Dict[str, Any]],
        enrolled_count: int,
    ) -> Dict[str, Any]:
        with self._lock:
            ms = list(self.metrics)
            non_skipped = [m for m in ms if not m["skipped"]]
            total_frames = self.total_frames
            skipped_frames = self.skipped_frames
            total_errors = self.total_errors
            last_cam = self.last_camera_ts
            last_ip = self.last_client_ip

        det_vals = [m["detect_ms"] for m in non_skipped]
        inf_vals = [m["infer_ms_per_card"] for m in non_skipped if m["card_count"] > 0]
        tot_vals = [m["total_ms"] for m in non_skipped]
        all_tot_vals = [m["total_ms"] for m in ms]
        fps_eff = (1000.0 / _mean(all_tot_vals)) if all_tot_vals and _mean(all_tot_vals) > 0.1 else 0.0
        fps_active = (1000.0 / _mean(tot_vals)) if tot_vals and _mean(tot_vals) > 0.1 else 0.0
        unk_rate = (
            sum(m["unknown_count"] for m in non_skipped) / max(1, sum(m["card_count"] for m in non_skipped))
            if non_skipped
            else 0.0
        )

        # Bottleneck diagnosis & actionable recommendations for LLM consumption
        recommendations: List[str] = []
        if non_skipped and fps_active < target_fps:
            recommendations.append(
                f"Active FPS ({fps_active:.1f}) is below target ({target_fps:.1f}). "
                "Try power_mode='eco' (smaller working_max_dim), switch active_model='hybrid' or 'fast_feature', "
                "or enable camera-side frame-diff throttling."
            )
        if inf_vals and _mean(inf_vals) > target_infer_ms:
            recommendations.append(
                f"Mean inference ({_mean(inf_vals):.1f} ms/card) exceeds target ({target_infer_ms:.1f} ms). "
                "Auto-enroll cards once via high-res still, then stream video in hybrid/fast_feature mode."
            )
        if unk_rate > 0.20:
            recommendations.append(
                f"UNK card ratio is high ({unk_rate * 100:.1f}%). "  # 🤖 UNK統一
                "Capture a high-res still to enroll cards, inspect /api/diagnostics/captures for original/mask/ROI logs, "
                "or add missing titles to data/catalog.json."
            )
        mem = self.memory_stats()
        if mem["budget_used_pct"] > 75.0:
            recommendations.append(
                f"Memory usage is at {mem['budget_used_pct']:.1f}% of budget ({mem['rss_mb']} MB). "
                "Consider clearing unused enrolled cards or lowering max_snapshots."
            )
        if not recommendations:
            recommendations.append("All active runtime KPIs are healthy or waiting for live camera frames.")

        return {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "uptime_sec": round(time.time() - self.started_at, 1),
            "system": {
                "os": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
                "cpu_percent": psutil.cpu_percent(interval=None),
            },
            "config": {
                "active_model": active_model,
                "power_mode": power_mode,
                "target_fps": target_fps,
                "target_infer_ms": target_infer_ms,
                "enrolled_cards": enrolled_count,
            },
            "targets": {
                "live_fps_target": target_fps,
                "live_fps_active_mean": round(fps_active, 2),
                "live_fps_effective_mean": round(fps_eff, 2),
                "live_fps_met": fps_active >= target_fps if non_skipped else None,
                "infer_ms_target": target_infer_ms,
                "infer_ms_mean": round(_mean(inf_vals), 2),
                "infer_ms_p95": round(_pct(inf_vals, 95), 2),
                "infer_ms_met": _mean(inf_vals) <= target_infer_ms if inf_vals else None,
            },
            "latency_ms": {
                "detect_mean": round(_mean(det_vals), 2),
                "detect_p50": round(_pct(det_vals, 50), 2),
                "detect_p95": round(_pct(det_vals, 95), 2),
                "infer_per_card_mean": round(_mean(inf_vals), 2),
                "infer_per_card_p95": round(_pct(inf_vals, 95), 2),
                "total_frame_mean": round(_mean(tot_vals), 2),
                "total_frame_p95": round(_pct(tot_vals, 95), 2),
            },
            "counters": {
                "total_frames": total_frames,
                "skipped_frames": skipped_frames,
                "skip_rate_pct": round((skipped_frames / max(1, total_frames)) * 100.0, 1),
                "unknown_card_rate_pct": round(unk_rate * 100.0, 1),
                "total_errors": total_errors,
            },
            "camera": {
                "last_seen_sec_ago": round(time.time() - last_cam, 1) if last_cam else None,
                "connected": (last_cam is not None and (time.time() - last_cam) < 10.0),
                "last_client_ip": last_ip,
            },
            "captures": {  # 🤖 自動採取バンドルの件数と直近ID
                "count": len(self.list_captures(limit=100)),
                "recent_ids": [c.get("capture_id") for c in self.list_captures(limit=5)],
            },
            "memory": mem,
            "models": models_status,
            "recommendations": recommendations,
        }

    def build_markdown_report(self, summary: Dict[str, Any]) -> str:
        t = summary["targets"]
        lat = summary["latency_ms"]
        cnt = summary["counters"]
        mem = summary["memory"]
        fb = self.list_feedback(limit=5)
        lines = [
            "# BSCardScouter 診断レポート (LLM向け)",
            "",
            f"- 取得時刻: `{summary['timestamp']}`",
            f"- 稼働時間: `{summary['uptime_sec']} s`",
            f"- アクティブモデル: `{summary['config']['active_model']}` / 省電力モード: `{summary['config']['power_mode']}`",
            f"- 登録済みカード特徴量: `{summary['config']['enrolled_cards']}` 件",
            f"- CPU: `{summary['system']['cpu_count']}` cores (`{summary['system']['cpu_percent']}%`) / RSS: `{mem['rss_mb']} MB` (`{mem['budget_used_pct']}%` of `{mem['rss_budget_mb']} MB`)",
            "",
            "## 目標達成状況",
            "| 項目 | 目標 | 実測 | 判定 |",
            "|---|---:|---:|:---:|",
            f"| ライブ検出FPS (処理フレーム平均) | ≥ {t['live_fps_target']:.1f} fps | {t['live_fps_active_mean']:.2f} fps | {'PASS' if t['live_fps_met'] else ('FAIL' if t['live_fps_met'] is False else 'N/A')} |",
            f"| ライブ検出FPS (スキップ込み実効) | ≥ {t['live_fps_target']:.1f} fps | {t['live_fps_effective_mean']:.2f} fps | - |",
            f"| 推論時間 / 枚 (平均) | ≤ {t['infer_ms_target']:.1f} ms | {t['infer_ms_mean']:.2f} ms (p95: {t['infer_ms_p95']:.2f} ms) | {'PASS' if t['infer_ms_met'] else ('FAIL' if t['infer_ms_met'] is False else 'N/A')} |",
            "",
            "## レイテンシ内訳",
            f"- 検出: mean `{lat['detect_mean']} ms` / p50 `{lat['detect_p50']} ms` / p95 `{lat['detect_p95']} ms`",
            f"- 推論/枚: mean `{lat['infer_per_card_mean']} ms` / p95 `{lat['infer_per_card_p95']} ms`",
            f"- 全体/フレーム: mean `{lat['total_frame_mean']} ms` / p95 `{lat['total_frame_p95']} ms`",
            f"- フレーム総数: `{cnt['total_frames']}` / スキップ率: `{cnt['skip_rate_pct']}%` / UNK率: `{cnt['unknown_card_rate_pct']}%` / エラー数: `{cnt['total_errors']}`",
            f"- 自動採取バンドル: `{summary.get('captures', {}).get('count', 0)}` 件 (`/api/diagnostics/captures`)",  # 🤖 採取情報追記
            "",
            "## 改善提案 (自動診断)",
        ]
        for r in summary["recommendations"]:
            lines.append(f"- {r}")
        if fb:
            lines.append("")
            lines.append("## 直近の人間合否判定")
            for item in fb:
                lines.append(f"- `{item.get('timestamp', '')}` **{item.get('verdict')}** ({item.get('active_model', '')}) — {item.get('comment', '')}")
        return "\n".join(lines)
