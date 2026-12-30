# 🤖 AI 作成 (Claude Fable 5.2): 開発補助の診断機構 (イベント記録・スナップショット・合否判定の記録・報告書)
"""実機で起きたことを、あとから人と LLM が把握できる形で残す。

- EventLog: 接続・仕様切り替え・エラーなどの出来事 (メモリ上の輪 + data/events.jsonl)
- SnapshotStore: 画像・認識結果・解析内訳の組 (data/snapshots/<id>/)。
    未識別 (UNK) が続いたとき・不合格判定・エラー時などに自動で採取する。
    自動採取分は件数と容量の上限で古い順に消す。合否判定に結びついたものと手動採取分は自動では消さない
- VerdictLog: 利用者の合否判定 (合格 / 不合格 とコメント) を data/verdicts.jsonl に追記
- build_report: 上記をまとめた Markdown。LLM に渡して状況把握と改善に使う
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

import cv2
import numpy as np

SNAPSHOT_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}-[a-z][a-z-]{1,24}$")
PINNED_REASONS = {"verdict-pass", "verdict-fail", "manual"}


def now_iso(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(time.time() if ts is None else ts).astimezone().isoformat(timespec="milliseconds")


class EventLog:
    """出来事の記録。最新の max_events 件をメモリに持ち、ファイルにも追記する。"""

    def __init__(self, path: Path | None, max_events: int = 2000, max_bytes: int = 2_000_000):
        self.path = Path(path) if path else None
        self.max_bytes = max_bytes
        self._events: collections.deque = collections.deque(maxlen=max_events)
        self._lock = threading.Lock()
        self._next_id = 1
        self.counts: collections.Counter = collections.Counter()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, /, **data) -> dict:
        with self._lock:
            # 出来事そのものの id / ts / kind と名前がぶつかる項目は ref_ を付けて残す
            data = {(f"ref_{k}" if k in ("id", "ts", "kind") else k): v for k, v in data.items()}
            event = {"id": self._next_id, "ts": now_iso(), "kind": kind, **data}
            self._next_id += 1
            self._events.append(event)
            self.counts[kind] += 1
            if self.path:
                try:
                    if self.path.exists() and self.path.stat().st_size > self.max_bytes:
                        self.path.replace(self.path.with_name(self.path.stem + ".1" + self.path.suffix))
                    with self.path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(event, ensure_ascii=False) + "\n")
                except OSError:
                    pass
            return event

    def recent(self, since_id: int = 0, limit: int = 200, kinds: set[str] | None = None) -> list[dict]:
        with self._lock:
            items = [e for e in self._events if e["id"] > since_id and (kinds is None or e["kind"] in kinds)]
        return items[-limit:]


class SnapshotStore:
    """スナップショット (画像 + 認識結果 + 解析内訳) の保存と保持数の管理。"""

    def __init__(self, root: Path, max_count: int = 200, max_mb: int = 300, save_images: bool = True):
        self.root = Path(root)
        self.max_count = max_count
        self.max_bytes = max_mb * 1024 * 1024
        self.save_images = save_images
        self._lock = threading.Lock()
        self._index: dict[str, dict] = {}
        self.root.mkdir(parents=True, exist_ok=True)
        self._scan()

    def _scan(self) -> None:
        for d in sorted(self.root.iterdir()):
            meta_path = d / "meta.json"
            if not d.is_dir() or not SNAPSHOT_ID_RE.match(d.name) or not meta_path.exists():
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            self._index[d.name] = self._brief(meta, self._dir_bytes(d))

    @staticmethod
    def _dir_bytes(d: Path) -> int:
        return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())

    @staticmethod
    def _brief(meta: dict, size: int) -> dict:
        cards = (meta.get("result") or {}).get("cards") or []
        return {
            "id": meta["id"], "ts": meta.get("ts"), "epoch": meta.get("epoch", 0.0), "reason": meta.get("reason"),
            "pinned": bool(meta.get("pinned")), "mode": meta.get("mode"), "spec": meta.get("spec"),
            "cards": len(cards), "unknown": sum(1 for c in cards if c.get("state") != "confirmed"),
            "cardNos": [c.get("cardNo") for c in cards][:12],
            "verdict": (meta.get("verdict") or {}).get("verdict"),
            "comment": (meta.get("verdict") or {}).get("comment", ""),
            "note": meta.get("note", ""), "hasImage": bool(meta.get("frame", {}).get("file")), "bytes": size,
        }

    def add(self, reason: str, jpeg: bytes | None, result: dict | None, *, pinned: bool | None = None,
            note: str = "", extra: dict | None = None, verdict: dict | None = None) -> str:
        """スナップショットを保存して ID を返す。jpeg はカメラから届いたフレーム (保存しない設定なら捨てる)。"""
        reason = re.sub(r"[^a-z-]", "-", reason.lower())[:24].strip("-") or "manual"
        now = time.time()
        snap_id = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{secrets.token_hex(3)}-{reason}"
        d = self.root / snap_id
        d.mkdir(parents=True, exist_ok=False)
        pinned = (reason in PINNED_REASONS) if pinned is None else pinned
        meta: dict = {"id": snap_id, "ts": now_iso(now), "epoch": now, "reason": reason, "pinned": pinned, "note": note,
                      "mode": (result or {}).get("mode"), "spec": (result or {}).get("spec"), "result": result,
                      "frame": {}, "cardImages": []}
        if verdict:
            meta["verdict"] = verdict
        if extra:
            meta.update(extra)
        if jpeg and self.save_images:
            (d / "frame.jpg").write_bytes(jpeg)
            meta["frame"] = {"file": "frame.jpg", "bytes": len(jpeg)}
            try:
                meta["cardImages"] = self._save_card_crops(d, jpeg, result)
            except Exception as exc:  # noqa: BLE001 - 切り出しの失敗で記録全体を失わない
                meta["cardImagesError"] = f"{type(exc).__name__}: {exc}"
        elif jpeg:
            meta["frame"] = {"bytes": len(jpeg), "note": "画像の保存は無効 (save_images=false)"}
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        with self._lock:
            self._index[snap_id] = self._brief(meta, self._dir_bytes(d))
        self._enforce_limits()
        return snap_id

    @staticmethod
    def _save_card_crops(d: Path, jpeg: bytes, result: dict | None) -> list[str]:
        """認識器が見たのと同じ「正面化したカード画像」を保存する (LLM が原因を調べるための材料)。"""
        cards = (result or {}).get("cards") or []
        if not cards:
            return []
        bgr = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            return []
        from .detect import warp_card

        h, w = bgr.shape[:2]
        names = []
        for i, card in enumerate(cards[:16]):
            quad = np.array(card.get("quad") or [], np.float32)
            if quad.shape != (4, 2):
                continue
            quad = quad * np.array([w, h], np.float32)
            crop = warp_card(bgr, quad, 252, 352)
            name = f"card_{i}.jpg"
            cv2.imwrite(str(d / name), crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
            names.append(name)
        return names

    def _enforce_limits(self) -> None:
        """自動採取分を、件数・容量の上限まで古い順に消す。ピン留め分は消さない。"""
        with self._lock:
            auto = sorted((b for b in self._index.values() if not b["pinned"]), key=lambda b: b["epoch"])
            total = sum(b["bytes"] for b in auto)
            doomed = []
            while auto and (len(auto) > self.max_count or total > self.max_bytes):
                b = auto.pop(0)
                total -= b["bytes"]
                doomed.append(b["id"])
            for snap_id in doomed:
                self._index.pop(snap_id, None)
        for snap_id in doomed:
            shutil.rmtree(self.root / snap_id, ignore_errors=True)

    def list(self, limit: int = 100, reason: str | None = None) -> list[dict]:
        with self._lock:
            items = sorted(self._index.values(), key=lambda b: b["epoch"], reverse=True)
        if reason:
            items = [b for b in items if b["reason"] == reason]
        return items[:limit]

    def get(self, snap_id: str) -> dict | None:
        if not SNAPSHOT_ID_RE.match(snap_id) or snap_id not in self._index:
            return None
        try:
            return json.loads((self.root / snap_id / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def file_path(self, snap_id: str, name: str) -> Path | None:
        if not SNAPSHOT_ID_RE.match(snap_id) or snap_id not in self._index:
            return None
        if not re.fullmatch(r"(frame|card_[0-9]{1,2})\.jpg", name):
            return None
        path = self.root / snap_id / name
        return path if path.is_file() else None

    def update_meta(self, snap_id: str, **fields) -> bool:
        meta = self.get(snap_id)
        if meta is None:
            return False
        meta.update(fields)
        d = self.root / snap_id
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        with self._lock:
            self._index[snap_id] = self._brief(meta, self._dir_bytes(d))
        return True

    def delete(self, snap_id: str) -> bool:
        if not SNAPSHOT_ID_RE.match(snap_id):
            return False
        with self._lock:
            if self._index.pop(snap_id, None) is None:
                return False
        shutil.rmtree(self.root / snap_id, ignore_errors=True)
        return True

    def stats(self) -> dict:
        with self._lock:
            items = list(self._index.values())
        by_reason = collections.Counter(b["reason"] for b in items)
        return {"count": len(items), "pinned": sum(1 for b in items if b["pinned"]),
                "bytes": sum(b["bytes"] for b in items), "byReason": dict(by_reason),
                "limits": {"autoMaxCount": self.max_count, "autoMaxMb": self.max_bytes // (1024 * 1024)},
                "saveImages": self.save_images}


class VerdictLog:
    """利用者の合否判定の記録 (追記のみ)。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._items: list[dict] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    self._items.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    def add(self, verdict: str, comment: str, **fields) -> dict:
        if verdict not in ("pass", "fail"):
            raise ValueError("verdict は pass / fail のどちらか")
        with self._lock:
            item = {"id": len(self._items) + 1, "ts": now_iso(), "verdict": verdict, "comment": comment[:2000], **fields}
            self._items.append(item)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            return item

    def list(self, limit: int = 50) -> list[dict]:
        with self._lock:
            return list(reversed(self._items[-limit:]))

    def stats(self) -> dict:
        with self._lock:
            n_pass = sum(1 for v in self._items if v["verdict"] == "pass")
            return {"total": len(self._items), "pass": n_pass, "fail": len(self._items) - n_pass}


class Counters:
    """認識結果の集計 (起動からの累計)。"""

    def __init__(self) -> None:
        self.started = time.time()
        self.frames_received = 0
        self.frames_processed = 0
        self.frames_dropped = 0
        self.frames_rejected = 0
        self.stills = 0
        self.cards_confirmed = 0
        self.cards_pending = 0
        self.cards_unknown = 0
        self.frames_without_cards = 0
        self.rules: collections.Counter = collections.Counter()
        self.unknown_reasons: collections.Counter = collections.Counter()
        self.confirmed_cards: collections.Counter = collections.Counter()
        self.errors = 0
        self._lock = threading.Lock()

    def record_result(self, result: dict) -> None:
        with self._lock:
            cards = result.get("cards") or []
            if result.get("mode") == "still":
                self.stills += 1
            else:
                self.frames_processed += 1
                if not cards:
                    self.frames_without_cards += 1
            for c in cards:
                state = c.get("state")
                if state == "confirmed":
                    self.cards_confirmed += 1
                    self.rules[c.get("rule") or "?"] += 1
                    self.confirmed_cards[c.get("cardNo")] += 1
                elif state == "pending":
                    self.cards_pending += 1
                else:
                    self.cards_unknown += 1
                    reason = re.sub(r"\(.*?\)|[0-9.]+", "", c.get("reason") or "理由なし").strip() or "理由なし"
                    self.unknown_reasons[reason[:40]] += 1

    def to_dict(self) -> dict:
        with self._lock:
            shown = self.cards_confirmed + self.cards_pending + self.cards_unknown
            return {
                "uptimeS": round(time.time() - self.started, 1),
                "framesReceived": self.frames_received, "framesProcessed": self.frames_processed,
                "framesDropped": self.frames_dropped, "framesRejected": self.frames_rejected,
                "framesWithoutCards": self.frames_without_cards, "stills": self.stills,
                "cardsConfirmed": self.cards_confirmed, "cardsPending": self.cards_pending,
                "cardsUnknown": self.cards_unknown,
                "unknownRate": round(self.cards_unknown / shown, 4) if shown else None,
                "rules": dict(self.rules), "unknownReasons": dict(self.unknown_reasons.most_common(10)),
                "topCards": dict(self.confirmed_cards.most_common(12)), "errors": self.errors,
            }


def _fmt_ms(stat: dict | None) -> str:
    if not stat:
        return "-"
    return f"中央 {stat.get('p50')} / 95% {stat.get('p95')}"


def build_report(summary: dict, snapshots: list[dict], details: list[dict], verdicts: list[dict],
                 events: list[dict], base_url: str = "") -> str:
    """診断情報をまとめた Markdown を作る (LLM が読んで状況を把握するための入口)。"""
    out: list[str] = []
    add = out.append
    eng = summary.get("engine", {})
    stats = summary.get("stats", {})
    counters = summary.get("counters", {})
    targets = summary.get("targets", {})
    add("# BSCardScouter 診断報告")
    add("")
    add(f"- 作成時刻: {now_iso()}")
    add(f"- サーバ版: {summary.get('version')} / 稼働 {counters.get('uptimeS')} 秒")
    spec = eng.get("spec", {})
    add(f"- モデル仕様: `{spec.get('key')}` ({spec.get('label')})")
    cat = eng.get("catalog", {})
    add(f"- カタログ: {cat.get('cards')} 番号 / 画像 {cat.get('images')} 枚 (取得 {cat.get('fetchedAt')})")
    add(f"- 状態: モード `{summary.get('mode')}` / カメラ接続 {summary.get('cameras')} 台 / 確認 UI {summary.get('viewers')} 台")
    add("")
    add("## 速度 (目標との比較)")
    add("")
    add("| 項目 | 実測 | 目標 |")
    add("|---|---|---|")
    add(f"| ライブ処理 fps (直近 5 秒) | {stats.get('fps', '-')} | {targets.get('fps')} |")
    add(f"| 1 枚の処理時間 ms (検出 + 識別) | {_fmt_ms(stats.get('totalMs'))} | {targets.get('inferenceMs')} 以下 |")
    add(f"| うち検出 ms | {_fmt_ms(stats.get('detectMs'))} | - |")
    add(f"| うち識別 ms | {_fmt_ms(stats.get('identifyMs'))} | - |")
    for kind, s in (stats.get("slow") or {}).items():
        add(f"| 重い認識 `{kind}` ms/枚 ({s.get('count')} 回) | {_fmt_ms(s)} | - |")
    add("")
    load = (summary.get("system") or {}).get("load")
    if load:
        recent = load.get("recent") or {}
        add(f"- PC の CPU 使用率 (直近 {load.get('intervalS')} 秒): 全体 {load.get('busyPct')}% / このサーバ {load.get('ownPct')}% / "
            f"ほかの処理 {load.get('othersPct')}%。直近 {recent.get('seconds')} 秒のほかの処理: 平均 {recent.get('othersAvgPct')}% "
            f"最大 {recent.get('othersMaxPct')}%")
        add("- ほかの処理の使用率が高いあいだは、fps と処理時間が落ちる (サーバ側の問題と区別するための値)")
        add("")
    add("## 認識の集計 (起動からの累計)")
    add("")
    add(f"- フレーム: 受信 {counters.get('framesReceived')} / 処理 {counters.get('framesProcessed')} / "
        f"間引き {counters.get('framesDropped')} / 拒否 {counters.get('framesRejected')} / "
        f"カードなし {counters.get('framesWithoutCards')}、スチル {counters.get('stills')} 回")
    add(f"- カード表示: 確定 {counters.get('cardsConfirmed')} / 確認待ち {counters.get('cardsPending')} / "
        f"UNK {counters.get('cardsUnknown')} (UNK 率 {counters.get('unknownRate')})")
    add(f"- 確定の根拠: {json.dumps(counters.get('rules', {}), ensure_ascii=False)}")
    if counters.get("unknownReasons"):
        add("- UNK の理由 (多い順):")
        for reason, n in counters["unknownReasons"].items():
            add(f"  - {reason}: {n}")
    add("")
    vs = summary.get("verdicts", {})
    add("## 利用者の合否判定")
    add("")
    add(f"- 合格 {vs.get('pass', 0)} 件 / 不合格 {vs.get('fail', 0)} 件")
    for v in verdicts[:20]:
        mark = "合格" if v.get("verdict") == "pass" else "不合格"
        wrong = f" 誤りとされたカード: {v.get('wrongCards')}" if v.get("wrongCards") else ""
        add(f"- {v.get('ts')} **{mark}** スナップショット `{v.get('snapshot')}` コメント: {v.get('comment') or '(なし)'}{wrong}")
    add("")
    add("## スナップショット (新しい順)")
    add("")
    snap_stats = summary.get("snapshots", {})
    add(f"- 保存数 {snap_stats.get('count')} (ピン留め {snap_stats.get('pinned')}) / 理由別 "
        f"{json.dumps(snap_stats.get('byReason', {}), ensure_ascii=False)}")
    add("")
    for meta in details:
        add(f"### `{meta.get('id')}` ({meta.get('reason')})")
        add("")
        verdict = meta.get("verdict")
        if verdict:
            add(f"- 判定: {'合格' if verdict.get('verdict') == 'pass' else '不合格'} / コメント: {verdict.get('comment') or '(なし)'}")
        result = meta.get("result") or {}
        add(f"- モード {meta.get('mode')} / 仕様 {meta.get('spec')} / 画像 {result.get('width')}x{result.get('height')} / "
            f"検出 {result.get('detected')} / 時間 {json.dumps(result.get('timing', {}))}")
        if meta.get("note"):
            add(f"- 補足: {meta['note']}")
        if meta.get("frame", {}).get("file"):
            add(f"- 画像: `{base_url}/api/diag/snapshots/{meta['id']}/frame.jpg` "
                f"(カード切り出し: `card_0.jpg` 〜、{len(meta.get('cardImages', []))} 枚)")
        for i, c in enumerate(result.get("cards") or []):
            cands = ", ".join(f"{x.get('cardNo')} {x.get('name')} (画像 {x.get('image', '-')})" for x in (c.get("candidates") or [])[:3])
            add(f"- カード {i}: **{c.get('cardNo')}** {c.get('name')} [{c.get('state')}/{c.get('rule')}] "
                f"確からしさ {c.get('score')} 差 {c.get('margin')} 短辺 {c.get('sizePx')}px"
                + (f" 理由: {c.get('reason')}" if c.get("reason") else ""))
            if cands:
                add(f"  - 候補: {cands}")
            bd = c.get("breakdown") or {}
            for src, label in (("layout", "色配置"), ("embed", "埋め込み")):
                if bd.get(src):
                    tops = ", ".join(f"{x.get('cardNo')} {x.get('score')}" for x in bd[src][:3])
                    add(f"  - {label}の上位: {tops}")
            for src in ("ocr", "llm"):
                if src in bd:
                    t = bd[src]
                    texts = " / ".join(str(ln.get("text")) for ln in (t.get("lines") or [])[:6])
                    add(f"  - {src} ({t.get('ms')} ms): {texts or '(読めず)'}"
                        + (f" 注: {t.get('note')}" if t.get("note") else ""))
            if "thresholds" in bd:
                add(f"  - しきい値: {json.dumps(bd['thresholds'], ensure_ascii=False)}")
        add("")
    if len(snapshots) > len(details):
        add(f"(ほか {len(snapshots) - len(details)} 件。一覧は `{base_url}/api/diag/snapshots`)")
        add("")
    add("## 最近の出来事")
    add("")
    for e in events[-40:]:
        rest = {k: v for k, v in e.items() if k not in ("id", "ts", "kind")}
        add(f"- {e.get('ts')} `{e.get('kind')}` {json.dumps(rest, ensure_ascii=False)[:300]}")
    add("")
    clients = summary.get("clients") or []
    if clients:
        add("## 接続中の端末")
        add("")
        for c in clients:
            add(f"- {c.get('role')} {c.get('app', '')} {c.get('device', '')} 状態: {json.dumps(c.get('status', {}), ensure_ascii=False)[:300]}")
        add("")
    add("## 詳細の取得先")
    add("")
    add(f"- 集計 JSON: `{base_url}/api/diag/summary`")
    add(f"- スナップショット一覧: `{base_url}/api/diag/snapshots` / 個別: `{base_url}/api/diag/snapshots/<id>` (解析内訳つき)")
    add(f"- 出来事: `{base_url}/api/diag/events?since=<id>`")
    add("")
    return "\n".join(out)
