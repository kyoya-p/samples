# 🤖 AI 作成 (Claude Fable 5.2): 速度の検査で使う、PC の混み具合 (ほかの処理の CPU 使用率) の測定と判定
"""この PC はほかの作業と共用で、ほかの処理が CPU を使い切っていることがある。
そのあいだは処理の速さを確かめられないので、速度の検査は次の手順にそろえる。

1. 測る前に、ほかの処理が静かになるのを少し待つ (wait_quiet)
2. 目標に届かなければ 3 回まで測る。各回、測っているあいだの「ほかの処理の CPU 使用率」も記録する (Meter)
3. どの回も目標に届かず、しかもどの回も混んでいた場合だけ「確かめられなかった」として飛ばす (settle)。
   静かな回があったのに届かなければ不合格。飛ばした理由と測った値は結果に表示される

「ほかの処理」= PC 全体の CPU 使用率から、この試験が動かしている処理 (試験自身と、そこから起動した
サーバ・ブラウザ・Gradle など) の分を引いたもの。全コアの合計を 100% とする。
"""
from __future__ import annotations

import sys
import threading
import time

import psutil
import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT))
from bscs import sysload  # noqa: E402

BUSY_PCT = 50.0     # ほかの処理が CPU 全体のこの割合以上を使っていた回は「混んでいた」とみなす
QUIET_PCT = 30.0    # 測り始める前に待つときの目安
ATTEMPTS = 3


def _tree_cpu() -> dict[int, float]:
    """この試験のプロセスと、そこから起動されたプロセスそれぞれの CPU 秒 (累計)。"""
    out: dict[int, float] = {}
    me = psutil.Process()
    for p in [me, *me.children(recursive=True)]:
        try:
            t = p.cpu_times()
            out[p.pid] = t.user + t.system
        except psutil.Error:
            pass
    return out


def _usage(sys0, mine0: dict[int, float], sys1, mine1: dict[int, float]) -> tuple[float, float] | None:
    """2 つの時点のあいだの (PC 全体の使用率 %, うちほかの処理の使用率 %)。"""
    if sys0 is None or sys1 is None or sys1[0] <= sys0[0]:
        return None
    total = sys1[0] - sys0[0]
    busy = total - (sys1[1] - sys0[1])
    used = sum(max(0.0, cpu - mine0.get(pid, 0.0)) for pid, cpu in mine1.items())   # 途中で起動した処理は全量を数える
    return round(busy / total * 100.0, 1), round(max(0.0, busy - used) / total * 100.0, 1)


class Meter:
    """with Meter() as m: ... のあいだに、ほかの処理が使った CPU の割合を測る (m.others, %)。"""

    others: float | None = None
    busy: float | None = None

    def __enter__(self) -> "Meter":
        self._sys = sysload.system_times()
        self._mine = _tree_cpu()
        return self

    def __exit__(self, *exc) -> None:
        usage = _usage(self._sys, self._mine, sysload.system_times(), _tree_cpu())
        if usage is not None:
            self.busy, self.others = usage


class Sampler:
    """with Sampler() as s: ... のあいだ、裏で 1 秒ごとにほかの処理の CPU 使用率を記録する (長い外部コマンドの実行中に使う)。"""

    def __init__(self, interval_s: float = 1.0):
        self.interval_s = interval_s
        self.samples: list[tuple[float, float]] = []             # (測り終えた時刻 epoch 秒, ほかの処理 %)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="load-sampler", daemon=True)

    def __enter__(self) -> "Sampler":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        prev_sys, prev_mine = sysload.system_times(), _tree_cpu()
        while not self._stop.wait(self.interval_s):
            now_sys, now_mine = sysload.system_times(), _tree_cpu()
            usage = _usage(prev_sys, prev_mine, now_sys, now_mine)
            if usage is not None:
                self.samples.append((time.time(), usage[1]))
            prev_sys, prev_mine = now_sys, now_mine

    def others_between(self, start: float, end: float) -> float | None:
        """start〜end (epoch 秒) のあいだの平均。その区間の記録がなければ None。"""
        rows = [v for t, v in self.samples if start + self.interval_s / 2 < t <= end + self.interval_s / 2]
        return round(sum(rows) / len(rows), 1) if rows else None


def others_now(seconds: float = 1.0) -> float | None:
    with Meter() as m:
        time.sleep(seconds)
    return m.others


def wait_quiet(max_wait: float = 40.0, need: int = 2) -> list[float]:
    """ほかの処理が静かになる (QUIET_PCT 未満が need 回続く) まで待つ。最長 max_wait 秒。測った値を返す。"""
    seen: list[float] = []
    end = time.monotonic() + max_wait
    while True:
        v = others_now(1.0)
        if v is None:
            return seen
        seen.append(v)
        if len(seen) >= need and all(x < QUIET_PCT for x in seen[-need:]):
            return seen
        if time.monotonic() >= end:
            return seen


def settle(reached: bool, message: str, loads: list[float | None]) -> None:
    """速度の検査の最後に呼ぶ。届いていれば何もしない。届かなかったときは、混み具合で不合格か「確かめられず」かを決める。"""
    if reached:
        return
    detail = f"{message} / 測定中のほかの処理の CPU 使用率 {loads} % (混んでいたとみなす目安 {BUSY_PCT:.0f}% 以上)"
    known = [v for v in loads if v is not None]
    if known and len(known) == len(loads) and min(known) >= BUSY_PCT:
        pytest.skip(f"PC がほかの処理で混んでいて速度を確かめられない: {detail}")
    pytest.fail(detail)
