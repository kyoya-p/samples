# 🤖 AI 作成 (Claude Fable 5.2): 公式カードリストからカタログ (番号・名称・画像) を作る
"""公式カードリストから照合用カタログを作る (事前準備。認識サーバの実行時は不要)。

出力 (既定 data/catalog):
    cards.json        cardNo ごとの名称・レアリティ・コスト・色・種類・画像 ID
    images/<id>.webp  公式カード画像 (特徴量の作成元。--names-only なら取得しない)

公式サイトへの負荷を抑えるため、直列・待ち時間つきで取得し、取得済みは再取得しない。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bscs.catalog_source import ProductSet, merge_cards, parse_listing, parse_products  # noqa: E402

BASE = "https://www.battlespirits.com"
LIST_URL = BASE + "/cardlist/index.php?search=true"
IMAGE_URL = BASE + "/images/cardlist/{image_id}.webp"
USER_AGENT = "BSCardScouter-catalog/1.0"


def _request(url: str, data: bytes | None = None, timeout: float = 30.0, retries: int = 4) -> bytes:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                raise
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = exc
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"取得失敗: {url}: {last}")


def fetch_products() -> list[ProductSet]:
    return parse_products(_request(BASE + "/cardlist/").decode("utf-8", "replace"))


def fetch_listing(prodid: str) -> str:
    body = urllib.parse.urlencode({"prodid": prodid, "view_switch": "on"}).encode()
    return _request(LIST_URL, data=body).decode("utf-8", "replace")


def select_products(products: list[ProductSet], args: argparse.Namespace, cfg: dict) -> list[ProductSet]:
    exclude = set(cfg.get("excludeProdids", []))
    if args.all:
        return [p for p in products if p.prodid not in exclude]
    codes = [c.strip().upper() for c in (args.sets or "").split(",") if c.strip()]
    if not codes:
        codes = [c.upper() for c in cfg.get("codes", [])]
    since = args.since_prodid if args.since_prodid is not None else cfg.get("sinceProdid")
    chosen: list[ProductSet] = []
    for p in products:
        if p.prodid in exclude:
            continue
        by_code = p.code.upper() in codes
        by_since = since is not None and p.prodid.isdigit() and int(p.prodid) >= int(since) and bool(p.code)
        if by_code or (by_since and not args.sets):
            chosen.append(p)
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "data" / "catalog"), help="出力先ディレクトリ")
    ap.add_argument("--config", default=str(ROOT / "config" / "catalog_sets.json"), help="対象弾の設定")
    ap.add_argument("--sets", help="収録弾コードをカンマ区切りで指定 (例: BS72,26RBS01)。設定より優先")
    ap.add_argument("--since-prodid", type=int, help="この prodid 以降の弾を対象にする")
    ap.add_argument("--all", action="store_true", help="全ての弾を対象にする (画像は数万枚になる)")
    ap.add_argument("--names-only", action="store_true", help="番号・名称のみ取得し画像は取得しない")
    ap.add_argument("--delay", type=float, default=0.35, help="リクエスト間の待ち時間 (秒)")
    ap.add_argument("--list", action="store_true", help="収録弾の一覧を表示して終了")
    args = ap.parse_args()

    out = Path(args.out)
    cfg = {}
    cfg_path = Path(args.config)
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    products = fetch_products()
    if args.list:
        for p in products:
            print(f"{p.prodid}\t{p.code}\t{p.title}")
        return 0

    chosen = select_products(products, args, cfg)
    if not chosen:
        print("対象の収録弾がありません。--sets / --since-prodid / --all を確認してください。", file=sys.stderr)
        return 2
    print(f"対象 {len(chosen)} 弾 / 全 {len(products)} 弾", flush=True)

    listings = []
    for i, p in enumerate(chosen, 1):
        cards = parse_listing(fetch_listing(p.prodid))
        listings.append((p, cards))
        print(f"[{i}/{len(chosen)}] {p.code or p.prodid}: {len(cards)} 件", flush=True)
        time.sleep(args.delay)

    merged = merge_cards(listings)
    image_ids = [img for c in merged for img in c["images"]]
    out.mkdir(parents=True, exist_ok=True)
    doc = {
        "version": 1,
        "source": BASE + "/cardlist/",
        "fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sets": [{"prodid": p.prodid, "code": p.code, "title": p.title, "count": len(cs)} for p, cs in listings],
        "cards": merged,
    }
    (out / "cards.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"cards.json: {len(merged)} 番号 / 画像 {len(image_ids)} 枚", flush=True)

    if args.names_only:
        return 0

    img_dir = out / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    done = skipped = failed = 0
    total_bytes = 0
    started = time.time()
    for i, image_id in enumerate(image_ids, 1):
        dest = img_dir / f"{image_id}.webp"
        if dest.exists() and dest.stat().st_size > 0:
            skipped += 1
            continue
        try:
            blob = _request(IMAGE_URL.format(image_id=urllib.parse.quote(image_id)))
        except Exception as exc:  # noqa: BLE001 - 1 枚の失敗で全体を止めない
            failed += 1
            print(f"  画像取得失敗 {image_id}: {exc}", flush=True)
            time.sleep(args.delay)
            continue
        part = dest.with_suffix(".part")
        part.write_bytes(blob)
        part.replace(dest)
        done += 1
        total_bytes += len(blob)
        if done % 100 == 0:
            rate = done / max(time.time() - started, 1e-6)
            print(f"  画像 {i}/{len(image_ids)} 取得 {done} 件 ({total_bytes / 1e6:.1f} MB, {rate:.1f} 件/秒)", flush=True)
        time.sleep(args.delay)
    print(f"画像: 取得 {done} / 既存 {skipped} / 失敗 {failed} ({total_bytes / 1e6:.1f} MB)", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
