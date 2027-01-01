# 🤖 AI生成 (Claude Opus 5.6): 高解像度静止画の結果を、自動学習と映像側の追跡へ反映する (2026-12-31 に engine.py から分離)
"""静止画は映像より細かく写るため、番号が食い違う時は静止画を優先する。認識に 1.5〜20 秒かかるので、撮った後に替わったカードへは付けない。"""
from __future__ import annotations

import cv2
import numpy as np

from . import occlude
from .catalog import THUMB_H, THUMB_W, identify_by_title_readings, similarity
from .detect import crop_quad, order_quad, quad_dims, quad_iou
from .tracker import CONFIRMED, IDENTIFIED, TENTATIVE, UNKNOWN, VERIFIED, Track, _covered_by, look_of


def thumb_of(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    return cv2.resize(crop_quad(img, order_quad(quad), THUMB_W * 5, THUMB_H * 5)[0], (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)


def likeness(a: np.ndarray, b: np.ndarray) -> tuple[float, bool]:
    """縮小絵柄どうしの (類似度, a が b に対して上下逆か)。"""
    up, down = similarity(a, b), similarity(cv2.rotate(a, cv2.ROTATE_180), b)
    return max(up, down), down > up


def align(a: np.ndarray, b: np.ndarray) -> np.ndarray | None:
    """🤖 AI 追記 (2026-12-31): 静止画 a の座標を映像 b の座標へ移す行列 (2x3)。写っている物の特徴点どうしを対応付ける。求まらない時は None"""
    sift, xs = cv2.SIFT_create(800), []
    for im in (a, b):
        s = min(1.0, 640 / max(im.shape[:2]))
        k, d = sift.detectAndCompute(cv2.cvtColor(cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY), None)
        if d is None or len(k) < 12:
            return None
        xs.append((np.float32([p.pt for p in k]) / s, d))
    ok = [(m[0].queryIdx, m[0].trainIdx) for m in cv2.BFMatcher().knnMatch(xs[0][1], xs[1][1], k=2) if len(m) == 2 and m[0].distance < 0.75 * m[1].distance]
    if len(ok) < 12:
        return None
    i, j = zip(*ok)
    A, good = cv2.estimateAffinePartial2D(xs[0][0][list(i)], xs[1][0][list(j)], ransacReprojThreshold=0.006 * max(b.shape[:2]))
    return A if A is not None and good.sum() >= 12 else None


def compare(t: Track, img: np.ndarray, now: float):
    """🤖 AI 追記 (2026-12-31): 番号を確かめた時の絵柄と、1 秒ごとに比べる。

    明暗の配置が似たカードどうし (26RSD03-002 と 26RBS01-116) は見た目の相関が 0.90 で、替えても前の番号が残った。
    縮小絵柄の類似度なら、番号の違うカードどうしは最大 0.65 (公式画像 460 件どうしの 105,474 組)。
    """
    if not t.no or t.look is None or t.occluded or now < t.pic_at or (t.pic is None and t.look_c < 0.95):
        return
    x = thumb_of(img, t.quad); t.pic_at = now + 1.0
    if t.pic is None:                               # 識別が終わった次のフレーム。見た目が識別した時のままの時だけ、基準にする
        t.pic = x
    else:
        t.pic_c = likeness(x, t.pic)[0]


class Readings:
    """印字の読みの控え。1 回の誤読を覚え込まないよう、別の画像でも同じ絵柄を同じ No と読めたかを調べる。"""

    def __init__(self, limit: int = 200):
        self.seen: dict[str, list[tuple]] = {}      # No -> [(縮小絵柄, どの画像か)]
        self.limit = limit

    def again(self, no: str, thumb: np.ndarray, source) -> bool:
        """別の画像 (source) で同じ読みが既にあるか。今回の読みも控える。"""
        olds = self.seen.pop(no, [])
        self.seen[no] = [(thumb, source), *olds][:4]
        while len(self.seen) > self.limit:
            self.seen.pop(next(iter(self.seen)))
        return any(s != source and likeness(thumb, t)[0] >= 0.6 for t, s in olds)


def title_agrees(eng, img: np.ndarray, quad: np.ndarray, no: str) -> bool | None:
    """題名の印字が、No の公式名と合うか。No と題名は別々の印字なので、両方が合えば誤読ではない。読めない・公式名が無い時は None"""
    if no not in eng.catalog.official or quad_dims(quad)[1] < eng.params["title_min_px"]:
        return None
    o = eng.ocr()
    with eng.gate:
        hit = identify_by_title_readings(eng.catalog, o.read_title_candidates(img, quad)) if hasattr(o, "read_title_candidates") else None
    return no in hit["nos"] if hit else None


def learn(eng, img: np.ndarray, dets: list, rs: list[dict], source):
    """印字で番号を決めたカードの絵柄を覚え、以後は映像の照合だけで出せるようにする。

    以前は確度 0.55 以上の読みを 1 回で覚えたため、誤読が固定された。今は次のどれかを満たす時だけ覚える:
    公式画像と絵柄が合う (_learn 内で確認) / 題名も公式名と合う / 確度 ocr_sure 以上の同じ読みが 2 枚の画像で続き、題名とも食い違わない。
    """
    p = eng.params
    if not p["auto_learn"]:
        return
    for d, r in zip(dets, rs):
        no = r["no"]
        w, h = quad_dims(d.quad)
        # 重なり・画面端で欠けた絵柄や、縦横比がカードと違う枠 (2 枚の連結など) は覚えない
        if (not no or "visual" in r["sources"] or r["conf"] < p["learn_conf"] or r.get("occluded") or d.clipped
                or not 1.22 <= h / max(w, 1.0) <= 1.62 or not eng.catalog.listed(no)):
            continue
        flip = next((s.get("flip") for s in r["stages"] if s.get("no") == no), False)
        twice = r["conf"] >= p["ocr_sure"] and eng.readings.again(no, thumb_of(img, d.quad), source)      # 確度の低い読みは回数に数えない
        if no not in eng.catalog.pictured():
            agree = None if "ocr_name" in r["sources"] else title_agrees(eng, img, d.quad, no)
            if agree is False or not (agree or twice):      # 題名が別のカードを指す時は、同じ読みが続いても覚えない
                continue
        eng._learn(no, r["name"], img, d.quad, "auto", bool(flip))


def strength(x) -> int:
    """番号の確からしさの順位 (絵柄と印字の一致 > 絵柄 > 印字だけ)。x: (状態, 根拠)"""
    status, sources = x
    if status in (CONFIRMED, VERIFIED):
        return 4
    return (2 if "visual" in sources else 0) + (status == IDENTIFIED)


def apply(t: Track, r: dict, look: np.ndarray, now: float, same: bool):
    """対応の付いた静止画の結果を、映像側の枠へ反映する (cam.lock 内で呼ぶ)。same: 静止画と今の映像が、同じカードといえるほど似ているか"""
    new, old = strength((r["status"], r["sources"])), strength((t.status, t.sources))
    if t.status == CONFIRMED:                       # 人の訂正は変えない
        return
    if not r["no"]:
        if not t.no and r["name"]:                  # 題名だけ読めた (同じ名称の番号が複数ある)
            t.name, t.cands = r["name"], list(r.get("candidates") or [])
        return
    t.still_at = now
    if t.no == r["no"]:
        if same and not t.occluded:                                  # 今の見た目で確かめ直せた
            t.sure(look)
        if new > old:
            t.status, t.sources = r["status"], list(r["sources"])
        t.conf, t.name = max(t.conf, r["conf"]), t.name or r["name"]
    elif not t.no or new >= old:
        t.history.clear()
        t.take(r, look)
    else:                                           # 映像の絵柄照合と食い違う: 今の映像で照合し直して決める
        t.pic_c, t.pic_at, t.next_try, t.broken = 0.0, now + 2.0, 0.0, True      # 🤖 AI 修正 (2026-12-31): look_c は次のフレームで計算し直され、照合し直しが始まらなかった


def pair(cam, img: np.ndarray, dets: list, p: dict, at: float) -> list[tuple]:
    """静止画の検出番号と映像の追跡カードを、縮小絵柄の類似度で 1 対 1 に対応付ける (cam.lock 内で呼ぶ)。戻り値: (番号, 枠, 類似度, 上下逆か)

    処理中も映像は進む。撮影を頼んだ後に替わった・現れた枠 (at: 静止画が届いた時刻) には、同じ絵柄といえる still_same 以上の時だけ付ける。
    番号の違うカードどうしの類似度は、カタログ 106,855 組で最大 0.65 だった。
    """
    if cam.frame is None:
        return []
    live = [(t, thumb_of(cam.frame, t.quad)) for t in cam.trk.visible()]
    cand = [(*likeness(a, x), i, k) for i, a in enumerate(thumb_of(img, d.quad) for d in dets) for k, (_, x) in enumerate(live)]
    out, used_i, used_k = [], set(), set()
    for v, turn, i, k in sorted(cand, reverse=True):
        t = live[k][0]
        if v >= p["still_sim"] and i not in used_i and k not in used_k and (v >= p["still_same"] or (t.since <= at and cam.plan.same(t.quad))):
            used_i.add(i); used_k.add(k); out.append((i, t, v, turn))
    return out


def place(eng, cam, img: np.ndarray, dets: list, rs: list[dict], left: list[int], A: np.ndarray, small: np.ndarray, s: float, now: float):
    """🤖 AI 追記 (2026-12-31): 静止画では読めたが、映像の枠と絵柄で対応の付かなかったカード left を、映像の同じ場所へ付ける (cam.lock 内で呼ぶ)。

    束の厚みなどで映像の枠がずれる場所では、静止画が毎回読めても映像は UNK のままだった。A: align の行列
    """
    for i in left:
        q = cv2.transform(np.float32(dets[i].quad)[:, None], A)[:, 0].astype(np.float32)
        if likeness(thumb_of(cam.frame, q), thumb_of(img, dets[i].quad))[0] < eng.params["still_same"]:      # 撮った後に動いた・替わった
            continue
        iou, k = max(((quad_iou(t.quad, q), k) for k, t in enumerate(cam.trk.tracks)), default=(0.0, -1))
        t = cam.trk.tracks[k] if iou >= 0.2 else None
        if t and (t.occluded or t.status == CONFIRMED or t.no and (t.no == rs[i]["no"] or iou < 0.5)):       # 番号の出ている枠は、同じ場所で番号が食い違う時だけ
            continue
        if t is None:
            cam.trk.seq += 1
            t = Track(cam.trk.seq, q, now, now, hits=eng.params["min_hits"], since=now); cam.trk.tracks.append(t)
        if not t.no:                                # 以後のフレームも、この位置を枠として使う
            t.quad, look = q, look_of(small, q * s)
            cam.scene["hits"] = [h for h in cam.scene["hits"] if quad_iou(h[0], q) < 0.3] + [(q, look)]
        apply(t, rs[i], look_of(small, t.quad * s), now, True)


def reflect(eng, cam, img: np.ndarray, dets: list, rs: list[dict], at: float, now: float):
    """静止画の結果を映像側の追跡へ反映する。at: 静止画が届いた時刻"""
    def rest(found):
        return [i for i, r in enumerate(rs) if r["no"] and i not in {f[0] for f in found}]
    with cam.lock:
        frame, left = cam.frame, rest(pair(cam, img, dets, eng.params, at))
    A = align(img, frame) if left and frame is not None else None      # 0.1〜0.3 秒かかるため、映像の処理を止めずに行う
    with cam.lock:
        found = pair(cam, img, dets, eng.params, at)
        if cam.frame is not None:
            s = min(1.0, 320 / max(cam.frame.shape[:2]))
            small = cv2.resize(cam.frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        corners = []
        for i, t, v, turn in found:
            corners.append((np.roll(order_quad(dets[i].quad), 2 if turn else 0, 0), order_quad(t.quad)))
            apply(t, rs[i], look_of(small, t.quad * s), now, v >= eng.params["still_same"])
        # 画面端で切れたカードも一部しか見えないが、上に別のカードは無い。隠れたカードとして足すと、1 秒足らずで消えた
        alone = [i for i in rest(found) if not any(_covered_by(dets[i].quad, d.quad) for j, d in enumerate(dets) if j != i)]
        if A is not None:
            place(eng, cam, img, dets, rs, alone, A, small, s, now)
        occlude.inject_still_occluded_tracks(cam, img, dets, rs, {f[0] for f in found} | set(alone), eng.params["min_hits"], occlude.still_to_live(corners) if A is None else A)
        for t in cam.trk.tracks:
            if t.status == UNKNOWN:
                t.next_try = 0.0
        eng._sync_names(cam)
        cam.cards = [t.public() for t in cam.trk.visible()]
    with cam.cond:
        cam.cond.notify_all()


def after_still(eng, cid: str, img: np.ndarray, dets: list, rs: list[dict], still_res: dict | None, at: float | None, now: float):
    """at: 静止画が届いた時刻、now: 認識が終わった時刻"""
    cam = eng.cam(cid)
    at = now if at is None else at
    cam.last_still = now
    # 🤖 AI 追記 (2026-12-28): 最新の高解像度静止画と解析内訳を保持し、未検出/未認識時は自動で診断スナップショットを採取
    with cam.lock:
        if at >= cam.still_at:                      # 🤖 AI 修正 (2026-12-31): 重なった静止画は、後に届いた方を最新とする (先に届いた方の認識が後に終わると、古い画像へ戻った)
            cam.still_img, cam.still_res, cam.still_ts, cam.still_at = img.copy(), still_res, now, at
        # 🤖 AI 追記 (2026-12-30): 表示中に無い No が得られたかどうかで、次の自動スチルまでの間隔を決める
        cam.plan.result(rs, cam.trk.visible(), now)
    if dets:
        learn(eng, img, dets, rs, ("still", at))
        reflect(eng, cam, img, dets, rs, at, now)
    else:                                           # 🤖 AI 修正 (2026-12-28): 0枚検出時は静止画リトライ回数を消費しない
        cam.still_n = max(0, cam.still_n - 1)
    # 🤖 AI 追記 (2026-12-28): 静止画で未認識カードが残った・何も検出しなかった場合は診断スナップショットを採取 (10秒間隔上限)
    if eng.persist and not all(r["no"] for r in rs or [{"no": None}]) and now - cam.last_auto_snap >= 10.0:
        cam.last_auto_snap = now
        try:
            eng.snapshot(cid, "auto_still_unresolved" if dets else "auto_still_zero_det")
        except Exception:  # noqa: BLE001
            pass
