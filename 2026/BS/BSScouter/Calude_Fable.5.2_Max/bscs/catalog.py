# 🤖 AI 作成 (Claude Fable 5.2): カードカタログ (番号・名称の辞書と特徴量索引)。実行時はオフラインで動く
"""カタログ (data/catalog) の読み込みと検索。

- cards.json: cardNo → 名称など (tools/build_catalog.py が作る)
- index/<モデル仕様>.npz: 公式画像の特徴量 (python -m bscs index が作る)
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

UNKNOWN_NO = "UNK"

_CARD_NO_RE = re.compile(r"(\d{2}R[A-Z]{2,3}\d{2}|[A-Z]{1,4}\d{0,3})\s*[-‐－—–ー_.·・]\s*([A-Z]{0,3}\s?\d{1,4})")
_NAME_STRIP_RE = re.compile(r"[\s　・･·.,，、。:：;'\"“”‘’`´\-‐－—–~〜～!！?？()（）\[\]［］【】「」『』<>＜＞《》/／\\|｜]+")


_SMALL_KANA = str.maketrans("ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎ", "アイウエオツヤユヨワカケあいうえおつやゆよわ")


@dataclass
class Card:
    no: str
    name: str
    rarity: str = ""
    cost: int | None = None
    colors: list[str] = field(default_factory=list)
    category: str = ""
    system: str = ""
    images: list[str] = field(default_factory=list)
    sets: list[str] = field(default_factory=list)


def normalize_name(text: str) -> str:
    """カード名の照合用の正規化 (全角/半角・空白・記号の揺れをなくす)。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = _NAME_STRIP_RE.sub("", text)
    # 長音と似た記号 (OCR の読み違い) を吸収
    text = text.replace("―", "ー").replace("─", "ー").replace("一", "ー") if _looks_katakana(text) else text
    # 小書きの仮名は OCR が大きい仮名と取り違えやすいので、大きい仮名へ寄せる (フィールド = フイールド)
    return text.translate(_SMALL_KANA).lower()


def fold_voiced(text: str) -> str:
    """濁点・半濁点を取り除く (パ / バ → ハ、ヴ → ウ)。読み取りで取り違えやすいための比較用。"""
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if ch not in "\u3099\u309a")


def _looks_katakana(text: str) -> bool:
    kata = sum(1 for ch in text if "ァ" <= ch <= "ヿ")
    return kata * 2 >= max(len(text), 1)


def normalize_card_no(text: str) -> str:
    """カード番号の表記揺れを直す (空白除去・大文字化・ハイフン統一)。"""
    text = unicodedata.normalize("NFKC", text or "").upper()
    text = re.sub(r"[‐－—–ー_.·・]", "-", text)
    return re.sub(r"\s+", "", text)


def extract_card_numbers(text: str) -> list[str]:
    """文字列からカード番号らしい部分を取り出す (OCR / LLM の出力用)。"""
    text = unicodedata.normalize("NFKC", text or "").upper()
    out = []
    for m in _CARD_NO_RE.finditer(text):
        out.append(f"{m.group(1)}-{re.sub(r'\\s+', '', m.group(2))}")
    return out


def _bigrams(text: str) -> set[str]:
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


class Catalog:
    """cards.json を読み、番号・名称で検索する。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.cards: dict[str, Card] = {}
        self.image_to_no: dict[str, str] = {}
        self.meta: dict = {}
        self._names: list[tuple[str, str, set[str]]] = []  # (正規化名, cardNo, bigram)
        self._bigram_index: dict[str, list[int]] = {}
        self._no_keys: dict[str, str] = {}

    @property
    def cards_path(self) -> Path:
        return self.root / "cards.json"

    @property
    def images_dir(self) -> Path:
        return self.root / "images"

    def load(self) -> "Catalog":
        if not self.cards_path.exists():
            raise FileNotFoundError(f"カタログがありません: {self.cards_path} (tools/build_catalog.py で作成)")
        doc = json.loads(self.cards_path.read_text(encoding="utf-8"))
        self.meta = {k: v for k, v in doc.items() if k != "cards"}
        self.cards.clear()
        self.image_to_no.clear()
        for raw in doc.get("cards", []):
            card = Card(
                no=raw["no"], name=raw.get("name", ""), rarity=raw.get("rarity", ""), cost=raw.get("cost"),
                colors=list(raw.get("colors", [])), category=raw.get("category", ""), system=raw.get("system", ""),
                images=list(raw.get("images", [])), sets=list(raw.get("sets", [])),
            )
            self.cards[card.no] = card
            for image_id in card.images:
                self.image_to_no[image_id] = card.no
        self._build_text_index()
        return self

    def _build_text_index(self) -> None:
        self._names = []
        self._bigram_index = {}
        self._no_keys = {}
        for card in self.cards.values():
            self._no_keys[normalize_card_no(card.no)] = card.no
            norm = normalize_name(card.name)
            if not norm:
                continue
            grams = _bigrams(norm)
            idx = len(self._names)
            self._names.append((norm, card.no, grams))
            for g in grams:
                self._bigram_index.setdefault(g, []).append(idx)

    def __len__(self) -> int:
        return len(self.cards)

    def get(self, no: str) -> Card | None:
        return self.cards.get(no)

    def image_ids(self) -> list[str]:
        return [img for card in self.cards.values() for img in card.images]

    def image_path(self, image_id: str) -> Path:
        return self.images_dir / f"{image_id}.webp"

    def load_image(self, image_id: str, size: tuple[int, int] | None = None) -> np.ndarray | None:
        """公式画像を BGR で読む。透明部分 (角の丸み) は黒で埋める。size=(幅, 高さ) で縮小して返す。"""
        path = self.image_path(image_id)
        if not path.exists():
            return None
        data = np.fromfile(str(path), dtype=np.uint8)
        im = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        if im is None:
            return None
        if size is not None and (im.shape[1], im.shape[0]) != tuple(size):
            im = cv2.resize(im, tuple(size), interpolation=cv2.INTER_AREA)
        if im.ndim == 2:
            return cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
        if im.shape[2] == 4:
            alpha = im[..., 3:4].astype(np.float32) * (1.0 / 255.0)
            return (im[..., :3].astype(np.float32) * alpha).astype(np.uint8)
        return im

    # ---- 文字での検索 (OCR / LLM の出力を番号・名称へ対応づける) ----

    def find_by_no(self, text: str) -> Card | None:
        """カード番号 (表記揺れを許す) でカードを探す。"""
        key = normalize_card_no(text)
        no = self._no_keys.get(key)
        if no:
            return self.cards[no]
        # OCR で起きやすい読み違い (O↔0, I/L↔1, S↔5, B↔8) を番号部分だけ直して再検索
        if "-" in key:
            head, tail = key.rsplit("-", 1)
            fixed_tail = tail.translate(str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}))
            for cand in {f"{head}-{fixed_tail}", f"{head.replace('O', '0')}-{fixed_tail}"}:
                no = self._no_keys.get(cand)
                if no:
                    return self.cards[no]
        return None

    def match_name(self, text: str, limit: int = 5, min_score: float = 0.5) -> list[tuple[Card, float]]:
        """カード名のあいまい検索。スコアは 0〜1 (1 が完全一致)。"""
        norm = normalize_name(text)
        if not norm:
            return []
        grams = _bigrams(norm)
        counts: dict[int, int] = {}
        for g in grams:
            for idx in self._bigram_index.get(g, ()):
                counts[idx] = counts.get(idx, 0) + 1
        scored: list[tuple[float, int]] = []
        for idx, hit in counts.items():
            name, _no, ngrams = self._names[idx]
            dice = 2.0 * hit / (len(grams) + len(ngrams))
            if dice >= min_score * 0.6:
                scored.append((dice, idx))
        scored.sort(reverse=True)
        out: list[tuple[Card, float]] = []
        folded = fold_voiced(norm)
        for dice, idx in scored[:40]:
            name, no, _ = self._names[idx]
            ratio = difflib.SequenceMatcher(None, norm, name, autojunk=False).ratio()
            score = 0.5 * dice + 0.5 * ratio
            if name == norm:
                score = 1.0
            elif score < 0.96:
                # 濁点・半濁点だけが違う場合は、ほぼ一致として扱う (パッファー と バッファー)
                ratio_f = difflib.SequenceMatcher(None, folded, fold_voiced(name), autojunk=False).ratio()
                score = max(score, 0.96 * ratio_f * ratio_f)
            if score >= min_score:
                out.append((self.cards[no], float(score)))
        out.sort(key=lambda t: t[1], reverse=True)
        return out[:limit]


class FeatureIndex:
    """公式画像の特徴量索引。コサイン類似度で近いものを探す。"""

    def __init__(self, feats: np.ndarray, image_ids: list[str], spec_key: str = "", extra: dict | None = None,
                 arrays: dict[str, np.ndarray] | None = None):
        self.feats = np.ascontiguousarray(feats, dtype=np.float32)
        self.image_ids = list(image_ids)
        self.spec_key = spec_key
        self.extra = extra or {}
        self.arrays = arrays or {}      # 射影行列など、索引に付随する配列

    def __len__(self) -> int:
        return len(self.image_ids)

    def search(self, queries: np.ndarray, k: int = 5) -> tuple[np.ndarray, np.ndarray]:
        """(スコア (M, k), 添字 (M, k)) を返す。スコアの降順。"""
        if len(self.image_ids) == 0:
            m = len(queries)
            return np.zeros((m, 0), np.float32), np.zeros((m, 0), np.int64)
        sims = np.asarray(queries, np.float32) @ self.feats.T
        k = min(k, sims.shape[1])
        part = np.argpartition(-sims, k - 1, axis=1)[:, :k]
        part_scores = np.take_along_axis(sims, part, axis=1)
        order = np.argsort(-part_scores, axis=1)
        idx = np.take_along_axis(part, order, axis=1)
        return np.take_along_axis(part_scores, order, axis=1), idx

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.stem + ".part.npz")  # np.savez は .npz で終わる名前にそのまま書く
        np.savez_compressed(tmp, feats=self.feats.astype(np.float16), image_ids=np.array(self.image_ids),
                            spec_key=np.array(self.spec_key), extra=np.array(json.dumps(self.extra)),
                            **{f"arr_{k}": v for k, v in self.arrays.items()})
        tmp.replace(path)

    @staticmethod
    def load(path: Path) -> "FeatureIndex":
        with np.load(path, allow_pickle=False) as z:
            feats = z["feats"].astype(np.float32)
            norms = np.linalg.norm(feats, axis=1, keepdims=True)
            feats = feats / np.maximum(norms, 1e-9)
            extra = json.loads(str(z["extra"])) if "extra" in z.files else {}
            arrays = {k[4:]: z[k].astype(np.float32) for k in z.files if k.startswith("arr_")}
            return FeatureIndex(feats, [str(s) for s in z["image_ids"]], str(z["spec_key"]), extra, arrays)


def index_path(catalog_root: Path, spec_key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", spec_key)
    return Path(catalog_root) / "index" / f"{safe}.npz"
