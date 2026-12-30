# 🤖 AI 作成 (Claude Fable 5.2): 認識パイプライン (検出 → 追跡 → 照合 → 判定) とモデル仕様の切り替え
"""フレームを受け取り、カードごとの cardNo・カード名・四角形を返す。

- ライブ: 検出と色配置照合を毎フレーム実行し、追跡で結果を平均する。
          重い認識 (埋め込み・OCR・LLM) は別スレッドで 1 件ずつ実行し、終わり次第反映する
- スチル: 1 枚を高解像度で処理する。速い判定を先に返し、重い認識は後から順に反映する
- モデル仕様 (config/models.json) は実行中に切り替えられる
"""
from __future__ import annotations

import collections
import json
import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import descriptor
from .catalog import UNKNOWN_NO, Catalog
from .decide import Reading, Thresholds, decide
from .detect import Candidate, DetectConfig, detect_cards, quad_metrics, warp_card
from .embedder import EmbedSpec
from .matchers import EmbedMatcher, LayoutMatcher
from .textmatch import TextEvidence, TextMatcher
from .tracker import Track, Tracker


class SpecError(RuntimeError):
    """モデル仕様を読み込めない (モデルや索引がない等)。"""


@dataclass
class SpecDef:
    key: str
    label: str = ""
    description: str = ""
    layout: bool = True
    embed: str | None = None
    ocr: str = "off"     # off / still / always
    llm: str = "off"     # off / still / always

    def to_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "description": self.description, "layout": self.layout,
                "embed": self.embed, "ocr": self.ocr, "llm": self.llm}


class ModelRegistry:
    """config/models.json の内容。"""

    def __init__(self, path: Path):
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        self.default: str = doc.get("default", "classic")
        self.specs: dict[str, SpecDef] = {}
        for key, raw in doc.get("specs", {}).items():
            self.specs[key] = SpecDef(key=key, label=raw.get("label", key), description=raw.get("description", ""),
                                      layout=bool(raw.get("layout", True)), embed=raw.get("embed"),
                                      ocr=raw.get("ocr", "off"), llm=raw.get("llm", "off"))
        self.embed_models: dict[str, EmbedSpec] = {}
        for key, raw in doc.get("embedModels", {}).items():
            size = raw.get("inputSize", [224, 224])
            self.embed_models[key] = EmbedSpec(key=key, path=raw["path"], input_size=(int(size[0]), int(size[1])),
                                               pooling=raw.get("pooling", "grid4c"),
                                               pca_dim=int(raw.get("pcaDim", 256)),
                                               description=raw.get("description", ""), files=raw.get("files", []))
        self.llm_models: dict[str, dict] = dict(doc.get("llmModels", {}))
        self.llm_default: str | None = doc.get("llmDefault")


@dataclass
class EngineConfig:
    threads: int = 4
    ema: float = 0.4                    # 色配置類似度の移動平均の係数 (新しいフレームの重み)
    hold_frames: int = 5                # 確定後、判定が揺れてもこのフレーム数は表示を保つ
    show_misses: int = 4                # 検出が途切れた追跡を表示し続けるフレーム数
    embed_min_short: float = 90.0       # 埋め込みで裏取りする最小のカード短辺 (px)。これ未満は色配置だけで判定
    change_sim: float = 0.6             # 追跡中のカードの見た目がこれ未満の類似度に変わったら差し替えとみなす
    change_frames: int = 3
    ocr_min_short: float = 300.0        # OCR / LLM に必要な最小のカード短辺 (px)
    embed_refresh_s: float = 4.0
    text_refresh_s: float = 30.0
    still_work_long: int = 768
    max_still_side: int = 4096          # これより大きい静止画は縮小 (メモリ保護)
    thresholds: Thresholds = field(default_factory=Thresholds)
    detect: DetectConfig = field(default_factory=DetectConfig)


class SlowLane:
    """重い認識を 1 件ずつ実行するスレッド。待ち行列は 1 件まで (メモリと発熱を抑える)。"""

    def __init__(self) -> None:
        self._jobs: queue.Queue = queue.Queue(maxsize=1)
        self._results: collections.deque = collections.deque(maxlen=64)
        self._busy = threading.Event()
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="bscs-slow", daemon=True)
        self._thread.start()

    def busy(self) -> bool:
        return self._busy.is_set() or not self._jobs.empty()

    def submit(self, tag: tuple, fn: Callable[[], object]) -> bool:
        if self.busy():
            return False
        try:
            self._jobs.put_nowait((tag, fn))
            return True
        except queue.Full:
            return False

    def drain(self) -> list[tuple]:
        out = []
        while self._results:
            out.append(self._results.popleft())
        return out

    def wait_idle(self, timeout: float = 60.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if not self.busy():
                return True
            time.sleep(0.01)
        return False

    def stop(self) -> None:
        self._stop = True
        try:
            self._jobs.put_nowait(None)
        except queue.Full:
            pass

    def _run(self) -> None:
        while not self._stop:
            job = self._jobs.get()
            if job is None:
                break
            tag, fn = job
            self._busy.set()
            t0 = time.perf_counter()
            try:
                result, error = fn(), None
            except Exception as exc:  # noqa: BLE001 - 認識の失敗でスレッドを止めない
                result, error = None, f"{type(exc).__name__}: {exc}"
            self._results.append((tag, result, error, (time.perf_counter() - t0) * 1000))
            self._busy.clear()


def _norm_quad(quad: np.ndarray, w: int, h: int) -> list[list[float]]:
    return [[round(float(x) / w, 5), round(float(y) / h, 5)] for x, y in quad]


class Engine:
    def __init__(self, catalog: Catalog, registry: ModelRegistry, models_dir: Path,
                 cfg: EngineConfig | None = None, on_event: Callable[[str, dict], None] | None = None,
                 log_dir: Path | None = None):
        self.catalog = catalog
        self.registry = registry
        self.models_dir = Path(models_dir)
        self.log_dir = Path(log_dir) if log_dir else None
        self.cfg = cfg or EngineConfig()
        self._on_event = on_event or (lambda kind, data: None)
        self.text = TextMatcher(catalog)
        self.card_nos: list[str] = sorted(catalog.cards.keys())
        self.card_index: dict[str, int] = {no: i for i, no in enumerate(self.card_nos)}
        self.layout: LayoutMatcher | None = None
        self.embed: EmbedMatcher | None = None
        self.ocr = None
        self.llm = None
        self.spec: SpecDef = SpecDef(key="none", layout=False)
        self.tracker = Tracker()
        self.slow = SlowLane()
        self._lock = threading.RLock()
        self._epoch = 0
        self._frame_no = 0
        self._timings: collections.deque = collections.deque(maxlen=300)
        self._slow_timings: dict[str, collections.deque] = {}
        self.load_notes: list[str] = []
        try:
            self.layout = LayoutMatcher.load(catalog)
        except FileNotFoundError as exc:
            self.load_notes.append(str(exc))

    # ------------------------------------------------------------------ 仕様の切り替え

    def available_specs(self) -> list[dict]:
        out = []
        for spec in self.registry.specs.values():
            d = spec.to_dict()
            d["active"] = spec.key == self.spec.key
            out.append(d)
        return out

    def set_spec(self, key: str) -> dict:
        """モデル仕様を切り替える。必要なモデルを読み込み、不要になったものは解放する。"""
        spec = self.registry.specs.get(key)
        if spec is None:
            raise SpecError(f"未定義のモデル仕様: {key}")
        t0 = time.perf_counter()
        embed = self.embed
        ocr = self.ocr
        llm = self.llm
        if spec.layout and self.layout is None:
            raise SpecError("色配置の索引がありません (python -m bscs index で作成)")
        if spec.embed:
            model = self.registry.embed_models.get(spec.embed)
            if model is None:
                raise SpecError(f"埋め込みモデルの定義がありません: {spec.embed}")
            if embed is None or embed.embedder.spec.key != model.key:
                try:
                    embed = EmbedMatcher.load(self.catalog, model, self.models_dir, self.cfg.threads)
                except FileNotFoundError as exc:
                    raise SpecError(str(exc)) from exc
        else:
            embed = None
        if spec.ocr != "off":
            if ocr is None:
                try:
                    from .ocr import OcrReader

                    ocr = OcrReader(threads=self.cfg.threads)
                except Exception as exc:  # noqa: BLE001
                    raise SpecError(f"OCR を初期化できません: {exc}") from exc
        else:
            ocr = None
        if spec.llm != "off":
            if llm is None:
                try:
                    from .llm import LlmReader

                    log_path = self.log_dir / "llama-server.log" if self.log_dir else None
                    llm = LlmReader.from_registry(self.registry, self.models_dir, threads=self.cfg.threads,
                                                  log_path=log_path)
                    llm.start()
                except Exception as exc:  # noqa: BLE001
                    raise SpecError(f"Local LLM を起動できません: {exc}") from exc
        else:
            llm = None
        with self._lock:
            old_llm = self.llm
            self.embed, self.ocr, self.llm = embed, ocr, llm
            self.spec = spec
            self._epoch += 1
            for t in self.tracker.tracks:
                self._forget(t)
        if old_llm is not None and old_llm is not llm:
            old_llm.stop()
        ms = (time.perf_counter() - t0) * 1000
        self._on_event("spec", {"spec": key, "loadMs": round(ms, 1)})
        return {"spec": key, "loadMs": round(ms, 1)}

    def close(self) -> None:
        self.slow.stop()
        if self.llm is not None:
            self.llm.stop()

    # ------------------------------------------------------------------ 共通部品

    def _layout_evidence(self, bgr: np.ndarray, quads: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
        """各四角形 × 上下 2 通りの色配置類似度。戻り値: (類似度 (2Q, C), 記述子 (Q, D))。並びは [正立..., 反転...]。"""
        crops = [warp_card(bgr, q, 64, 88) for q in quads]
        descs = descriptor.describe_many(crops)
        feats = np.concatenate([descs, np.stack([descriptor.flip_descriptor(d) for d in descs])])
        return self.layout.card_scores(feats), descs

    def _embed_job(self, embed: EmbedMatcher, crops: list[np.ndarray]) -> np.ndarray:
        sims = embed.card_scores(embed.describe(crops))
        return sims.max(axis=0)

    def _text_job(self, reader, source: str, card: np.ndarray, upright: bool) -> TextEvidence:
        lines, ms = reader.read_card(card, upright=upright)
        return self.text.build(lines, source, ms)

    def _card_dict(self, ident: int, quad: np.ndarray, outer: np.ndarray, reading: Reading, w: int, h: int,
                   pending: list[str], extra: dict | None = None, with_breakdown: bool = False) -> dict:
        d = reading.to_dict(with_breakdown=with_breakdown)
        d.update({
            "id": ident,
            "quad": _norm_quad(quad, w, h),
            "outer": _norm_quad(outer, w, h),
            "sizePx": round(quad_metrics(quad)[2], 1),
            "pending": pending,
        })
        if extra:
            d.update(extra)
        return d

    # ------------------------------------------------------------------ ライブ

    def process_live(self, bgr: np.ndarray, now: float | None = None, with_breakdown: bool = False) -> dict:
        now = time.time() if now is None else now
        t0 = time.perf_counter()
        h, w = bgr.shape[:2]
        with self._lock:
            self._frame_no += 1
            cands = detect_cards(bgr, self.cfg.detect)
            t1 = time.perf_counter()
            tracks = self.tracker.update(cands, (w, h), now)
            self._merge_slow(now)
            cards = []
            for t in tracks:
                if t.matched:
                    self._live_identify(bgr, t)
                    self._explain(t.state)     # 結果を作る前に、証拠を集められない理由を入れる
                if t.matched or t.misses <= self.cfg.show_misses:
                    reading: Reading | None = t.state.get("reading")
                    if reading is None:
                        continue
                    quad = self._chosen_quad(t)
                    cards.append(self._card_dict(t.id, quad, t.outer, reading, w, h, list(t.state.get("pending", [])),
                                                 {"coasting": not t.matched, "hits": t.hits}, with_breakdown))
            t2 = time.perf_counter()
            self._schedule_slow(bgr, tracks, now)
            t3 = time.perf_counter()
        timing = {"detectMs": (t1 - t0) * 1000, "identifyMs": (t2 - t1) * 1000, "scheduleMs": (t3 - t2) * 1000,
                  "totalMs": (t3 - t0) * 1000}
        self._timings.append((now, timing["detectMs"], timing["identifyMs"], timing["totalMs"], len(cards)))
        return {"mode": "live", "spec": self.spec.key, "width": w, "height": h, "cards": cards,
                "detected": len(cands), "timing": {k: round(v, 2) for k, v in timing.items()}}

    @staticmethod
    def _forget(t: Track) -> None:
        """追跡に溜めた識別の証拠を捨てる (仕様の切り替え・カードの差し替え時)。"""
        for k in ("embed", "embed_at", "text", "text_at", "layout", "reading", "held", "pending", "notes",
                  "desc", "changed", "unk_frames"):
            t.state.pop(k, None)

    def _chosen_quad(self, t: Track) -> np.ndarray:
        variant = t.state.get("variant")
        if variant and variant[0] == "inner" and t.inner is not None:
            return t.inner
        if variant and variant[0] == "outer":
            return t.outer
        return t.inner if t.inner is not None else t.outer

    def _live_identify(self, bgr: np.ndarray, t: Track) -> None:
        st = t.state
        spec = self.spec
        layout_vec = None
        if self.layout is not None:
            quads = t.quads()
            names = ["inner", "outer"] if len(quads) == 2 else ["outer"]
            sims, descs = self._layout_evidence(bgr, quads)
            keys = [(n, False) for n in names] + [(n, True) for n in names]
            # 同じ場所のカードが差し替えられたら、溜めた証拠を捨ててやり直す
            now_desc = descs[-1]
            ref = st.get("desc")
            if ref is not None and float(now_desc @ ref) < self.cfg.change_sim:
                st["changed"] = st.get("changed", 0) + 1
                if st["changed"] >= self.cfg.change_frames:
                    self._forget(t)
                    st.pop("vscore", None)
                    ref = None
            else:
                st["changed"] = 0
            if ref is None:
                st["desc"] = now_desc
            elif st["changed"] == 0:
                mixed = 0.7 * ref + 0.3 * now_desc
                st["desc"] = mixed / max(float(np.linalg.norm(mixed)), 1e-9)
            # 四角形と上下の選択は、各候補の最高類似度を移動平均して決める (フレームごとの揺れを防ぐ)
            vscore: dict = st.setdefault("vscore", {})
            maxes = sims.max(axis=1)
            for k in list(vscore):
                if k not in keys:
                    vscore[k] *= 0.8
            for k, m in zip(keys, maxes):
                vscore[k] = float(m) if k not in vscore else 0.6 * vscore[k] + 0.4 * float(m)
            best_key = max(keys, key=lambda k: vscore[k])
            st["variant"] = best_key
            cur = sims[keys.index(best_key)]
            if spec.layout:
                prev = st.get("layout")
                a = self.cfg.ema
                st["layout"] = cur.copy() if prev is None else (1.0 - a) * prev + a * cur
                layout_vec = st["layout"]
        expect = (spec.embed is not None and self.embed is not None and st.get("embed") is None
                  and quad_metrics(self._chosen_quad(t))[2] >= self.cfg.embed_min_short)
        reading = decide(self.catalog, self.card_nos, self.card_index, self.cfg.thresholds,
                         layout=layout_vec, embed=st.get("embed"), text=st.get("text"), expect_embed=expect)
        # 確定後は、数フレームの揺れでは表示を変えない
        prev: Reading | None = st.get("reading")
        if reading.state != "confirmed" and prev is not None and prev.state == "confirmed":
            held = st.get("held", 0) + 1
            if held <= self.cfg.hold_frames:
                st["held"] = held
                return
        st["held"] = 0
        if reading.state != "confirmed" and not reading.reason:
            reading.reason = "認識中"
        st["reading"] = reading

    def _live_needs(self, t: Track, now: float) -> list[tuple[float, str]]:
        """この追跡に必要な重い認識と優先度 (小さいほど先)。"""
        spec, st, cfg = self.spec, t.state, self.cfg
        short = quad_metrics(self._chosen_quad(t))[2]
        needs: list[tuple[float, str]] = []
        pending: list[str] = []
        notes: dict = st.setdefault("notes", {})
        if spec.embed and self.embed is not None:
            if short < cfg.embed_min_short:
                notes["embed"] = f"解像度不足のため省略 (短辺 {short:.0f}px < {cfg.embed_min_short:.0f}px)"
            else:
                notes.pop("embed", None)
                at = st.get("embed_at")
                if at is None:
                    needs.append((0.0, "embed"))
                    pending.append("embed")
                elif now - at > cfg.embed_refresh_s:
                    needs.append((1.0 + 1.0 / (1.0 + now - at), "embed"))
        for kind, mode, reader in (("ocr", spec.ocr, self.ocr), ("llm", spec.llm, self.llm)):
            if mode != "always" or reader is None:
                continue
            if short < cfg.ocr_min_short:
                notes[kind] = f"解像度不足 (短辺 {short:.0f}px < {cfg.ocr_min_short:.0f}px)"
                continue
            notes.pop(kind, None)
            at = st.get("text_at")
            if at is None:
                needs.append((0.5, kind))
                pending.append(kind)
            elif now - at > cfg.text_refresh_s:
                needs.append((2.0, kind))
        st["pending"] = pending
        self._explain(st)
        return needs

    @staticmethod
    def _explain(st: dict) -> None:
        """未確定のカードに、証拠を集められない理由 (解像度不足など) があれば、それを表示する理由にする。

        理由 (notes) は _live_needs が追跡ごとに更新する。判定はフレームごとにやり直すので、
        結果を作る前にも毎回これを呼ぶ (呼ばないと、理由が「証拠なし」のまま結果に出る)。
        """
        reading: Reading | None = st.get("reading")
        notes: dict | None = st.get("notes")
        if reading is not None and reading.state != "confirmed" and notes and reading.reason in ("", "認識中", "証拠なし"):
            reading.reason = "; ".join(f"{k}: {v}" for k, v in notes.items())

    def _schedule_slow(self, bgr: np.ndarray, tracks: list[Track], now: float) -> None:
        best: tuple[float, float, Track, str] | None = None
        for t in tracks:
            if not t.matched or t.hits < 2:
                continue
            for prio, kind in self._live_needs(t, now):
                key = (prio, t.state.get(kind + "_at") or 0.0, t, kind)
                if best is None or key[:2] < best[:2]:
                    best = key
        if best is None or self.slow.busy():
            return
        _prio, _at, t, kind = best
        variant = t.state.get("variant")
        quad = self._chosen_quad(t)
        epoch = self._epoch
        if kind == "embed":
            embed = self.embed
            if variant is not None:
                crops = [warp_card(bgr, quad, 224, 312, flip=variant[1])]
            else:
                crops = [warp_card(bgr, q, 224, 312, flip=f) for q in t.quads() for f in (False, True)]
            self.slow.submit((epoch, t.id, "embed"), lambda: self._embed_job(embed, crops))
        else:
            reader = self.ocr if kind == "ocr" else self.llm
            from .ocr import OCR_CARD_H, OCR_CARD_W

            card = warp_card(bgr, quad, OCR_CARD_W, OCR_CARD_H, flip=bool(variant[1]) if variant else False)
            upright = variant is not None
            self.slow.submit((epoch, t.id, kind), lambda: self._text_job(reader, kind, card, upright))

    def _merge_slow(self, now: float) -> None:
        for tag, result, error, ms in self.slow.drain():
            epoch, ident, kind = tag
            self._slow_timings.setdefault(kind, collections.deque(maxlen=100)).append(ms)
            if epoch != self._epoch or not isinstance(ident, int):
                continue
            track = next((t for t in self.tracker.tracks if t.id == ident), None)
            if track is None:
                continue
            st = track.state
            if error is not None:
                self._on_event("slowError", {"kind": kind, "track": ident, "error": error})
                st[("embed_at" if kind == "embed" else "text_at")] = now
                continue
            if kind == "embed":
                prev = st.get("embed")
                st["embed"] = result if prev is None else 0.5 * prev + 0.5 * result
                st["embed_at"] = now
            else:
                st["text"] = result
                st["text_at"] = now

    def reset_tracks(self) -> None:
        with self._lock:
            self.tracker.reset()

    # ------------------------------------------------------------------ スチル

    def process_still(self, bgr: np.ndarray, on_update: Callable[[int, dict], None] | None = None,
                      on_done: Callable[[], None] | None = None, with_breakdown: bool = True) -> dict:
        """静止画 1 枚を処理する。速い判定を返し、重い認識は後から on_update(カード番号, カード) で知らせる。"""
        t0 = time.perf_counter()
        cfg = self.cfg
        h, w = bgr.shape[:2]
        if max(h, w) > cfg.max_still_side:
            s = cfg.max_still_side / float(max(h, w))
            bgr = cv2.resize(bgr, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
            h, w = bgr.shape[:2]
        with self._lock:
            spec = self.spec
            embed, ocr, llm = self.embed, self.ocr, self.llm
            epoch = self._epoch
            det_cfg = DetectConfig(**{**cfg.detect.__dict__, "work_long": cfg.still_work_long})
            cands = detect_cards(bgr, det_cfg)
            t1 = time.perf_counter()
            items: list[dict] = []
            cards: list[dict] = []
            for i, c in enumerate(cands):
                quads = [c.inner, c.outer] if c.inner is not None else [c.outer]
                names = ["inner", "outer"] if c.inner is not None else ["outer"]
                layout_vec, variant = None, None
                if self.layout is not None:
                    sims, _ = self._layout_evidence(bgr, quads)
                    keys = [(n, False) for n in names] + [(n, True) for n in names]
                    best = int(sims.max(axis=1).argmax())
                    variant = keys[best]
                    if spec.layout:
                        layout_vec = sims[best]
                quad = quads[names.index(variant[0])] if variant else quads[0]
                short = quad_metrics(quad)[2]
                pending: list[str] = []
                embed_vec = None
                if spec.embed and embed is not None:
                    if variant is not None:
                        crops = [warp_card(bgr, quad, 224, 312, flip=variant[1])]
                    else:
                        crops = [warp_card(bgr, q, 224, 312, flip=f) for q in quads for f in (False, True)]
                    embed_vec = self._embed_job(embed, crops)
                text_kind = None
                if spec.ocr in ("still", "always") and ocr is not None:
                    text_kind = "ocr"
                elif spec.llm in ("still", "always") and llm is not None:
                    text_kind = "llm"
                note = ""
                if text_kind and short < cfg.ocr_min_short:
                    note = f"解像度不足 (短辺 {short:.0f}px < {cfg.ocr_min_short:.0f}px)"
                    text_kind = None
                if text_kind:
                    pending.append(text_kind)
                reading = decide(self.catalog, self.card_nos, self.card_index, cfg.thresholds,
                                 layout=layout_vec, embed=embed_vec)
                if reading.state != "confirmed" and note and not spec.layout and not spec.embed:
                    reading.reason = note
                if reading.state != "confirmed" and pending and not reading.reason:
                    reading.reason = "文字の読み取り待ち"
                card = self._card_dict(i, quad, c.outer, reading, w, h, pending, {"hits": 1, "coasting": False},
                                       with_breakdown)
                cards.append(card)
                items.append({"index": i, "quad": quad, "outer": c.outer, "variant": variant, "layout": layout_vec,
                              "embed": embed_vec, "textKind": text_kind})
            t2 = time.perf_counter()
        timing = {"detectMs": (t1 - t0) * 1000, "identifyMs": (t2 - t1) * 1000, "totalMs": (t2 - t0) * 1000}
        result = {"mode": "still", "spec": spec.key, "width": w, "height": h, "cards": cards, "detected": len(cands),
                  "timing": {k: round(v, 2) for k, v in timing.items()},
                  "pending": sorted({k for c in cards for k in c["pending"]})}

        slow_items = [it for it in items if it["textKind"]]
        if slow_items:
            def run_slow() -> None:
                from .ocr import OCR_CARD_H, OCR_CARD_W

                for it in slow_items:
                    if epoch != self._epoch:
                        break
                    kind = it["textKind"]
                    reader = ocr if kind == "ocr" else llm
                    variant = it["variant"]
                    card_img = warp_card(bgr, it["quad"], OCR_CARD_W, OCR_CARD_H,
                                         flip=bool(variant[1]) if variant else False)
                    ts = time.perf_counter()
                    try:
                        ev = self._text_job(reader, kind, card_img, variant is not None)
                    except Exception as exc:  # noqa: BLE001
                        ev = TextEvidence(source=kind, note=f"{type(exc).__name__}: {exc}")
                        self._on_event("slowError", {"kind": kind, "card": it["index"], "error": ev.note})
                    self._slow_timings.setdefault(kind, collections.deque(maxlen=100)).append(
                        (time.perf_counter() - ts) * 1000)
                    reading = decide(self.catalog, self.card_nos, self.card_index, cfg.thresholds,
                                     layout=it["layout"], embed=it["embed"], text=ev)
                    card = self._card_dict(it["index"], it["quad"], it["outer"], reading, w, h, [],
                                           {"hits": 1, "coasting": False}, with_breakdown)
                    if on_update:
                        on_update(it["index"], card)
                if on_done:
                    on_done()

            threading.Thread(target=run_slow, name="bscs-still-slow", daemon=True).start()
        elif on_done:
            on_done()
        return result

    # ------------------------------------------------------------------ 統計

    def stats(self) -> dict:
        rows = list(self._timings)
        out: dict = {"spec": self.spec.key, "frames": self._frame_no, "tracks": len(self.tracker.tracks)}
        if rows:
            now = rows[-1][0]
            recent = [r for r in rows if now - r[0] <= 5.0]
            span = recent[-1][0] - recent[0][0] if len(recent) >= 2 else 0.0
            out["fps"] = round((len(recent) - 1) / span, 2) if span > 0 else 0.0
            for name, col in (("detectMs", 1), ("identifyMs", 2), ("totalMs", 3)):
                vals = np.array([r[col] for r in rows], np.float32)
                out[name] = {"p50": round(float(np.percentile(vals, 50)), 2), "p95": round(float(np.percentile(vals, 95)), 2),
                             "mean": round(float(vals.mean()), 2)}
            out["cardsPerFrame"] = round(float(np.mean([r[4] for r in rows])), 2)
        slow = {}
        for kind, vals in self._slow_timings.items():
            if vals:
                arr = np.array(vals, np.float32)
                slow[kind] = {"count": int(len(arr)), "p50": round(float(np.percentile(arr, 50)), 1),
                              "p95": round(float(np.percentile(arr, 95)), 1)}
        out["slow"] = slow
        return out

    def describe(self) -> dict:
        return {
            "spec": self.spec.to_dict(),
            "catalog": {"cards": len(self.catalog), "images": len(self.catalog.image_to_no),
                        "sets": len(self.catalog.meta.get("sets", [])), "fetchedAt": self.catalog.meta.get("fetchedAt")},
            "layoutIndex": None if self.layout is None else {"images": len(self.layout), "cards": self.layout.covered_cards},
            "embedIndex": None if self.embed is None else {"images": len(self.embed), "cards": self.embed.covered_cards,
                                                           "model": self.embed.embedder.spec.path,
                                                           "loadMs": round(self.embed.embedder.load_ms, 1)},
            "ocr": self.ocr is not None,
            "llm": None if self.llm is None else self.llm.describe(),
            "notes": self.load_notes,
        }
