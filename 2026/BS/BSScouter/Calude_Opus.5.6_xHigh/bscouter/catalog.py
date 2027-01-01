# 🤖 AI生成 (Claude Opus 5.6): カードカタログ (局所特徴) の保存・読込・照合
"""公式画像そのものは保存せず、SIFT 特徴 (uint8)・32x46 の縮小絵柄・No/名称だけを保持する。

照合の流れ: 全カードの特徴へ近似最近傍探索 (FLANN) -> カード別に投票 ->
上位候補だけ射影変換 (RANSAC) を求める -> 縮小絵柄との相関で最終確認。
枠デザインが同じ別カードは特徴だけだと紛れるため、相関での確認を必須にしている。
"""
from __future__ import annotations

import difflib
import json
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

CARD_W, CARD_H = 290, 420          # 特徴抽出時の基準カードサイズ (px)
FEATS_PER_CARD = 220
THUMB_W, THUMB_H = 32, 46
# 🤖 AI 追記 (2026-12-31): 画面端で切れたカードに求める、2 位の番号との類似度の差 (特徴点の一致が min_inliers 以上の時、未満の時)。
# 未登録のカードが切れて写る模擬 189,830 通りで、別番号の差が 0.25 以上は 3 通り (最大 0.27。粗い角度の模擬では 0.29)。実機で切れた 039 は一致 14〜29 点・差 0.26〜0.33
CUT_MARGIN, CUT_MARGIN_FEW = 0.25, 0.35
# 🤖 AI 追記 (2026-12-31): 重なって一部しか見えないカードに求める、2 位の番号との差 (絵柄が見えている時、下側の文章の欄だけの時)。
# 文章の欄だけなら、未登録のカードの 6 割に類似度 0.6 以上の別番号がある。採取画像と合成の 92 件で、正しい番号の差は絵柄ありなら 0.099 以上、誤った番号の差は 0.011 以下
PART_LEAD, PART_LEAD_LOW = 0.05, 0.15
THUMB_SIM, THUMB_MARGIN = 0.70, 0.20    # 🤖 AI 追記 (2026-12-30): 縮小絵柄だけで番号を決める条件 (実測: 別番号は最大 0.68 / 0.16、正しい番号は 0.73 / 0.26 以上)


def base_no(card_id: str) -> str:
    """'26RBS01-116_p1' のような版違い識別子をカードNoへ戻す。"""
    return card_id.split("_", 1)[0]


_tls = threading.local()


def _sift(n: int):
    cache = getattr(_tls, "sift", None)
    if cache is None:
        cache = _tls.sift = {}
    if n not in cache:
        cache[n] = cv2.SIFT_create(nfeatures=n, contrastThreshold=0.02, edgeThreshold=12)
    return cache[n]


def extract(gray: np.ndarray, n: int = FEATS_PER_CARD, mask: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(座標 Nx2 float32, RootSIFT 風 uint8 記述子 Nx128)"""
    kps, des = _sift(n).detectAndCompute(gray, mask)
    if des is None or len(kps) == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.uint8)
    des = des[:n]
    xy = np.float32([k.pt for k in kps[:n]])
    s = des / (des.sum(1, keepdims=True) + 1e-6)
    return xy, np.clip(np.sqrt(s) * 512, 0, 255).astype(np.uint8)


def extract_grid(
    gray: np.ndarray,
    rows: int = 3,
    cols: int = 3,
    per_cell: int = 320,
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """🤖 AI 追記 (2026-12-30): 全画面 1 回の SIFT ピラミッドで検出し、グリッドセル毎に上位特徴点を選んで記述子を一括算出する。"""
    sift = _sift(0)
    kps = sift.detect(gray, mask)
    if not kps:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.uint8)
    sh, sw = gray.shape[:2]
    buckets: list[list] = [[] for _ in range(rows * cols)]
    for kp in kps:
        r = min(rows - 1, max(0, int(kp.pt[1] * rows / max(sh, 1))))
        c = min(cols - 1, max(0, int(kp.pt[0] * cols / max(sw, 1))))
        buckets[r * cols + c].append(kp)
    kept = []
    for b in buckets:
        if len(b) > per_cell:
            b.sort(key=lambda k: -k.response)
            b = b[:per_cell]
        kept.extend(b)
    if not kept:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.uint8)
    kept, des = sift.compute(gray, kept)
    if des is None or len(kept) == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.uint8)
    xy = np.float32([k.pt for k in kept])
    s = des / (des.sum(1, keepdims=True) + 1e-6)
    return xy, np.clip(np.sqrt(s) * 512, 0, 255).astype(np.uint8)


def features_from_card(bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """正面向きカード画像 -> (座標, 記述子, 縮小絵柄)"""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    interp = cv2.INTER_AREA if g.shape[0] > CARD_H else cv2.INTER_CUBIC
    xy, des = extract(cv2.resize(g, (CARD_W, CARD_H), interpolation=interp))
    return xy, des, cv2.resize(bgr, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """縮小絵柄どうしの類似度 (-1..1)。

    同じ枠デザインの別カードは全体の明暗が似るため、(1) 低周波を除いた全面の相関 と
    (2) 絵柄部分 (上半分) の相関 の平均を使う。
    """
    a = cv2.GaussianBlur(a, (3, 3), 0).astype(np.float32); b = cv2.GaussianBlur(b, (3, 3), 0).astype(np.float32)
    ha = a - cv2.GaussianBlur(a, (0, 0), 5); hb = b - cv2.GaussianBlur(b, (0, 0), 5)
    return 0.5 * _ncc(ha[2:-2, 3:-3], hb[2:-2, 3:-3]) + 0.5 * _ncc(a[3:23, 3:-3], b[3:23, 3:-3])


# 🤖 AI 追記 (2026-12-30): 全カードとの一括比較用
def _thumb_vec(a: np.ndarray) -> np.ndarray:
    """縮小絵柄をベクトルにする。2 つの内積が similarity() と同じ値になる。"""
    a = cv2.GaussianBlur(a, (3, 3), 0).astype(np.float32)
    v = [x - x.mean((0, 1)) for x in ((a - cv2.GaussianBlur(a, (0, 0), 5))[2:-2, 3:-3], a[3:23, 3:-3])]
    return np.concatenate([(x / (np.sqrt(2 * (x * x).sum()) + 1e-6)).ravel() for x in v])


def _ncc(a, b) -> float:
    a = a - a.mean((0, 1)); b = b - b.mean((0, 1))
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


# 🤖 AI 追記 (2026-12-30): カード重なり時、上側カードで隠れていない可視領域だけで正規化平滑化＋縮小絵柄相関を算出
def masked_similarity(a: np.ndarray, b: np.ndarray, vis_mask: np.ndarray, *, min_px: int = 36, min_ratio: float = 0.14) -> float:
    """vis_mask (>0 が露出領域、THUMB_H x THUMB_W) 上の可視ピクセルのみで正規化平滑化類似度を算出する。"""
    from .occlude import masked_similarity_norm
    return masked_similarity_norm(a, b, vis_mask, min_px=min_px, min_ratio=min_ratio)


# 🤖 AI 追記 (2026-12-30): 画面端で切れたカード用。画面外の黒を比べると相関が下がり、写っていても番号が出なかった
def in_frame(H: np.ndarray, w: int, h: int) -> np.ndarray:
    """カード (縮小絵柄の座標) のうち、w x h の画像内に写っている画素を 255 にしたマスク。H はカタログ座標 -> 画像座標。"""
    x, y = np.meshgrid((np.arange(THUMB_W) + 0.5) * CARD_W / THUMB_W, (np.arange(THUMB_H) + 0.5) * CARD_H / THUMB_H)
    p = cv2.perspectiveTransform(np.dstack([x, y]), H)
    return ((p >= 0) & (p < [w, h])).all(2).astype(np.uint8) * 255


# 🤖 AI 追記 (2026-12-30): 見える範囲が狭いと、枠の同じ別番号どうしも 0.9 以上似る。候補 1 枚の相関だけでは番号を決められない
def masked_similarity_all(th: np.ndarray, stack: np.ndarray, vis_mask: np.ndarray, min_px: int = 36, min_ratio: float = 0.14) -> np.ndarray:
    """縮小絵柄 th と全カード (stack: THUMB_H x THUMB_W x 3N) の、可視領域だけの類似度 (N 個)。式は masked_similarity と同じ。"""
    from .occlude import _norm_blur
    m = (vis_mask > 0).astype(np.float32)
    ys, xs = (slice(2, -2), slice(3, -3)) if m.mean() >= 0.30 else (slice(1, -1), slice(1, -1))
    m_all, m_top = vis_mask[ys, xs] > 0, vis_mask[3:23, 2:-2] > 0
    if m.mean() < min_ratio * 0.8 or int(m_all.sum()) < max(min_px, int(m_all.size * min_ratio)):
        return np.full(stack.shape[2] // 3, -1.0, np.float32)

    def parts(im):
        a = _norm_blur(im.astype(np.float32), m, (3, 3), 0)
        hi = (a - _norm_blur(a, m, (0, 0), 5))[ys, xs][m_all]
        return [hi, a[3:23, 2:-2][m_top]] if int(m_top.sum()) >= max(20, int(m_top.size * 0.14)) else [hi]

    def unit(v):                                          # (画素, 3N) -> 色ごとに平均を引き、カードごとに長さ 1
        v = (v - v.mean(0)).reshape(len(v), -1, 3)
        return v / (np.sqrt((v * v).sum((0, 2), keepdims=True)) + 1e-6)

    ref = [unit(v)[:, 0] for v in parts(th)]
    out = [np.mean([np.einsum("pc,pkc->k", r, unit(v)) for r, v in zip(ref, parts(stack[:, :, i:i + 126]))], axis=0)
           for i in range(0, stack.shape[2], 126)]        # OpenCV 5 の上限 128 チャンネルごとに分ける
    return np.concatenate(out)


def part_lead(no: str, known) -> tuple[float, float]:
    """重なったカードに求める差 (絵柄が見えている時、文章の欄だけの時)。known: 同じ場面で決まっている番号。同じカードの 2 枚目なら、似た別番号があっても採る"""
    return (-1.0, -1.0) if no in known else (PART_LEAD, PART_LEAD_LOW)


def visible_similarity(th: np.ndarray, thumbs: list, num: np.ndarray, c: int, vis_mask: np.ndarray, margin: float = CUT_MARGIN, low: float | None = None, **area) -> float:
    """カード c との可視領域だけの類似度。番号を決められない時 (同じ範囲で別の番号とも似ている) は -1。low: 絵柄が写っていない時に求める差 (無ければ決めない)"""
    if float((vis_mask[3:23, 2:-2] > 0).mean()) < 0.14:
        if low is None:
            return -1.0
        margin = low
    sims = masked_similarity_all(th, np.concatenate(thumbs, 2), vis_mask, **area)
    return float(sims[c]) if sims[c] - sims[num != num[c]].max(initial=-1.0) >= margin else -1.0


@dataclass
class Match:
    card_id: str
    no: str
    name: str
    inliers: int
    votes: int
    similarity: float
    score: float
    H: np.ndarray | None            # カタログ座標 -> 入力画像座標
    source: str = "official"
    runner_up: list = field(default_factory=list)
    occluded: bool = False
    ref: np.ndarray | None = None      # 🤖 AI 追記 (2026-12-31): 当たった登録の縮小絵柄。学習の取り消しで、どの登録かを指す


class Catalog:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.ids: list[str] = []
        self.names: list[str] = []
        self.sources: list[str] = []
        self._xy: list[np.ndarray] = []
        self._des: list[np.ndarray] = []
        self._thumb: list[np.ndarray] = []
        self._human: list[bool] = []              # 🤖 AI 追記 (2026-12-31): 人の訂正で覚えた登録か (印字の読みと食い違っても取り消さない)
        self.broken: list[str] = []               # 🤖 AI 追記 (2026-12-31): 読めなかったファイル
        self.save_error = ""                      # 🤖 AI 追記 (2026-12-31): 学習内容を保存できていない理由
        self._flat = None
        self._tvec = None                         # 🤖 AI 追記 (2026-12-30): (_flat, 縮小絵柄のベクトル)
        self._qlock = threading.Lock()
        self.set_codes: set[str] = set()
        # 🤖 AI 追記 (2026-12-28): No -> カード名。公式 (names.json と公式カタログ) を優先し、無い No だけ OCR・人の入力で補う
        self.official: dict[str, str] = {}
        self.official_sets: set[str] = set()
        self.extra: dict[str, str] = {}
        # 🤖 AI 追記 (2026-12-30): Fable 参考のカード名あいまい照合用 2-gram 転置索引 (遅延構築)
        self._name_idx = None

    # ---- 永続化 ----
    def load(self) -> "Catalog":
        with self.lock:
            self.ids, self.names, self.sources, self._xy, self._des, self._thumb, self._human, self.broken = [], [], [], [], [], [], [], []

            # 🤖 AI 修正 (2026-12-31): 1 つのファイルが壊れていても起動する。以前は例外でサーバごと起動できなかった
            def listing(name, key):
                try:
                    return json.loads((self.root / name).read_text("utf-8"))[key]
                except FileNotFoundError:
                    return {}
                except (OSError, ValueError, KeyError, TypeError) as e:
                    self.broken.append(f"{name} ({type(e).__name__})")
                    return {}
            self.official = dict(listing("names.json", "names"))
            # 🤖 AI 追記 (2026-12-29): 公式辞書に収録済みの弾プレフィックス集合（チラシ等の誤OCR自動学習を防止）
            self.official_sets = {k.split("-", 1)[0] for k in self.official if "-" in k}
            self._name_idx = None
            self.extra = {}
            for f in sorted(self.root.glob("*.npz")):
                if f.name.endswith(".tmp.npz"):       # 🤖 AI 追記 (2026-12-31): 旧版が書き込み中に終了した時の残り
                    continue
                src = "learned" if f.name.startswith("learned") else "official"
                try:
                    with np.load(f, allow_pickle=False) as z:
                        ofs = z["ofs"]
                        ids, names, xy, des, th = z["ids"], z["names"], z["xy"], z["des"], z["thumb"]
                        human = z["human"] if "human" in z.files else [False] * len(ids)
                except Exception as e:  # noqa: BLE001
                    self.broken.append(f"{f.name} ({type(e).__name__})")
                    continue
                for i in range(len(ids)):
                    a, b = int(ofs[i]), int(ofs[i + 1])
                    self._append(str(ids[i]), str(names[i]), src, xy[a:b].astype(np.float32), des[a:b], th[i], bool(human[i]))
            self.set_codes = set(listing("set_codes.json", "codes")) or self.set_codes
            self._flat = None
        return self

    def _append(self, cid, name, src, xy, des, thumb, human=False):
        self.ids.append(cid); self.names.append(name); self.sources.append(src)
        self._xy.append(xy); self._des.append(des); self._thumb.append(thumb); self._human.append(human)
        if name:
            (self.extra if src == "learned" else self.official).setdefault(base_no(cid), name)

    @staticmethod
    def save_npz(path: Path, items: list[tuple], **extra):
        ofs = np.cumsum([0] + [len(i[2]) for i in items]).astype(np.int32)
        tmp = path.with_suffix(".tmp")            # 🤖 AI 修正 (2026-12-31): *.npz だと、書き込み中に終了した残りを次の起動で読もうとして失敗する
        try:
            with open(tmp, "wb") as f:
                np.savez_compressed(
                    f, ids=np.array([i[0] for i in items]), names=np.array([i[1] for i in items]), ofs=ofs,
                    xy=np.concatenate([i[2] for i in items]).astype(np.float16),
                    des=np.concatenate([i[3] for i in items]), thumb=np.stack([i[4] for i in items]), **extra)
            tmp.replace(path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def __len__(self):
        return len(self.ids)

    def numbers(self) -> set[str]:
        return {base_no(i) for i in self.ids}

    def name_of(self, no: str) -> str:
        return self.official.get(no) or self.extra.get(no, "")

    # 🤖 AI 追記 (2026-12-28): 名称が空のまま学習されたカードを補完し、learned.npz にも書き戻す
    def set_name(self, no: str, name: str, persist: bool = True, human: bool = False) -> bool:
        """公式名の無い No に名称を付ける。人の入力は OCR の読みを上書きする。戻り値: 変更の有無"""
        with self.lock:
            if not name or no in self.official or (self.extra.get(no) and not human) or self.extra.get(no) == name:
                return False
            self.extra[no] = name
        self.repair_names(persist)
        return True

    def repair_names(self, persist: bool = True) -> list[str]:
        """学習済みカードの名称を name_of に揃える (空名の補完、OCR の誤読を公式名へ訂正)。戻り値: 直した No"""
        fixed = []
        with self.lock:
            for k, (i, n, s) in enumerate(zip(self.ids, self.names, self.sources)):
                want = self.name_of(base_no(i))
                if s == "learned" and want and n != want:
                    self.names[k] = want; fixed.append(base_no(i))
            if fixed and persist:
                self._save_learned()
        return fixed

    def search(self, q: str, limit: int = 200) -> list[tuple[str, str]]:
        """No または名称の部分一致。特徴が未登録でも公式名があれば候補に出す。"""
        q = q.upper()
        with self.lock:
            known = {**dict.fromkeys(self.numbers(), ""), **self.extra, **self.official}
        return sorted((k, v) for k, v in known.items() if q in k or q in v.upper())[:limit]

    # 🤖 AI 修正 (2026-12-31): 保存できない時 (空き容量不足・他のソフトが使用中) も認識を続ける。内容はメモリに残り、次に学習した時に書き直す
    def _save_learned(self):
        rows = [((i, n, x, d, t), h) for i, n, s, x, d, t, h in
                zip(self.ids, self.names, self.sources, self._xy, self._des, self._thumb, self._human) if s == "learned"][-400:]
        p = self.root / "learned.npz"
        try:
            bad = [b for b in self.broken if b.startswith(p.name)]
            if bad and p.exists():                    # 読めなかった前の内容を上書きで失わない
                p.replace(p.with_suffix(".npz.bad"))
            if rows:
                self.save_npz(p, [r for r, _ in rows], human=np.array([h for _, h in rows]))
            else:
                p.unlink(missing_ok=True)
            self.broken = [b for b in self.broken if b not in bad]
            self.save_error = ""
        except OSError as e:
            self.save_error = f"{type(e).__name__}: {e}"

    def learn(self, no: str, name: str, card_bgr: np.ndarray, persist: bool = True, human: bool = False) -> int:
        """利用者の訂正、または高解像度で読めた No から特徴を登録する。"""
        xy, des, thumb = features_from_card(card_bgr)
        if len(xy) < 12:
            return 0
        with self.lock:
            if human:                                 # 同じ絵柄を別の No で覚えていれば、最後の訂正を優先して取り消す
                self._forget(no, thumb)
            self._append(no, self.official.get(no) or name or self.name_of(no), "learned", xy, des, thumb, human)
            self._flat = None
            if persist:
                self._save_learned()
        return len(xy)

    # 🤖 AI 追記 (2026-12-31): 自動学習の向きと絵柄の確認 (実機では 3 件中 2 件が上下逆・一部隠れのまま登録された)
    def learn_turn(self, no: str, card_bgr: np.ndarray, flip: bool, min_sim: float) -> bool | None:
        """180 度回して登録すべきか。公式画像がある番号は絵柄の合う向きを返し、どちらも合わなければ None。無ければ OCR で読めた向き (flip) に従う。"""
        with self.lock:
            refs = [t for i, s, t in zip(self.ids, self.sources, self._thumb) if s != "learned" and base_no(i) == base_no(no)]
        if not refs:
            return flip
        a = cv2.resize(card_bgr, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA); b = cv2.rotate(a, cv2.ROTATE_180)
        up, down = max(similarity(a, r) for r in refs), max(similarity(b, r) for r in refs)
        return None if max(up, down) < min_sim else down > up

    # 🤖 AI 追記 (2026-12-31)
    def listed(self, no: str) -> bool:
        """公式辞書に収録済みの弾なのに載っていない番号 (チラシ等の誤読) でないか。"""
        return no.split("-", 1)[0] not in self.official_sets or no in self.official

    def pictured(self) -> set[str]:
        """公式画像の特徴がある番号。"""
        with self.lock:
            return {base_no(i) for i, s in zip(self.ids, self.sources) if s != "learned"}

    def taught(self, thumb: np.ndarray) -> bool:
        """人の訂正で覚えた登録か。"""
        with self.lock:
            return any(t is thumb and h for t, h in zip(self._thumb, self._human))

    def auto_learned(self, m: Match) -> bool:
        """照合で当たった登録が、自動学習で覚えた物か (公式画像・人の訂正なら False)。"""
        with self.lock:
            return any(t is m.ref and s == "learned" and not h for t, s, h in zip(self._thumb, self.sources, self._human))

    def unlearn(self, m: Match, persist: bool = True) -> bool:
        """印字の読みと食い違った自動学習を取り消す。誤読を 1 度覚えると、以後は正しく読めても直らなかった。"""
        with self.lock:
            if not self.auto_learned(m):
                return False
            self._keep([i for i, t in enumerate(self._thumb) if t is not m.ref])
            if persist:
                self._save_learned()
        return True

    def _keep(self, idx: list[int]):
        for k in ("ids", "names", "sources", "_xy", "_des", "_thumb", "_human"):
            v = getattr(self, k); setattr(self, k, [v[i] for i in idx])
        self._flat = None

    def _forget(self, no: str, thumb: np.ndarray):
        turned = cv2.rotate(thumb, cv2.ROTATE_180)
        keep = [i for i in range(len(self.ids)) if self.sources[i] != "learned" or base_no(self.ids[i]) == no
                or max(similarity(thumb, self._thumb[i]), similarity(turned, self._thumb[i])) < 0.64]
        self._keep(keep)      # 🤖 AI 修正 (2026-12-31)

    def without(self, numbers: set[str]) -> "Catalog":
        """評価用: 指定 No を除いた複製 (未登録カードの誤答確認)。"""
        c = Catalog(self.root); c.set_codes, c.official = self.set_codes, dict(self.official)
        for t in zip(self.ids, self.names, self.sources, self._xy, self._des, self._thumb):
            if base_no(t[0]) not in numbers:
                c._append(*t)
        return c

    # ---- 照合 ----
    def _index(self):
        with self.lock:
            if self._flat is None:
                if not self.ids:
                    return None
                des = np.concatenate(self._des).astype(np.float32)
                des /= np.linalg.norm(des, axis=1, keepdims=True) + 1e-6
                cnt = [len(d) for d in self._des]
                nos = np.array([base_no(i) for i in self.ids])
                _, num = np.unique(nos, return_inverse=True)      # 版違いは同じ番号へ
                fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=32))
                fl.add([des]); fl.train()
                self._flat = (fl, des, np.repeat(np.arange(len(cnt)), cnt), np.cumsum([0] + cnt), num,
                              list(self.ids), list(self.names), list(self.sources), list(self._xy), list(self._thumb))
            return self._flat

    def _vecs(self, idx: tuple) -> np.ndarray:
        with self.lock:
            if self._tvec is None or self._tvec[0] is not idx:
                self._tvec = (idx, np.stack([_thumb_vec(t) for t in idx[9]]))
            return self._tvec[1]

    # 🤖 AI 追記 (2026-12-31): 差し替わった後のカードを照合できないと、前の番号が残り続けた。残してよい番号かを絵柄の順位で確かめる
    def unlike(self, bgr: np.ndarray, no: str) -> bool:
        """枠の中が番号 no のカードらしくないか (縮小絵柄の類似度で、全番号の上位 4% に入らない。377 番号なら 15 位まで)。

        実機の採取画像では、番号どおりのカードは 53 枠中 49 枠が 1 位 (残りは枠のゆがみ・重なり)。違うカードの 88% は 20 位より下。
        """
        idx = self._index()
        if idx is None or no not in self.numbers():
            return False
        a = cv2.resize(bgr, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
        s = (self._vecs(idx) @ np.stack([_thumb_vec(a), _thumb_vec(cv2.rotate(a, cv2.ROTATE_180))], 1)).max(1)
        mine = max(float(v) for v, i in zip(s, idx[5]) if base_no(i) == no)
        return len({base_no(i) for v, i in zip(s, idx[5]) if v > mine}) >= max(len(self.numbers()) // 25, 5)

    # 🤖 AI 追記 (2026-12-30): ぶれた画像は枠があっても特徴点が合わず番号が出なかった。縮小絵柄はぶれの影響が小さい
    def _match_thumb(self, bgr: np.ndarray, idx: tuple) -> tuple[int, float, float, np.ndarray] | None:
        """枠の中を縮小絵柄にして全カードと比べる。戻り値: (カード, 類似度, 2 位の番号との差, H)。

        スリーブの余白などで枠がカードより大きい分は、大きさと位置を数通り試して合わせる。
        """
        num, thumbs = idx[4], idx[9]
        V = self._vecs(idx)
        W, H = THUMB_W * 6, THUMB_H * 6
        im = cv2.resize(bgr, (W, H), interpolation=cv2.INTER_AREA)
        turned = (im, cv2.rotate(im, cv2.ROTATE_180))
        best = np.full(len(thumbs), -1.0, np.float32); top = (-1.0, None)

        def look(poses):
            nonlocal best, top
            q = []
            for turn, sx, sy, dx, dy in poses:
                w, h = W * sx, H * sy; x, y = max((W - w) / 2 + dx * W, 0), max((H - h) / 2 + dy * H, 0)
                q.append(_thumb_vec(cv2.resize(turned[turn][int(y):int(y + h), int(x):int(x + w)], (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)))
            sims = np.stack(q) @ V.T; i = int(sims.max(1).argmax())
            if sims[i].max() > top[0]:
                top = (float(sims[i].max()), poses[i])
            best = np.maximum(best, sims.max(0))

        look([(t, sx, sy, 0.0, 0.0) for t in (0, 1) for sx in (0.94, 0.88, 0.83) for sy in (0.94, 0.89, 0.85)])
        if top[0] < 0.50:                                 # 粗い探索で似たカードが無ければ終える (カード以外の枠に時間をかけない)
            return None
        t, sx, sy, _, _ = top[1]
        look([(t, a, b, dx, dy) for a in (sx - 0.03, sx, sx + 0.03) for b in (sy - 0.025, sy, sy + 0.025) for dx in (-0.03, 0.0, 0.03) for dy in (-0.03, 0.0, 0.03)])
        c = int(best.argmax()); t, sx, sy, dx, dy = top[1]; h0, w0 = bgr.shape[:2]
        M = np.array([[sx * w0 / CARD_W, 0, ((1 - sx) / 2 + dx) * w0], [0, sy * h0 / CARD_H, ((1 - sy) / 2 + dy) * h0], [0, 0, 1.0]])
        if t:
            M = np.array([[-1, 0, w0], [0, -1, h0], [0, 0, 1.0]]) @ M
        return c, float(best[c]), float(best[c] - best[num != num[c]].max(initial=-1.0)), M

    def warmup(self):
        self._index()

    def match(self, bgr: np.ndarray, *, topk=4, ratio=0.86, local_ratio=0.88, n_query=260,
              min_inliers=12, min_sim=0.64, full_img: np.ndarray | None = None,
              crop_M: np.ndarray | None = None) -> tuple[Match | None, dict]:
        idx = self._index()
        info = {"query": 0, "cands": []}
        if idx is None:
            info["reason"] = "catalog_empty"
            return None, info
        fl, D, owner, ofs, num, ids, names, sources, txy, thumbs = idx
        # 🤖 AI 修正 (2026-12-28): 索引作成後に補完された名称も反映されるよう、学習分の名称は照合のたびに引く
        label = lambda c: (names[c] if sources[c] == "official" else "") or self.name_of(base_no(ids[c])) or names[c]  # noqa: E731

        # 🤖 AI 修正 (2026-12-30): 特徴点で決まらない時 (ぶれなど) は、縮小絵柄だけで番号を決められるか確かめる
        def by_thumb(reason: str) -> tuple[Match | None, dict]:
            info["reason"] = reason
            hit = self._match_thumb(bgr, idx)
            if hit:
                c, sim, margin, H = hit
                info["thumb"] = {"no": base_no(ids[c]), "similarity": round(sim, 3), "margin": round(margin, 3)}
                if sim >= THUMB_SIM and margin >= THUMB_MARGIN:
                    return Match(ids[c], base_no(ids[c]), label(c), 0, 0, round(sim, 3), round(0.35 + sim * 0.5, 3), H, sources[c], ref=thumbs[c]), info
            return None, info

        xy, des = extract(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), n_query)
        info["query"] = len(xy)
        if len(xy) < 12:
            return by_thumb("few_features")
        q = des.astype(np.float32)
        q /= np.linalg.norm(q, axis=1, keepdims=True) + 1e-6
        with self._qlock:
            knn = fl.knnMatch(q, k=8)
        votes: dict[int, int] = {}
        for ms in knn:
            if len(ms) < 2:
                continue
            o = [int(owner[m.trainIdx]) for m in ms]
            n0 = num[o[0]]
            d2 = next((m.distance for m, c in zip(ms, o) if num[c] != n0), ms[-1].distance)
            if ms[0].distance <= ratio * d2:
                for c in {c for c in o if num[c] == n0}:
                    votes[c] = votes.get(c, 0) + 1
        rows = np.arange(len(q))
        results = []
        for c in sorted(votes, key=lambda c: -votes[c])[:topk]:
            if votes[c] < 4:
                continue
            sim = q @ D[ofs[c]:ofs[c + 1]].T
            b = sim.argmax(1); s1 = sim[rows, b].copy()
            mutual = sim.argmax(0)[b] == rows
            sim[rows, b] = -1
            ok = (np.sqrt(np.maximum(2 - 2 * s1, 0)) < local_ratio * np.sqrt(np.maximum(2 - 2 * sim.max(1), 0))) & mutual
            if ok.sum() < 6:
                continue
            H, m = cv2.findHomography(txy[c][b[ok]], xy[ok], cv2.RANSAC, 5.0, maxIters=600, confidence=0.99)
            if H is None or not _plausible(H):
                continue
            S = np.diag([THUMB_W / CARD_W, THUMB_H / CARD_H, 1.0])
            half = np.diag([4.0, 4.0, 1.0])                  # 4倍で切り出して面積平均 (折り返し防止)
            w4 = cv2.warpPerspective(bgr, half @ S @ np.linalg.inv(H), (THUMB_W * 4, THUMB_H * 4))
            ncc = similarity(cv2.resize(w4, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA), thumbs[c])
            # 🤖 AI 追記 (2026-12-30): 不完全枠(カード半分切り出し等)で高inlierだがcrop外欠損により低相関の場合、元画像全体からexact再切出で相関検証
            ninl_c = int(m.sum())
            if ncc < min_sim and ninl_c >= min_inliers and full_img is not None and crop_M is not None:
                try:
                    H_img = np.linalg.inv(crop_M) @ H
                    w4f = cv2.warpPerspective(full_img, half @ S @ np.linalg.inv(H_img), (THUMB_W * 4, THUMB_H * 4))
                    th_f = cv2.resize(w4f, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
                    ncc_f = similarity(th_f, thumbs[c])
                    # 🤖 AI 修正 (2026-12-30): 画面端で切れたカードは、写っている部分だけで比べる
                    vis = in_frame(H_img, full_img.shape[1], full_img.shape[0])
                    if ncc_f < min_sim and float((vis > 0).mean()) < 0.97:
                        ncc_f = max(ncc_f, visible_similarity(th_f, thumbs, num, c, vis))
                    if ncc_f > ncc:
                        ncc = ncc_f
                except np.linalg.LinAlgError:
                    pass
            results.append((ninl_c, votes[c], ncc, c, H))
        results.sort(key=lambda r: -(r[0] * max(r[2], 0.0)))
        info["cands"] = [{"no": base_no(ids[c]), "id": ids[c], "name": label(c), "inliers": a, "votes": v,
                          "similarity": round(n, 3)} for a, v, n, c, _ in results]
        if not results:
            return by_thumb("no_candidate")
        # 🤖 AI 追記 (2026-12-31): 人の訂正で覚えた絵柄が同じくらい合えば、そちらを採る (公式画像と同じ絵柄を訂正すると、見せる角度で元の番号へ戻った)
        inl, v, ncc, c, H = next((r for r in results if r[0] >= min_inliers and r[2] >= max(min_sim, results[0][2] - 0.05) and self.taught(thumbs[r[3]])), results[0])
        if inl < min_inliers or ncc < min_sim:
            return by_thumb("low_inliers" if inl < min_inliers else "low_similarity")
        score = float(np.clip(0.35 + ncc * 0.5 + min(inl, 40) / 40 * 0.2, 0, 1))
        return Match(ids[c], base_no(ids[c]), label(c), inl, v, round(ncc, 3), round(score, 3), H, sources[c], ref=thumbs[c]), info

    # 🤖 AI 追記 (2026-12-29/30): 複雑背景・重なりカード向け反復 2パス・タイルSIFT直接検出 (棄却理由診断・前後関係判定・スリーブ余白マスク)
    def locate_in_scene(
        self,
        bgr: np.ndarray,
        existing_quads: list,
        *,
        max_side: int = 1600,
        rows: int = 3,
        cols: int = 3,
        n_tile: int = 340,
        min_inliers: int = 11,
        min_sim: float = 0.64,
    ) -> list[tuple[np.ndarray, Match]]:
        """背景色差や輪郭線・重なりで見落としたカタログ登録カードを、重複タイル分割SIFT＋局所相互近傍＋射影・可視領域相関検証で検出する。"""
        import time
        from collections import Counter
        from .detect import order_quad, quad_dims, quad_iou
        from .occlude import expand_quad, overlap_front_corr

        t0 = time.perf_counter()
        rejects: Counter = Counter()
        self.last_locate_diag = {"ms": 0.0, "pass1": 0, "pass2": 0, "deferred": 0, "rejects": {}}
        idx = self._index()
        if idx is None or bgr is None or bgr.size == 0:
            return []
        fl, D, owner, ofs, num, ids, names, sources, txy, thumbs = idx
        H0, W0 = bgr.shape[:2]
        s = min(1.0, max_side / max(H0, W0))
        sm = cv2.resize(bgr, (max(1, round(W0 * s)), max(1, round(H0 * s))), interpolation=cv2.INTER_AREA) if s < 1 else bgr
        sh, sw = sm.shape[:2]
        gray = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
        label = lambda c: (names[c] if sources[c] == "official" else "") or self.name_of(base_no(ids[c])) or names[c]  # noqa: E731

        # existing_quads は quad 単体 または (quad, card_no) の両形式を受け入れる
        occupied: list[tuple[np.ndarray, str, bool]] = []
        for item in existing_quads:
            if isinstance(item, tuple) and len(item) == 2:
                occupied.append((np.asarray(item[0], np.float32), str(item[1] or ""), True))
            else:
                occupied.append((np.asarray(item, np.float32), "", True))

        def _blocked(quad: np.ndarray, no: str) -> bool:
            c_new = quad.mean(0)
            w_new = max(quad_dims(quad)[0], 1.0)
            for ex_q, ex_no, _ in occupied:
                iou = quad_iou(quad, ex_q)
                dist = float(np.hypot(*(c_new - ex_q.mean(0)))) / w_new
                if iou >= 0.72 or dist < 0.14:
                    return True
                if (not ex_no and iou >= 0.35) or (ex_no and ex_no == no and iou >= 0.68 and dist < 0.22):
                    return True
            return False

        found: list[tuple[np.ndarray, Match]] = []
        deferred: list[dict] = []
        step_y, step_x = sh / rows, sw / cols
        S = np.diag([THUMB_W / CARD_W, THUMB_H / CARD_H, 1.0])
        half = np.diag([4.0, 4.0, 1.0])

        # 🤖 AI 修正 (2026-12-30): 既知カード内側 85% を除外し、全画面 1 回 SIFT＋セル均等抽出＋FLANN 一括照合へ高速化
        tile_mask = np.full((sh, sw), 255, np.uint8)
        for ex_q, ex_no, _ in occupied:
            if ex_no:
                inner = expand_quad(ex_q * s, 0.85)
                cv2.fillConvexPoly(tile_mask, np.round(inner).astype(np.int32), 0)

        all_xy, all_des = extract_grid(gray, rows=rows, cols=cols, per_cell=n_tile, mask=tile_mask)
        if len(all_xy) < 12:
            self.last_locate_diag["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
            return []
        all_q = all_des.astype(np.float32)
        all_q /= np.linalg.norm(all_q, axis=1, keepdims=True) + 1e-6
        with self._qlock:
            all_knn = fl.knnMatch(all_q, k=4)
        # 各特徴点の最良投票先カード (不採用は -1) を一括計算
        kp_vote = np.full(len(all_q), -1, np.int32)
        for qi, ms in enumerate(all_knn):
            if len(ms) < 2:
                continue
            o0 = int(owner[ms[0].trainIdx])
            n0 = num[o0]
            d2 = next((m.distance for m in ms[1:] if num[int(owner[m.trainIdx])] != n0), ms[-1].distance)
            if ms[0].distance <= 0.88 * d2:
                kp_vote[qi] = o0

        for r in range(rows):
            for c_idx in range(cols):
                y0 = max(0, int((r - 0.25) * step_y))
                y1 = min(sh, int((r + 1.25) * step_y))
                x0 = max(0, int((c_idx - 0.25) * step_x))
                x1 = min(sw, int((c_idx + 1.25) * step_x))
                sel = (all_xy[:, 0] >= x0) & (all_xy[:, 0] < x1) & (all_xy[:, 1] >= y0) & (all_xy[:, 1] < y1)
                if int(sel.sum()) < 12:
                    continue
                xy = all_xy[sel]
                q = all_q[sel]
                vs = kp_vote[sel]
                valid_v = vs[vs >= 0]
                if len(valid_v) < 4:
                    continue
                u_cids, u_cnts = np.unique(valid_v, return_counts=True)
                order = np.argsort(-u_cnts)
                q_rows = np.arange(len(q))
                for oi in order[:8]:
                    cid, v = int(u_cids[oi]), int(u_cnts[oi])
                    if v < 4:
                        break
                    sim_m = q @ D[ofs[cid]:ofs[cid + 1]].T
                    b = sim_m.argmax(1)
                    s1 = sim_m[q_rows, b].copy()
                    mutual = sim_m.argmax(0)[b] == q_rows
                    sim_m[q_rows, b] = -1
                    ok = (np.sqrt(np.maximum(2 - 2 * s1, 0)) < 0.88 * np.sqrt(np.maximum(2 - 2 * sim_m.max(1), 0))) & mutual
                    if ok.sum() < 8:
                        rejects["few_mutual"] += 1
                        continue
                    H_full, mask = cv2.findHomography(txy[cid][b[ok]], xy[ok], cv2.RANSAC, 5.0, maxIters=600, confidence=0.99)
                    if H_full is None or mask is None or not _plausible(H_full):
                        rejects["bad_homography"] += 1
                        continue
                    ninl = int(mask.sum())
                    if ninl < max(8, min_inliers - 2):
                        rejects["low_inliers"] += 1
                        continue
                    corners = card_corners(H_full)
                    area = cv2.contourArea(corners.astype(np.float32))
                    if area < 0.003 * sh * sw or area > 0.35 * sh * sw:
                        rejects["bad_area"] += 1
                        continue
                    w4 = cv2.warpPerspective(sm, half @ S @ np.linalg.inv(H_full), (THUMB_W * 4, THUMB_H * 4))
                    th = cv2.resize(w4, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
                    ncc = similarity(th, thumbs[cid])
                    quad = order_quad((corners / s).astype(np.float32))
                    H_orig = np.diag([1.0 / s, 1.0 / s, 1.0]) @ H_full
                    no = base_no(ids[cid])
                    if ninl >= min_inliers and ncc >= min_sim:
                        if _blocked(quad, no):
                            rejects["blocked_pass1"] += 1
                            continue
                        score = float(np.clip(0.35 + ncc * 0.5 + min(ninl, 40) / 40 * 0.2, 0, 1))
                        m_obj = Match(ids[cid], no, label(cid), ninl, v, round(ncc, 3), round(score, 3), H_orig, sources[cid])
                        found.append((quad, m_obj))
                        occupied.append((quad, no, True))
                        self.last_locate_diag["pass1"] += 1
                    else:
                        # パス 2 で上側カード領域をマスク除外した可視相関を反復再評価するため保留
                        deferred.append({"ninl": ninl, "v": v, "cid": cid, "no": no, "quad": quad, "H": H_full, "H_orig": H_orig, "th": th, "ncc": ncc,
                                         "vis": in_frame(H_full, sw, sh)})

        # パス 2: 新規確定が無くなるまで反復再評価 + 重なり領域の相関比較で前後関係を判定 (3枚以上の階段状重なり対応)
        self.last_locate_diag["deferred"] = len(deferred)
        remaining = sorted(deferred, key=lambda x: (-x["ncc"], -x["ninl"]))
        for _ in range(6):
            changed = False
            next_rem = []
            for d in remaining:
                no, quad, cid, H_full, th, ninl = d["no"], d["quad"], d["cid"], d["H"], d["th"], d["ninl"]
                if _blocked(quad, no):
                    rejects["blocked_pass2"] += 1
                    continue
                # 他の未確定候補のうち、重なり領域で自分より実画像一致度が高い (=上側にある) 候補があれば先送り
                behind_other = False
                for o in remaining:
                    if o is d or o["no"] == no or quad_iou(quad, o["quad"]) < 0.05:
                        continue
                    sc_self = overlap_front_corr(th, thumbs[cid], H_full, o["quad"], s)
                    sc_other = overlap_front_corr(o["th"], thumbs[o["cid"]], o["H"], quad, s)
                    if sc_other > sc_self + 0.08:
                        behind_other = True
                        break
                if behind_other:
                    next_rem.append(d)
                    continue
                # 同一 No の別コピーも重なり範囲なら遮蔽物として扱う (スリーブ余白 3% 拡大)
                ov_quads = [ex_q for ex_q, _ex_no, _ in occupied if 0.05 <= quad_iou(quad, ex_q) < 0.72]
                # 🤖 AI 修正 (2026-12-30): 画面端で切れたカードも、重なりと同じく写っている部分だけで比べる (以前は no_overlap で必ず捨てていた)
                vis = d["vis"].copy()
                cut = float((vis > 0).mean()) < 0.97
                if not ov_quads and not cut:
                    rejects["no_overlap"] += 1
                    next_rem.append(d)
                    continue
                inv_m = S @ np.linalg.inv(H_full)
                for ex_q in ov_quads:
                    exp_q = expand_quad(ex_q, 1.09)
                    pts = cv2.perspectiveTransform((exp_q * s).reshape(-1, 1, 2).astype(np.float32), inv_m).reshape(-1, 2)
                    cv2.fillConvexPoly(vis, np.round(pts).astype(np.int32), 0)
                mncc = (visible_similarity(th, thumbs, num, cid, vis, CUT_MARGIN if ninl >= min_inliers else CUT_MARGIN_FEW) if cut
                        else visible_similarity(th, thumbs, num, cid, vis, *part_lead(no, [o[1] for o in occupied])))      # 🤖 AI 修正 (2026-12-31): 重なりも、全カードの中での差で決める
                need_sim = min_sim if ninl >= min_inliers else max(min_sim + 0.08, 0.72)
                if mncc < need_sim:
                    rejects["low_masked_sim" if mncc > -0.9 else "low_vis_area"] += 1
                    next_rem.append(d)
                    continue
                score = float(np.clip(0.35 + mncc * 0.5 + min(ninl, 40) / 40 * 0.2, 0, 1))
                m_obj = Match(ids[cid], no, label(cid), ninl, d["v"], round(mncc, 3), round(score, 3), d["H_orig"], sources[cid], occluded=True)
                found.append((quad, m_obj))
                occupied.append((quad, no, False))
                self.last_locate_diag["pass2"] += 1
                changed = True
            remaining = next_rem
            if not changed:
                break
        self.last_locate_diag["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
        self.last_locate_diag["rejects"] = dict(rejects)
        return found


def _plausible(H: np.ndarray) -> bool:
    """カード外形が、つぶれず裏返らずに写っている射影変換だけを許可。"""
    c = np.float32([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]]).reshape(-1, 1, 2)
    p = cv2.perspectiveTransform(c, H).reshape(4, 2)
    if not np.isfinite(p).all() or not cv2.isContourConvex(p.astype(np.float32)):
        return False
    e = np.linalg.norm(p - np.roll(p, -1, 0), axis=1)
    if e.min() < 20 or max(e[0], e[2]) / min(e[0], e[2]) > 1.8 or max(e[1], e[3]) / min(e[1], e[3]) > 1.8:
        return False
    a = cv2.contourArea(p.astype(np.float32), oriented=True)
    r = (e[1] + e[3]) / (e[0] + e[2])
    return a > 0 and 0.9 < r < 2.2


def card_corners(H: np.ndarray) -> np.ndarray:
    c = np.float32([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]]).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(c, H).reshape(4, 2)


_NO_RE = re.compile(r"^(\d{2}R)?[A-Z]{2,4}\d{0,2}-[A-Z]{0,3}\d{2,3}$")


def is_card_no(s: str) -> bool:
    return bool(_NO_RE.match(s))


# 🤖 AI 追記 (2026-12-30): Fable 参考のカード名正規化・2-gram 転置索引あいまい照合
_HIRA_TO_KATA = str.maketrans({chr(c): chr(c + 0x60) for c in range(0x3041, 0x3097)})
_NAME_STRIP_RE = re.compile(r"[\s・･\-―〜~∴:：!！?？「」『』()（）\[\].,、。/\\\'\"`]+")


def normalize_card_name(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text).translate(_HIRA_TO_KATA)
    return _NAME_STRIP_RE.sub("", s).upper()


def _fold_voiced(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else ({s} if s else set())


def _no_priority(no: str) -> tuple[int, int, str]:
    if no.startswith("26R"):
        return (0, 0, no)
    m = re.match(r"^BS(\d{2})-", no)
    if m:
        return (1, -int(m.group(1)), no)
    return (2, 0, no)


def _ensure_name_index(cat: Catalog):
    if cat._name_idx is not None:
        return cat._name_idx
    grouped: dict[str, list[tuple[str, str]]] = {}
    for no, name in cat.official.items():
        nk = normalize_card_name(name)
        if len(nk) >= 2:
            grouped.setdefault(nk, []).append((no, name))
    entries: list[tuple[str, str, str, str, set[str]]] = []
    bg_idx: dict[str, list[int]] = {}
    for nk, pairs in grouped.items():
        pairs.sort(key=lambda kv: _no_priority(kv[0]))
        no, name = pairs[0]
        folded = _fold_voiced(nk)
        grams = _bigrams(nk) | _bigrams(folded)
        i = len(entries)
        entries.append((nk, folded, no, name, grams))
        for g in grams:
            bg_idx.setdefault(g, []).append(i)
    cat._name_idx = (entries, bg_idx, {nk: [no for no, _ in pairs] for nk, pairs in grouped.items()})      # 🤖 AI 修正 (2026-12-31): 名称 -> 番号の一覧
    return cat._name_idx


# 🤖 AI 追記 (2026-12-31): 公式辞書には同じ名称で番号の違うカードが 869 組 1,759 番号ある。以前はその中の 1 つに決め打ちしていた
def numbers_named(cat: Catalog, name: str) -> list[str]:
    """名称が name のカードの番号一覧。2 つ以上なら、題名だけでは番号を決められない。"""
    return _ensure_name_index(cat)[2].get(normalize_card_name(name), [])


def match_official_name(cat: Catalog, text: str, limit: int = 5, min_score: float = 0.62) -> list[tuple[str, str, float]]:
    """公式辞書(names.json)に対しカード名候補 [(cardNo, cardName, score 0..1)] を返す。"""
    if not cat.official:
        return []
    norm = normalize_card_name(text)
    if len(norm) < 3:
        return []
    folded = _fold_voiced(norm)
    grams = _bigrams(norm) | _bigrams(folded)
    entries, bg_idx, _ = _ensure_name_index(cat)
    counts: dict[int, int] = {}
    for g in grams:
        for i in bg_idx.get(g, ()):
            counts[i] = counts.get(i, 0) + 1
    scored: list[tuple[float, int]] = []
    for i, hit in counts.items():
        nk, _f, _no, _nm, ngrams = entries[i]
        dice = 2.0 * hit / max(len(grams) + len(ngrams), 1)
        if dice >= min_score * 0.55:
            scored.append((dice, i))
    scored.sort(reverse=True)
    out: list[tuple[str, str, float]] = []
    for dice, i in scored[:40]:
        nk, nf, no, name, _ = entries[i]
        ratio = difflib.SequenceMatcher(None, norm, nk, autojunk=False).ratio()
        score = 1.0 if norm == nk else (0.45 * dice + 0.55 * ratio)
        if score < 0.96:
            rf = difflib.SequenceMatcher(None, folded, nf, autojunk=False).ratio()
            score = max(score, 0.95 * rf * rf)
        if score >= min_score:
            out.append((no, name, round(float(score), 3)))
    out.sort(key=lambda t: -t[2])
    return out[:limit]


def identify_by_title_readings(cat: Catalog, readings: list[tuple[str, float, bool]]) -> dict | None:
    """複数のタイトル OCR 候補 [(text, ocr_conf, flip)] から厳格なマージン条件で公式カード 1 件を特定する。"""
    best: dict | None = None
    for text, conf, flip in readings:
        if conf < 0.48:
            continue
        hits = match_official_name(cat, text, limit=3, min_score=0.72)
        if not hits:
            continue
        no1, name1, s1 = hits[0]
        s2 = hits[1][2] if len(hits) > 1 else 0.0
        margin = round(s1 - s2, 3)
        # 誤同定防止: 高類似度かつ 2 位との明確な差を要求 (または完全一致級)
        if not (s1 >= 0.95 or (s1 >= 0.80 and margin >= 0.08) or (len(normalize_card_name(name1)) >= 8 and s1 >= 0.74 and margin >= 0.12)):
            continue
        score = round(min(0.96, s1 * (0.85 + 0.15 * min(max(conf, 0.0), 1.0))), 3)
        if best is None or score > best["conf"]:
            best = {"no": no1, "name": name1, "conf": score, "margin": margin, "text": text, "flip": flip, "nos": numbers_named(cat, name1)}      # 🤖 AI 修正 (2026-12-31)
    return best
