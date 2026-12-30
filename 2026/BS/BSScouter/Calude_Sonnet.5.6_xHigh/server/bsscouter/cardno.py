# 🤖[AI 生成 (Claude)]
"""BS カード番号の抽出と正規化。

対応する書式の例: BS72-063 / BS72-CX03 / BS60-X01 / 26RBS01-116 / 26RSD03-002 / BSC40-001
OCR / LLM の出力はレアリティ記号の混入、区切りの欠落、字形の近い文字の取り違え
(B↔8, S↔5, 0↔O など) を含むため、位置ごとに許す文字を限定して解釈し、
置換した文字数を減点する。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PREFIXES = ("BSC", "BS", "SD", "CB", "PB", "LM", "CP")
KINDS = ("10TH", "TCP", "TX", "CX", "XX", "SP", "RV", "CP", "X")

# 字形が近く OCR が取り違える文字 (期待する文字 -> 代わりに現れる文字)
_LETTER_CONFUSION = {
    "B": "8R60E3", "S": "5$", "D": "0O", "C": "G", "P": "F", "L": "1I",
    "M": "", "X": "K", "R": "HPKB8", "T": "7", "V": "Y", "H": "",
}
_DIGIT_FIX = str.maketrans({"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "|": "1",
                            "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7", "A": "4"})
_DASHES = "‐‑‒–—―−－ー一~_"

_CANONICAL = re.compile(
    r"^(?:\d{2}R)?(?:%s)\d{2}-(?:(?:%s)\d{2}|\d{3})$" % ("|".join(PREFIXES), "|".join(KINDS))
)


@dataclass(frozen=True)
class CardNo:
    value: str           # 正規化後の番号
    substitutions: int   # 取り違え補正した文字数
    number: int          # 通し番号部分

    def penalty(self) -> float:
        return 0.08 * self.substitutions + (0.15 if self.number > 250 else 0.0)


def is_canonical(text: str) -> bool:
    return bool(_CANONICAL.match(text))


# 利用者の手入力はプロモ等の書式も受け付ける (例: Pnn-nn)
_MANUAL = re.compile(r"^(?:\d{2}R)?[A-Z]{1,4}\d{0,3}-[A-Z0-9]{1,8}$")


def is_manual(text: str) -> bool:
    return bool(_MANUAL.match(text))


def normalize_manual(text: str) -> str | None:
    """手入力の全角・小文字・区切り記号を整える。書式外は None。"""
    value = text.strip().upper()
    for d in _DASHES:
        value = value.replace(d, "-")
    value = "".join(chr(ord(ch) - 0xFEE0) if 0xFF01 <= ord(ch) <= 0xFF5E else ch for ch in value)
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-+", "-", value)
    return value if is_manual(value) else None


def _compact(text: str) -> str:
    text = text.upper()
    for d in _DASHES:
        text = text.replace(d, "-")
    # 全角英数字を半角に寄せる
    text = "".join(chr(ord(ch) - 0xFEE0) if 0xFF01 <= ord(ch) <= 0xFF5E else ch for ch in text)
    return re.sub(r"[^A-Z0-9$|]", "", text)


def _match_letters(s: str, pos: int, word: str) -> int | None:
    """s[pos:] が word に一致するなら置換数、しなければ None。"""
    if pos + len(word) > len(s):
        return None
    subs = 0
    for want, got in zip(word, s[pos:pos + len(word)]):
        if got == want:
            continue
        if got in _LETTER_CONFUSION.get(want, ""):
            subs += 1
        else:
            return None
    return subs


def _digits(s: str, pos: int, n: int) -> tuple[str, int] | None:
    if pos + n > len(s):
        return None
    raw = s[pos:pos + n]
    fixed = raw.translate(_DIGIT_FIX)
    if not fixed.isdigit():
        return None
    return fixed, sum(a != b for a, b in zip(raw, fixed))


def _parse_at(s: str, i: int) -> CardNo | None:
    best: CardNo | None = None
    for prefix in PREFIXES:
        subs = _match_letters(s, i, prefix)
        if subs is None or subs > 2:
            continue
        j = i + len(prefix)
        set_no = _digits(s, j, 2)
        if set_no is None:
            continue
        j += 2
        total = subs + set_no[1]

        # 年度接頭辞 (例: 26R)
        year = ""
        if i >= 3:
            y = _digits(s, i - 3, 2)
            r = _match_letters(s, i - 1, "R")
            if y is not None and r is not None and y[0].startswith("2"):
                year = y[0] + "R"
                total += y[1] + r

        tail = None
        for kind in KINDS:
            ks = _match_letters(s, j, kind)
            if ks is None or ks > 1:
                continue
            num = _digits(s, j + len(kind), 2)
            if num is not None:
                tail = (kind + num[0], int(num[0]), ks + num[1])
                break
        if tail is None:
            num = _digits(s, j, 3)
            if num is not None:
                tail = (num[0], int(num[0]), num[1])
        if tail is None:
            continue
        cand = CardNo(f"{year}{prefix}{set_no[0]}-{tail[0]}", total + tail[2], tail[1])
        if cand.substitutions <= 3 and (best is None or cand.penalty() < best.penalty()):
            best = cand
    return best


def parse(text: str) -> CardNo | None:
    """文字列中から最も確からしいカード番号を 1 つ取り出す。"""
    s = _compact(text)
    best: CardNo | None = None
    for i in range(len(s)):
        cand = _parse_at(s, i)
        if cand is None:
            continue
        if best is None or (cand.penalty(), -len(cand.value)) < (best.penalty(), -len(best.value)):
            best = cand
    return best


class Vote:
    """複数回の読み取りを集計する。"""

    def __init__(self) -> None:
        self._score: dict[str, float] = {}
        self._count: dict[str, int] = {}
        self._clean: dict[str, int] = {}
        self._best: dict[str, float] = {}

    def add(self, text: str, confidence: float) -> CardNo | None:
        cand = parse(text)
        if cand is None:
            return None
        s = max(0.05, confidence - cand.penalty())
        self._score[cand.value] = self._score.get(cand.value, 0.0) + s
        self._count[cand.value] = self._count.get(cand.value, 0) + 1
        self._best[cand.value] = max(s, self._best.get(cand.value, 0.0))
        if cand.substitutions == 0:
            self._clean[cand.value] = self._clean.get(cand.value, 0) + 1
        return cand

    def _merged(self) -> dict[str, tuple[float, int, int, float]]:
        out = {k: (self._score[k], self._count[k], self._clean.get(k, 0), self._best[k]) for k in self._score}
        # 年度接頭辞を読み落とした票は、接頭辞付きの候補へ合算する
        for key in list(out):
            if key in out and key[2:3] == "R":
                short = key[3:]
                if short in out:
                    a, b = out[key], out.pop(short)
                    out[key] = (a[0] + b[0], a[1] + b[1], a[2] + b[2], max(a[3], b[3]))
        return out

    def result(self) -> tuple[str, float, int] | None:
        """(番号, 信頼度 0-1, 一致票数)"""
        merged = self._merged()
        if not merged:
            return None
        key, (score, count, clean, best) = max(merged.items(), key=lambda kv: (kv[1][0], kv[1][2]))
        share = score / sum(v[0] for v in merged.values())
        agreement = {1: 0.65, 2: 0.9}.get(count, 1.0)
        confidence = best * agreement * (0.5 + 0.5 * share) * (1.0 if clean else 0.8)
        return key, round(min(confidence, 0.99), 3), count

    def settled(self) -> bool:
        """置換なしの読み取りが 2 回一致し、優勢なら打ち切ってよい。"""
        merged = self._merged()
        if not merged:
            return False
        score, _, clean, _ = max(merged.values(), key=lambda v: v[0])
        return clean >= 2 and score / sum(v[0] for v in merged.values()) >= 0.6
