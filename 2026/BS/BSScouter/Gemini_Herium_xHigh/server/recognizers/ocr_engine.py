from __future__ import annotations

import asyncio
import concurrent.futures
import platform
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..catalog import CardCatalog, extract_card_codes
from .base import BaseRecognizer, RecognitionResult, UNKNOWN_CARD_NO, is_unknown_card_no  # 🤖 UNK定数を利用

_CJK_SPACE_RE = re.compile(r"(?<=[^\x00-\x7f])\s+(?=[^\x00-\x7f])")

# 🤖 未登録カードのタイトル帯からカード名を汎用抽出するノイズ判定キーワード（ハードコード名なし）
_EFFECT_NOISE_TOKENS = (
    "フラッシュ", "メイン", "ターン", "アタック", "ブロック", "ステップ", "コア",
    "ボイド", "トラッシュ", "デッキ", "スピリット", "ネクサス", "ブレイヴ", "マジック",
    "疲労", "破壊", "召喚", "手札", "自分", "相手", "対象", "以下", "以上", "置かれ",
    "置い", "置く", "できる", "する", "とき", "場合", "こと", "シンボル", "コスト",
    "軽減", "効果", "Lv", "LV", "BANDAI", "MADE", "JAPAN", "GREEN", "RED", "WHITE",
    "PURPLE", "YELLOW", "BLUE", "SPIRIT", "MAGIC", "BRAVE", "NEXUS", "SECRET",
)
_TRIM_TITLE_EDGE_RE = re.compile(r"^[\s・･◆◇■□●○★☆※′'\"`「」『』()（）\[\]【】,.:;／/|\\\-ー―〜~]+|[\s・･◆◇■□●○★☆※′'\"`「」『』()（）\[\]【】,.:;／/|\\\-―〜~]+$")
_JP_CHAR_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def _compact_ja(text: str) -> str:
    return _CJK_SPACE_RE.sub("", text).strip()


def extract_title_candidate(primary_lines: List[str], fallback_lines: Optional[List[str]] = None) -> Tuple[str, float]:
    """
    🤖 カタログ未登録カードでもOCRタイトル帯から汎用的にカード名を抽出する。
    特定のカード名ハードコードには依存せず、日本語比率・長さ・効果文ノイズ除外でスコアリングする。
    """
    candidates: List[Tuple[str, float]] = []

    def _score_lines(lines: List[str], is_primary: bool) -> None:
        for idx, raw_ln in enumerate(lines):
            ln = _TRIM_TITLE_EDGE_RE.sub("", _compact_ja(raw_ln))
            # Strip trailing punctuation or OCR artifacts
            if len(ln) < 2 or len(ln) > 22:
                continue
            # Ignore lines that look like effect text or metadata
            noise_hits = sum(1 for tok in _EFFECT_NOISE_TOKENS if tok in ln)
            if noise_hits >= 1 and len(ln) >= 6:
                continue
            if ln in _EFFECT_NOISE_TOKENS:
                continue
            if "。" in ln or "、" in ln:
                continue
            jp_chars = len(_JP_CHAR_RE.findall(ln))
            if jp_chars < 2:
                continue
            jp_ratio = jp_chars / max(1, len(ln))
            if jp_ratio < 0.55:
                continue
            # Katakana + Kanji names score slightly higher than stray hiragana fragments
            kk_chars = len(re.findall(r"[\u30a0-\u30ff\u4e00-\u9fff]", ln))
            kk_ratio = kk_chars / max(1, len(ln))
            if kk_chars < 2:
                continue
            # Position bonus: title tends to be the top readable line in title band
            pos_bonus = 0.16 if (is_primary and idx == 0) else (0.08 if is_primary else 0.0)
            len_bonus = min(0.18, 0.025 * len(ln))
            noise_pen = 0.25 * noise_hits
            score = jp_ratio * 0.40 + kk_ratio * 0.26 + pos_bonus + len_bonus - noise_pen
            candidates.append((ln, round(float(score), 3)))

    _score_lines(primary_lines, True)
    if fallback_lines:
        _score_lines(fallback_lines, False)

    if not candidates:
        return "", 0.0
    candidates.sort(key=lambda x: x[1], reverse=True)
    best_name, best_score = candidates[0]
    if best_score < 0.50:
        return "", 0.0
    return best_name, best_score


def _resolve_from_lines(
    catalog: CardCatalog,
    lines: List[str],
    method: str,
    elapsed_ms: float,
    raw_extra: str = "",
    title_lines: Optional[List[str]] = None,
) -> RecognitionResult:
    joined = " | ".join([ln for ln in lines if ln.strip()])
    if raw_extra:
        joined = f"{joined} | {raw_extra}" if joined else raw_extra

    # 🤖 診断ログ用の候補リストを蓄積
    diag_candidates: List[Dict[str, Any]] = []
    # 🤖 未登録カードでもタイトル帯OCRからカード名候補を汎用抽出
    extracted_title, extracted_score = extract_title_candidate(
        title_lines if title_lines is not None else lines,
        fallback_lines=lines if title_lines is not None else None,
    )
    if extracted_title:
        diag_candidates.append({"type": "title_ocr", "card_name": extracted_title, "score": extracted_score})

    # 1. Direct BS card number regex hit (highest precision)
    codes = extract_card_codes(joined)
    for c_no, c_conf in codes[:4]:
        diag_candidates.append({"type": "code_regex", "card_no": c_no, "score": round(c_conf, 3)})

    if codes:
        best_code, code_conf = codes[0]
        exact = catalog.lookup_code(best_code)
        if exact:
            return RecognitionResult(
                card_no=exact.card_no,
                card_name=exact.name or extracted_title,
                confidence=min(0.98, max(code_conf, 0.90)),
                method=method,
                match_source="ocr_code",
                infer_ms=elapsed_ms,
                ocr_raw=joined[:300],
                metadata={
                    "candidates": diag_candidates,
                    "reason": f"code_regex_exact:{best_code}",
                    "extracted_title": extracted_title,
                },
            )
        fuzzy = catalog.match_code_fuzzy(best_code, min_ratio=0.78)
        if fuzzy:
            entry, ratio = fuzzy
            diag_candidates.append({"type": "code_fuzzy_catalog", "card_no": entry.card_no, "score": round(ratio, 3)})
            return RecognitionResult(
                card_no=entry.card_no,
                card_name=entry.name or extracted_title,
                confidence=min(0.92, ratio * 0.96),
                method=method,
                match_source="ocr_code_fuzzy",
                infer_ms=elapsed_ms,
                ocr_raw=joined[:300],
                metadata={
                    "raw_code": best_code,
                    "fuzzy_ratio": round(ratio, 3),
                    "candidates": diag_candidates,
                    "reason": f"code_fuzzy:{best_code}->{entry.card_no}",
                    "extracted_title": extracted_title,
                },
            )
        # 🤖 カタログ未登録コードでもOCR抽出カード名を付与して返す
        return RecognitionResult(
            card_no=best_code,
            card_name=extracted_title,
            confidence=code_conf,
            method=method,
            match_source="ocr_code",
            infer_ms=elapsed_ms,
            ocr_raw=joined[:300],
            metadata={
                "candidates": diag_candidates,
                "reason": "code_regex_unregistered_catalog",
                "extracted_title": extracted_title,
            },
        )

    # 2. Title match against offline catalog (works cleanly even when tiny corner code is blurred)
    title_hit = catalog.match_title(lines, min_ratio=0.62)
    if title_hit:
        entry, ratio = title_hit
        diag_candidates.append({"type": "title_catalog", "card_no": entry.card_no, "card_name": entry.name, "score": round(ratio, 3)})
        return RecognitionResult(
            card_no=entry.card_no,
            card_name=entry.name,
            confidence=float(np.clip(ratio, 0.50, 0.94)),
            method=method,
            match_source="ocr_title_catalog",
            infer_ms=elapsed_ms,
            ocr_raw=joined[:300],
            metadata={
                "title_score": round(ratio, 3),
                "candidates": diag_candidates,
                "reason": f"title_catalog_match:{entry.name}",
                "extracted_title": extracted_title,
            },
        )

    # 3. Last resort: fuzzy match normalized alphanumeric tokens against known catalog codes
    alnum_tokens = re.findall(r"[A-Z0-9\-]{6,14}", joined.upper().replace(" ", ""))
    for tok in alnum_tokens:
        fuzzy = catalog.match_code_fuzzy(tok, min_ratio=0.74)
        if fuzzy:
            entry, ratio = fuzzy
            diag_candidates.append({"type": "token_fuzzy_catalog", "raw": tok, "card_no": entry.card_no, "score": round(ratio, 3)})
            return RecognitionResult(
                card_no=entry.card_no,
                card_name=entry.name,
                confidence=min(0.84, ratio * 0.92),
                method=method,
                match_source="ocr_code_fuzzy",
                infer_ms=elapsed_ms,
                ocr_raw=joined[:300],
                metadata={
                    "raw_token": tok,
                    "fuzzy_ratio": round(ratio, 3),
                    "candidates": diag_candidates,
                    "reason": f"alnum_token_fuzzy:{tok}->{entry.card_no}",
                    "extracted_title": extracted_title,
                },
            )

    # 🤖 cardNo識別不可でも "UNK" とともにタイトル帯OCRから得たカード名を出力する
    reason = "code_and_catalog_miss_but_title_extracted" if extracted_title else (
        "ocr_empty" if not joined.strip() else "no_code_or_title_match"
    )
    return RecognitionResult(
        card_no=UNKNOWN_CARD_NO,
        card_name=extracted_title,
        confidence=0.0,
        method=method,
        match_source="ocr_title_unregistered" if extracted_title else "none",
        infer_ms=elapsed_ms,
        ocr_raw=joined[:300],
        metadata={
            "candidates": diag_candidates,
            "reason": reason,
            "extracted_title": extracted_title,
        },
    )


class WinOCRRecognizer(BaseRecognizer):
    """
    Native offline Windows Japanese OCR (Windows.Media.Ocr.OcrEngine, lang=ja).
    Zero external model download; fast CPU execution (~15–80 ms on card title band).
    """

    name = "ocr_win"
    display_name = "Windows OCR (ja・オフライン)"
    description = "Windows標準オフライン日本語OCR。モデルDL不要で高速（タイトル帯15–80ms/枚目安）。"

    def __init__(self, catalog: CardCatalog) -> None:
        self.catalog = catalog
        self._engine: Any = None
        self._wocr: Any = None
        self._wimg: Any = None
        self._wstr: Any = None
        self._available = False
        self._error = ""
        self._lock = threading.Lock()
        self._init_engine()

    def _init_engine(self) -> None:
        if platform.system() != "Windows":
            self._error = "Windows platform required"
            return
        try:
            import winrt.windows.globalization as wglob
            import winrt.windows.graphics.imaging as wimg
            import winrt.windows.media.ocr as wocr
            import winrt.windows.storage.streams as wstr

            eng = wocr.OcrEngine.try_create_from_language(wglob.Language("ja"))
            if eng is None:
                eng = wocr.OcrEngine.try_create_from_user_profile_languages()
            if eng is None:
                self._error = "No Japanese OCR language pack available"
                return
            self._wocr = wocr
            self._wimg = wimg
            self._wstr = wstr
            self._engine = eng
            self._available = True
        except Exception as exc:
            self._error = str(exc)

    def _run_ocr_sync(self, img_bgr: np.ndarray) -> List[str]:
        if not self._available or img_bgr is None or img_bgr.size == 0:
            return []

        async def _go() -> List[str]:
            bgra = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2BGRA)
            h, w = bgra.shape[:2]
            writer = self._wstr.DataWriter()
            writer.write_bytes(bgra.tobytes())
            ibuf = writer.detach_buffer()
            sb = self._wimg.SoftwareBitmap.create_copy_from_buffer(
                ibuf,
                self._wimg.BitmapPixelFormat.BGRA8,
                w,
                h,
                self._wimg.BitmapAlphaMode.IGNORE,
            )
            res = await self._engine.recognize_async(sb)
            return [_compact_ja(line.text) for line in res.lines if line.text.strip()]

        with self._lock:
            # Run safely even if caller happens to be on an active asyncio event loop
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(_go())
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(lambda: asyncio.run(_go())).result(timeout=10.0)

    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        t0 = time.perf_counter()
        if not self._available:
            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=0.0,
                method=self.name,
                match_source="none",
                infer_ms=(time.perf_counter() - t0) * 1000.0,
                metadata={"error": self._error, "reason": "win_ocr_unavailable"},
            )

        h, w = crop_bgr.shape[:2]
        # Pass 1: fast title band (covers Spirit/Brave/Magic/Contract Nexus card title region)
        title_band = crop_bgr[int(h * 0.44) : int(h * 0.68), int(w * 0.05) : int(w * 0.95)]
        lines = self._run_ocr_sync(title_band)
        res = _resolve_from_lines(self.catalog, lines, self.name, (time.perf_counter() - t0) * 1000.0, title_lines=lines)
        if res.is_identified and res.confidence >= 0.66:
            return res

        # Pass 2: wider lower-half crop (catches Nexus/Contract title positioned lower + effect hints)
        lower_band = crop_bgr[int(h * 0.50) : int(h * 0.96), int(w * 0.04) : int(w * 0.96)]
        # Keep size moderate for speed
        if max(lower_band.shape[:2]) > 780:
            s = 780.0 / float(max(lower_band.shape[:2]))
            lower_band = cv2.resize(lower_band, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        lines2 = self._run_ocr_sync(lower_band)
        all_lines = lines + lines2
        res2 = _resolve_from_lines(
            self.catalog,
            all_lines,
            self.name,
            (time.perf_counter() - t0) * 1000.0,
            title_lines=lines,  # 🤖 タイトル帯1stパスを優先して未登録カード名を抽出
        )
        if res2.is_identified:
            return res2

        # Pass 3: full upside-down check only when nothing matched (handles 180-deg ambiguity)
        if len("".join(all_lines)) < 12:
            rot180 = cv2.rotate(crop_bgr, cv2.ROTATE_180)
            tb180 = rot180[int(h * 0.44) : int(h * 0.72), int(w * 0.05) : int(w * 0.95)]
            lines180 = self._run_ocr_sync(tb180)
            res180 = _resolve_from_lines(
                self.catalog,
                lines180,
                self.name,
                (time.perf_counter() - t0) * 1000.0,
                title_lines=lines180,
            )
            if res180.is_identified or (res180.card_name and not res2.card_name):
                res180.metadata["flipped_180"] = True
                return res180

        return res2

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": self._available,
            "details": {"language": "ja", "error": self._error},
        }


class RapidOCRRecognizer(BaseRecognizer):
    """
    Cross-platform ONNX Runtime OCR (RapidOCR PP-OCRv4).
    Strong at tiny Latin/digit card numbers on the bottom-right edge (e.g. 26RBS01-116, 26RSD03-002).
    """

    name = "ocr_onnx"
    display_name = "RapidOCR (ONNX・カード番号読取)"
    description = "クロスプラットフォームONNX OCR。カード右下の英数字番号直接読取に強い（CPU 1〜2秒/枚目安）。"

    def __init__(self, catalog: CardCatalog, det_limit_side_len: int = 480) -> None:
        self.catalog = catalog
        self.det_limit_side_len = det_limit_side_len
        self._ocr: Any = None
        self._lock = threading.Lock()
        self._init_error = ""
        self._available = self._check_import()

    def _check_import(self) -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except Exception as exc:
            self._init_error = str(exc)
            return False

    def _ensure_loaded(self) -> Any:
        if self._ocr is None:
            with self._lock:
                if self._ocr is None:
                    from rapidocr_onnxruntime import RapidOCR

                    self._ocr = RapidOCR(det_limit_side_len=self.det_limit_side_len, use_angle_cls=False)
        return self._ocr

    def _run_rapid(self, img_bgr: np.ndarray) -> List[str]:
        if img_bgr is None or img_bgr.size == 0:
            return []
        ocr = self._ensure_loaded()
        with self._lock:
            res, _ = ocr(img_bgr)
        if not res:
            return []
        return [str(item[1]).strip() for item in res if len(item) >= 2 and str(item[1]).strip()]

    def recognize_code_strip(self, crop_bgr: np.ndarray) -> Tuple[List[str], float]:
        t0 = time.perf_counter()
        h, w = crop_bgr.shape[:2]
        # Slim bottom-right strip containing BS card code without excessive upscaling
        strip = crop_bgr[int(h * 0.84) : int(h * 0.99), int(w * 0.40) : int(w * 0.99)]
        if strip.size == 0:
            return [], 0.0
        # Keep strip width bounded for latency
        if strip.shape[1] > 560:
            s = 560.0 / float(strip.shape[1])
            strip = cv2.resize(strip, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        lines = self._run_rapid(strip)
        return lines, (time.perf_counter() - t0) * 1000.0

    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        t0 = time.perf_counter()
        if not self._available:
            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=0.0,
                method=self.name,
                match_source="none",
                infer_ms=(time.perf_counter() - t0) * 1000.0,
                metadata={"error": self._init_error, "reason": "rapid_ocr_unavailable"},
            )
        try:
            code_lines, _ = self.recognize_code_strip(crop_bgr)
            res = _resolve_from_lines(self.catalog, code_lines, self.name, (time.perf_counter() - t0) * 1000.0, title_lines=[])
            if res.is_identified and res.card_name:
                return res

            # 🤖 番号のみ読取時や未登録カードでもタイトル帯からカード名を取得する
            h, w = crop_bgr.shape[:2]
            tband = crop_bgr[int(h * 0.46) : int(h * 0.72), int(w * 0.08) : int(w * 0.92)]
            if max(tband.shape[:2]) > 560:
                s = 560.0 / float(max(tband.shape[:2]))
                tband = cv2.resize(tband, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            title_lines = self._run_rapid(tband)
            res2 = _resolve_from_lines(
                self.catalog,
                code_lines + title_lines,
                self.name,
                (time.perf_counter() - t0) * 1000.0,
                title_lines=title_lines,
            )
            if res.is_identified and is_unknown_card_no(res2.card_no):
                res.card_name = res2.card_name or res.card_name
                res.infer_ms = (time.perf_counter() - t0) * 1000.0
                return res
            return res2
        except Exception as exc:
            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=0.0,
                method=self.name,
                match_source="none",
                infer_ms=(time.perf_counter() - t0) * 1000.0,
                metadata={"error": str(exc), "reason": "rapid_ocr_exception"},
            )

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": self._available,
            "details": {
                "loaded": self._ocr is not None,
                "det_limit_side_len": self.det_limit_side_len,
                "error": self._init_error,
            },
        }
