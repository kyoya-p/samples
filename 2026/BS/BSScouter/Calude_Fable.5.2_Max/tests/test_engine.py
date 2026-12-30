# 🤖 AI 作成 (Claude Fable 5.2): 認識エンジンの試験 (標本の静止画・動画での識別結果と速度、仕様の切り替え、未識別の扱い)
"""実際のカタログ・索引・モデルを使う (なければ飛ばす)。動画は実時間で流すので 1 本あたり約 12 秒かかる。"""
from __future__ import annotations

import sys
import threading
import time

import cv2
import numpy as np
import pytest

from conftest import ROOT
from loadcheck import ATTEMPTS, Meter, settle, wait_quiet
from scenes import card_corners, fake_card, paste_image, table

sys.path.insert(0, str(ROOT / "tools"))
from bench import Tally, load_video, still_summary  # noqa: E402

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def engine(real_catalog, registry):
    from bscs.pipeline import Engine, EngineConfig

    eng = Engine(real_catalog, registry, ROOT / "models", EngineConfig(threads=4))
    if eng.layout is None:
        pytest.skip("色配置の索引がありません (python -m bscs index で作成)")
    yield eng
    eng.close()


def use(engine, spec: str) -> dict:
    from bscs.pipeline import SpecError

    try:
        info = engine.set_spec(spec)
    except SpecError as exc:
        pytest.skip(f"仕様 {spec} を読み込めません: {exc}")
    engine.reset_tracks()
    return info


def read_still(path) -> np.ndarray:
    return cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)


def play(engine, frames, fps: float) -> tuple[Tally, list[float], list[dict]]:
    """動画を実時間で流す (重い認識は別スレッドで追いつく。実際の使い方と同じ条件)。"""
    tally = Tally(play.truth)
    total, last = [], []
    start = time.perf_counter()
    for i, frame in enumerate(frames):
        wait = start + i / fps - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
        r = engine.process_live(frame)
        total.append(r["timing"]["totalMs"])
        tally.add(r["cards"], i)
        last = r["cards"]
    return tally, total, last


def timed_play(engine, frames, fps: float) -> tuple[Tally, list[float], list[dict], list[float], list[float | None]]:
    """動画を実時間で流し、1 枚の処理時間の中央値と、測定中の PC の混み具合も返す。

    PC がほかの処理で混んでいると処理時間が延びるので、静かになるのを待ってから測り、
    目標 (100 ms) を超えたら 2 回まで測り直す (測った値はすべて返す。扱いは loadcheck.py)。
    """
    medians: list[float] = []
    loads: list[float | None] = []
    for _ in range(ATTEMPTS):
        engine.slow.wait_idle(60)
        wait_quiet()
        engine.reset_tracks()
        with Meter() as meter:
            tally, total, last = play(engine, frames, fps)
        medians.append(round(float(np.median(total)), 1))
        loads.append(meter.others)
        if medians[-1] < 100.0:
            break
    return tally, total, last, medians, loads


@pytest.fixture(autouse=True)
def _truth(truth):
    play.truth = truth


@pytest.fixture(scope="module")
def video(sample_video):
    return load_video(sample_video)


# ---- 仕様の切り替え (実行中に切り替えられること)

def test_specs_can_be_switched_at_runtime(engine):
    keys = {s["key"] for s in engine.available_specs()}
    assert {"classic", "embed", "ocr", "hybrid", "llm", "hybrid-llm"} <= keys
    use(engine, "classic")
    d = engine.describe()
    assert d["spec"]["key"] == "classic" and d["embedIndex"] is None and d["ocr"] is False and d["llm"] is None
    info = use(engine, "hybrid")
    d = engine.describe()
    assert d["spec"]["key"] == "hybrid" and d["embedIndex"]["images"] > 2000 and d["ocr"] is True
    assert info["loadMs"] >= 0
    assert [s["key"] for s in engine.available_specs() if s["active"]] == ["hybrid"]
    use(engine, "classic")
    assert engine.describe()["embedIndex"] is None            # 使わなくなったモデルは手放す


def test_unknown_spec_is_rejected_and_current_spec_is_kept(engine):
    from bscs.pipeline import SpecError

    use(engine, "classic")
    with pytest.raises(SpecError):
        engine.set_spec("no-such-spec")
    assert engine.spec.key == "classic"


# ---- 静止画

def test_classic_still_identifies_all_six_cards(engine, sample_still, truth):
    use(engine, "classic")
    done = threading.Event()
    r = engine.process_still(read_still(sample_still), on_done=done.set)
    assert done.wait(30)
    s = still_summary(r["cards"], truth)
    assert s["detected"] == 6 and s["correctInPosition"] == 6
    assert s["names"] == [t["name"] for t in truth]
    for c in r["cards"]:
        assert c["state"] == "confirmed" and len(c["quad"]) == 4 and c["breakdown"]["layout"]
        assert all(0.0 <= v <= 1.0 for p in c["quad"] for v in p)
    assert set(r["timing"]) >= {"detectMs", "identifyMs", "totalMs"}


def test_hybrid_still_gives_fast_result_then_text_confirmation(engine, sample_still, truth):
    use(engine, "hybrid")
    done = threading.Event()
    updates: dict[int, dict] = {}
    t0 = time.perf_counter()
    r = engine.process_still(read_still(sample_still), on_update=lambda i, c: updates.__setitem__(i, c), on_done=done.set)
    fast_s = time.perf_counter() - t0
    fast = still_summary(r["cards"], truth)
    assert fast["correctInPosition"] == 6, fast                # 速い判定 (色配置 + 埋め込み) だけで 6 枚
    assert r["pending"], "文字の読み取りが予定されていない"
    assert done.wait(120), "文字の読み取りが終わらない"
    assert sorted(updates) == [0, 1, 2, 3, 4, 5]               # 6 枚とも読み取り後の結果が届く
    cards = [updates[i] for i in range(6)]
    final = still_summary(cards, truth)
    assert final["correctInPosition"] == 6, final
    assert any(c["rule"] in ("name", "number") for c in cards)  # 文字が根拠になったカードがある
    assert all("ocr" in c["breakdown"] for c in cards)
    print(f"\nhybrid still: 速い判定 {fast_s * 1000:.0f} ms, 根拠 {final['rules']}")


def test_ocr_spec_reads_names_and_never_misidentifies(engine, sample_still, truth):
    use(engine, "ocr")
    done = threading.Event()
    updates: dict[int, dict] = {}
    r = engine.process_still(read_still(sample_still), on_update=lambda i, c: updates.__setitem__(i, c), on_done=done.set)
    assert done.wait(180)
    cards = list(r["cards"])
    for i, c in updates.items():
        cards[i] = c
    want = {t["cardNo"] for t in truth}
    confirmed = [c["cardNo"] for c in cards if c["state"] == "confirmed"]
    assert len(cards) == 6
    assert set(confirmed) <= want, f"誤認識: {set(confirmed) - want}"
    assert len(confirmed) >= 5, confirmed                       # 実測: 6 枚中 5 枚 (弓魔神は読み違えて UNK)
    assert all(c["cardNo"] == "UNK" and c["name"] == "" for c in cards if c["state"] != "confirmed")


# ---- 動画 (ライブ)

def test_live_unknown_cards_say_why_text_was_not_read(engine, video):
    """ocr 仕様のライブでカードが小さいとき (540x960 の動画): UNK の理由に「解像度不足」と必要な大きさが出る。"""
    frames, _fps = video
    use(engine, "ocr")
    seen = []
    for frame in frames[:12]:
        seen.append([(c["cardNo"], c["reason"]) for c in engine.process_live(frame)["cards"]])
    assert len(seen[-1]) == 6
    for cards in seen[3:]:                  # 追跡が始まって数フレーム後からは、どのフレームの結果にも理由が入っている
        assert all(no == "UNK" and "ocr: 解像度不足" in reason and "< 300px" in reason for no, reason in cards), cards


def test_classic_live_is_correct_and_within_time_target(engine, video, truth):
    frames, fps = video
    use(engine, "classic")
    tally, total, last, medians, loads = timed_play(engine, frames, fps)
    r = tally.to_dict()
    print(f"\nclassic live: {r} / 合計 ms 中央 {medians[-1]:.1f} 95% {np.percentile(total, 95):.1f} "
          f"(測定ごとの中央値 {medians}, ほかの処理の CPU {loads} %)")
    assert r["wrong"] == 0 and r["unknown"] == 0
    assert r["correct"] >= r["overlays"] * 0.98 and r["overlays"] >= len(frames) * 5
    assert r["framesAllSixCorrectInPosition"] >= 100            # 6 枚すべてが位置も含めて正しいフレーム
    assert {c["cardNo"] for c in last if c["state"] == "confirmed"} <= {t["cardNo"] for t in truth}
    settle(medians[-1] < 100.0, f"1 枚の処理時間が目標 (100 ms) を超えた: {medians} ms", loads)


def test_hybrid_live_confirms_with_embedding_and_stays_fast(engine, video, truth):
    frames, fps = video
    use(engine, "hybrid")
    tally, total, _last, medians, loads = timed_play(engine, frames, fps)
    engine.slow.wait_idle(60)
    r = tally.to_dict()
    stats = engine.stats()
    print(f"\nhybrid live: {r} / 合計 ms 中央 {medians[-1]:.1f} 95% {np.percentile(total, 95):.1f} "
          f"(測定ごとの中央値 {medians}, ほかの処理の CPU {loads} %) / 重い認識 {stats['slow']}")
    assert r["wrong"] == 0 and r["unknown"] == 0
    assert r["correct"] >= r["overlays"] * 0.95                 # 残りは埋め込みの結果待ち (確認待ち)
    assert stats["slow"].get("embed", {}).get("count", 0) >= 1  # 埋め込みによる裏取りが実際に走った
    settle(medians[-1] < 100.0, f"1 枚の処理時間が目標 (100 ms) を超えた: {medians} ms", loads)


def test_throughput_exceeds_ten_frames_per_second(engine, video):
    """待たずに次々渡したときの処理能力が、目標の 10 fps を上回ること。"""
    frames, _fps = video
    use(engine, "classic")
    tries: list[float] = []
    loads: list[float | None] = []
    for _ in range(ATTEMPTS):                                    # PC が混んでいるときは 2 回まで測り直す
        wait_quiet()
        engine.reset_tracks()
        with Meter() as meter:
            t0 = time.perf_counter()
            for frame in frames[:60]:
                engine.process_live(frame)
            tries.append(round(60 / (time.perf_counter() - t0), 1))
        loads.append(meter.others)
        if tries[-1] >= 10.0:
            break
    print(f"\nclassic 連続処理: {tries[-1]:.1f} fps (測定ごと {tries}, ほかの処理の CPU {loads} %)")
    settle(tries[-1] >= 10.0, f"連続処理が 10 fps に届かない: {tries}", loads)


# ---- カタログにないカード・カードの差し替え

def scene_with(real_catalog, image_ids: list[str | None], seed: int = 0) -> np.ndarray:
    """机の上にカードを横に並べた画像。None の位置にはカタログにない偽カードを置く。"""
    img = table(seed=seed)
    xs = [200, 520]
    for i, image_id in enumerate(image_ids):
        card = fake_card(seed + i) if image_id is None else real_catalog.load_image(image_id)
        assert card is not None, image_id
        paste_image(img, card, card_corners(xs[i], 480, 230, 3 if i == 0 else -4))
    return img


def test_card_not_in_catalog_is_unknown_in_hybrid(engine, real_catalog):
    use(engine, "hybrid")
    done = threading.Event()
    r = engine.process_still(scene_with(real_catalog, ["BS72-063", None]), on_done=done.set)
    assert done.wait(120)
    assert len(r["cards"]) == 2
    left, right = sorted(r["cards"], key=lambda c: c["quad"][0][0])
    assert (left["state"], left["cardNo"], left["name"]) == ("confirmed", "BS72-063", "弓魔神")
    assert (right["state"], right["cardNo"], right["name"]) == ("unknown", "UNK", "")
    assert right["reason"] and right["candidates"]              # なぜ UNK か・何に似ていたかを残す


def test_replacing_a_card_changes_the_result(engine, real_catalog):
    """同じ場所のカードを別のカードに置き換えたら、前のカードの結果を引きずらない。"""
    use(engine, "classic")
    first = scene_with(real_catalog, ["BS72-063", "BS72-084"])
    second = scene_with(real_catalog, ["26RBS01-116", "BS72-084"])
    now = 1000.0
    for _ in range(8):
        r = engine.process_live(first, now=now)
        now += 0.1
    assert {c["cardNo"] for c in r["cards"]} == {"BS72-063", "BS72-084"}
    seen = []
    for _ in range(12):
        r = engine.process_live(second, now=now)
        now += 0.1
        seen.append(sorted(c["cardNo"] for c in r["cards"]))
    assert seen[-1] == ["26RBS01-116", "BS72-084"], seen
    assert all("BS72-063" not in s for s in seen[8:]), seen     # 0.8 秒後には前のカードを出さない
