# 🤖 AI生成 (Claude Opus 5.6): フレーム間のカード追跡と識別結果の保持
"""識別は重いので、カードが現れた時・見た目が変わった時だけ行い、以後は追跡で No を引き継ぐ。"""
from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from .detect import Detection, edge_scrap, is_piece, order_quad, quad_dims, quad_iou

LOOK_W, LOOK_H = 24, 34

# 識別状態
PENDING, UNKNOWN, TENTATIVE, IDENTIFIED, VERIFIED, CONFIRMED = "pending", "unknown", "tentative", "identified", "verified", "confirmed"
# 🤖 AI 追記 (2026-12-29): app.md の出力項目 cardNo。識別できていないカードは UNK (内部の no は従来どおり None)
UNK = "UNK"


@dataclass(eq=False)      # 配列を持つため内容比較は不可。同一物かどうかで比べる
class Track:
    id: int
    quad: np.ndarray
    first: float
    last: float
    hits: int = 1
    miss: int = 0
    clipped: bool = False
    slot: int = 0
    status: str = PENDING
    no: str | None = None
    name: str = ""
    conf: float = 0.0
    sources: list = field(default_factory=list)
    look: np.ndarray | None = None       # 識別した時の見た目
    look_bad: int = 0
    inflight: bool = False
    attempts: int = 0
    next_try: float = 0.0
    gen: int = 0                          # 差し替え検知で増え、古い識別結果を捨てる
    history: deque = field(default_factory=lambda: deque(maxlen=8))
    # 🤖 AI 追記 (2026-12-30): P2 ライブ遮蔽保持 (別カードが上に重なった間は No を保持し、離れた時に再確認)
    occluded: bool = False
    occluded_since: float = 0.0
    # 🤖 AI 追記 (2026-12-31): 差し替え・食い違いの確認用
    cands: list = field(default_factory=list)      # 題名だけ読めて、同じ名称の番号が複数ある時の候補
    since: float = 0.0                    # 今のカードになった時刻
    still_at: float = 0.0                 # 静止画の結果・人の訂正を反映した時刻 (先に始まっていた映像側の識別で上書きしない)
    look_c: float = 1.0                   # 識別した時の見た目との相関
    broken: bool = False                  # 識別した後に、検出の途切れや見た目の急変があった (置き替えの可能性)
    bad_since: float = 0.0                # 重なりの外に見えている部分が、別の見た目になった時刻
    checking: bool = False                # 照合し直し中
    piece: bool = False                   # 番号の付いた大きい枠の内側に収まる、同じカードの断片か、画面端の物の切れ端 (表示しない)
    buried: bool = False                  # 上のカードに全て覆われ、見えている部分が無い (追跡は続けるが表示しない)
    doubt: int = 0                        # 照合し直して確かめられなかった連続回数
    pic: np.ndarray | None = None         # 番号を確かめた時の縮小絵柄 (看板のような全体の明暗でなく、絵柄の違いを見る)
    pic_c: float = 1.0                    # pic との類似度
    pic_at: float = 0.0                   # 次に pic と比べる時刻

    def sure(self, look: np.ndarray | None):
        """今の見た目 look で、番号を確かめられた。"""
        self.look, self.look_bad, self.look_c, self.broken, self.bad_since, self.doubt = look, 0, 1.0, False, 0.0, 0
        self.pic, self.pic_c, self.pic_at = None, 1.0, 0.0

    def take(self, r: dict, look: np.ndarray):
        """識別結果を採用する。look: その番号を確かめた時の見た目"""
        self.no, self.name, self.conf, self.status, self.sources, self.cands = r["no"], r["name"], r["conf"], r["status"], list(r["sources"]), []
        self.sure(look)

    def renew(self, now: float):
        """別のカードに替わったので、前のカードの結果を捨てて識別し直す。"""
        self.take({"no": None, "name": "", "conf": 0.0, "status": PENDING, "sources": []}, None)
        self.inflight, self.attempts, self.next_try, self.since, self.gen = False, 0, 0.0, now, self.gen + 1
        self.history.clear()              # 残すと、前の番号との多数決で新しい番号の確定が 5 回目まで遅れる

    def recheck_due(self, now: float, p: dict) -> bool:
        """見た目が変わった識別済みカードは、番号が今も正しいか照合し直す (同じ弾どうしの差し替えは相関 0.6〜0.8 で、swap_corr では分からない)。"""
        # 人が確かめた番号は、絵柄がはっきり違う時だけ
        changed = self.pic_c < 0.5 if self.status == CONFIRMED else self.look_c < p["recheck_corr"] or self.pic_c < p["recheck_sim"]
        return bool(self.no and self.look is not None and changed and not self.occluded and not self.inflight and not self.checking and now >= self.next_try)

    def rechecked(self, r: dict, look: np.ndarray, now: float, p: dict, known: bool) -> bool:
        """照合し直した結果の反映。known: 今の番号の絵柄がカタログにあるか。戻り値: 別のカードに替わったと判断したか"""
        if r["no"] == self.no:
            self.sure(look); self.next_try = now + p["recheck_s"]
            return False
        self.doubt += 1
        self.next_try = now + min(p["recheck_s"] * self.doubt, 10.0)
        if r["no"] and (not r.get("weak") or self.history and self.history[-1] == r["no"]):
            self.renew(now); self.history.append(r["no"]); self.take(r, look)
            return True
        if r["no"]:
            self.history.append(r["no"])
        # 3 回続けて確かめられない時。反射などで見た目が少しずつ変わっただけなら番号を保つ
        if self.doubt >= 3 and self.broken and (self.look_c < p["same_corr"] or self.pic_c < p["recheck_sim"]):
            if known:
                self.renew(now)
                return True
            self.status = TENTATIVE       # 絵柄がカタログに無い番号は照合では確かめられないため、要確認にして静止画で読み直す
        return False

    def public(self) -> dict:
        w, h = quad_dims(self.quad)
        # 🤖 AI 修正 (2026-12-29/30): cardNo と occluded を追加
        return {"slot": self.slot, "track": self.id, "gen": self.gen, "cardNo": self.no or UNK, "no": self.no, "name": self.name, "status": self.status,
                **({"candidates": self.cands} if self.cands else {}),      # 🤖 AI 追記 (2026-12-31)
                "conf": round(self.conf, 3), "sources": self.sources, "clipped": self.clipped, "occluded": self.occluded,
                "quad": [[round(float(x), 1), round(float(y), 1)] for x, y in self.quad],
                "card_px": round(h), "attempts": self.attempts}


def look_of(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    dst = np.float32([[0, 0], [LOOK_W, 0], [LOOK_W, LOOK_H], [0, LOOK_H]])
    g = cv2.warpPerspective(img, cv2.getPerspectiveTransform(quad.astype(np.float32), dst), (LOOK_W, LOOK_H), flags=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)


def look_corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def _covered_by(q_base: np.ndarray, q_other: np.ndarray) -> bool:
    if quad_iou(q_base, q_other) >= 0.12:
        return True
    area = float(cv2.contourArea(q_base.astype(np.float32)))
    if area <= 1.0:
        return False
    inter = float(cv2.intersectConvexConvex(q_base.astype(np.float32), q_other.astype(np.float32))[0])
    return inter / area >= 0.25


# 🤖 AI 追記 (2026-12-31)
def _seen_corr(t: Track, cur: np.ndarray, others: list, scale: float) -> tuple[float | None, float]:
    """t のうち others に隠れていない部分が、識別した時の見た目と合うか。戻り値: (相関。見える部分が少ない・模様が無い時は None, 見えている割合)"""
    M = cv2.getPerspectiveTransform((t.quad * scale).astype(np.float32), np.float32([[0, 0], [LOOK_W, 0], [LOOK_W, LOOK_H], [0, LOOK_H]]))
    vis = np.full((LOOK_H, LOOK_W), 255, np.uint8)
    for q in others:
        cv2.fillConvexPoly(vis, np.round(cv2.perspectiveTransform((q * scale).reshape(-1, 1, 2).astype(np.float32), M)).astype(np.int32), 0)
    m = cv2.erode(vis, np.ones((3, 3), np.uint8)) > 0      # 境目は上のカードがにじむため除く
    seen = float(m.mean())
    return (None if seen < 0.15 or t.look[m].std() < 8 else look_corr(cur[m], t.look[m])), seen


class Tracker:
    def __init__(self, params: dict):
        self.p = params                   # エンジンと共有し、実行中の変更をそのまま使う
        for k, v in (("occluded_keep_s", 12.0), ("recheck_corr", 0.85), ("same_corr", 0.80), ("recheck_sim", 0.75)):
            params.setdefault(k, v)
        self.tracks: list[Track] = []
        self.seq = 0

    # 🤖 AI 修正 (2026-12-31): 前のカードの番号が残る・同じカードが 2 枚になる不具合への対策として、対応付けと遮蔽の判断を見直し
    def update(self, dets: list[Detection], small: np.ndarray, scale: float, now: float, on_swap=None, moved: bool = False) -> list[Track]:
        """small/scale: 検出に使った縮小画像 (見た目の変化確認用)。moved: 画像の大きさ・向きが変わり、前フレームの位置が使えない。"""
        p = self.p
        looks: dict[int, list] = {}
        used_t, used_d = set(), set()

        def fit(t: Track, di: int) -> tuple[float, np.ndarray]:
            """検出 di をカード t とみなした時の (見た目の相関, 四隅)。上下の向きは見た目の合う方を採る。"""
            if di not in looks:
                q = order_quad(dets[di].quad)
                looks[di] = [(c, look_of(small, c * scale)) for c in (q, np.roll(q, 2, 0))]
            return max(((look_corr(lk, t.look), q) for q, lk in looks[di]), key=lambda x: x[0])

        def swapped(t: Track, c: float):
            if on_swap:
                on_swap(t, c)
            t.renew(now)

        def gone(t: Track, cur: np.ndarray, others: list) -> tuple[bool, float | None, float]:
            """重なりで隠れていない部分が 1 秒続けて別の見た目なら、そのカードはもう無い。戻り値: (無いか, 見えている部分の相関, 見えている割合)"""
            c, seen = _seen_corr(t, cur, others, scale)
            if c is None or c >= p["swap_corr"]:
                t.bad_since = 0.0
                return False, c, seen
            t.bad_since = t.bad_since or now
            return now - t.bad_since >= 1.0, c, seen

        def assign(ti: int, di: int):
            t, d = self.tracks[ti], dets[di]
            used_t.add(ti); used_d.add(di)
            q = _align(d.quad, t.quad)
            jump = moved or np.abs(q - t.quad).max() > 0.08 * quad_dims(q)[1]
            if jump and t.look is not None:
                q = fit(t, di)[1]
            t.quad = q if jump else (0.5 * t.quad + 0.5 * q).astype(np.float32)
            t.broken |= t.miss > 1                        # 途切れた間に置き替えられた可能性がある
            t.last, t.hits, t.miss, t.clipped, t.buried = now, t.hits + 1, 0, d.clipped, False
            if t.look is None:
                t.occluded = False
                return
            cur = look_of(small, t.quad * scale)
            others = [o.quad for k, o in enumerate(dets) if k != di and _covered_by(t.quad, o.quad)] if t.no else []
            if others:                                    # 他のカードが重なっている間は、隠れていない部分だけで差し替えを判断する
                if not t.occluded:
                    t.occluded_since = now
                t.occluded, t.look_bad = True, 0
                bad, c, _ = gone(t, cur, others)
                if bad and not t.inflight:
                    swapped(t, c)
                return
            t.occluded, t.occluded_since, t.bad_since = False, 0.0, 0.0
            if t.inflight:
                return
            c = t.look_c = look_corr(cur, t.look)
            t.broken |= c < p["swap_corr"]
            t.look_bad = t.look_bad + 1 if c < p["swap_corr"] else 0
            if t.look_bad >= p["swap_frames"]:
                swapped(t, c)
            elif not t.no and c < p["recheck_corr"]:      # 番号の出なかった枠は、見た目が変われば待たずに識別し直す
                t.next_try = min(t.next_try, now + 2.0)

        # 1) 位置で対応付ける
        pairs = []
        for ti, t in enumerate(() if moved else self.tracks):
            size = quad_dims(t.quad)[0]
            for di, d in enumerate(dets):
                iou = quad_iou(t.quad, d.quad)
                dist = float(np.hypot(*(t.quad.mean(0) - d.quad.mean(0)))) / max(size, 1)
                if iou > 0.2 or dist < 0.45:
                    pairs.append((iou - dist * 0.5, ti, di, iou, dist))
        for _, ti, di, iou, dist in sorted(pairs, reverse=True):
            if ti in used_t or di in used_d:
                continue
            t = self.tracks[ti]
            # 🤖 AI 追記 (2026-12-30): P2.1 識別済みカードに別カードが部分重なりした単一枠を「移動」と誤認せず、下側を遮蔽保持して上側を新規追跡
            # 🤖 AI 修正 (2026-12-31): 中心と大きさが同じなら、その場で回した・真上に重ねたとみなす (下側として残すと同じ番号が 2 つ出た)
            ratio = cv2.contourArea(dets[di].quad) / max(cv2.contourArea(t.quad), 1.0)
            if (t.no and t.look is not None and not t.inflight and iou < 0.65 and not (dist < 0.15 and 0.75 < ratio < 1.33)
                    and fit(t, di)[0] < p["swap_corr"]):
                continue
            assign(ti, di)
        # 2) 位置で決まらない識別済みカードを、見た目で探す (撮影範囲が大きく動いた・画像の大きさや向きが変わった・カードを動かした)
        rest = [(*fit(t, di), ti, di) for ti, t in enumerate(self.tracks) if ti not in used_t and t.no and t.look is not None
                for di in range(len(dets)) if di not in used_d]
        for c, _q, ti, di in sorted(rest, key=lambda x: -x[0]):
            if c >= p["same_corr"] and ti not in used_t and di not in used_d:
                assign(ti, di)
        # 3) 検出の無い枠: 別カードに覆われた物だけ保持する
        for ti, t in enumerate(self.tracks):
            if ti in used_t:
                continue
            t.miss += 1
            others = [] if moved else [d.quad for d in dets if _covered_by(t.quad, d.quad)]
            if t.no and t.hits >= p["min_hits"] and others:
                bad, c, seen = gone(t, look_of(small, t.quad * scale), others) if t.look is not None else (False, None, 1.0)
                if not t.occluded or (c is not None and c >= p["recheck_corr"]):      # 見えている部分が変わらない間は保持を続ける
                    t.occluded_since = now
                t.occluded, t.look_bad = not bad, 0
                # 束の一番上を替えると、前のカードの番号が新しい番号と並んで 12 秒残った。上のカードがどけば、番号はすぐに戻る
                t.buried = seen < 0.15 and now - t.occluded_since >= 1.0
                if bad:
                    t.last = 0.0
            elif t.occluded or moved:
                # 上側カードが移動したのに下側カードも消えていた場合は速やかに失効させ残留を防ぐ
                t.occluded, t.occluded_since = False, 0.0
                t.last = 0.0 if moved else min(t.last, now - p["keep_s"] * 0.5)
        self.tracks = [
            t for t in self.tracks
            if (t.occluded and now - t.occluded_since <= p["occluded_keep_s"])
            or (now - t.last <= (p["keep_s"] if t.hits >= p["min_hits"] else 0.35))
        ]
        for di, d in enumerate(dets):
            if di not in used_d:
                self.seq += 1
                self.tracks.append(Track(self.seq, d.quad.copy(), now, now, clipped=d.clipped, since=now))
        # 1 枚のカードに大きい枠と断片の枠が付くと、照合は断片にも同じ番号か UNK を返す (実機で 1 枚が 2 件、UNK が 3 件表示された)
        whole: list[Track] = []
        for t in sorted(self.tracks, key=lambda t: -cv2.contourArea(t.quad)):
            # 番号の無い枠は、カードの 6 割より小さい時だけ断片とみなす (同じ大きさなら、上に載った・差し替わった別のカード)
            t.piece = any((u.no == t.no if t.no else cv2.contourArea(t.quad) < 0.6 * cv2.contourArea(u.quad)) and is_piece(t.quad, u.quad, bool(t.no)) for u in whole)
            if t.no and not t.piece:
                whole.append(t)
        for t in self.tracks:
            t.piece |= not t.no and edge_scrap(t.quad, (small.shape[1] / scale, small.shape[0] / scale), [u.quad for u in whole])
        self._slots()
        return self.visible()

    def visible(self) -> list[Track]:
        return sorted((t for t in self.tracks if t.hits >= self.p["min_hits"] and not (t.piece or t.buried)), key=lambda t: t.slot)

    def _slots(self):
        """画面の左上から右下へ、行ごとに 1,2,...6 と番号を振る。"""
        for i, t in enumerate(reading_order([t for t in self.tracks if t.hits >= self.p["min_hits"] and not (t.piece or t.buried)], lambda t: t.quad), 1):
            t.slot = i


class StillPlan:
    """🤖 AI 追記 (2026-12-30): 自動スチルを撮る時機と、届いた結果を今の映像へ付けてよいかの判断。
    撮っても結果が増えない間は間隔を倍々に延ばし (4, 8, 16, 32, 64 秒)、新しいカードが現れたら 4 秒へ戻す。
    検出の途切れで追跡番号は変わるため、「もう撮った物」は No か見た目で見分ける。"""
    SAME = 0.85      # 同じ物とみなす見た目の相関。固定カメラの同じ物は 0.86 以上。番号の違うカードどうしで 0.85 以上は 1.5% (カタログ 106,855 組)

    def __init__(self):
        self.idle = 0                    # 結果が増えなかった連続回数
        self.seen: list[list] = []       # もう撮った物: [No, 見た目, 最後に見えた時刻]
        self.unread: list[list] = []     # 映像の題名 OCR で読めなかった物: [見た目, 回数, 時刻]
        self.view = self.ref = self.was = None      # (時刻, 縮小映像, 縮小率, 各枠): 最新 / 端末へ撮影を頼んだ時 / 今届いた静止画を頼んだ時

    def ask(self, cam, tracks: list[Track], small: np.ndarray, scale: float, now: float, p: dict, stages: list) -> bool:
        """今のフレームで撮影を頼むか (毎フレーム、cam.lock 内で呼ぶ)。"""
        self.view = (now, small, scale, [t.quad for t in tracks])
        # 検出が途切れている間は、その場所に写った手や机を新しい物と取り違えないよう、読めていない枠を数えない
        need = [t for t in tracks if (t.status in (UNKNOWN, TENTATIVE, IDENTIFIED) or (t.no and not t.name)) and (t.no or not t.miss)]
        self.seen = [k for k in self.seen if now - k[2] < (12 if k[0] else 60)]
        new, fresh = [], False
        for t in need:
            look = None if t.no else look_of(small, t.quad * scale)
            k = next((k for k in self.seen if (k[0] == t.no if t.no or k[0] else look_corr(k[1], look) >= self.SAME)), None)
            if k:
                k[2] = now
                continue
            new.append([t.no, look, now])
            a, b = sorted(quad_dims(t.quad))          # 小さい・細長い検出の切れ端は、新しいカードの出現とみなさない
            if t.no or (b * scale >= 32 and 1.2 <= b / max(a, 1.0) <= 1.8):
                fresh = True
                if t.id not in cam.still_for:         # 新しいカードが加わったら数え直す。追跡番号が変わっただけの物では数え直さない
                    cam.still_n = 0
        cam.still_for = frozenset(t.id for t in tracks if t.id in cam.still_for or t in need)
        # 印字を読む段 (ocr / llm) を含む構成か、No は決まったが名称が無いカードがある時だけ要求する。PC 画面のスチル要求の間は自動撮影を重ねない
        ok = need and cam.still_ok and not cam.still_busy and not (cam.shot and not cam.shot.claimed.is_set()) and ({"ocr", "llm"} & set(stages) or any(t.no and not t.name for t in need))
        if not ok or cam.still_n >= p["still_max"] or now - cam.last_still <= p["still_interval_s"] * (1 if fresh else 2 ** min(self.idle, 4)):
            return False
        self.idle = 0 if fresh else self.idle
        self.seen += new
        cam.last_still, cam.still_n = now, cam.still_n + 1      # 読めない印字のために撮り続けない (電池と発熱)
        return True

    def sent(self, now: float):
        """端末へ撮影を頼んだ時の映像を控える。先に頼んだ分が届いていなければ、そちらを残す (20 秒届かなければ失敗とみなす)。"""
        if self.ref is None or now - self.ref[0] > 20:
            self.ref = self.view

    def result(self, rs: list[dict], tracks: list[Track], now: float):
        """静止画の結果 rs に、表示中の tracks に無い No (同じ No は枚数も比べる) があれば、間隔を元へ戻す。"""
        self.was, self.ref = self.ref, None
        nos = [r["no"] for r in rs if r["no"]]
        self.idle = 0 if Counter(nos) - Counter(t.no for t in tracks) else self.idle + 1
        self.seen = [k for k in self.seen if k[0] not in nos] + [[n, None, now] for n in set(nos)]
        for t in tracks:                              # 静止画でも確かめられた遮蔽カードは、保持の期限を数え直す
            if t.occluded and t.no in nos and self.same(t.quad, 0.9):
                t.occluded_since = now

    def again(self, no: str):
        """番号が疑わしくなったカードを、もう撮った物から外す (4 秒間隔で撮り直す)。🤖 AI 追記 (2026-12-31)"""
        self.seen = [k for k in self.seen if k[0] != no]

    def same(self, quad: np.ndarray, least: float = SAME) -> bool:
        """今の映像の枠 quad の中身が、届いた静止画を頼んだ時からあった物か。カメラが動いた場合のため、頼んだ時の各枠とも比べる。"""
        if not self.was:                              # 端末のボタンで撮った分。処理中は映像を止めているので、届いた時のまま
            return True
        _, old, s0, quads = self.was
        _, small, s, _ = self.view
        look = look_of(small, quad * s)
        return any(look_corr(look, look_of(old, q * s0)) >= least for q in (quad, *quads))

    def trim(self, stages: list, look: np.ndarray) -> list:
        """映像で 2 度読めなかった物には、60 秒は OCR の段 (題名 1 回 0.6〜2.5 秒) を省く。特徴照合は続ける。"""
        return [x for x in stages if x != "ocr" or not any(k[1] >= 2 and look_corr(k[0], look) >= self.SAME for k in self.unread)]

    def tried(self, r: dict, look: np.ndarray):
        """時間のかかる OCR でも読めなかった物を控える。"""
        now = self.view[0] if self.view else 0.0
        self.unread = [k for k in self.unread if now - k[2] < 60]
        if not r["no"] and any(x["stage"].startswith("ocr") and x.get("ms", 0) > 50 for x in r["stages"]):
            k = next((k for k in self.unread if look_corr(k[0], look) >= self.SAME), None)
            if k:
                k[1], k[2] = k[1] + 1, now
            else:
                self.unread.append([look, 1, now])


def reading_order(items, quad_of):
    items = sorted(items, key=lambda t: float(quad_of(t)[:, 1].mean()))
    rows: list[list] = []
    for t in items:
        q = quad_of(t); cy = float(q[:, 1].mean()); hgt = float(np.ptp(q[:, 1]))
        if rows and cy - float(np.mean([quad_of(o)[:, 1].mean() for o in rows[-1]])) < 0.5 * hgt:
            rows[-1].append(t)
        else:
            rows.append([t])
    return [t for r in rows for t in sorted(r, key=lambda t: float(quad_of(t)[:, 0].mean()))]


def _align(q: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """頂点の開始位置を直前フレームに合わせる (向きの反転によるちらつき防止)。"""
    q = order_quad(q)
    w, h = quad_dims(q)
    ks = (0, 2) if h > 1.12 * w else range(4)      # 🤖 AI 修正 (2026-12-31): 90 度回すと縦横が入れ替わったまま追跡し、潰れた絵柄を学習していた
    return min((np.roll(q, k, 0) for k in ks), key=lambda c: float(np.abs(c - ref).sum())).astype(np.float32)
