"""🤖 AI 新規作成 (2026-12-28): 未登録カード向け日本語カード名抽出器 (japan_PP-OCRv4_rec_mobile.onnx + RapidOCR フォールバック)。"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort

from ..config import DATA_DIR


def _is_classic_top_title_card(card_no: Optional[str]) -> bool:
    """BS01..BS67 等の旧枠カードはカード名が上部(コスト右横)にある。"""
    if not card_no:
        return False
    m = re.match(r"^(BS|SD|CB|PB|PC|BSC)(\d{2})-", card_no.upper())
    if not m:
        return False
    pre, num = m.group(1), int(m.group(2))
    if pre == "BS":
        return num <= 67
    if pre == "SD":
        return num <= 65
    if pre == "CB":
        return num <= 29
    if pre == "BSC":
        return num <= 41
    return False


def _clean_title_text(raw: str) -> str:
    """タイトル帯OCR結果から先頭・末尾のゴミ記号を除去しつつ記号(∴・：等)を保持する。"""
    if not raw:
        return ""
    s = raw.strip()
    # 連続空白の正規化
    s = re.sub(r"\s+", " ", s)
    # 端のノイズ文字のみトリム
    s = s.strip("|｜[]()（）「」『』.,、。_=~^`'\"\\/")
    return s.strip()


def _score_title_candidate(text: str, conf: float, tag: str) -> float:
    """日本語カード名らしい候補を高く評価する（効果テキスト長文や1文字ノイズを抑制）。"""
    if not text or conf < 0.42:
        return -1.0
    n = len(text)
    if n < 2 or n > 24:
        return -1.0
    # 効果テキスト特有の句点やコスト説明フレーズは減点
    if "。" in text or "コスト" in text or "トラッシュ" in text or "ステップ" in text or "Lv" in text:
        return conf * 0.25
    # 日本語文字(カナ/漢字)または英字の比率を確認
    jp_or_alpha = sum(
        1
        for ch in text
        if ("\u3040" <= ch <= "\u30ff")
        or ("\u4e00" <= ch <= "\u9fff")
        or ("A" <= ch <= "Z")
        or ("a" <= ch <= "z")
        or ch in ("ー", "・", "∴", "＆", "&", " ")
    )
    ratio = jp_or_alpha / float(n)
    if ratio < 0.60:
        return -1.0
    # ちょうどよい長さ(3..16文字)と高信頼度を加点
    len_bonus = 0.08 if 3 <= n <= 16 else 0.02
    pri_bonus = 0.04 if tag.startswith("pri_") else 0.0
    return conf * 0.85 + ratio * 0.10 + len_bonus + pri_bonus


def _prep_title_variants(crop: np.ndarray, tag: str) -> List[Tuple[str, np.ndarray]]:
    """暗背景白文字と明背景黒文字の両方に対応する前処理バリアントを生成する。"""
    if crop is None or crop.size == 0:
        return []
    out: List[Tuple[str, np.ndarray]] = [(tag, crop)]
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    med = float(np.median(g))
    if med < 120.0:
        p10, p99 = np.percentile(g, (10, 99))
        if p99 - p10 > 20:
            gs = np.clip((g.astype(np.float32) - p10) * 255.0 / (p99 - p10), 0, 255).astype(np.uint8)
        else:
            gs = g
        inv_bgr = cv2.cvtColor(255 - gs, cv2.COLOR_GRAY2BGR)
        out.append((f"{tag}_inv", inv_bgr))
    return out


class JapaneseTitleExtractor:
    """
    🤖 AI 新規作成 (2026-12-28):
    `data/models/japan_PP-OCRv4_rec_mobile.onnx` を用いてバトルスピリッツの
    未登録カード（旧枠上部タイトル / 新枠中央タイトル）から日本語カード名を高速抽出する。
    """

    def __init__(self, onnx_threads: int = 3, target_w: int = 320):  # 🤖 AI 修正 (2026-12-29): 精度と速度の最適バランス target_w=320
        self.onnx_threads = max(1, int(onnx_threads))
        self.target_w = target_w
        self._lock = threading.Lock()
        self._sess: Optional[ort.InferenceSession] = None
        self._inp_name: str = ""
        self._ctc_chars: List[str] = []
        self._model_path = DATA_DIR / "models" / "japan_PP-OCRv4_rec_mobile.onnx"
        self._dict_path = DATA_DIR / "models" / "japan_dict.txt"
        self._fallback_ocr = None

    @property
    def has_jp_onnx(self) -> bool:
        return self._model_path.exists()

    def _ensure_loaded(self) -> bool:
        if self._sess is not None:
            return True
        if not self._model_path.exists():
            return False
        with self._lock:
            if self._sess is not None:
                return True
            so = ort.SessionOptions()
            so.intra_op_num_threads = self.onnx_threads
            so.inter_op_num_threads = 1
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            sess = ort.InferenceSession(str(self._model_path), sess_options=so, providers=["CPUExecutionProvider"])
            meta = sess.get_modelmeta().custom_metadata_map
            if "character" in meta:
                chars = meta["character"].splitlines()
            elif self._dict_path.exists():
                chars = self._dict_path.read_text(encoding="utf-8").splitlines()
            else:
                return False
            self._sess = sess
            self._inp_name = sess.get_inputs()[0].name
            self._ctc_chars = ["<blank>"] + chars + [" "]
            # Warmup once
            dummy = np.zeros((1, 3, 48, 128), dtype=np.float32)
            sess.run(None, {self._inp_name: dummy})
            return True

    def unload(self) -> None:
        with self._lock:
            self._sess = None
            self._fallback_ocr = None

    def _run_batch(self, crops: List[np.ndarray]) -> List[Tuple[str, float]]:
        if not crops:
            return []
        if not self._ensure_loaded():
            return self._run_fallback(crops)
        assert self._sess is not None
        tw = self.target_w
        batch = np.zeros((len(crops), 3, 48, tw), dtype=np.float32)
        for b, img in enumerate(crops):
            h, w = img.shape[:2]
            rw = min(tw, max(8, int(round(48.0 * w / float(max(h, 1))))))
            rs = cv2.resize(img, (rw, 48), interpolation=cv2.INTER_CUBIC)
            arr = ((rs.astype(np.float32) / 255.0) - 0.5) / 0.5
            batch[b, :, :, :rw] = arr.transpose(2, 0, 1)

        probs = self._sess.run(None, {self._inp_name: batch})[0]
        out: List[Tuple[str, float]] = []
        n_chars = len(self._ctc_chars)
        for b in range(len(crops)):
            p = probs[b]
            bk = np.argmax(p, axis=1)
            bp = np.max(p, axis=1)
            chars_out: List[str] = []
            confs: List[float] = []
            prev = -1
            for k, pr in zip(bk, bp):
                ki = int(k)
                if ki != 0 and ki != prev and ki < n_chars:
                    chars_out.append(self._ctc_chars[ki])
                    confs.append(float(pr))
                prev = ki
            txt = _clean_title_text("".join(chars_out))
            conf = float(np.mean(confs)) if confs else 0.0
            out.append((txt, conf))
        return out

    def _run_fallback(self, crops: List[np.ndarray]) -> List[Tuple[str, float]]:
        """日本語ONNX未配置時は同梱RapidOCR(rec-only)へフォールバック。"""
        with self._lock:
            if self._fallback_ocr is None:
                from rapidocr_onnxruntime import RapidOCR

                self._fallback_ocr = RapidOCR(
                    use_det=False,
                    use_cls=False,
                    intra_op_num_threads=2,
                    inter_op_num_threads=1,
                )
        out: List[Tuple[str, float]] = []
        for c in crops:
            res, _ = self._fallback_ocr(c)
            if res and res[0]:
                out.append((_clean_title_text(str(res[0][0])), float(res[0][1])))
            else:
                out.append(("", 0.0))
        return out

    @staticmethod
    def extract_title_crop(card_img: np.ndarray, card_no: Optional[str] = None) -> np.ndarray:
        """診断保存用に代表的なタイトル帯クロップを切り出す。"""
        h, w = card_img.shape[:2]
        if _is_classic_top_title_card(card_no):
            return card_img[int(h * 0.025):int(h * 0.12), int(w * 0.18):int(w * 0.94)]
        return card_img[int(h * 0.43):int(h * 0.62), int(w * 0.12):int(w * 0.88)]

    def extract_titles_batch(
        self,
        card_images: List[np.ndarray],
        card_nos: List[Optional[str]],
    ) -> List[Tuple[str, float, Optional[np.ndarray]]]:
        """
        複数枚の正規化カード画像から日本語カード名を一括バッチ抽出する。
        Returns: [(card_name, score, best_title_crop), ...]
        """
        if not card_images:
            return []

        all_crops: List[np.ndarray] = []
        meta: List[Tuple[int, str, np.ndarray]] = []

        for idx, (card, cno) in enumerate(zip(card_images, card_nos)):
            h, w = card.shape[:2]
            if h < 120 or w < 80:
                continue
            classic_top = _is_classic_top_title_card(cno)
            if classic_top:
                # 🤖 AI 修正 (2026-12-29): BS61等の実機中段タイトル(y=0.558..0.608)と旧枠上部タイトルの両方をバッジ除去して走査
                bands = [
                    ("pri_top1", (0.030, 0.102, 0.22, 0.92)),
                    ("pri_top2", (0.042, 0.118, 0.20, 0.92)),
                    ("pri_mid_cls", (0.558, 0.608, 0.25, 0.74)),
                    ("mid_bs72", (0.486, 0.540, 0.24, 0.76)),
                ]
            else:
                # 🤖 AI 修正 (2026-12-29): 契約創界神(0.440..0.502) + 26R六角帯(0.498..0.560) + マジック/BS中段帯(0.556..0.620, 広めx=0.15..0.85)を全網羅
                bands = [
                    ("pri_mid0", (0.440, 0.502, 0.16, 0.84)),
                    ("pri_mid1", (0.498, 0.560, 0.15, 0.85)),
                    ("pri_mid2", (0.556, 0.620, 0.15, 0.85)),
                    ("pri_mid3", (0.584, 0.638, 0.25, 0.76)),
                    ("top_cls", (0.032, 0.108, 0.21, 0.92)),
                ]
            for tag, (y0, y1, x0, x1) in bands:
                crop = card[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]
                for vtag, vim in _prep_title_variants(crop, tag):
                    all_crops.append(vim)
                    meta.append((idx, vtag, crop))

        raw_res = self._run_batch(all_crops)
        best_by_idx: List[Tuple[str, float, Optional[np.ndarray]]] = [("", 0.0, None) for _ in card_images]

        for (idx, tag, raw_crop), (txt, conf) in zip(meta, raw_res):
            sc = _score_title_candidate(txt, conf, tag)
            if sc > best_by_idx[idx][1]:
                best_by_idx[idx] = (txt, round(sc, 3), raw_crop)

        # フォールバックで代表タイトル帯クロップを補完
        for idx, (name, sc, crop) in enumerate(best_by_idx):
            if crop is None and idx < len(card_images):
                best_by_idx[idx] = (name, sc, self.extract_title_crop(card_images[idx], card_nos[idx]))

        return best_by_idx

    # 🤖 AI 追記 (2026-12-29): 高解像度スチル未識別カード向け 0°/180° 両向き・バッジ除外タイト帯タイトル候補一括抽出
    def extract_title_candidates_both_orientations(
        self,
        cards_0: List[np.ndarray],
        cards_180: List[np.ndarray],
        match_fn=None,
    ) -> List[Tuple[str, float, List[Tuple[str, float, int]]]]:
        """
        0° を先に1バッチ走査し、公式辞書マッチしなかったカード(逆さま配置含む)に対して 180° を追加走査する。
        Returns: [(best_clean_title, best_score, [(raw_text, ocr_conf, orient_deg), ...]), ...]
        """
        n = len(cards_0)
        if n == 0:
            return []

        # 🤖 AI 修正 (2026-12-29): 契約神/マジック帯 + BS26R六角帯x2 + BS58..75中段帯(スリーブ除去有無x3) + BS01..57上部帯を1行タイト帯で網羅
        tight_bands_0 = [
            ("mid_cx", (0.444, 0.498, 0.18, 0.82)),
            ("mid_26r_a", (0.486, 0.538, 0.24, 0.76)),
            ("mid_26r_b", (0.514, 0.566, 0.24, 0.76)),
            ("mid_bs_a", (0.560, 0.614, 0.26, 0.74)),
            ("mid_bs_b", (0.586, 0.640, 0.26, 0.76)),
            ("mid_bs_c", (0.600, 0.648, 0.27, 0.76)),
            ("top_cls", (0.032, 0.098, 0.21, 0.90)),
        ]
        tight_bands_180 = tight_bands_0[:6]

        def _collect(indices: List[int], imgs: List[np.ndarray], orient_deg: int, bands):
            crops: List[np.ndarray] = []
            meta: List[Tuple[int, str, int]] = []
            for idx in indices:
                card = imgs[idx]
                h, w = card.shape[:2]
                if h < 120 or w < 80:
                    continue
                for tag, (y0, y1, x0, x1) in bands:
                    crop = card[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]
                    if crop.size == 0:
                        continue
                    crops.append(crop)
                    meta.append((idx, tag, orient_deg))
                    # 暗背景白文字帯(26R六角帯)のみ反転ストレッチ版を追加
                    if tag in ("mid_26r_a", "mid_26r_b"):
                        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                        if float(np.median(g)) < 120.0:
                            p5, p98 = np.percentile(g, (5, 98))
                            gs = np.clip((g.astype(np.float32) - p5) * 255.0 / max(p98 - p5, 18.0), 0, 255).astype(np.uint8)
                            crops.append(cv2.cvtColor(255 - gs, cv2.COLOR_GRAY2BGR))
                            meta.append((idx, f"{tag}_inv", orient_deg))
            return crops, meta

        all_readings: List[List[Tuple[str, float, int]]] = [[] for _ in range(n)]
        best_clean: List[Tuple[str, float]] = [("", 0.0) for _ in range(n)]

        # Pass A: 0° upright
        c0, m0 = _collect(list(range(n)), cards_0, 0, tight_bands_0)
        for (idx, tag, deg), (txt, conf) in zip(m0, self._run_batch(c0)):
            if txt and len(txt) >= 3 and conf >= 0.36:
                all_readings[idx].append((txt, conf, deg))
                sc = _score_title_candidate(txt, conf, f"pri_{tag}")
                if sc > best_clean[idx][1]:
                    best_clean[idx] = (txt, round(sc, 3))

        # Pass B: 180° ONLY for cards that did NOT match any official card in 0° (catches upside-down cards like ーン山山!)
        # 🤖 AI 修正 (2026-12-29): 逆さまカードのゴミ文字列(conf>=0.5)で180°走査をスキップしてしまう不具合を解消
        if match_fn is not None:
            need_180 = [i for i in range(n) if match_fn(all_readings[i]) is None]
        else:
            need_180 = [
                i for i in range(n)
                if not any(cf >= 0.72 and len(t) >= 5 for t, cf, _d in all_readings[i])
            ]
        if need_180:
            c1, m1 = _collect(need_180, cards_180, 180, tight_bands_180)
            for (idx, tag, deg), (txt, conf) in zip(m1, self._run_batch(c1)):
                if txt and len(txt) >= 3 and conf >= 0.36:
                    all_readings[idx].append((txt, conf, deg))
                    sc = _score_title_candidate(txt, conf, f"pri_{tag}")
                    if sc > best_clean[idx][1]:
                        best_clean[idx] = (txt, round(sc, 3))

        return [(best_clean[i][0], best_clean[i][1], all_readings[i]) for i in range(n)]
