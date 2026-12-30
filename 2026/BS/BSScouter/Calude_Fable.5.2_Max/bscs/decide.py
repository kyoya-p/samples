# 🤖 AI 作成 (Claude Fable 5.2): 証拠 (画像の類似度・読み取った文字) からカードを決める
"""1 枚のカードについて集めた証拠を統合し、cardNo とカード名、または UNK を決める。

証拠:
    layout  色配置の類似度 (全カード)
    embed   画像埋め込みの類似度 (全カード)
    text    OCR / LLM が読んだ文字から得たカード名・番号の一致

決め方 (上から順に当てはめる):
    R1 番号一致: 読み取ったカード番号がカタログにあり、カード名か画像でも裏づけられる
    R2 名称一致: カード名がよく一致し、同名カードが複数あれば画像で選ぶ
    R3 画像一致: 類似度としきい値・2 位との差で判定
    どれにも当てはまらなければ UNK
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field

import numpy as np

from .catalog import UNKNOWN_NO, Catalog, normalize_name
from .textmatch import TextEvidence


@dataclass
class Thresholds:
    """判定のしきい値。合成劣化 500 枚と実動画の切り出し 241 枚で決めた (tools/evaluate.py で再計測できる)。"""

    # 色配置だけで決めるとき
    layout_accept: float = 0.58
    layout_margin: float = 0.045
    # 色配置だけで即決してよい強い一致 (埋め込みの確認を待たない)
    layout_strong: float = 0.72
    layout_strong_margin: float = 0.10
    # 画像埋め込みだけで決めるとき (白色化した類似度なので値は小さめ)
    embed_accept: float = 0.30
    embed_margin: float = 0.08
    # 色配置と埋め込みの平均
    fused_accept: float = 0.50
    fused_margin: float = 0.06
    # 文字
    name_accept: float = 0.90        # 文字だけで決めるときのカード名一致度
    name_unique: float = 0.80        # 一致度がこれ以上で、別名の候補と name_gap 以上の差があれば一意とみなす
    name_gap: float = 0.15
    name_support: float = 0.60       # 画像の候補を裏づけるのに必要な一致度
    low_image: float = 0.40          # 文字で決めるとき、色配置の類似度がこれ未満なら矛盾とみなす
    low_embed: float = 0.20          # 同上 (埋め込みだけのとき)
    low_fused: float = 0.32          # 同上 (色配置 + 埋め込み)
    top_k: int = 5


@dataclass
class Reading:
    """1 枚のカードの識別結果。"""

    card_no: str = UNKNOWN_NO
    name: str = ""
    score: float = 0.0               # 0〜1 の確からしさ (決め方ごとの目安。較正済みの確率ではない)
    margin: float = 0.0
    state: str = "unknown"           # confirmed / pending (確認待ち) / unknown
    rule: str = ""                   # number / name / image / none
    reason: str = ""                 # UNK の理由など
    candidates: list[dict] = field(default_factory=list)
    breakdown: dict = field(default_factory=dict)

    def to_dict(self, with_breakdown: bool = False) -> dict:
        d = {
            "cardNo": self.card_no,
            "name": self.name,
            "score": round(float(self.score), 3),
            "margin": round(float(self.margin), 3),
            "state": self.state,
            "rule": self.rule,
            "reason": self.reason,
            "candidates": self.candidates,
        }
        if with_breakdown:
            d["breakdown"] = self.breakdown
        return d


def name_similarity(a: str, b: str) -> float:
    """正規化したカード名どうしの一致度 (0〜1)。"""
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb, autojunk=False).ratio()


def _same_name(catalog: Catalog, a: str, b: str) -> bool:
    ca, cb = catalog.get(a), catalog.get(b)
    return ca is not None and cb is not None and normalize_name(ca.name) == normalize_name(cb.name)


def _top(vec: np.ndarray, card_nos: list[str], k: int) -> list[tuple[str, float]]:
    k = min(k, len(vec))
    if k <= 0:
        return []
    part = np.argpartition(-vec, k - 1)[:k]
    part = part[np.argsort(-vec[part])]
    return [(card_nos[i], float(vec[i])) for i in part]


def decide(catalog: Catalog, card_nos: list[str], card_index: dict[str, int], th: Thresholds,
           layout: np.ndarray | None = None, embed: np.ndarray | None = None,
           text: TextEvidence | None = None, expect_embed: bool = False) -> Reading:
    """証拠を統合して Reading を返す。layout / embed は card_nos と同じ並びの類似度。

    expect_embed=True は「埋め込みの結果がこれから届く」状態。色配置が強く一致しない限り確定せず pending を返す。
    """
    breakdown: dict = {}
    image: np.ndarray | None = None
    accept, min_margin, kind, low = 0.0, 0.0, "", th.low_image
    if layout is not None and embed is not None:
        image = 0.5 * layout + 0.5 * embed
        accept, min_margin, kind, low = th.fused_accept, th.fused_margin, "layout+embed", th.low_fused
    elif layout is not None:
        image, accept, min_margin, kind = layout, th.layout_accept, th.layout_margin, "layout"
    elif embed is not None:
        image, accept, min_margin, kind, low = embed, th.embed_accept, th.embed_margin, "embed", th.low_embed
    breakdown["thresholds"] = {"kind": kind, "accept": accept, "margin": min_margin}

    img_top: list[tuple[str, float]] = []
    if image is not None:
        img_top = _top(image, card_nos, max(th.top_k, 10))
        if layout is not None:
            breakdown["layout"] = [{"cardNo": no, "score": round(s, 3)} for no, s in _top(layout, card_nos, th.top_k)]
        if embed is not None:
            breakdown["embed"] = [{"cardNo": no, "score": round(s, 3)} for no, s in _top(embed, card_nos, th.top_k)]
    if text is not None:
        breakdown[text.source] = text.to_dict()

    def img_score(no: str) -> float | None:
        i = card_index.get(no)
        if image is None or i is None:
            return None
        return float(image[i])

    def img_rank(no: str) -> int:
        for r, (cand, _s) in enumerate(img_top):
            if cand == no:
                return r + 1
        return 999

    def candidates(first: str | None = None) -> list[dict]:
        seen: list[str] = []
        if first:
            seen.append(first)
        for no, _s in img_top[: th.top_k]:
            if no not in seen:
                seen.append(no)
        if text is not None:
            for no in list(text.numbers) + [n for n, _ in sorted(text.names.items(), key=lambda kv: -kv[1])[:3]]:
                if no not in seen:
                    seen.append(no)
        out = []
        for no in seen[: th.top_k + 2]:
            card = catalog.get(no)
            item = {"cardNo": no, "name": card.name if card else ""}
            s = img_score(no)
            if s is not None:
                item["image"] = round(s, 3)
            if text is not None:
                if no in text.names:
                    item["nameMatch"] = round(text.names[no], 3)
                if no in text.numbers:
                    item["numberMatch"] = True
            out.append(item)
        return out

    def confirmed(no: str, score: float, margin: float, rule: str) -> Reading:
        card = catalog.get(no)
        return Reading(card_no=no, name=card.name if card else "", score=min(max(score, 0.0), 1.0), margin=margin,
                       state="confirmed", rule=rule, candidates=candidates(no), breakdown=breakdown)

    img_best = img_top[0] if img_top else None
    img_margin = (img_top[0][1] - img_top[1][1]) if len(img_top) >= 2 else (img_top[0][1] if img_top else 0.0)

    # 画像候補のカード名が、読み取った行のどれかと似ているか (短い名前の 1 文字違いも拾う)
    def text_support(no: str) -> float:
        if text is None:
            return 0.0
        card = catalog.get(no)
        if card is None:
            return 0.0
        best = text.names.get(no, 0.0)
        for line in text.lines:
            if line.get("role") == "number":
                continue
            best = max(best, name_similarity(str(line.get("text", "")), card.name))
        return best

    if text is not None:
        ranked = sorted(text.names.items(), key=lambda kv: -kv[1])
        best_name = ranked[0] if ranked else None
        # 2 番目に似ている「別の名前」との差 (差が大きければ、読み違いが 1 文字あっても一意に決まる)
        other = next((s for no, s in ranked[1:] if best_name and not _same_name(catalog, no, best_name[0])), 0.0)
        name_gap = (best_name[1] - other) if best_name else 0.0
        strong_name = best_name is not None and (best_name[1] >= th.name_accept
                                                 or (best_name[1] >= th.name_unique and name_gap >= th.name_gap))
        # R1: カード番号が読めた
        for no in text.numbers:
            name_ok = text.names.get(no, 0.0) >= th.name_support or text_support(no) >= th.name_support
            rank = img_rank(no)
            # 番号だけが根拠のとき、カード名が別のカードをはっきり指していれば番号の読み違いとみなす
            alone_ok = image is None and len(text.numbers) == 1 and not (strong_name and best_name[0] != no)
            if name_ok or rank <= th.top_k or alone_ok:
                score = 0.9 + (0.05 if name_ok else 0.0) + (0.05 if rank == 1 else 0.0)
                breakdown["agreement"] = {"number": True, "name": bool(name_ok), "imageRank": rank if rank < 999 else None}
                return confirmed(no, score, img_margin if rank == 1 else 0.0, "number")
        # R2: カード名がよく一致
        if best_name is not None:
            best_score = best_name[1]
            same = [no for no, s in ranked if s >= best_score - 0.02]
            if strong_name or (best_score >= th.name_support and image is not None):
                pick = None
                if image is not None:
                    # 同名カード (再録・絵違い) は画像で選ぶ。画像の上位と食い違うなら採用しない
                    scored = sorted(((img_score(no) or -1.0, no) for no in same), reverse=True)
                    s_img, cand = scored[0]
                    if s_img >= low and (img_rank(cand) <= max(th.top_k, 10) or strong_name):
                        pick = cand
                elif strong_name:
                    pick = same[0]
                    if len(same) > 1:
                        breakdown["ambiguousNames"] = same[:6]
                if pick is not None:
                    rank = img_rank(pick)
                    score = 0.55 + 0.3 * best_score + (0.1 if rank == 1 else 0.0)
                    breakdown["agreement"] = {"number": False, "name": True, "imageRank": rank if rank < 999 else None,
                                              "nameScore": round(best_score, 3), "nameGap": round(name_gap, 3)}
                    return confirmed(pick, score, img_margin if rank == 1 else 0.0, "name")

    # R3: 画像だけで判定
    if img_best is not None:
        no, s = img_best
        support = text_support(no) if text is not None else 0.0
        strong = (kind == "layout" and s >= th.layout_strong and img_margin >= th.layout_strong_margin)
        usual = s >= accept and img_margin >= min_margin
        by_text = support >= th.name_support and s >= low
        waiting = expect_embed and kind == "layout" and not strong and not by_text
        if (usual or strong or by_text) and not waiting:
            # 目安の確からしさ: しきい値ちょうどで 0.6、類似度と差が大きいほど 1 に近づく
            score = 0.6 + 0.25 * min(max((s - accept) / max(1.0 - accept, 1e-6), 0.0), 1.0) \
                + 0.15 * min(max(img_margin / 0.2, 0.0), 1.0)
            if text is not None:
                breakdown["agreement"] = {"number": False, "name": support >= th.name_support,
                                          "imageRank": 1, "nameSupport": round(support, 3)}
            return confirmed(no, score, img_margin, "image")
        if waiting:
            return Reading(score=s, margin=img_margin, state="pending", rule="none",
                           reason=f"埋め込みで確認中 ({kind}: {s:.2f}, 差 {img_margin:.2f})",
                           candidates=candidates(), breakdown=breakdown)
        reason = "類似度不足" if s < accept else "2 位との差が小さい"
        return Reading(score=s, margin=img_margin, reason=f"{reason} ({kind}: {s:.2f}, 差 {img_margin:.2f})",
                       rule="none", candidates=candidates(), breakdown=breakdown)

    reason = "文字を読み取れない" if text is not None else "証拠なし"
    if text is not None and text.note:
        reason = text.note
    return Reading(reason=reason, rule="none", candidates=candidates(), breakdown=breakdown)
