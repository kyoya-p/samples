# 🤖 AI生成 (Claude Opus 5.6): カードNo印字の OCR (PP-OCR ONNX) と No 表記の正規化
from __future__ import annotations

import logging
import re
import threading
import time

import cv2
import numpy as np

from .detect import crop_quad, quad_dims

# 印字が約20pxと小さく B/8, S/5, O/0 等を取り違えるため、同じ見た目の文字を同じ記号へ
# 畳んだうえで「実在する収録弾コード + 番号」だけを拾う。
_FOLD = str.maketrans("BSOQDILZG", "850001126")
_LETTER = str.maketrans("0O58", "OOSB")
_KINDS = ("CX", "CP", "RV", "AX", "XX", "TX", "TCP", "XV", "X", "A", "")      # 番号部の接頭辞


def _codes(set_codes):
    key = id(set_codes), len(set_codes)
    if _codes.cache[0] != key:
        m: dict[str, str] = {}
        for c in sorted(set_codes, key=lambda c: (len(c), c)):
            m.setdefault(c.translate(_FOLD), c)
        _codes.cache = (key, sorted(m.items(), key=lambda kv: -len(kv[0])))
    return _codes.cache[1]


_codes.cache = (None, [])


def parse_numbers(text: str, set_codes: set[str]) -> list[tuple[str, float]]:
    """文字列 -> [(カードNo, 補正の少なさ 0..1)] (最良の1件)。

    行ごとに調べ、考えられる読み方を全部挙げてから、補正が最も少ないものを採る。
    収録弾コードの一覧が無い時は厳密一致のみ。
    """
    found: list[tuple[float, int, str]] = []
    for line in re.split(r"[\r\n]+", text.upper()):
        t = re.sub(r"[^0-9A-Z]", "", line)
        t = re.sub(r"2[6G][R8BAPK](?=[B8][S5]0)", "26R", t)   # 26RBS の R は 8 と読まれやすい
        if set_codes:
            found += _readings(t, set_codes)
        elif m := re.search(r"((?:\d{2}R)?[A-Z]{2,4}\d{2})([A-Z]{0,3}\d{2,3})$", t):
            found.append((1.0, len(m[0]), f"{m[1]}-{m[2]}"))
    if not found and set_codes:                    # 「BS72 / CX03」のように途中で改行された場合
        rows = [re.sub(r"[^0-9A-Z]", "", x) for x in re.split(r"[\r\n]+", text.upper())]
        found = [(s, n, no) for a, b in zip(rows, rows[1:]) if a in set_codes for s, n, no in _readings(a + b, set_codes) if s == 1.0]
    if not found:
        return []
    same, _, no = max(found)
    return [(no, round(same, 3))]


def _readings(t: str, set_codes: set[str]):
    f = t.translate(_FOLD)
    for fc, code0 in _codes(set_codes):
        i = f.find(fc)
        while i >= 0:
            code, raw = code0, t[i + len(fc):]
            if not code.startswith("26R") and re.search(r"(?<!20)2[6G].?$", t[max(0, i - 5):i]):
                code = "26R" + code                      # 直前が 26? なら 2026年版の番号。旧弾 (SD03 等) と取り違えない
            for kind in _KINDS if code in set_codes else ():
                body = raw[len(kind):]
                n = 3 if kind in ("", "RV", "TCP") else 2
                digits = body[:n].translate(_FOLD)
                if (raw[:len(kind)].translate(_FOLD) != kind.translate(_FOLD) or len(digits) < n or not digits.isdigit()
                        or body[n:n + 1].isdigit()):
                    continue
                got = t[i:i + len(fc)] + raw[:len(kind)] + body[:n]
                want = (code + kind + digits)[-len(got):]
                yield sum(a == b for a, b in zip(got, want)) / len(want), len(code), f"{code}-{kind}{digits}"
                break
            i = f.find(fc, i + 1)


def sharpen(x: np.ndarray) -> np.ndarray:
    return np.clip(x.astype(np.float32) * 2 - cv2.GaussianBlur(x, (0, 0), 3).astype(np.float32), 0, 255).astype(np.uint8)


def _stretch(x: np.ndarray) -> np.ndarray:
    """🤖 AI 追記 (2026-12-28): 薄色装飾枠の低コントラスト印字向けパーセンタイルコントラスト伸長。"""
    g = cv2.cvtColor(x, cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(g, (2, 98))
    if hi <= lo:
        return x
    s = np.clip((g.astype(np.float32) - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)
    return cv2.cvtColor(s, cv2.COLOR_GRAY2BGR)


def warp_box(img: np.ndarray, quad: np.ndarray, box, dy=0.0, W=1160, H=1680) -> np.ndarray:
    """カード全体を W x H とした時の box (相対座標) 部分だけを正面化する。"""
    x0, y0, x1, y1 = box[0] * W, (box[1] + dy) * H, box[2] * W, (box[3] + dy) * H
    M = cv2.getPerspectiveTransform(quad.astype(np.float32), np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
    T = np.float64([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]])
    return cv2.warpPerspective(img, T @ M, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


# 正面化したカード上での No 印字位置 (新旧デザイン共通 + 🤖 AI 追記: BS61等クラシック最下部枠用)
NO_BOX = (0.765, 0.951, 0.96, 0.984)
NO_BOX_CLASSIC = (0.772, 0.958, 0.948, 0.992)
# 🤖 AI 追記 (2026-12-28/30): カード名欄 (中段帯 + 旧枠上段帯)
TITLE_BOX = (0.14, 0.48, 0.84, 0.63)
TITLE_BOX_WIDE = (0.08, 0.44, 0.92, 0.65)
TITLE_BOX_TOP = (0.14, 0.02, 0.92, 0.15)


class OcrReader:
    """検出+認識 (カタログ不要) と、位置が既知の時の認識のみ、の2経路を持つ。"""

    def __init__(self, cfg: dict):
        from rapidocr import RapidOCR
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        p = {"Global.use_cls": False, "Global.log_level": "error", "Global.text_score": 0.3,
             "EngineConfig.onnxruntime.intra_op_num_threads": int(cfg.get("threads", 2)),
             "EngineConfig.onnxruntime.inter_op_num_threads": 1,
             "Det.limit_side_len": int(cfg.get("det_side", 320)), "Det.limit_type": "min"}
        if cfg.get("rec_model"):
            p["Rec.model_path"] = cfg["rec_model"]
        if cfg.get("det_model"):
            p["Det.model_path"] = cfg["det_model"]
        self.eng = RapidOCR(params=p)
        self.lock = threading.Lock()
        # 🤖 AI 修正 (2026-12-28): 1080p動画でもOCR試行できるよう既定下限を620->450へ緩和
        self.min_card_h = int(cfg.get("min_card_px", 450))

    def _run(self, img, det: bool):
        with self.lock:
            r = self.eng(img, use_det=det, use_cls=False, use_rec=True)
        txts, scores = getattr(r, "txts", None), getattr(r, "scores", None)
        return [] if not txts else [(t, float(s)) for t, s in zip(txts, scores)]

    def read_region(self, img: np.ndarray, card_quad: np.ndarray, set_codes, shifts=(0.0,), expect: str | None = None) -> dict:
        """カード四隅が分かっている時: No の1行だけを切り出して認識のみ実行。
        expect (特徴照合の結果) と1回目で一致すれば、鮮鋭化した2回目は省く。"""
        t0 = time.perf_counter()
        out = {"no": None, "conf": 0.0, "texts": [], "ms": 0.0}
        if quad_dims(card_quad)[1] < self.min_card_h:
            out["reason"] = "low_resolution"
            return out
        for d in shifts:
            r = warp_box(img, card_quad, NO_BOX, d)
            for v in ((r, sharpen(r)) if d == shifts[0] else (r,)):
                out["texts"] += [[t, round(s, 3)] for t, s in self._run(v, False)]
                _pick(out, set_codes)
                if out["no"] and (out["no"] == expect or (expect is None and out["conf"] > 0.6)):
                    out["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
                    return out
        # 🤖 AI 追記 (2026-12-28): クラシック装飾枠最下部(BS61等)の帯＋コントラスト伸長をフォールバック実行
        if not out["no"]:
            rc = warp_box(img, card_quad, NO_BOX_CLASSIC, 0.0)
            for v in (rc, sharpen(_stretch(rc))):
                out["texts"] += [[t, round(s, 3)] for t, s in self._run(v, False)]
                _pick(out, set_codes)
                if out["no"] and out["conf"] > 0.45:
                    break
        out["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
        return out

    def read_card(self, img: np.ndarray, quad: np.ndarray, set_codes) -> dict:
        """向き不明・カタログ不要の経路: 上下2方向の下端帯を検出+認識する。"""
        t0 = time.perf_counter()
        out = {"no": None, "conf": 0.0, "texts": [], "ms": 0.0, "flip": False}
        qw, qh = quad_dims(quad)
        if qh < self.min_card_h:
            out["reason"] = "low_resolution"
            return out
        # 1) スリーブ無し (外形 = カード) と仮定して No 位置を直接読む。速い
        for flip in (False, True):
            r = self.read_region(img, np.roll(quad, 2, 0) if flip else quad, set_codes, (0.0, -0.01, 0.01))
            out["texts"] += r["texts"]
            if r["no"] and r["conf"] > max(out["conf"], 0.35):
                out.update(no=r["no"], conf=r["conf"], flip=flip)
                if out["conf"] >= 0.55:
                    break
        # 2) 読めなければスリーブの余白があるとみなし、下端帯で文字検出から行う
        h = 1500; w = int(h * qw / qh)
        for flip in (False, True):
            if out["no"]:
                break
            c, _ = crop_quad(img, np.roll(quad, 2, 0) if flip else quad, w, h)
            band = c[int(h * 0.84):, int(w * 0.45):]
            one = {"no": None, "conf": 0.0,
                   "texts": [[t, round(s, 3)] for t, s in self._run(band, True)]}
            _pick(one, set_codes)
            if not one["no"]:
                one["texts"] += [[t, round(s, 3)] for t, s in self._run(sharpen(_stretch(band)), True)]
                _pick(one, set_codes)
            out["texts"] += one["texts"]
            if one["no"] and one["conf"] > max(out["conf"], 0.35):
                out.update(no=one["no"], conf=one["conf"], flip=flip)
        out["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
        return out

    # 🤖 AI 追記 (2026-12-28): カタログ未登録カード向けに正立カードのタイトル帯からカード名をOCR抽出
    def read_title(self, img: np.ndarray, upright_quad: np.ndarray) -> str:
        """正立済みカード四隅からカード名帯をOCRし、最も確からしいカード名1行を返す。"""
        return self.read_title_scored(img, upright_quad)[2]

    def read_title_scored(self, img: np.ndarray, upright_quad: np.ndarray) -> tuple[bool, float, str]:
        """🤖 AI 追記 (2026-12-28): (日本語を含むか, 確度, 名称)。向きが不明な時に上下2方向の読みを比べるため確度も返す。"""
        crop = warp_box(img, upright_quad, TITLE_BOX, 0.0, 580, 840)
        cands = []
        for t, s in self._run(crop, True):
            txt = t.strip()
            if s < 0.55 or len(txt) < 2 or len(txt) > 24:
                continue
            if re.fullmatch(r"[0-9A-Za-z\-/:.\s]{1,5}", txt):
                continue
            if any(w in txt for w in ("。", "自分の", "ボイド", "トラッシュ", "コスト", "LV", "Lv", "マジック:")):
                continue
            has_jp = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", txt))
            cands.append((has_jp, s, txt))
        return max(cands, default=(False, 0.0, ""))

    # 🤖 AI 追記 (2026-12-30): Fable 参考のカード名候補抽出 (上下2方向 + 白飛び低コントラスト補正)
    def read_title_candidates(self, img: np.ndarray, quad: np.ndarray) -> list[tuple[str, float, bool]]:
        """向き不明カードからカード名らしい OCR 行 [(text, score, flip)] を返す。"""
        out: list[tuple[str, float, bool]] = []
        seen: set[tuple[str, bool]] = set()
        for flip in (False, True):
            q = np.roll(quad, 2, 0) if flip else quad
            for box in (TITLE_BOX_WIDE, TITLE_BOX_TOP):
                crop = warp_box(img, q, box, 0.0, 640, 920)
                variants = [crop]
                if box is TITLE_BOX_WIDE:
                    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                    if float(np.median(g)) > 170.0 or float(g.std()) < 38.0:
                        variants.append(sharpen(_stretch(crop)))
                for v in variants:
                    for t, s in self._run(v, True):
                        txt = t.strip()
                        if s < 0.48 or len(txt) < 3 or len(txt) > 26:
                            continue
                        if re.fullmatch(r"[0-9A-Za-z\-/:.\s]{1,5}", txt):
                            continue
                        if any(w in txt for w in ("。", "自分の", "ボイド", "トラッシュ", "コスト", "LV", "Lv", "マジック:", "メイン", "フラッシュ")):
                            continue
                        if not re.search(r"[\u3040-\u30ff\u4e00-\u9fffA-Za-z]{2,}", txt):
                            continue
                        key = (txt, flip)
                        if key not in seen:
                            seen.add(key)
                            out.append((txt, round(s, 3), flip))
        out.sort(key=lambda x: -x[1])
        return out[:12]


def _pick(out: dict, set_codes):
    best: dict[str, float] = {}
    for t, s in out["texts"]:
        for no, same in parse_numbers(t, set_codes):
            v = s * (0.7 + 0.3 * same)
            best[no] = max(best[no], v) + 0.05 if no in best else v
    if best:
        no = max(best, key=best.get)
        out["no"], out["conf"] = no, round(min(best[no], 1.0), 3)
        if len(best) > 1:
            out["alt"] = {k: round(v, 3) for k, v in best.items() if k != no}


def number_strip(img: np.ndarray, quad: np.ndarray, precise: bool) -> np.ndarray:
    """LLM へ渡す、No 周辺の拡大画像。"""
    return warp_box(img, quad, (.40, .925, .97, .99) if precise else (.45, .86, 1.0, 1.0))
