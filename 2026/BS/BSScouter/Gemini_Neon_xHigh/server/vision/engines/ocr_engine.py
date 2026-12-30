"""Local ONNX OCR recognition engines: Fast Constrained-CTC PP-OCRv4 and Full DBNet RapidOCR."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort
import rapidocr_onnxruntime
from rapidocr_onnxruntime import RapidOCR

from ..bs_parser import lookup_known_title, parse_bs_card_no, select_best_candidate
from ..catalog import CatalogTitleMatch, match_card_by_title  # 🤖 AI 追記 (2026-12-29): 遠景スチル時の日本語タイトルOCR→公式辞書逆引き
from ..detector import WarpedCard
from ..title_ocr import JapaneseTitleExtractor  # 🤖 AI 追記 (2026-12-28): 未登録カード向け日本語タイトル抽出
from .base import CardRecognition, RecognitionEngine


def _extract_footer(card_img: np.ndarray) -> np.ndarray:
    """Extract bottom-right Battle Spirits footer region (y: 91..99.5%, x: 50..98.5%)."""
    h, w = card_img.shape[:2]
    return card_img[int(h * 0.91):int(h * 0.995), int(w * 0.50):int(w * 0.985)]


def _prep_strip(crop: np.ndarray, sharp_k: float = 1.65, pad_x: int = 7) -> np.ndarray:
    """Mild unsharp + compact edge padding so text fills ~80% of 48px CRNN height."""
    if crop.size == 0:
        return np.zeros((24, 96, 3), dtype=np.uint8)
    blur = cv2.GaussianBlur(crop, (0, 0), 0.9)
    sharp = cv2.addWeighted(crop, sharp_k, blur, -(sharp_k - 1.0), 0)
    return cv2.copyMakeBorder(sharp, 2, 2, pad_x, pad_x + 3, cv2.BORDER_REPLICATE)


def _find_white_pill_crop(footer: np.ndarray) -> Optional[np.ndarray]:
    """
    Detect the classic BS white-pill box(es) ([BS72][063], [BS72][CX03], [BS72][084])
    inside the right half of the footer so dark surround borders are cropped away cleanly.
    """
    fh, fw = footer.shape[:2]
    sub = footer[int(fh * 0.28):int(fh * 0.90), int(fw * 0.60):int(fw * 0.95)]
    if sub.shape[0] < 12 or sub.shape[1] < 40:
        return None
    sg = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
    thr = max(140, int(np.percentile(sg, 68)))
    bw = (sg >= thr).astype(np.uint8) * 255
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w >= 20 and 10 <= h <= sub.shape[0] * 0.56 and (x + w) > sub.shape[1] * 0.52:
            boxes.append((x, y, w, h))
    if not boxes:
        return None

    boxes.sort(key=lambda b: b[0] + b[2], reverse=True)
    x0, y0, w0, h0 = boxes[0]
    x1, y1 = x0 + w0, y0 + h0
    for x, y, w, h in boxes[1:]:
        if abs((y + h / 2.0) - ((y0 + y1) / 2.0)) < max(h0, 12) and 0 <= (x0 - (x + w)) <= 12:
            # Skip single-char rarity box [M]/[R] on left once the two main pills are joined
            if (x1 - x0) > sub.shape[1] * 0.45 and w < h * 1.35:
                continue
            x0 = min(x0, x)
            y0 = min(y0, y)
            x1 = max(x1, x + w)
            y1 = max(y1, y + h)

    pill = sub[y0:y1, x0:x1]
    if pill.shape[0] < 10 or pill.shape[1] < 36:
        return None
    return pill


class FastBSOCREngine(RecognitionEngine):
    """
    Ultra-fast local ONNX PP-OCRv4 recognition engine with Constrained BS-Vocabulary CTC decoding.
    Restricts the 6625-class Chinese+English softmax strictly to {blank, 0-9, A-Z, -}, eliminating
    Kanji hallucinations and batching all cards in a frame into a single ONNX Runtime call.
    """

    engine_id = "ocr_fast"
    ALLOWED_CHARS = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-")

    def __init__(
        self,
        onnx_threads: int = 4,
        target_w: int = 224,
        enable_pass2: bool = True,
        read_unregistered_titles: bool = True,  # 🤖 AI 追記 (2026-12-28): 未登録カードのタイトル帯OCR有効化
    ):
        self.onnx_threads = max(1, int(onnx_threads))
        self.target_w = target_w
        self.enable_pass2 = enable_pass2
        self.read_unregistered_titles = read_unregistered_titles
        self._lock = threading.Lock()
        self._sess: Optional[ort.InferenceSession] = None
        self._inp_name: str = ""
        self._ctc_chars: List[str] = []
        self._allowed_ids: List[int] = []
        self._allowed_idx: Optional[np.ndarray] = None
        # 🤖 AI 追記 (2026-12-28): 日本語カード名抽出器 (japan_PP-OCRv4_rec_mobile.onnx)
        self.title_extractor = JapaneseTitleExtractor(onnx_threads=max(2, self.onnx_threads))
        self._model_path = os.path.join(
            os.path.dirname(rapidocr_onnxruntime.__file__),
            "models",
            "ch_PP-OCRv4_rec_infer.onnx",
        )

    def _ensure_loaded(self) -> None:
        if self._sess is not None:
            return
        with self._lock:
            if self._sess is not None:
                return
            so = ort.SessionOptions()
            so.intra_op_num_threads = self.onnx_threads
            so.inter_op_num_threads = 1
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            sess = ort.InferenceSession(self._model_path, sess_options=so, providers=["CPUExecutionProvider"])
            meta = sess.get_modelmeta().custom_metadata_map
            chars = meta["character"].splitlines()
            ctc_chars = ["<blank>"] + chars + [" "]
            allowed_ids = [0] + [i for i, c in enumerate(ctc_chars) if i > 0 and c in self.ALLOWED_CHARS]
            self._sess = sess
            self._inp_name = sess.get_inputs()[0].name
            self._ctc_chars = ctc_chars
            self._allowed_ids = allowed_ids
            self._allowed_idx = np.array(allowed_ids, dtype=np.int64)
            # Warm up once on tiny tensor
            dummy = np.zeros((1, 3, 48, 128), dtype=np.float32)
            sess.run(None, {self._inp_name: dummy})

    def unload(self) -> None:
        with self._lock:
            self._sess = None
        # 🤖 AI 追記 (2026-12-28): タイトルOCRモデルもメモリ解放対象に含める
        self.title_extractor.unload()

    def health(self) -> Dict[str, Any]:
        exists = os.path.exists(self._model_path)
        return {
            "engine_id": self.engine_id,
            "available": exists,
            "loaded": self._sess is not None,
            "model_file": os.path.basename(self._model_path),
            "vocab_size": len(self.ALLOWED_CHARS) + 1,
            "onnx_threads": self.onnx_threads,
            "jp_title_onnx": self.title_extractor.has_jp_onnx,  # 🤖 AI 追記 (2026-12-28)
        }

    def _run_rec_batch(self, crops: List[np.ndarray]) -> List[Tuple[str, float]]:
        if not crops:
            return []
        self._ensure_loaded()
        assert self._sess is not None and self._allowed_idx is not None
        tw = self.target_w
        batch = np.zeros((len(crops), 3, 48, tw), dtype=np.float32)
        for b, img in enumerate(crops):
            h, w = img.shape[:2]
            rw = min(tw, max(8, int(round(48.0 * w / float(max(h, 1))))))
            rs = cv2.resize(img, (rw, 48), interpolation=cv2.INTER_CUBIC)
            arr = ((rs.astype(np.float32) / 255.0) - 0.5) / 0.5
            batch[b, :, :, :rw] = arr.transpose(2, 0, 1)

        probs = self._sess.run(None, {self._inp_name: batch})[0][:, :, self._allowed_idx]
        results: List[Tuple[str, float]] = []
        for b in range(len(crops)):
            p = probs[b]
            best_k = np.argmax(p, axis=1)
            best_p = np.max(p, axis=1)
            chars_out: List[str] = []
            confs: List[float] = []
            prev = -1
            for k, pr in zip(best_k, best_p):
                ki = int(k)
                if ki != 0 and ki != prev:
                    chars_out.append(self._ctc_chars[self._allowed_ids[ki]])
                    confs.append(float(pr))
                prev = ki
            txt = "".join(chars_out)
            conf = float(np.mean(confs)) if confs else 0.0
            results.append((txt, conf))
        return results

    @staticmethod
    def _build_pass1_strips(footer: np.ndarray) -> List[Tuple[str, np.ndarray]]:
        """Build 3 tight horizontal strips covering 26R-SECRET, classic BS72 mid, and 26R/BS72 bottom."""
        fh, fw = footer.shape[:2]
        strips: List[Tuple[str, np.ndarray]] = []
        bands = [
            ("p1_top", (0.24, 0.52, 0.54, 0.94, 1.65)),
            ("p1_mid", (0.42, 0.68, 0.60, 0.92, 1.75)),
            ("p1_bot", (0.56, 0.84, 0.53, 0.94, 1.65)),
        ]
        for tag, (ry0, ry1, rx0, rx1, sk) in bands:
            c = footer[int(fh * ry0):int(fh * ry1), int(fw * rx0):int(fw * rx1)]
            strips.append((tag, _prep_strip(c, sharp_k=sk, pad_x=6)))
        return strips

    @staticmethod
    def _build_pass2_strips(footer_0: np.ndarray, footer_180: np.ndarray) -> List[Tuple[str, int, np.ndarray]]:
        """
        Targeted fallback strips for cards unresolved in Pass 1:
        - Tight right-aligned BS72 band & white-pill detector (handles dark-frame classic cards like BS72-063)
        - 180-deg rotated footer bands (handles cards placed upside-down)
        """
        out: List[Tuple[str, int, np.ndarray]] = []
        fh, fw = footer_0.shape[:2]
        # Tight right-aligned bottom band (classic BS72 on dark cards, skips [M]/[R] icon)
        c_tb = footer_0[int(fh * 0.60):int(fh * 0.82), int(fw * 0.66):int(fw * 0.92)]
        out.append(("p2_bs_bot", 0, _prep_strip(c_tb, sharp_k=1.85, pad_x=8)))

        # 🤖 AI 追記 (2026-12-27): BS61等クラシック装飾枠の最下部(y: 72..92%)にあるカード番号帯を0度/180度で追加
        for tag, (ry0, ry1, rx0, rx1, sk) in [
            ("p2_cls_low_w", (0.72, 0.91, 0.58, 0.89, 1.85)),
            ("p2_cls_low_t", (0.74, 0.92, 0.64, 0.89, 1.90)),
        ]:
            c_low = footer_0[int(fh * ry0):int(fh * ry1), int(fw * rx0):int(fw * rx1)]
            out.append((tag, 0, _prep_strip(c_low, sharp_k=sk, pad_x=8)))
            if c_low.size > 0:
                g = cv2.cvtColor(c_low, cv2.COLOR_BGR2GRAY)
                p2, p98 = np.percentile(g, (2, 98))
                if p98 > p2:
                    gs = np.clip((g.astype(np.float32) - p2) * 255.0 / (p98 - p2), 0, 255).astype(np.uint8)
                    out.append((f"{tag}_str", 0, _prep_strip(cv2.cvtColor(gs, cv2.COLOR_GRAY2BGR), sharp_k=2.0, pad_x=8)))

        # 180-degree rotated card fallback (covers top, mid, bot, and classic bottom border)
        fh2, fw2 = footer_180.shape[:2]
        for tag, (ry0, ry1, rx0, rx1, sk) in [
            ("p2_180_top", (0.24, 0.52, 0.54, 0.94, 1.65)),
            ("p2_180_mid", (0.42, 0.68, 0.60, 0.92, 1.75)),
            ("p2_180_bot", (0.56, 0.84, 0.53, 0.94, 1.65)),
            ("p2_180_cls_low", (0.72, 0.92, 0.60, 0.89, 1.85)),
        ]:
            c180 = footer_180[int(fh2 * ry0):int(fh2 * ry1), int(fw2 * rx0):int(fw2 * rx1)]
            out.append((tag, 180, _prep_strip(c180, sharp_k=sk, pad_x=6)))
        return out

    def recognize_batch(self, cards: List[WarpedCard]) -> List[CardRecognition]:
        if not cards:
            return []
        # Ensure ONNX session is initialized before measuring per-frame inference latency
        self._ensure_loaded()
        t0 = time.perf_counter()

        # Pass 1: single batched ONNX call across all cards!
        pass1_crops: List[np.ndarray] = []
        pass1_meta: List[Tuple[int, str]] = []
        footers_0: List[np.ndarray] = []
        for idx, wc in enumerate(cards):
            f0 = _extract_footer(wc.image)
            footers_0.append(f0)
            for tag, strip in self._build_pass1_strips(f0):
                pass1_crops.append(strip)
                pass1_meta.append((idx, tag))

        p1_raw = self._run_rec_batch(pass1_crops)
        readings_by_card: List[List[Tuple[str, float, str]]] = [[] for _ in cards]
        orient_by_card: List[int] = [0 for _ in cards]

        for (c_idx, tag), (txt, conf) in zip(pass1_meta, p1_raw):
            if txt:
                readings_by_card[c_idx].append((txt, conf, tag))

        parsed_by_card: List[Any] = [select_best_candidate(r) for r in readings_by_card]

        # Pass 2: ONLY for cards not yet confidently parsed in Pass 1 (keeps avg latency < 0.1s/card!)
        if self.enable_pass2:
            unresolved = [
                i for i, p in enumerate(parsed_by_card)
                if p is None or p.parse_score < 0.58
            ]
            if unresolved:
                p2_crops: List[np.ndarray] = []
                p2_meta: List[Tuple[int, str, int]] = []
                for i in unresolved:
                    f180 = _extract_footer(cards[i].image_180)
                    for tag, deg, strip in self._build_pass2_strips(footers_0[i], f180):
                        p2_crops.append(strip)
                        p2_meta.append((i, tag, deg))
                p2_raw = self._run_rec_batch(p2_crops)
                for (c_idx, tag, deg), (txt, conf) in zip(p2_meta, p2_raw):
                    if txt:
                        readings_by_card[c_idx].append((txt, conf, tag))
                        cand = parse_bs_card_no(txt, conf)
                        if cand is not None and deg == 180:
                            orient_by_card[c_idx] = 180
                for i in unresolved:
                    parsed_by_card[i] = select_best_candidate(readings_by_card[i])

        # 🤖 AI 追記 (2026-12-28/29):
        # 1) フッターOCRで識別済みの未登録カードは日本語タイトル帯からカード名を抽出
        # 2) フッターOCRが物理解像度不足/光沢反射で未識別となった高解像度スチルカードは、
        #    0°/180°両向き日本語タイトルOCR＋公式辞書(14,691件)厳格照合で cardNo + 公式カード名を復元
        title_ocr_map: Dict[int, str] = {}
        title_catalog_matches: Dict[int, CatalogTitleMatch] = {}
        if self.read_unregistered_titles:
            # 1) フッター認識済みだが辞書未登録のカード (純粋タイトルOCR)
            reg_need_idx: List[int] = []
            reg_need_imgs: List[np.ndarray] = []
            reg_need_nos: List[Optional[str]] = []
            # 2) フッター未識別の高解像度カード (0°/180°両向きタイトルOCR + 公式辞書厳格照合)
            unres_idx: List[int] = []
            unres_0: List[np.ndarray] = []
            unres_180: List[np.ndarray] = []

            for i, wc in enumerate(cards):
                if not wc.is_high_res:
                    continue
                parsed = parsed_by_card[i]
                if parsed is not None:
                    if not lookup_known_title(parsed.card_no):
                        reg_need_idx.append(i)
                        reg_need_imgs.append(wc.image if orient_by_card[i] == 0 else wc.image_180)
                        reg_need_nos.append(parsed.card_no)
                else:
                    unres_idx.append(i)
                    unres_0.append(wc.image)
                    unres_180.append(wc.image_180)

            if reg_need_idx:
                extracted = self.title_extractor.extract_titles_batch(reg_need_imgs, reg_need_nos)
                for idx_i, (t_name, _t_sc, _t_crop) in zip(reg_need_idx, extracted):
                    if t_name:
                        title_ocr_map[idx_i] = t_name

            if unres_idx:
                # 🤖 AI 修正 (2026-12-29): 0°で公式辞書一致しなかったカード(逆さま配置含む)へ確実に180°走査を適用
                cand_out = self.title_extractor.extract_title_candidates_both_orientations(
                    unres_0, unres_180, match_fn=match_card_by_title
                )
                for idx_i, (best_txt, best_sc, raw_cands) in zip(unres_idx, cand_out):
                    cat_hit = match_card_by_title(raw_cands)
                    if cat_hit is not None:
                        title_catalog_matches[idx_i] = cat_hit
                        orient_by_card[idx_i] = cat_hit.orientation_deg
                    elif best_txt and best_sc >= 0.78:
                        # 🤖 AI 修正 (2026-12-29): UNK時の低信頼ゴミ文字列表示を抑止するため閾値を 0.78 へ厳格化
                        title_ocr_map[idx_i] = best_txt

        total_ms = (time.perf_counter() - t0) * 1000.0
        per_card_ms = total_ms / float(len(cards))

        results: List[CardRecognition] = []
        for i, wc in enumerate(cards):
            parsed = parsed_by_card[i]
            roi_img = footers_0[i] if orient_by_card[i] == 0 else _extract_footer(wc.image_180)
            if parsed is not None:
                # 🤖 AI 修正 (2026-12-28): 既知タイトル優先＋未登録カードは日本語タイトルOCR結果を使用
                resolved_name = lookup_known_title(parsed.card_no) or title_ocr_map.get(i, "")
                results.append(
                    CardRecognition(
                        card_no=parsed.card_no,
                        card_name=resolved_name,
                        confidence=round(parsed.parse_score, 3),
                        engine_id=self.engine_id,
                        engine_short="OCR",
                        infer_ms=round(per_card_ms, 2),
                        raw_text=parsed.raw_text,
                        candidates=readings_by_card[i][:6],
                        orientation_deg=orient_by_card[i],
                        needs_keyframe=False,
                        roi_crop=roi_img,
                        notes=f"format={parsed.format_kind}, exact={parsed.exact_match}",
                    )
                )
            elif i in title_catalog_matches:
                # 🤖 AI 追記 (2026-12-29): 遠景スチル等でフッター文字が6px未満でも日本語タイトルOCR＋公式辞書照合で識別
                cm = title_catalog_matches[i]
                results.append(
                    CardRecognition(
                        card_no=cm.card_no,
                        card_name=cm.card_name,
                        confidence=cm.confidence,
                        engine_id=self.engine_id,
                        engine_short="TIT",
                        infer_ms=round(per_card_ms, 2),
                        raw_text=cm.raw_text,
                        candidates=[(cm.raw_text, cm.similarity, f"title_{cm.orientation_deg}deg")] + readings_by_card[i][:4],
                        orientation_deg=cm.orientation_deg,
                        needs_keyframe=False,
                        roi_crop=roi_img,
                        notes=f"title_catalog_match(sim={cm.similarity},margin={cm.margin},votes={cm.votes})",
                    )
                )
            else:
                best_raw = max(readings_by_card[i], key=lambda x: x[1])[0] if readings_by_card[i] else ""
                results.append(
                    CardRecognition(
                        card_no=None,
                        card_name=title_ocr_map.get(i, ""),  # 🤖 AI 修正 (2026-12-28): UNK時でも抽出できた高信頼カード名を保持
                        confidence=0.0,
                        engine_id=self.engine_id,
                        engine_short="OCR",
                        infer_ms=round(per_card_ms, 2),
                        raw_text=best_raw,
                        candidates=readings_by_card[i][:6],
                        orientation_deg=orient_by_card[i],
                        # 🤖 AI 修正 (2026-12-27): 1080p動画(長辺<950px)で極小フッターOCR失敗時も高解像度キーフレームを自動要求
                        needs_keyframe=(not wc.is_high_res) or (wc.detection.long_side_px < 950.0),
                        roi_crop=roi_img,
                        notes="low_res_card" if not wc.is_high_res else "no_bs_pattern_matched",
                    )
                )
        return results


class FullRapidOCREngine(RecognitionEngine):
    """General-purpose DBNet + PP-OCRv4 engine reading full footer and Japanese card title."""

    engine_id = "ocr_dbnet"

    def __init__(self, onnx_threads: int = 2, read_title: bool = True):
        self.onnx_threads = max(1, int(onnx_threads))
        self.read_title = read_title
        self._lock = threading.Lock()
        self._ocr: Optional[RapidOCR] = None
        # 🤖 AI 追記 (2026-12-28): DBNetモードでも日本語カタカナ/漢字タイトルを正確に抽出
        self._title_extractor = JapaneseTitleExtractor(onnx_threads=self.onnx_threads)

    def _ensure_loaded(self) -> RapidOCR:
        if self._ocr is None:
            with self._lock:
                if self._ocr is None:
                    self._ocr = RapidOCR(
                        use_det=True,
                        use_cls=False,
                        det_limit_side_len=360,
                        det_db_thresh=0.22,
                        det_db_box_thresh=0.30,
                        intra_op_num_threads=self.onnx_threads,
                        inter_op_num_threads=1,
                    )
        return self._ocr

    def unload(self) -> None:
        with self._lock:
            self._ocr = None

    def health(self) -> Dict[str, Any]:
        return {
            "engine_id": self.engine_id,
            "available": True,
            "loaded": self._ocr is not None,
            "onnx_threads": self.onnx_threads,
        }

    def recognize_batch(self, cards: List[WarpedCard]) -> List[CardRecognition]:
        if not cards:
            return []
        ocr = self._ensure_loaded()
        out: List[CardRecognition] = []
        for wc in cards:
            t0 = time.perf_counter()
            f0 = _extract_footer(wc.image)
            res, _ = ocr(f0)
            readings: List[Tuple[str, float, str]] = []
            for item in res or []:
                readings.append((str(item[1]), float(item[2]), "dbnet_footer"))
            parsed = select_best_candidate(readings)
            orient = 0
            roi = f0

            if parsed is None and wc.is_high_res:
                f180 = _extract_footer(wc.image_180)
                res180, _ = ocr(f180)
                for item in res180 or []:
                    readings.append((str(item[1]), float(item[2]), "dbnet_footer_180"))
                parsed = select_best_candidate(readings)
                if parsed is not None:
                    orient = 180
                    roi = f180

            title_text = ""
            if self.read_title and wc.is_high_res:
                src = wc.image if orient == 0 else wc.image_180
                # 🤖 AI 修正 (2026-12-28): 日本語専用PP-OCRv4タイトル抽出を優先使用
                cno_hint = parsed.card_no if parsed is not None else None
                t_res_jp = self._title_extractor.extract_titles_batch([src], [cno_hint])
                if t_res_jp and t_res_jp[0][0]:
                    title_text = t_res_jp[0][0]
                else:
                    h, w = src.shape[:2]
                    title_crop = src[int(h * 0.45):int(h * 0.56), int(w * 0.14):int(w * 0.86)]
                    t_res, _ = ocr(title_crop)
                    if t_res:
                        title_text = " ".join(str(x[1]) for x in t_res if float(x[2]) >= 0.5).strip()

            dt_ms = (time.perf_counter() - t0) * 1000.0
            if parsed is not None:
                out.append(
                    CardRecognition(
                        card_no=parsed.card_no,
                        card_name=title_text or lookup_known_title(parsed.card_no),
                        confidence=round(parsed.parse_score, 3),
                        engine_id=self.engine_id,
                        engine_short="DBN",
                        infer_ms=round(dt_ms, 2),
                        raw_text=parsed.raw_text,
                        candidates=readings[:6],
                        orientation_deg=orient,
                        needs_keyframe=False,
                        roi_crop=roi,
                        notes="dbnet_match",
                    )
                )
            else:
                out.append(
                    CardRecognition(
                        card_no=None,
                        card_name=title_text,
                        confidence=0.0,
                        engine_id=self.engine_id,
                        engine_short="DBN",
                        infer_ms=round(dt_ms, 2),
                        raw_text=readings[0][0] if readings else "",
                        candidates=readings[:6],
                        orientation_deg=orient,
                        needs_keyframe=(not wc.is_high_res),
                        roi_crop=roi,
                        notes="no_bs_pattern_matched",
                    )
                )
        return out
