# 🤖 AI 作成 (Claude Fable 5.2): 読み取った文字 (OCR / LLM) をカタログのカードへ対応づける
"""文字の証拠 (カード名・カード番号) からカード候補を作る。

OCR は「S と 5」「B と 8」「O と 0」などを取り違えるので、カード番号は
取り違えやすい文字を同じ文字へ寄せた「照合キー」で比べる。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .catalog import Catalog

# 取り違えやすい文字を代表文字へ寄せる
_CONFUSE = str.maketrans({
    "O": "0", "Q": "0", "D": "0", "U": "0",
    "I": "1", "L": "1", "|": "1", "!": "1", "T": "1",
    "Z": "2", "S": "5", "G": "6", "B": "8",
})
_ALNUM_RE = re.compile(r"[^0-9A-Z]")
# 番号らしい文字列: 英数字が 6 文字以上続き、数字を 3 つ以上含む
_TOKEN_RE = re.compile(r"[0-9A-Z][0-9A-Z\-‐－—–_.·・ ]{4,18}[0-9]")


def confusion_key(text: str) -> str:
    """カード番号の照合キー (記号を除き、取り違えやすい文字を寄せる)。"""
    text = unicodedata.normalize("NFKC", text or "").upper()
    return _ALNUM_RE.sub("", text).translate(_CONFUSE)


@dataclass
class TextEvidence:
    """1 枚のカードから読み取った文字と、そこから得たカード候補。"""

    source: str = "ocr"                       # ocr / llm
    lines: list[dict] = field(default_factory=list)       # [{text, score, h, y}]
    names: dict[str, float] = field(default_factory=dict)  # cardNo → カード名の一致度 (0〜1)
    numbers: dict[str, str] = field(default_factory=dict)  # cardNo → 一致した読み取り文字列
    best_name_text: str = ""
    ms: float = 0.0
    note: str = ""

    def to_dict(self) -> dict:
        top_names = sorted(self.names.items(), key=lambda kv: -kv[1])[:5]
        return {
            "source": self.source,
            "ms": round(self.ms, 1),
            "lines": self.lines[:12],
            "nameMatches": [{"cardNo": no, "score": round(s, 3)} for no, s in top_names],
            "numberMatches": [{"cardNo": no, "text": t} for no, t in list(self.numbers.items())[:5]],
            "bestNameText": self.best_name_text,
            "note": self.note,
        }


class TextMatcher:
    """カタログの番号・名称に対する文字照合。"""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self._keys: dict[str, list[str]] = {}
        for no in catalog.cards:
            self._keys.setdefault(confusion_key(no), []).append(no)
        self._min_key = min((len(k) for k in self._keys), default=6)

    def match_numbers(self, text: str) -> dict[str, str]:
        """文字列に含まれるカード番号を探す。cardNo → 一致した部分文字列。"""
        found: dict[str, str] = {}
        norm = unicodedata.normalize("NFKC", text or "").upper()
        tokens = [m.group(0) for m in _TOKEN_RE.finditer(norm)] or [norm]
        for token in tokens:
            key = confusion_key(token)
            if len(key) < max(5, self._min_key):
                continue
            # 完全一致を優先し、なければ前後に余分な文字が付いた場合 (アイコンの数字など) を部分一致で拾う
            if key in self._keys:
                for no in self._keys[key]:
                    found.setdefault(no, token.strip())
                continue
            best: tuple[int, str] | None = None
            for cand_key in self._keys:
                if len(cand_key) >= 6 and cand_key in key and (best is None or len(cand_key) > best[0]):
                    best = (len(cand_key), cand_key)
            if best is not None:
                for no in self._keys[best[1]]:
                    found.setdefault(no, token.strip())
        return found

    def build(self, lines: list[dict], source: str, ms: float = 0.0, note: str = "") -> TextEvidence:
        """読み取った行の一覧 [{text, score, h, y}] から証拠を作る。"""
        ev = TextEvidence(source=source, lines=lines, ms=ms, note=note)
        best_name = 0.0
        for line in lines:
            text = str(line.get("text", "")).strip()
            if not text:
                continue
            for no, token in self.match_numbers(text).items():
                ev.numbers.setdefault(no, token)
            if len(text) < 2 or text.isascii() and len(text) < 4:
                continue
            for card, score in self.catalog.match_name(text, limit=8, min_score=0.6):
                # 読み取りの確からしさを軽く反映 (低信頼の行は一致度を割り引く)
                conf = float(line.get("score", 1.0))
                value = score * (0.85 + 0.15 * min(max(conf, 0.0), 1.0))
                if value > ev.names.get(card.no, 0.0):
                    ev.names[card.no] = value
                if value > best_name:
                    best_name, ev.best_name_text = value, text
        return ev
