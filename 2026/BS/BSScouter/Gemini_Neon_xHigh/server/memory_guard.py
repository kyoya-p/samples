"""Low-memory resilience monitor, adaptive pressure relief, and system telemetry."""

from __future__ import annotations

import gc
import os
import time
from dataclasses import dataclass, asdict
from typing import Callable, List, Optional

import psutil

from .config import MEM_HARD_LIMIT_MB, MEM_SOFT_LIMIT_MB


@dataclass
class MemorySnapshot:
    ts: float
    rss_mb: float
    vms_mb: float
    process_cpu_pct: float
    sys_total_mb: float
    sys_available_mb: float
    sys_used_pct: float
    pressure: str  # "normal" | "elevated" | "critical"
    gc_runs: int
    evictions: int

    def to_dict(self):
        return asdict(self)


class MemoryGuard:
    """Tracks process RSS & host available RAM and invokes eviction hooks under pressure."""

    def __init__(
        self,
        soft_limit_mb: float = MEM_SOFT_LIMIT_MB,
        hard_limit_mb: float = MEM_HARD_LIMIT_MB,
    ):
        self.soft_limit_mb = soft_limit_mb
        self.hard_limit_mb = hard_limit_mb
        self._proc = psutil.Process(os.getpid())
        self._proc.cpu_percent(interval=None)  # prime cpu counter
        self._evict_hooks: List[Callable[[str], None]] = []
        self.gc_runs = 0
        self.evictions = 0
        self._last_gc_ts = 0.0
        self._last_snapshot: Optional[MemorySnapshot] = None

    def register_eviction_hook(self, hook: Callable[[str], None]) -> None:
        self._evict_hooks.append(hook)

    def sample(self, enforce: bool = True) -> MemorySnapshot:
        now = time.time()
        mem = self._proc.memory_info()
        rss_mb = mem.rss / (1024 * 1024)
        vms_mb = mem.vms / (1024 * 1024)
        cpu_pct = self._proc.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        sys_total_mb = vm.total / (1024 * 1024)
        sys_avail_mb = vm.available / (1024 * 1024)

        pressure = "normal"
        if rss_mb >= self.hard_limit_mb or sys_avail_mb < 350.0:
            pressure = "critical"
        elif rss_mb >= self.soft_limit_mb or sys_avail_mb < 750.0:
            pressure = "elevated"

        if enforce and pressure != "normal" and (now - self._last_gc_ts) >= 5.0:
            self._last_gc_ts = now
            for hook in self._evict_hooks:
                try:
                    hook(pressure)
                    self.evictions += 1
                except Exception:
                    pass
            gc.collect()
            self.gc_runs += 1
            # Re-read RSS after GC
            rss_mb = self._proc.memory_info().rss / (1024 * 1024)

        snap = MemorySnapshot(
            ts=now,
            rss_mb=round(rss_mb, 2),
            vms_mb=round(vms_mb, 2),
            process_cpu_pct=round(cpu_pct, 1),
            sys_total_mb=round(sys_total_mb, 1),
            sys_available_mb=round(sys_avail_mb, 1),
            sys_used_pct=round(vm.percent, 1),
            pressure=pressure,
            gc_runs=self.gc_runs,
            evictions=self.evictions,
        )
        self._last_snapshot = snap
        return snap

    @property
    def last_snapshot(self) -> MemorySnapshot:
        if self._last_snapshot is None:
            return self.sample(enforce=False)
        return self._last_snapshot

    def recommended_client_hints(self, base_fps: float = 10.0) -> dict:
        """Compute thermal/memory-aware pacing hints sent back to the camera app."""
        snap = self.last_snapshot
        if snap.pressure == "critical":
            return {"recommended_fps": min(3.0, base_fps), "recommended_quality": 65, "pressure": "critical"}
        if snap.pressure == "elevated":
            return {"recommended_fps": min(6.0, base_fps), "recommended_quality": 74, "pressure": "elevated"}
        return {"recommended_fps": base_fps, "recommended_quality": 82, "pressure": "normal"}
