from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import CATALOG_PATH

# Covers classic and modern Battle Spirits card numbering:
# Examples: BS72-063, BS72-CX03, BS72-084, BS63-X01, SD68-001, CB31-012, BSC44-019,
#           PX24-01, PB36-002, PC12-001, LM01-01, 26RBS01-116, 26RBS01-039, 26RSD03-002
_CARD_CODE_PATTERNS = [
    re.compile(r"\b(2[0-9]R(?:BS|SD|CB|EX)\d{2})\s*[-–—―_ ]\s*([A-Z]{0,3}\d{2,3}[A-Z]?)\b"),
    re.compile(r"\b((?:BS|SD|CB|BSC|PX|PB|PC|LM|EX|SJ|CP|RV|TX)\d{2}[A-Z]?)\s*[-–—―_ ]\s*([A-Z]{0,3}\d{2,3}[A-Z]?)\b"),
    # Tight variant with no delimiter (sometimes OCR drops '-')
    re.compile(r"\b(2[0-9]R(?:BS|SD|CB|EX)\d{2})(\d{3})\b"),
    re.compile(r"\b(BS\d{2})(CX\d{2}|X\d{2}|TX\d{2}|\d{3})\b"),
]

_DASH_TRANSLATE = str.maketrans({
    "—": "-",
    "–": "-",
    "―": "-",
    "ー": "-",
    "－": "-",
    "〜": "-",
    "~": "-",
    "‐": "-",
    "‑": "-",
    "_": "-",
})

_NON_KEY_CHARS = re.compile(r"[\s・･!！?？「」『』()（）\[\]【】,:;./／\-ー―]+")


def _clean_code_chars(raw: str) -> str:
    s = raw.upper().translate(_DASH_TRANSLATE)
    s = re.sub(r"[^A-Z0-9\-\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_ocr_digits(token: str) -> str:
    return (
        token.replace("O", "0")
        .replace("Q", "0")
        .replace("D", "0")
        .replace("I", "1")
        .replace("L", "1")
        .replace("S", "5")
        .replace("B", "8")
        .replace("G", "6")
        .replace("Z", "2")
    )


def extract_card_codes(text: str) -> List[Tuple[str, float]]:
    """
    Extract candidate Battle Spirits card numbers from OCR/VLM text.
    Returns list of (normalized_card_no, confidence_heuristic).
    """
    if not text:
        return []
    cleaned = _clean_code_chars(text)
    found: Dict[str, float] = {}

    for pat in _CARD_CODE_PATTERNS:
        for m in pat.finditer(cleaned):
            prefix, suffix = m.group(1), m.group(2)
            # Fix digit confusions inside numeric parts
            code = f"{prefix}-{suffix}"
            found[code] = max(found.get(code, 0.0), 0.92 if "-" in m.group(0) else 0.78)

    # Second pass: tolerant OCR confusion correction for classic BS/26R codes
    tokens = re.findall(r"[A-Z0-9]{2,8}-[A-Z0-9]{2,5}", cleaned.replace(" - ", "-").replace(" -", "-").replace("- ", "-"))
    for tok in tokens:
        if "-" not in tok:
            continue
        p, s = tok.split("-", 1)
        # Try normalizing digits in numeric tail of prefix and suffix (handles stray OCR prefixes like 'TO26R8S01-116')
        p_fix = p.replace("8S", "BS").replace("85", "BS").replace("R8", "RB").replace("O", "0")
        m2 = re.search(r"(2[0-9]R(?:BS|SD|CB|EX)|BS|SD|CB|BSC|PX|PB|PC|LM|EX)([A-Z0-9]{2,3})$", p_fix)
        if not m2:
            m2 = re.search(r"(2[0-9]R(?:BS|SD|CB|EX)|BS|SD|CB|BSC|PX|PB|PC|LM|EX)([A-Z0-9]{2,3})$", p)
        if m2:
            head, num = m2.group(1), normalize_ocr_digits(m2.group(2))
            if re.match(r"^\d{2}[A-Z]?$", num):
                # Keep letter prefix in suffix (e.g., CX03, X01), fix digits after
                ms = re.match(r"^([A-Z]{0,2})([A-Z0-9]{2,3})$", s)
                if ms:
                    s_let, s_num = ms.group(1), normalize_ocr_digits(ms.group(2))
                    if s_let in ("", "X", "CX", "TX", "CP", "RV", "AX", "EX", "PX") and re.match(r"^\d{2,3}$", s_num):
                        cand = f"{head}{num}-{s_let}{s_num}"
                        found[cand] = max(found.get(cand, 0.0), 0.72)

    return sorted(found.items(), key=lambda kv: kv[1], reverse=True)


@dataclass
class CatalogEntry:
    card_no: str
    name: str
    card_type: str = ""
    color: str = ""
    cost: Optional[int] = None
    rarity: str = ""
    aliases: Tuple[str, ...] = ()


class CardCatalog:
    """Offline local Battle Spirits card catalog for code validation and title-to-code lookup."""

    def __init__(self, path: Path = CATALOG_PATH) -> None:
        self.path = path
        self.by_no: Dict[str, CatalogEntry] = {}
        self.by_name_key: Dict[str, CatalogEntry] = {}
        self.load()

    @staticmethod
    def _name_key(name: str) -> str:
        return _NON_KEY_CHARS.sub("", name).lower()

    def load(self) -> None:
        self.by_no.clear()
        self.by_name_key.clear()
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        cards = data.get("cards", []) if isinstance(data, dict) else []
        for item in cards:
            entry = CatalogEntry(
                card_no=str(item["card_no"]).upper(),
                name=str(item["name"]),
                card_type=str(item.get("card_type", "")),
                color=str(item.get("color", "")),
                cost=item.get("cost"),
                rarity=str(item.get("rarity", "")),
                aliases=tuple(str(a) for a in item.get("aliases", [])),
            )
            self.by_no[entry.card_no] = entry
            self.by_name_key[self._name_key(entry.name)] = entry
            for alias in entry.aliases:
                self.by_name_key[self._name_key(alias)] = entry

    def lookup_code(self, code: str) -> Optional[CatalogEntry]:
        return self.by_no.get(code.upper())

    def match_code_fuzzy(self, code: str, min_ratio: float = 0.80) -> Optional[Tuple[CatalogEntry, float]]:
        code_u = code.upper()
        if code_u in self.by_no:
            return self.by_no[code_u], 1.0
        if not self.by_no:
            return None
        best_entry: Optional[CatalogEntry] = None
        best_ratio = 0.0
        for known_no, entry in self.by_no.items():
            ratio = difflib.SequenceMatcher(None, code_u, known_no).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_entry = entry
        if best_entry and best_ratio >= min_ratio:
            return best_entry, best_ratio
        return None

    def match_title(self, ocr_lines: List[str], min_ratio: float = 0.66) -> Optional[Tuple[CatalogEntry, float]]:
        """Match card name/title from OCR text lines against offline catalog using substring & fuzzy ratio."""
        if not ocr_lines or not self.by_name_key:
            return None
        # Build normalized candidate strings from individual lines and concatenated text
        norm_lines = [self._name_key(ln) for ln in ocr_lines if len(self._name_key(ln)) >= 2]
        if not norm_lines:
            return None
        full_norm = "".join(norm_lines)

        best_entry: Optional[CatalogEntry] = None
        best_score = 0.0

        for name_key, entry in self.by_name_key.items():
            if len(name_key) < 2:
                continue
            # Exact substring match inside full OCR text is very strong!
            if name_key in full_norm:
                # Longer names give higher confidence
                sc = min(0.95, 0.78 + 0.025 * len(name_key))
                if sc > best_score:
                    best_score = sc
                    best_entry = entry
                continue
            # Fuzzy match against each line (especially good for katakana title lines)
            for ln in norm_lines:
                if abs(len(ln) - len(name_key)) > max(4, len(name_key)):
                    continue
                ratio = difflib.SequenceMatcher(None, ln, name_key).ratio()
                if ratio > best_score:
                    best_score = ratio
                    best_entry = entry

        if best_entry and best_score >= min_ratio:
            return best_entry, min(0.95, best_score)
        return None

    def upsert_entry(self, card_no: str, name: str = "") -> CatalogEntry:
        code_u = card_no.upper()
        existing = self.by_no.get(code_u)
        if existing:
            if name and not existing.name:
                existing = CatalogEntry(
                    card_no=existing.card_no,
                    name=name,
                    card_type=existing.card_type,
                    color=existing.color,
                    cost=existing.cost,
                    rarity=existing.rarity,
                    aliases=existing.aliases,
                )
                self.by_no[code_u] = existing
                self.by_name_key[self._name_key(name)] = existing
            return existing
        entry = CatalogEntry(card_no=code_u, name=name)
        self.by_no[code_u] = entry
        if name:
            self.by_name_key[self._name_key(name)] = entry
        return entry
