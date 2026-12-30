# 🤖[AI 生成 (Claude)]
"""登録済みカード画像との照合。

高解像度の 1 枚 (OCR / LLM / 利用者の入力) で番号が確定したカードを登録し、
以後のライブ映像では番号が読めない解像度でも見た目の一致で識別する。
縮小画像の正規化相関で候補を絞り、曖昧な場合のみ ORB 特徴点 + 射影一致で確かめる。
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .cardno import is_canonical, is_manual

STORE_SIZE = (360, 504)  # 保存する登録画像 (幅, 高さ)
_QUERY_MARGINS = (0.02, 0.06, 0.10)
_ENTRY_MARGIN = 0.06


def _unit(v: np.ndarray) -> np.ndarray:
    v = v - v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else v


def descriptor(card: np.ndarray, margin: float) -> tuple[np.ndarray, np.ndarray]:
    h, w = card.shape[:2]
    dx, dy = int(w * margin), int(h * margin)
    inner = card[dy:h - dy, dx:w - dx]
    small = cv2.resize(inner, (32, 44), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    lum = _unit(lab[..., 0].ravel())
    ab = cv2.resize(lab[..., 1:], (16, 22), interpolation=cv2.INTER_AREA)
    # 色味は照明で全体にずれるため、チャンネルごとに平均を引く
    chroma = _unit((ab - ab.reshape(-1, 2).mean(axis=0)).ravel())
    return lum, chroma


def similarity(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> float:
    return float(0.65 * np.dot(a[0], b[0]) + 0.35 * np.dot(a[1], b[1]))


_orb = threading.local()


def _features(card: np.ndarray):
    if not hasattr(_orb, "orb"):
        _orb.orb = cv2.ORB_create(nfeatures=600, scaleFactor=1.2, nlevels=6, fastThreshold=10)
    g = cv2.cvtColor(cv2.resize(card, STORE_SIZE, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    kp, des = _orb.orb.detectAndCompute(g, None)
    pts = np.float32([k.pt for k in kp]) if kp else np.empty((0, 2), np.float32)
    return pts, des


def _inliers(a, b) -> int:
    pts_a, des_a = a
    pts_b, des_b = b
    if des_a is None or des_b is None or len(pts_a) < 8 or len(pts_b) < 8:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(des_a, des_b, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.78 * p[1].distance]
    if len(good) < 8:
        return 0
    src = np.float32([pts_a[m.queryIdx] for m in good])
    dst = np.float32([pts_b[m.trainIdx] for m in good])
    h, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if h is None or mask is None:
        return 0
    # 同じカードなら射影はほぼ恒等に近い
    corners = np.float32([[0, 0], [360, 0], [360, 504], [0, 504]]).reshape(-1, 1, 2)
    moved = cv2.perspectiveTransform(corners, h).reshape(-1, 2)
    if np.abs(moved - corners.reshape(-1, 2)).max() > 90:
        return 0
    return int(mask.sum())


@dataclass
class Entry:
    card_no: str
    path: Path | None
    confirmed: bool
    source: str
    desc: tuple[np.ndarray, np.ndarray]
    feats: tuple


@dataclass
class Match:
    card_no: str
    confidence: float
    orientation: int   # 0 または 180
    confirmed: bool
    method: str        # "corr" / "orb"


class Gallery:
    def __init__(self, root: Path | None, max_refs: int = 6,
                 accept: float = 0.70, margin: float = 0.10) -> None:
        self.root = Path(root) if root else None
        self.max_refs = max_refs
        self.accept = accept
        self.margin = margin
        self._entries: list[Entry] = []
        self._lock = threading.RLock()
        self.version = 0
        if self.root:
            self.root.mkdir(parents=True, exist_ok=True)
            self._load()

    def _load(self) -> None:
        for meta in sorted(self.root.glob("*/*.json")):
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
                img = cv2.imread(str(meta.with_suffix(".png")))
                if img is None or not is_manual(info["card_no"]):
                    continue
                self._entries.append(self._entry(info["card_no"], img, info["confirmed"],
                                                 info["source"], meta.with_suffix(".png")))
            except (OSError, ValueError, KeyError):
                continue

    @staticmethod
    def _entry(card_no, img, confirmed, source, path) -> Entry:
        return Entry(card_no, path, confirmed, source, descriptor(img, _ENTRY_MARGIN), _features(img))

    def __len__(self) -> int:
        return len(self._entries)

    def summary(self) -> list[dict]:
        with self._lock:
            out: dict[str, dict] = {}
            for e in self._entries:
                s = out.setdefault(e.card_no, {"card_no": e.card_no, "refs": 0, "confirmed": False, "sources": set()})
                s["refs"] += 1
                s["confirmed"] |= e.confirmed
                s["sources"].add(e.source)
            return [{**s, "sources": sorted(s["sources"])} for _, s in sorted(out.items())]

    def add(self, card_no: str, card: np.ndarray, *, confirmed: bool, source: str) -> bool:
        """縦向き (上が上) のカード画像を登録する。自動登録は BS の書式だけを受け付ける。"""
        if not (is_manual(card_no) if confirmed else is_canonical(card_no)):
            return False
        img = cv2.resize(card, STORE_SIZE, interpolation=cv2.INTER_AREA)
        with self._lock:
            desc = descriptor(img, _ENTRY_MARGIN)
            if confirmed:  # 同じ見た目を別番号で自動登録した誤りを取り消す
                for e in list(self._entries):
                    if e.card_no != card_no and not e.confirmed and similarity(desc, e.desc) > 0.85:
                        self._drop(e)
            same = [e for e in self._entries if e.card_no == card_no]
            for e in same:
                if similarity(desc, e.desc) > 0.97 and (e.confirmed or not confirmed):
                    return False
            if len(same) >= self.max_refs:
                victim = next((e for e in same if not e.confirmed), None)
                if victim is None:
                    if not confirmed:
                        return False
                    victim = same[0]
                self._drop(victim)
            path = None
            if self.root:
                folder = self.root / re.sub(r"[^A-Za-z0-9-]", "_", card_no)
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"{time.time_ns()}.png"
                cv2.imwrite(str(path), img)
                path.with_suffix(".json").write_text(
                    json.dumps({"card_no": card_no, "confirmed": confirmed, "source": source}), encoding="utf-8")
            self._entries.append(self._entry(card_no, img, confirmed, source, path))
            self.version += 1
            return True

    def _drop(self, entry: Entry) -> None:
        self._entries.remove(entry)
        if entry.path:
            entry.path.unlink(missing_ok=True)
            entry.path.with_suffix(".json").unlink(missing_ok=True)
        self.version += 1

    def remove(self, card_no: str) -> int:
        with self._lock:
            victims = [e for e in self._entries if e.card_no == card_no]
            for e in victims:
                self._drop(e)
            if victims and self.root:
                folder = self.root / re.sub(r"[^A-Za-z0-9-]", "_", card_no)
                if folder.is_dir() and not any(folder.iterdir()):
                    shutil.rmtree(folder, ignore_errors=True)
            return len(victims)

    def scores(self, card: np.ndarray) -> list[tuple[float, int, Entry]]:
        """番号ごとの最高相関 (降順)。"""
        with self._lock:
            entries = list(self._entries)
        if not entries:
            return []
        queries = []
        for angle, img in ((0, card), (180, cv2.rotate(card, cv2.ROTATE_180))):
            small = cv2.resize(img, STORE_SIZE, interpolation=cv2.INTER_AREA)
            queries += [(angle, descriptor(small, m)) for m in _QUERY_MARGINS]
        lum = np.stack([q[1][0] for q in queries])
        chroma = np.stack([q[1][1] for q in queries])
        table = 0.65 * (lum @ np.stack([e.desc[0] for e in entries]).T) \
            + 0.35 * (chroma @ np.stack([e.desc[1] for e in entries]).T)
        best: dict[str, tuple[float, int, Entry]] = {}
        for j, e in enumerate(entries):
            i = int(np.argmax(table[:, j]))
            item = (float(table[i, j]), queries[i][0], e)
            if e.card_no not in best or item[0] > best[e.card_no][0]:
                best[e.card_no] = item
        return sorted(best.values(), key=lambda x: -x[0])

    def match(self, card: np.ndarray) -> Match | None:
        ranked = self.scores(card)
        if not ranked:
            return None
        top, angle, entry = ranked[0]
        second = ranked[1][0] if len(ranked) > 1 else -1.0
        if top >= self.accept and top - second < self.margin:
            # 拮抗した場合、利用者が確認した登録が 1 つだけならそれを採る
            close = [r for r in ranked if top - r[0] < self.margin]
            sure = [r for r in close if r[2].confirmed]
            if len(sure) == 1:
                score, angle, entry = sure[0]
                return Match(entry.card_no, round(min(score, 0.99), 3), angle, True, "corr")
        if top >= self.accept and top - second >= self.margin:
            return Match(entry.card_no, round(min(top, 0.99), 3), angle, entry.confirmed, "corr")
        if top < 0.35:
            return None
        verified = []
        cache: dict[int, tuple] = {}
        for _, a, e in ranked[:3]:
            if a not in cache:
                cache[a] = _features(card if a == 0 else cv2.rotate(card, cv2.ROTATE_180))
            verified.append((_inliers(cache[a], e.feats), a, e))
        verified.sort(key=lambda x: -x[0])
        n, a, e = verified[0]
        runner = verified[1][0] if len(verified) > 1 else 0
        if n >= 18 and n >= runner * 1.6:
            return Match(e.card_no, round(min(0.55 + n / 200, 0.97), 3), a, e.confirmed, "orb")
        return None
