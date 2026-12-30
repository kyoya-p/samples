# 🤖 AI 作成 (Claude Fable 5.2): コマンドラインの道具が動くこと (単発認識・全カタログ評価)
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from conftest import ROOT

pytestmark = pytest.mark.slow


def run(args: list[str], timeout: float = 900) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def test_recognize_command_prints_card_numbers_and_names(real_catalog, sample_still, truth):
    proc = run(["-m", "bscs", "recognize", str(sample_still), "--spec", "classic"])
    assert proc.returncode == 0, proc.stderr[-800:]
    result = json.loads(proc.stdout)
    got = {c["cardNo"]: c["name"] for c in result["cards"] if c["state"] == "confirmed"}
    assert got == {t["cardNo"]: t["name"] for t in truth}
    assert result["mode"] == "still" and result["spec"] == "classic" and result["timing"]["totalMs"] > 0


def test_recognize_command_reports_unreadable_file(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not an image")
    proc = run(["-m", "bscs", "recognize", str(bad)])
    assert proc.returncode == 2 and "画像を読めません" in proc.stderr


def test_specs_command_lists_all_specs():
    proc = run(["-m", "bscs", "specs"])
    assert proc.returncode == 0
    keys = [line.split()[1] if line.startswith("*") else line.split()[0] for line in proc.stdout.splitlines() if line.strip()]
    assert keys == ["classic", "embed", "ocr", "hybrid", "llm", "hybrid-llm"]
    assert [line for line in proc.stdout.splitlines() if line.startswith("*")][0].split()[1] == "hybrid"     # 既定の仕様


def test_evaluate_tool_counts_closed_and_open_set(real_catalog, tmp_path):
    """全カタログ評価の道具: 少数の合成画像で、数え方のつじつまと誤認識の少なさを確かめる。"""
    proc = run([str(ROOT / "tools" / "evaluate.py"), "--samples", "40", "--seed", "3", "--out", str(tmp_path)])
    assert proc.returncode == 0, proc.stderr[-800:]
    doc = json.loads((tmp_path / "evaluate.json").read_text(encoding="utf-8"))
    assert doc["samples"] == 40 and set(doc["specs"]) == {"classic", "embed", "hybrid"}
    assert doc["orientationCorrectPct"] >= 95.0
    for key, spec in doc["specs"].items():
        closed, opened = spec["closed"], spec["open"]
        assert closed["correct"] + closed["wrong"] + closed["notConfirmed"] == 40, key
        assert opened["falseConfirm"] + opened["notConfirmed"] == 40, key
        assert closed["wrong"] <= 1 and closed["correct"] >= 34, (key, closed)
    print(f"\nevaluate (40 枚): " + ", ".join(f"{k} 正解 {v['closed']['correct']} 誤り {v['closed']['wrong']} 開集合の誤確定 {v['open']['falseConfirm']}"
                                               for k, v in doc["specs"].items()))
