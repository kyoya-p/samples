# 🤖 AI 作成 (Claude Fable 5.2): PC の混み具合 (CPU 使用率) の測定。追加ライブラリなし
"""認識が遅いとき、原因がこのサーバなのか、同じ PC で動くほかの処理なのかを切り分けるための測定。

- busyPct  : PC 全体の CPU 使用率 (全コアの平均, %)
- ownPct   : そのうち、このプロセスが使った分
- othersPct: 残り (このプロセス以外の処理)

Windows は GetSystemTimes、Linux は /proc/stat を読む。どちらも使えない環境では None を返す。
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import deque


def system_times() -> tuple[float, float] | None:
    """(全コア合計の CPU 秒, うち何もしていなかった秒) を返す。起動からの累計。取得できなければ None。"""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
            k32 = ctypes.WinDLL("kernel32")
            if not k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return None

            def seconds(ft) -> float:
                return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7      # 100 ナノ秒単位

            return seconds(kernel) + seconds(user), seconds(idle)               # kernel の値は idle を含む
        with open("/proc/stat", encoding="ascii") as f:
            parts = f.readline().split()
        if not parts or parts[0] != "cpu":
            return None
        vals = [float(v) for v in parts[1:9]]                                    # user nice system idle iowait irq softirq steal
        hz = float(os.sysconf("SC_CLK_TCK"))
        return sum(vals) / hz, (vals[3] + vals[4]) / hz
    except Exception:  # noqa: BLE001 - 測定できない環境では「不明」として扱う
        return None


def snapshot() -> tuple[float, float, float] | None:
    """(全コア合計の CPU 秒, 何もしていなかった秒, このプロセスの CPU 秒)。"""
    st = system_times()
    if st is None:
        return None
    return st[0], st[1], time.process_time()


def between(a: tuple[float, float, float] | None, b: tuple[float, float, float] | None) -> dict | None:
    """2 つの時点のあいだの使用率 (%)。"""
    if a is None or b is None:
        return None
    total = b[0] - a[0]
    if total <= 0:
        return None
    busy = max(0.0, min(100.0, (total - (b[1] - a[1])) / total * 100.0))
    own = max(0.0, min(busy, (b[2] - a[2]) / total * 100.0))
    return {"busyPct": round(busy, 1), "ownPct": round(own, 1), "othersPct": round(busy - own, 1)}


def measure(seconds: float = 1.0) -> dict | None:
    """seconds 秒のあいだの使用率を測る (その間は待つ)。"""
    a = snapshot()
    time.sleep(seconds)
    return between(a, snapshot())


class LoadMeter:
    """一定間隔で混み具合を測り、直近の値と履歴を持つ (診断 API の system.load)。"""

    def __init__(self, interval_s: float = 1.0, keep: int = 120):
        self.interval_s = interval_s
        self._history: deque[tuple[float, float, float]] = deque(maxlen=keep)   # (時刻 epoch 秒, busyPct, ownPct)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None or snapshot() is None:
            return
        self._thread = threading.Thread(target=self._run, name="bscs-load", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.interval_s + 1.0)
            self._thread = None

    def _run(self) -> None:
        prev = snapshot()
        while not self._stop.wait(self.interval_s):
            cur = snapshot()
            usage = between(prev, cur)
            prev = cur
            if usage is not None:
                with self._lock:
                    self._history.append((round(time.time(), 2), usage["busyPct"], usage["ownPct"]))

    def read(self) -> dict | None:
        """直近 1 回分と、履歴 (最長 keep 回分) のまとめ。まだ測れていなければ None。"""
        with self._lock:
            hist = list(self._history)
        if not hist:
            return None
        _t, busy, own = hist[-1]
        others = [round(b - o, 1) for _, b, o in hist]
        return {
            "busyPct": busy, "ownPct": own, "othersPct": round(busy - own, 1), "intervalS": self.interval_s,
            "recent": {"seconds": round(len(hist) * self.interval_s, 1), "othersAvgPct": round(sum(others) / len(others), 1),
                       "othersMaxPct": max(others), "busyAvgPct": round(sum(b for _, b, _ in hist) / len(hist), 1)},
            "history": [[t, b, o] for t, b, o in hist],
        }
