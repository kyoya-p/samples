# 🤖[AI 生成 (Claude)]
import pytest

from bsscouter.cardno import Vote, is_canonical, normalize_manual, parse


@pytest.mark.parametrize("text, expected", [
    ("BS72-063", "BS72-063"),
    ("M BS72 063", "BS72-063"),
    ("BS72・CX03", "BS72-CX03"),
    ("契約X BS72-CX03", "BS72-CX03"),
    ("26RBS01-116", "26RBS01-116"),
    ("26RSD03－002", "26RSD03-002"),
    ("bs60-x01", "BS60-X01"),
    ("BSC40-001", "BSC40-001"),
    ("26RBSO1-116", "26RBS01-116"),   # O と 0
    ("R：8572084", "BS72-084"),        # B/8, S/5
])
def test_parse(text, expected):
    assert parse(text).value == expected


@pytest.mark.parametrize("text", ["", "MADE IN JAPAN", "BANDAI 2026", "Lv1 4000", "+5000", "BS7-1"])
def test_parse_rejects_other_text(text):
    assert parse(text) is None


def test_clean_reading_costs_nothing_and_confusions_are_penalised():
    assert parse("BS72-063").substitutions == 0
    assert parse("8572063").substitutions == 2


def test_canonical():
    assert is_canonical("BS72-063")
    assert is_canonical("26RSD03-002")
    assert not is_canonical("BS72063")
    assert not is_canonical("../BS72-063")


@pytest.mark.parametrize("text, expected", [
    ("bs72-063", "BS72-063"), ("BS72 CX03", "BS72-CX03"), ("ＢＳ７２－０６３", "BS72-063"),
    ("26RSD03-002", "26RSD03-002"), ("P26-01", "P26-01"),
    ("hello", None), ("../BS72-063", None), ("", None),
])
def test_manual_input(text, expected):
    assert normalize_manual(text) == expected


def test_vote_prefers_agreeing_readings():
    vote = Vote()
    vote.add("BS72-084", 0.9)
    vote.add("BS72-034", 0.6)
    vote.add("BS72-084", 0.8)
    number, confidence, count = vote.result()
    assert (number, count) == ("BS72-084", 2)
    assert confidence > 0.5


def test_vote_single_confused_reading_is_weak():
    vote = Vote()
    vote.add("M0572053", 0.6)
    assert vote.result()[1] < 0.5
    assert not vote.settled()


def test_vote_merges_reading_that_lost_year_prefix():
    vote = Vote()
    vote.add("26RBS01-116", 0.9)
    vote.add("BS01-116", 0.9)
    assert vote.result()[0] == "26RBS01-116"
    assert vote.result()[2] == 2
