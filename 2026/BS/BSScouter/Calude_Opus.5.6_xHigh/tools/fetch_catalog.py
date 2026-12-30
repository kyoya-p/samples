# 🤖 AI生成 (Claude Opus 5.6): 公式カードリストから No/名称/局所特徴を取得しオフライン用カタログを作る
"""使い方: python tools/fetch_catalog.py BS72 26RBS01 26RSD03
画像はメモリ上で特徴と 32x46 の縮小絵柄へ変換し、原寸画像は保存しない。取得時だけ通信が必要。
🤖 AI 追記 (2026-12-28): python tools/fetch_catalog.py --names [収録弾...]  No と名称だけを names.json へ取得 (省略時は全弾)"""
import concurrent.futures as cf
import html
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter.catalog import Catalog, base_no, features_from_card  # noqa: E402

BASE = "https://www.battlespirits.com"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0"


def get(url):
    for i in range(4):
        try:
            r = S.get(url, timeout=40)
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
        time.sleep(1.5 * (i + 1))
    raise RuntimeError("取得失敗: " + url)


# 🤖 AI 追記 (2026-12-28): 一覧ページの解析を共通化し、特徴の無いカードの名称も引けるよう No -> 公式名 の表を作る
def card_list(pid: str) -> dict[str, tuple[str, str]]:
    """収録弾の一覧ページ -> {カード識別子: (名称, 画像の場所)}"""
    cards = {}
    for li in get(f"{BASE}/cardlist/?search=true&prodid={pid}").text.split('<li class="cardCol')[1:]:
        i = re.search(r"card_no2=([A-Za-z0-9_-]+)", li)
        n = re.search(r'<h3 class="name">(.*?)</h3>', li, re.S)
        u = re.search(r'data-src="(/images/cardlist/[^"]+)"', li)
        if i and u:
            name = " ".join(html.unescape(re.sub(r"<rt>.*?</rt>|<[^>]+>", "", n[1])).split()) if n else ""
            cards[i[1]] = (name, u[1])
    return cards


def fetch_names(out: Path, pids: dict[str, str]):
    f = out / "names.json"
    names = json.loads(f.read_text("utf-8"))["names"] if f.exists() else {}
    failed = []

    def one(kv):
        try:
            return card_list(kv[1])
        except Exception as e:  # noqa: BLE001
            failed.append(kv[0]); print("  skip", kv[0], e)
            return {}
    with cf.ThreadPoolExecutor(4) as ex:
        for cards in ex.map(one, pids.items()):
            for cid, (name, _) in cards.items():
                if name and ("_" not in cid or base_no(cid) not in names):      # 版違いより通常版の表記を優先
                    names[base_no(cid)] = name
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"_comment": "AI生成ツールの出力 (出典: 公式カードリスト No と名称)", "names": dict(sorted(names.items()))},
                              ensure_ascii=False, indent=0), "utf-8")
    tmp.replace(f)
    print(f"名称 {len(names)} 件 / 収録弾 {len(pids) - len(failed)}/{len(pids)}", flush=True)


def main(codes, names_only=False):
    out = ROOT / "data" / "catalog"
    out.mkdir(parents=True, exist_ok=True)
    top = get(f"{BASE}/cardlist/").text
    sets = {m[1]: (m[0], html.unescape(m[2]).strip()) for m in
            re.findall(r'data-tags="prodid" data-id="(\d+)"[^>]*>\[([0-9A-Z]+)\]([^<]*)<', top)}
    (out / "set_codes.json").write_text(json.dumps(
        {"_comment": "AI生成ツールの出力 (出典: 公式カードリスト 収録弾一覧)", "codes": sorted(sets)}, ensure_ascii=False, indent=0), "utf-8")
    print("収録弾", len(sets))
    if names_only:
        return fetch_names(out, {c: sets[c][0] for c in (codes or sorted(sets))})
    for code in codes:
        if (out / f"{code}.npz").exists():
            print(code, "取得済み"); continue
        pid, title = sets[code]
        cards = card_list(pid)

        def one(kv):
            cid, (name, u) = kv
            try:
                im = cv2.imdecode(np.frombuffer(get(BASE + u).content, np.uint8), cv2.IMREAD_COLOR)
                return (cid, name, *features_from_card(im))
            except Exception as e:  # noqa: BLE001
                print("  skip", cid, e)
        t0 = time.time()
        with cf.ThreadPoolExecutor(4) as ex:
            items = [r for r in ex.map(one, cards.items()) if r and len(r[2])]
        Catalog.save_npz(out / f"{code}.npz", items)
        print(f"{code} {title}: {len(items)}/{len(cards)} 件 {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    if "--names" in sys.argv:
        main([a for a in sys.argv[1:] if a != "--names"], True)
    else:
        main(sys.argv[1:] or ["BS72", "26RBS01", "26RSD03"])
