# 🤖 AI 作成 (Claude Fable 5.2): 証拠の統合 (判定規則) の単体試験。確定・確認待ち・UNK の境目を確かめる
from __future__ import annotations

import numpy as np
import pytest

from bscs.decide import Reading, Thresholds, decide, name_similarity
from bscs.textmatch import TextMatcher
from conftest import make_catalog
from test_text import CARDS

TH = Thresholds()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    catalog = make_catalog(tmp_path_factory.mktemp("catalog"), CARDS)
    nos = sorted(catalog.cards)
    return catalog, nos, {no: i for i, no in enumerate(nos)}, TextMatcher(catalog)


def vec(env, base: float = 0.2, **scores: float) -> np.ndarray:
    """カードごとの類似度。指定のないカードは base。キーは番号の - を _ にしたもの。"""
    _catalog, nos, index, _tm = env
    v = np.full(len(nos), base, np.float32)
    for key, s in scores.items():
        v[index[key.strip("_").replace("_", "-")]] = s        # 数字で始まる番号は先頭に _ を付けて渡す
    return v


def run(env, **kw) -> Reading:
    catalog, nos, index, _tm = env
    return decide(catalog, nos, index, TH, **kw)


def text(env, *lines: str, source: str = "ocr"):
    return env[3].build([{"text": t, "score": 0.9} for t in lines], source=source)


# ---- 画像だけ

def test_layout_match_above_threshold_is_confirmed(env):
    r = run(env, layout=vec(env, BS72_063=0.70, BS72_084=0.45))
    assert (r.state, r.rule, r.card_no, r.name) == ("confirmed", "image", "BS72-063", "弓魔神")
    assert 0.6 <= r.score <= 1.0 and r.margin == pytest.approx(0.25, abs=1e-5)
    assert r.candidates[0]["cardNo"] == "BS72-063" and r.candidates[0]["image"] == pytest.approx(0.70, abs=1e-3)
    assert r.breakdown["thresholds"] == {"kind": "layout", "accept": TH.layout_accept, "margin": TH.layout_margin}


def test_low_similarity_is_unknown_with_reason(env):
    r = run(env, layout=vec(env, BS72_063=0.50))
    assert (r.state, r.card_no, r.name, r.rule) == ("unknown", "UNK", "", "none")
    assert "類似度不足" in r.reason and "0.50" in r.reason
    assert r.to_dict()["cardNo"] == "UNK"
    assert r.candidates[0]["cardNo"] == "BS72-063"            # 何に似ていたかは残す (原因調査用)


def test_two_similar_candidates_are_unknown(env):
    r = run(env, layout=vec(env, BS72_063=0.66, SD68_001=0.64))
    assert r.state == "unknown" and "2 位との差が小さい" in r.reason


def test_boundaries_of_layout_thresholds(env):
    ok = run(env, layout=vec(env, 0.2, BS72_063=TH.layout_accept + 0.005, BS72_084=TH.layout_accept - TH.layout_margin - 0.005))
    assert ok.state == "confirmed"
    low = run(env, layout=vec(env, 0.2, BS72_063=TH.layout_accept - 0.005))
    assert low.state == "unknown"
    close = run(env, layout=vec(env, 0.2, BS72_063=0.70, BS72_084=0.70 - TH.layout_margin + 0.005))
    assert close.state == "unknown"


def test_embed_only_uses_its_own_thresholds(env):
    assert run(env, embed=vec(env, 0.05, BS72_084=0.36)).card_no == "BS72-084"
    assert run(env, embed=vec(env, 0.05, BS72_084=0.27)).state == "unknown"
    assert run(env, embed=vec(env, 0.05, BS72_084=0.40, BS70_010=0.36)).state == "unknown"


def test_layout_and_embed_are_fused(env):
    # どちらも単独では足りないが、同じカードを指していれば確定
    r = run(env, layout=vec(env, 0.30, BS72_CX03=0.56), embed=vec(env, 0.10, BS72_CX03=0.48))
    assert (r.state, r.card_no) == ("confirmed", "BS72-CX03")
    assert r.breakdown["thresholds"]["kind"] == "layout+embed"
    assert [x["cardNo"] for x in r.breakdown["layout"]][0] == "BS72-CX03"
    # 食い違っていれば UNK
    r = run(env, layout=vec(env, 0.30, BS72_CX03=0.60), embed=vec(env, 0.10, BS72_084=0.50))
    assert r.state == "unknown"


def test_waiting_for_embedding_is_pending_unless_layout_is_strong(env):
    usual = vec(env, BS72_063=0.63, BS72_084=0.50)
    assert run(env, layout=usual).state == "confirmed"
    waiting = run(env, layout=usual, expect_embed=True)
    assert (waiting.state, waiting.card_no) == ("pending", "UNK") and "確認中" in waiting.reason
    strong = run(env, layout=vec(env, BS72_063=0.80, BS72_084=0.50), expect_embed=True)
    assert (strong.state, strong.card_no) == ("confirmed", "BS72-063")
    # 色配置が足りなくても、埋め込みの結果が出るまでは UNK と決めつけない (届いた時点で確定か UNK になる)
    low = vec(env, BS72_063=0.45)
    assert run(env, layout=low, expect_embed=True).state == "pending"
    assert run(env, layout=low).state == "unknown"
    assert run(env, layout=low, embed=vec(env, 0.05, BS72_063=0.60)).state == "confirmed"
    assert run(env, layout=low, embed=vec(env, 0.05, BS72_063=0.20)).state == "unknown"


# ---- 文字 + 画像

def test_number_read_confirms_even_with_weak_image(env):
    r = run(env, layout=vec(env, 0.30, BS72_084=0.42, BS70_010=0.40), text=text(env, "BS72-084"))
    assert (r.state, r.rule, r.card_no) == ("confirmed", "number", "BS72-084")
    assert r.breakdown["agreement"]["number"] is True and r.breakdown["agreement"]["imageRank"] == 1
    assert r.candidates[0]["numberMatch"] is True


def test_number_and_name_together_score_highest(env):
    both = run(env, layout=vec(env, BS72_084=0.7), text=text(env, "キズナフィールド", "BS72-084"))
    only_number = run(env, layout=vec(env, BS72_084=0.7), text=text(env, "BS72-084"))
    assert both.rule == only_number.rule == "number" and both.score > only_number.score


def test_lone_number_without_image_is_accepted_unless_name_disagrees(env):
    assert run(env, text=text(env, "BS72-084")).card_no == "BS72-084"
    # 番号は BS72-084 と読めたが、名前ははっきり別のカード → 番号の読み違いとみなし、名前で決める
    r = run(env, text=text(env, "月光の契約神アルテミス", "BS72-084"))
    assert (r.rule, r.card_no) == ("name", "BS72-CX03")


def test_strong_name_confirms_and_image_picks_among_same_name_cards(env):
    r = run(env, layout=vec(env, 0.30, SD68_001=0.52, BS72_063=0.45), text=text(env, "弓魔神"))
    assert (r.state, r.rule, r.card_no) == ("confirmed", "name", "SD68-001")
    r = run(env, layout=vec(env, 0.30, SD68_001=0.44, BS72_063=0.55), text=text(env, "弓魔神"))
    assert r.card_no == "BS72-063"


def test_name_without_image_reports_ambiguity_between_same_name_cards(env):
    r = run(env, text=text(env, "弓魔神", source="llm"))
    assert r.state == "confirmed" and r.rule == "name" and r.card_no in ("BS72-063", "SD68-001")
    assert set(r.breakdown["ambiguousNames"]) == {"BS72-063", "SD68-001"}
    assert r.breakdown["llm"]["source"] == "llm"


def test_name_that_contradicts_the_image_is_not_accepted(env):
    # 名前は アルテミス と読めたが、そのカードの見た目の類似度がとても低い (別のカードの文字を拾った可能性)
    r = run(env, layout=vec(env, 0.30, BS72_CX03=0.10, BS72_084=0.50), text=text(env, "月光の契約神アルテミス"))
    assert r.state == "unknown"


def test_weak_name_supports_an_image_candidate_but_does_not_decide_alone(env):
    # 2 文字違いの読み取り (一致度 0.68): 単独では決めないが、画像の 1 位と同じなら確定を後押しする
    weak = text(env, "ハンマーグフワ")
    assert run(env, text=weak).state == "unknown"
    r = run(env, layout=vec(env, 0.30, _26RBS01_039=0.50, BS72_084=0.47), text=weak)
    assert (r.state, r.card_no) == ("confirmed", "26RBS01-039")


def test_single_misread_character_still_identifies_a_unique_name(env):
    # 1 文字違い (一致度 0.83) でも、ほかに似た名前がなければ一意に決まる
    r = run(env, text=text(env, "ハンマーグラワ"))
    assert (r.state, r.rule, r.card_no) == ("confirmed", "name", "26RBS01-039")
    assert r.breakdown["agreement"]["nameGap"] >= TH.name_gap


def test_nothing_readable_gives_reason(env):
    assert run(env, text=text(env)).reason == "文字を読み取れない"
    note = env[3].build([], source="llm", note="LLM が応答しない")
    assert run(env, text=note).reason == "LLM が応答しない"
    assert run(env).reason == "証拠なし"


def test_name_similarity():
    assert name_similarity("キズナ・フィールド", "キズナフィールド") == 1.0
    assert 0.8 < name_similarity("ハンマーグラワ", "ハンマーグラウ") < 1.0
    assert name_similarity("", "弓魔神") == 0.0
    assert name_similarity("弓魔神", "ダブルヴォーテックス") < 0.2
