# 🤖 AI 作成 (Claude Fable 5.2): 文字照合の単体試験 (カード名・カード番号の表記揺れと読み違いの吸収)
from __future__ import annotations

import pytest

from bscs.catalog import extract_card_numbers, fold_voiced, normalize_card_no, normalize_name
from bscs.textmatch import TextMatcher, confusion_key
from conftest import make_catalog

CARDS = [
    {"no": "BS72-063", "name": "弓魔神", "images": ["BS72-063"]},
    {"no": "SD68-001", "name": "弓魔神", "images": ["SD68-001"]},                  # 同名の別番号 (再録)
    {"no": "BS72-084", "name": "キズナフィールド", "images": ["BS72-084"]},
    {"no": "BS70-010", "name": "キズナブレイヴ", "images": ["BS70-010"]},
    {"no": "26RSD03-002", "name": "パッファー", "images": ["26RSD03-002"]},
    {"no": "26RBS01-116", "name": "ダブルヴォーテックス", "images": ["26RBS01-116"]},
    {"no": "26RBS01-039", "name": "ハンマーグラウ", "images": ["26RBS01-039"]},
    {"no": "BS72-CX03", "name": "月光の契約神アルテミス", "images": ["BS72-CX03"]},
]


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    return make_catalog(tmp_path_factory.mktemp("catalog"), CARDS)


def test_name_normalization_absorbs_width_spaces_symbols_and_small_kana():
    assert normalize_name("キズナ・フィールド ") == normalize_name("ｷｽﾞﾅフイールド")
    assert normalize_name("月光の契約神　アルテミス") == normalize_name("月光の契約神アルテミス")
    assert normalize_name("ＡＢＣ－１２") == "abc12"
    assert normalize_name("ダブルヴォ一テックス") == normalize_name("ダブルヴォーテックス")     # 長音を漢数字の一と読み違えた場合
    assert normalize_name("一撃必殺") == "一撃必殺"                                            # 漢字の名前の「一」は変えない
    assert normalize_name("") == "" and normalize_name(None) == ""


def test_voiced_marks_are_folded_for_comparison():
    assert fold_voiced("パッファー") == fold_voiced("バッファー") == "ハッファー"
    assert fold_voiced("ヴォーテックス") == "ウォーテックス"
    assert fold_voiced("弓魔神") == "弓魔神"


@pytest.mark.parametrize("text, expected", [
    ("bs72‐063", "BS72-063"), ("ＢＳ７２－０６３", "BS72-063"), (" 26rbs01 - 116 ", "26RBS01-116"), ("BS72・CX03", "BS72-CX03"),
])
def test_card_number_normalization(text, expected):
    assert normalize_card_no(text) == expected


def test_card_numbers_are_extracted_from_surrounding_text():
    assert extract_card_numbers("R BS72-063 ©BNP") == ["BS72-063"]
    assert extract_card_numbers("26RBS01-116") == ["26RBS01-116"]
    assert extract_card_numbers("BS72-CX03 / SD68-001") == ["BS72-CX03", "SD68-001"]
    assert extract_card_numbers("カード名だけ") == []


def test_find_by_number_tolerates_common_misreads(catalog):
    assert catalog.find_by_no("BS72-063").name == "弓魔神"
    assert catalog.find_by_no("bs72－O63").no == "BS72-063"         # 0 を O と読み違い
    assert catalog.find_by_no("BS72-CXO3").no == "BS72-CX03"
    assert catalog.find_by_no("26RSD03-OO2").no == "26RSD03-002"
    assert catalog.find_by_no("BS99-999") is None
    assert catalog.find_by_no("") is None


@pytest.mark.parametrize("read, expected_no, min_score", [
    ("キズナフィールド", "BS72-084", 1.0),
    ("キズナフイールド", "BS72-084", 1.0),            # 小書きの ィ を イ と読み違い
    ("バッファー", "26RSD03-002", 0.9),               # 半濁点を濁点と読み違い
    ("ダブルウォーテックス", "26RBS01-116", 0.9),     # ヴ を ウ と読み違い
    ("ハンマーグラワ", "26RBS01-039", 0.75),          # 1 文字違い
    ("月光の契約神アルテミス", "BS72-CX03", 1.0),
])
def test_name_matching_tolerates_typical_misreads(catalog, read, expected_no, min_score):
    hits = catalog.match_name(read)
    assert hits, read
    card, score = hits[0]
    assert card.no == expected_no
    assert score >= min_score


def test_name_matching_does_not_force_a_match(catalog):
    assert catalog.match_name("まったく関係のない文字列") == []
    assert catalog.match_name("コスト") == []
    assert catalog.match_name("") == []
    # 前半だけ同じ別のカードは、同名扱いにならない程度に低い
    scores = {c.no: s for c, s in catalog.match_name("キズナフィールド", limit=8, min_score=0.3)}
    assert scores["BS72-084"] == 1.0 and scores.get("BS70-010", 0.0) < 0.8


def test_same_name_cards_are_both_returned(catalog):
    hits = catalog.match_name("弓魔神")
    assert {c.no for c, s in hits if s == 1.0} == {"BS72-063", "SD68-001"}


def test_confusion_key_merges_lookalike_characters():
    assert confusion_key("BS72-O63") == confusion_key("8572-063") == confusion_key("bs72・063")
    assert confusion_key("26RSD03-002") == confusion_key("Z6R5DO3-OOZ")
    assert confusion_key("BS72-063") != confusion_key("BS72-064")


def test_number_matching_in_ocr_lines(catalog):
    tm = TextMatcher(catalog)
    assert list(tm.match_numbers("BS72-063")) == ["BS72-063"]
    assert list(tm.match_numbers("R B572-O63 ©")) == ["BS72-063"]              # 読み違い + 前後の余分な文字
    assert list(tm.match_numbers("26R8S01-116")) == ["26RBS01-116"]
    assert list(tm.match_numbers("BS72 - CX03")) == ["BS72-CX03"]
    assert tm.match_numbers("コスト 3 / BP 5000") == {}
    assert tm.match_numbers("BS72-06") == {}                                    # 桁が足りないものは番号としない
    assert tm.match_numbers("") == {}


def test_text_evidence_combines_names_and_numbers(catalog):
    tm = TextMatcher(catalog)
    ev = tm.build([
        {"text": "弓魔神", "score": 0.95},
        {"text": "フラッシュ", "score": 0.9},
        {"text": "BS72-063", "score": 0.7},
        {"text": "R", "score": 0.5},
    ], source="ocr", ms=12.5)
    assert list(ev.numbers) == ["BS72-063"]
    assert set(ev.names) == {"BS72-063", "SD68-001"}                            # 名前だけでは 2 枚に絞れない
    assert ev.names["BS72-063"] > 0.95 and ev.best_name_text == "弓魔神"
    d = ev.to_dict()
    assert d["source"] == "ocr" and d["ms"] == 12.5 and d["numberMatches"][0]["cardNo"] == "BS72-063"
    low = tm.build([{"text": "弓魔神", "score": 0.0}], source="ocr")
    assert 0.8 < low.names["BS72-063"] < ev.names["BS72-063"]                   # 読み取りの信頼度が低い行は割り引く
    empty = tm.build([], source="llm", note="応答なし")
    assert empty.names == {} and empty.numbers == {} and empty.note == "応答なし"


def test_real_catalog_names_and_numbers(real_catalog, truth):
    """実カタログ: 標本の 6 枚が番号・名前のどちらからも引ける。"""
    tm = TextMatcher(real_catalog)
    for card in truth:
        assert real_catalog.find_by_no(card["cardNo"]).name == card["name"]
        assert list(tm.match_numbers(card["cardNo"])) == [card["cardNo"]]
        best, score = real_catalog.match_name(card["name"])[0]
        assert score == 1.0 and best.name == card["name"]
    assert len(real_catalog) > 2000
