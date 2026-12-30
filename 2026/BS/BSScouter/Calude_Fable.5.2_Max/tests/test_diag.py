# 🤖 AI 作成 (Claude Fable 5.2): 診断機構の単体試験 (出来事の記録・スナップショットの保存と自動削除・合否記録・報告書)
from __future__ import annotations

import json
import time

import cv2
import numpy as np
import pytest

from bscs.diag import Counters, EventLog, SnapshotStore, VerdictLog, build_report


def _jpeg(w: int = 320, h: int = 480, value: int = 90) -> bytes:
    img = np.full((h, w, 3), value, np.uint8)
    cv2.rectangle(img, (80, 120), (240, 360), (40, 160, 220), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _result(state: str = "unknown", card_no: str = "UNK") -> dict:
    return {"mode": "live", "spec": "hybrid", "width": 320, "height": 480, "cards": [{
        "id": 1, "cardNo": card_no, "name": "", "state": state, "score": 0.3, "reason": "類似度不足",
        "quad": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]],
        "breakdown": {"layout": [{"cardNo": "BS72-063", "score": 0.41}]},
    }]}


def test_event_log_keeps_its_own_id_and_renames_colliding_keys(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    a = log.log("snapshot", id="20260101-000000-abcdef-manual", kind="x", ts="y", note="n")
    b = log.log("error", where="worker")
    assert (a["id"], b["id"]) == (1, 2)
    assert a["kind"] == "snapshot" and a["ref_id"] == "20260101-000000-abcdef-manual"
    assert a["ref_kind"] == "x" and a["ref_ts"] == "y" and a["note"] == "n"
    assert [e["id"] for e in log.recent(since_id=1)] == [2]
    assert [e["kind"] for e in log.recent(kinds={"error"})] == ["error"]
    assert log.counts["snapshot"] == 1
    lines = (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["id"] for x in lines] == [1, 2]


def test_event_log_ring_and_file_rotation(tmp_path):
    log = EventLog(tmp_path / "events.jsonl", max_events=5, max_bytes=600)
    for i in range(40):
        log.log("tick", n=i, text="あ" * 10)
    recent = log.recent()
    assert len(recent) == 5 and recent[-1]["n"] == 39 and recent[-1]["id"] == 40
    assert (tmp_path / "events.1.jsonl").exists()                # 大きくなったら 1 世代だけ残して切り替える
    assert (tmp_path / "events.jsonl").stat().st_size < 1400
    assert EventLog(None).log("memory-only")["id"] == 1          # ファイルなしでも使える


def test_snapshot_saves_frame_result_and_card_crops(tmp_path):
    store = SnapshotStore(tmp_path / "snapshots")
    snap_id = store.add("unk-live", _jpeg(), _result(), note="12 フレーム UNK")
    meta = store.get(snap_id)
    assert meta["reason"] == "unk-live" and meta["pinned"] is False and meta["note"] == "12 フレーム UNK"
    assert meta["result"]["cards"][0]["breakdown"]["layout"][0]["cardNo"] == "BS72-063"     # 解析内訳も残る
    assert meta["frame"]["file"] == "frame.jpg" and meta["cardImages"] == ["card_0.jpg"]
    crop = cv2.imread(str(store.file_path(snap_id, "card_0.jpg")))
    assert crop.shape[:2] == (352, 252)
    assert abs(int(crop[176, 126, 2]) - 220) < 20                 # 切り出しはカード (橙色の四角) の中身
    brief = store.list()[0]
    assert brief["id"] == snap_id and brief["unknown"] == 1 and brief["cards"] == 1 and brief["hasImage"]
    # 再起動後も一覧に出る
    assert SnapshotStore(tmp_path / "snapshots").list()[0]["id"] == snap_id


def test_snapshot_without_image_storage_keeps_only_the_analysis(tmp_path):
    store = SnapshotStore(tmp_path / "snapshots", save_images=False)
    snap_id = store.add("unk-still", _jpeg(), _result())
    meta = store.get(snap_id)
    assert "file" not in meta["frame"] and meta["frame"]["bytes"] > 0
    assert store.file_path(snap_id, "frame.jpg") is None
    assert sorted(p.name for p in (tmp_path / "snapshots" / snap_id).iterdir()) == ["meta.json"]
    assert store.stats()["saveImages"] is False


def test_automatic_snapshots_are_pruned_but_pinned_ones_stay(tmp_path):
    store = SnapshotStore(tmp_path / "snapshots", max_count=3)
    fail_id = store.add("verdict-fail", _jpeg(), _result(), verdict={"verdict": "fail", "comment": "名前が違う"})
    manual_id = store.add("manual", _jpeg(), _result())
    auto = []
    for _ in range(6):
        auto.append(store.add("unk-live", _jpeg(), _result()))
        time.sleep(0.01)
    ids = {b["id"] for b in store.list()}
    assert fail_id in ids and manual_id in ids                   # 合否判定つき・手動採取は自動では消さない
    assert ids & set(auto) == set(auto[-3:])                     # 自動採取は新しい 3 件だけ残る
    for gone in auto[:3]:
        assert not (tmp_path / "snapshots" / gone).exists()
    stats = store.stats()
    assert stats["count"] == 5 and stats["pinned"] == 2 and stats["byReason"]["unk-live"] == 3
    assert store.list(reason="verdict-fail")[0]["verdict"] == "fail"
    assert store.list(reason="verdict-fail")[0]["comment"] == "名前が違う"


def test_snapshot_size_limit_prunes_oldest(tmp_path):
    store = SnapshotStore(tmp_path / "snapshots", max_count=100, max_mb=1)
    big = cv2.imencode(".jpg", np.random.default_rng(0).integers(0, 255, (900, 900, 3), dtype=np.uint8))[1].tobytes()
    assert len(big) > 300_000
    ids = []
    for _ in range(5):
        ids.append(store.add("no-cards", big, {"mode": "live", "cards": []}))
        time.sleep(0.01)
    left = [b["id"] for b in store.list()]
    assert ids[-1] in left and ids[0] not in left
    assert store.stats()["bytes"] <= 1024 * 1024


@pytest.mark.parametrize("name", ["../meta.json", "meta.json", "frame.jpg/..", "card_x.jpg", "card_100.jpg", "", "frame.png"])
def test_snapshot_file_access_is_limited_to_known_names(tmp_path, name):
    store = SnapshotStore(tmp_path / "snapshots")
    snap_id = store.add("manual", _jpeg(), _result())
    assert store.file_path(snap_id, "frame.jpg") is not None
    assert store.file_path(snap_id, name) is None
    assert store.file_path("../" + snap_id, "frame.jpg") is None
    assert store.get("..") is None and store.get("20260101-000000-abcdef-none") is None
    assert store.delete("../../x") is False


def test_snapshot_update_and_delete(tmp_path):
    store = SnapshotStore(tmp_path / "snapshots")
    snap_id = store.add("manual", None, _result("confirmed", "BS72-063"), note="first")
    assert store.update_meta(snap_id, verdict={"verdict": "pass", "comment": "ok"})
    assert store.list()[0]["verdict"] == "pass" and store.list()[0]["hasImage"] is False
    assert store.delete(snap_id) and not store.delete(snap_id)
    assert store.list() == [] and not (tmp_path / "snapshots" / snap_id).exists()
    assert store.update_meta(snap_id, note="x") is False


def test_verdict_log_appends_and_reloads(tmp_path):
    path = tmp_path / "verdicts.jsonl"
    log = VerdictLog(path)
    one = log.add("pass", "6 枚とも正しい", spec="hybrid", snapshot="s1")
    two = log.add("fail", "x" * 5000, wrongCards=[2])
    assert (one["id"], two["id"]) == (1, 2) and len(two["comment"]) == 2000
    with pytest.raises(ValueError):
        log.add("maybe", "")
    assert log.stats() == {"total": 2, "pass": 1, "fail": 1}
    again = VerdictLog(path)
    assert [v["verdict"] for v in again.list()] == ["fail", "pass"]          # 新しい順
    assert again.add("pass", "")["id"] == 3
    path.write_text(path.read_text(encoding="utf-8") + "{broken\n", encoding="utf-8")
    assert VerdictLog(path).stats()["total"] == 3                             # 壊れた行は読み飛ばす


def test_counters_and_report_show_what_went_wrong(tmp_path):
    counters = Counters()
    counters.record_result({"mode": "live", "cards": [{"state": "confirmed", "cardNo": "BS72-063"},
                                                      {"state": "unknown", "cardNo": "UNK", "reason": "類似度不足 (layout: 0.41)"}]})
    summary = {"version": "0.1.0", "mode": "live", "counters": counters.to_dict(), "targets": {"fps": 10, "inferenceMs": 100},
               "engine": {"spec": {"key": "hybrid", "label": "ハイブリッド"}, "catalog": {"cards": 2098, "images": 2634}},
               "stats": {"fps": 9.8, "totalMs": {"p50": 30.1, "p95": 55.0}}, "verdicts": {"pass": 0, "fail": 1},
               "system": {"load": {"busyPct": 97.5, "ownPct": 6.5, "othersPct": 91.0, "intervalS": 1.0,
                                   "recent": {"seconds": 60.0, "othersAvgPct": 88.2, "othersMaxPct": 93.4}}}}
    store = SnapshotStore(tmp_path / "snapshots")
    snap_id = store.add("verdict-fail", _jpeg(), _result(), verdict={"verdict": "fail", "comment": "弓魔神が UNK のまま"})
    verdicts = [{"id": 1, "ts": "2026-12-29T10:00:00", "verdict": "fail", "comment": "弓魔神が UNK のまま", "snapshot": snap_id}]
    events = [{"id": 1, "ts": "2026-12-29T10:00:00", "kind": "error", "where": "worker", "error": "ValueError: boom"}]
    text = build_report(summary, store.list(), [store.get(snap_id)], verdicts, events, "http://127.0.0.1:8105")
    assert text.startswith("#")
    for needle in ("弓魔神が UNK のまま", snap_id, "不合格", "ValueError: boom", "類似度不足", "BS72-063", "`hybrid`",
                   "中央 30.1 / 95% 55.0", "frame.jpg", "ほかの処理 91.0%", "平均 88.2% 最大 93.4%"):
        assert needle in text, needle


# ---- PC の混み具合 (遅い原因がこのサーバか、ほかの処理かの切り分け)

def test_system_load_agrees_with_the_os_and_counts_own_work():
    import psutil

    from bscs import sysload

    psutil.cpu_percent(None)
    before = sysload.snapshot()
    end = time.perf_counter() + 0.6
    while time.perf_counter() < end:                              # この試験自身が CPU を使う
        sum(i * i for i in range(2000))
    usage = sysload.between(before, sysload.snapshot())
    by_psutil = psutil.cpu_percent(None)
    assert usage is not None
    assert 0 < usage["ownPct"] <= usage["busyPct"] <= 100
    assert usage["othersPct"] == pytest.approx(usage["busyPct"] - usage["ownPct"], abs=0.11)
    assert abs(usage["busyPct"] - by_psutil) < 12, (usage, by_psutil)   # 別の方法 (psutil) で測った PC 全体の使用率と合う


def test_load_meter_keeps_a_bounded_history():
    from bscs.sysload import LoadMeter

    meter = LoadMeter(interval_s=0.1, keep=5)
    assert meter.read() is None                                   # まだ測っていない
    meter.start()
    try:
        time.sleep(1.0)
        r = meter.read()
    finally:
        meter.stop()
    assert r is not None and 2 <= len(r["history"]) <= 5 and r["intervalS"] == 0.1
    assert r["history"][-1][1] == r["busyPct"] and r["recent"]["othersMaxPct"] >= r["recent"]["othersAvgPct"]
    assert all(t2 > t1 for (t1, *_), (t2, *_) in zip(r["history"], r["history"][1:]))
