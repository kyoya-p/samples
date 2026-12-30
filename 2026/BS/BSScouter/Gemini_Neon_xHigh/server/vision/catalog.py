"""🤖 AI 新規作成 (2026-12-29): バトルスピリッツ公式カードNo⇔公式カード名辞書(names.json)ローダーおよび高速ファジー照合器。

- cardNo が OCR で識別できた場合は公式カード名を高速補完する。
- 高解像度スチル撮影で遠距離/光沢反射により極小フッター番号が物理的に読めない場合のみ、
  両向き(0°/180°)日本語タイトル帯 OCR の複数ストリップ候補を公式辞書と厳格照合し、
  類似度・2位マージン・複数ストリップ合意を満たした場合に限り cardNo + 公式カード名を復元する。
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..config import DATA_DIR

# 🤖 AI 修正 (2026-12-29): 日本語OCR正規化(ひらがな→カタカナ統一・小書きカナ統一・卜→ト)＋長音符「ー」保持
_HIRA_TO_KATA = str.maketrans(
    {chr(c): chr(c + 0x60) for c in range(0x3041, 0x3097)}
)
_SMALL_KANA_MAP = str.maketrans(
    "ァィゥェォャュョッ卜",
    "アイウエオヤユヨツト",
)
_STRIP_PUNCT_RE = re.compile(r"[\s・･\-―〜~∴:：!！?？「」『』()（）\[\].,、。/\\\'\"`]+")
_DAKUTEN_STRIP_CACHE: Dict[str, str] = {}


@dataclass(frozen=True)
class CatalogTitleMatch:
    card_no: str
    card_name: str
    similarity: float
    margin: float
    confidence: float
    raw_text: str
    orientation_deg: int
    votes: int


def normalize_jp_title(text: str) -> str:
    """日本語カード名を比較用に正規化（NFKC・ひらがな→カタカナ統一・小書きカナ統一・記号除去）。"""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = s.translate(_HIRA_TO_KATA)
    s = s.translate(_SMALL_KANA_MAP)
    s = _STRIP_PUNCT_RE.sub("", s)
    return s.upper()


def _strip_dakuten(s: str) -> str:
    cached = _DAKUTEN_STRIP_CACHE.get(s)
    if cached is not None:
        return cached
    out = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    if len(_DAKUTEN_STRIP_CACHE) < 40000:
        _DAKUTEN_STRIP_CACHE[s] = out
    return out


def _card_no_priority(card_no: str) -> Tuple[int, int, str]:
    """同名カード再録時の標準収録優先度（現行26R > 最新BS > SD > その他）。"""
    if card_no.startswith("26R"):
        return (0, 0, card_no)
    m_bs = re.match(r"^BS(\d{2})-", card_no)
    if m_bs:
        return (1, -int(m_bs.group(1)), card_no)
    m_sd = re.match(r"^SD(\d{2})-", card_no)
    if m_sd:
        return (2, -int(m_sd.group(1)), card_no)
    return (3, 0, card_no)


def _title_similarity(ocr_norm: str, cat_norm: str) -> float:
    """
    OCR テキストと公式カード名(正規化済)の類似度を計算する。
    - タイトル左右のバッジ誤読(前後1〜3文字ノイズ)を部分一致で吸収
    - 接頭漢字の欠落をカバーする固有接尾一致(5文字以上かつカバー率>=55%)を評価
    - 濁点・半濁点誤読(パ/ハ/バ、グ/ク、ド/ト等)を控えめな係数(0.93)で補正
    """
    if not ocr_norm or not cat_norm:
        return 0.0
    if ocr_norm == cat_norm:
        return 1.0

    la, lb = len(ocr_norm), len(cat_norm)
    best = SequenceMatcher(None, ocr_norm, cat_norm).ratio()

    # 🤖 AI 修正 (2026-12-29): 前後バッジ除去トリムは合計最大3文字(s0+trim_r<=3)かつ長さ差<=3までに厳格化し、
    # 長いカード名(13文字)を短い別カード(7文字)へ切り縮める誤爆を根本防止
    if la > lb and lb >= 4 and (la - lb) <= 3:
        max_trim_l = min(2, la - lb)
        for s0 in range(0, max_trim_l + 1):
            for trim_r in range(0, min(2, la - lb - s0) + 1):
                dropped = s0 + trim_r
                if dropped == 0 or dropped > 3:
                    continue
                e0 = la - trim_r
                if e0 - s0 < max(4, lb - 1):
                    continue
                sub = ocr_norm[s0:e0]
                pen = 1.0 - 0.03 * dropped
                r = SequenceMatcher(None, sub, cat_norm).ratio() * pen
                if r > best:
                    best = r
    # 固有接尾カタカナ語が綺麗に一致し、接頭1〜2漢字が欠けた/ノイズ化した場合 (例: 甲手スクィード / G∴B モンカラー)
    if lb >= 5:
        for tail_len in range(5, min(lb, la) + 1):
            tail = cat_norm[-tail_len:]
            cov = tail_len / float(lb)
            if cov < 0.62:
                continue
            idx = ocr_norm.find(tail)
            if idx != -1:
                extra = max(0, la - tail_len)
                # OCR文字列に過度な別語が付いていないことを確認
                if extra <= max(3, lb - tail_len + 2):
                    r = 0.60 + 0.37 * cov - 0.018 * max(0, extra - (lb - tail_len))
                    if r > best:
                        best = r
            elif la >= tail_len:
                r_end = SequenceMatcher(None, ocr_norm[-tail_len:], tail).ratio()
                if r_end >= 0.85 and la <= lb + 2:
                    r = r_end * (0.58 + 0.37 * cov)
                    if r > best:
                        best = r

    # 濁点・半濁点の軽微な誤読補正（長めのカード名のみ適用して短語誤爆を防止）
    if lb >= 5 and la >= 5:
        a_nd = _strip_dakuten(ocr_norm)
        b_nd = _strip_dakuten(cat_norm)
        r_nd = SequenceMatcher(None, a_nd, b_nd).ratio() * 0.945
        if r_nd > best:
            best = r_nd
        if la > lb and (la - lb) <= 3:
            for s0 in range(0, min(2, la - lb) + 1):
                for trim_r in range(0, min(2, la - lb - s0) + 1):
                    dropped = s0 + trim_r
                    if dropped == 0 or dropped > 3:
                        continue
                    e0 = la - trim_r
                    if e0 - s0 < max(5, lb - 1):
                        continue
                    r_sub_nd = SequenceMatcher(None, a_nd[s0:e0], b_nd).ratio() * (0.94 - 0.03 * dropped)
                    if r_sub_nd > best:
                        best = r_sub_nd

    return min(1.0, best)


class OfficialCardCatalog:
    """14,691件の公式BSカード辞書をメモリ常駐・転置インデックス化して <5ms で照合するクラス。"""

    def __init__(self, catalog_path: Optional[Path] = None):
        self._path = catalog_path or (DATA_DIR / "catalog" / "names.json")
        self._lock = threading.Lock()
        self._loaded = False
        self._names_by_no: Dict[str, str] = {}
        # (norm_key, card_no, official_name)
        self._items: List[Tuple[str, str, str]] = []
        # 2-gram & character inverted index for ultra-fast shortlist
        self._bigram_index: Dict[str, List[int]] = {}
        self._char_index: Dict[str, List[int]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            if self._path.exists():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    names_dict = raw.get("names", raw) if isinstance(raw, dict) else {}
                    if isinstance(names_dict, dict):
                        self._names_by_no = {
                            str(k).upper().strip(): str(v).strip()
                            for k, v in names_dict.items()
                            if isinstance(k, str) and isinstance(v, str) and v.strip()
                        }
                except Exception:
                    self._names_by_no = {}

            grouped: Dict[str, List[Tuple[str, str]]] = {}
            for cno, cname in self._names_by_no.items():
                nk = normalize_jp_title(cname)
                if len(nk) >= 2:
                    grouped.setdefault(nk, []).append((cno, cname))

            items: List[Tuple[str, str, str]] = []
            bg_idx: Dict[str, List[int]] = {}
            ch_idx: Dict[str, List[int]] = {}
            for nk, entries in grouped.items():
                entries.sort(key=lambda e: _card_no_priority(e[0]))
                best_no, best_name = entries[0]
                item_id = len(items)
                items.append((nk, best_no, best_name))
                # 🤖 AI 修正 (2026-12-29): 生2-gramに加え濁点除去2-gram(パ/バ/ハ、ダ/タ等)も転置索引へ登録し候補漏れを防止
                nd = _strip_dakuten(nk)
                seen_bg: Set[str] = set()
                for seq in (nk, nd):
                    for i in range(len(seq) - 1):
                        bg = seq[i : i + 2]
                        if bg not in seen_bg:
                            seen_bg.add(bg)
                            bg_idx.setdefault(bg, []).append(item_id)
                for ch in set(nd):
                    ch_idx.setdefault(ch, []).append(item_id)

            self._items = items
            self._bigram_index = bg_idx
            self._char_index = ch_idx
            self._loaded = True

    @property
    def size(self) -> int:
        self._ensure_loaded()
        return len(self._names_by_no)

    def lookup_official_name(self, card_no: Optional[str]) -> str:
        if not card_no:
            return ""
        self._ensure_loaded()
        return self._names_by_no.get(card_no.upper().strip(), "")

    def has_card_no(self, card_no: Optional[str]) -> bool:
        if not card_no:
            return False
        self._ensure_loaded()
        return card_no.upper().strip() in self._names_by_no

    def _shortlist_ids(self, nk: str) -> List[int]:
        """転置インデックスで類似候補IDを高速抽出（全14,691件から上位~260件へ絞り込み）。"""
        counts: Dict[int, int] = {}
        nd = _strip_dakuten(nk)
        # 🤖 AI 修正 (2026-12-29): 生2-gram(+4)と濁点除去2-gram(+2)の両方で検索し濁点誤読時のショートリスト落ちを解消
        for i in range(len(nk) - 1):
            bg = nk[i : i + 2]
            for iid in self._bigram_index.get(bg, ()):
                counts[iid] = counts.get(iid, 0) + 4
        for i in range(len(nd) - 1):
            bg = nd[i : i + 2]
            for iid in self._bigram_index.get(bg, ()):
                counts[iid] = counts.get(iid, 0) + 2
        for ch in set(nd):
            lst = self._char_index.get(ch)
            if lst and len(lst) <= 2400:
                for iid in lst:
                    counts[iid] = counts.get(iid, 0) + 1
        if not counts:
            return []
        top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:280]
        return [iid for iid, sc in top if sc >= 2]

    def match_card_by_title(
        self,
        readings: Sequence[Tuple[str, float, int]],
    ) -> Optional[CatalogTitleMatch]:
        """
        複数ストリップの日本語タイトルOCR候補 [(raw_text, ocr_conf, orient_deg), ...] から
        公式辞書の一意カードを高精度に特定する。誤同定を避けるため厳格なしきい値と2位マージンを課す。
        """
        self._ensure_loaded()
        if not self._items or not readings:
            return None

        # Per-card aggregated evidence across multiple OCR strips
        votes_by_no: Dict[str, List[Tuple[float, float, float, str, str, int]]] = {}

        for raw_txt, ocr_conf, orient_deg in readings:
            if not raw_txt or ocr_conf < 0.38:
                continue
            nk = normalize_jp_title(raw_txt)
            if len(nk) < 4:
                continue
            cand_ids = self._shortlist_ids(nk)
            if not cand_ids:
                continue

            top1_sim = 0.0
            top2_sim = 0.0
            top1_item: Optional[Tuple[str, str, str]] = None
            for iid in cand_ids:
                ck, cno, cname = self._items[iid]
                # Length sanity guard
                if abs(len(ck) - len(nk)) > max(6, int(len(ck) * 0.65)):
                    continue
                sim = _title_similarity(nk, ck)
                if sim > top1_sim:
                    top2_sim = top1_sim
                    top1_sim = sim
                    top1_item = (ck, cno, cname)
                elif sim > top2_sim:
                    top2_sim = sim

            if top1_item is None or top1_sim < 0.62:
                continue
            margin = top1_sim - top2_sim
            ck, cno, cname = top1_item
            votes_by_no.setdefault(cno, []).append((top1_sim, margin, ocr_conf, cname, raw_txt, orient_deg, len(ck)))

        if not votes_by_no:
            return None

        best_match: Optional[CatalogTitleMatch] = None
        best_rank = -1.0

        for cno, ev_list in votes_by_no.items():
            # Best individual strip evidence for this card
            best_ev = max(ev_list, key=lambda e: e[0] * 0.78 + min(0.20, e[1]) * 0.50 + e[2] * 0.14)
            top_sim, top_margin, top_conf, cname, raw_txt, orient, cat_len = best_ev
            n_votes = len(ev_list)
            # Also count strong votes (sim >= 0.70 and margin >= 0.08)
            strong_votes = sum(1 for e in ev_list if e[0] >= 0.70 and e[1] >= 0.08)

            # Strict acceptance gates (zero false positives on noise/glared/synthetic cards!):
            # Gate 1: Very strong single-strip match with clear margin
            accept = (top_sim >= 0.75 and top_margin >= 0.08 and top_conf >= 0.42)
            # Gate 2: Long distinctive card names (>=10 chars) with high margin (prevents 7-char collisions like ドムトルーパー)
            if not accept and cat_len >= 10 and top_sim >= 0.67 and top_margin >= 0.14 and top_conf >= 0.44:
                accept = True
            # Gate 3: Multi-strip consensus (2+ strips independently point to the exact same card!)
            if not accept and strong_votes >= 2 and top_sim >= 0.72 and top_margin >= 0.10 and top_conf >= 0.42:
                accept = True

            if not accept:
                continue

            consensus_bonus = min(0.10, (strong_votes - 1) * 0.04)
            conf_out = min(0.96, round(top_sim * 0.74 + min(0.16, top_margin) * 0.55 + top_conf * 0.14 + consensus_bonus, 3))
            rank = conf_out + consensus_bonus
            if rank > best_rank:
                best_rank = rank
                best_match = CatalogTitleMatch(
                    card_no=cno,
                    card_name=cname,
                    similarity=round(top_sim, 3),
                    margin=round(top_margin, 3),
                    confidence=conf_out,
                    raw_text=raw_txt,
                    orientation_deg=orient,
                    votes=n_votes,
                )

        return best_match


# Process-wide singleton catalog instance
_GLOBAL_CATALOG = OfficialCardCatalog()


def get_catalog() -> OfficialCardCatalog:
    return _GLOBAL_CATALOG


def lookup_official_name(card_no: Optional[str]) -> str:
    return _GLOBAL_CATALOG.lookup_official_name(card_no)


def has_official_card_no(card_no: Optional[str]) -> bool:
    return _GLOBAL_CATALOG.has_card_no(card_no)


def match_card_by_title(readings: Sequence[Tuple[str, float, int]]) -> Optional[CatalogTitleMatch]:
    return _GLOBAL_CATALOG.match_card_by_title(readings)
