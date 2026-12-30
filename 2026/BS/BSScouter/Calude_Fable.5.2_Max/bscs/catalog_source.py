# 🤖 AI 作成 (Claude Fable 5.2): 公式カードリスト HTML の解析 (ネットワーク処理は tools/build_catalog.py)
"""公式カードリスト (https://www.battlespirits.com/cardlist/) の HTML を解析する純粋関数。

ここにはネットワーク処理を置かない。実行時 (認識サーバ) はこのモジュールを使わず、
事前に作ったカタログ (data/catalog) だけで動く。
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

_OPTION_RE = re.compile(
    r'<option\s+data-tags="prodid"\s+data-id="(\d*)"\s+value="(\d*)"\s*>([^<]*)</option>'
)
_ITEM_RE = re.compile(r'<li class="cardCol[^"]*">(.*?)</li>', re.S)
_NUM_RE = re.compile(r'<span class="num">([^<]+)</span>')
_RARITY_RE = re.compile(r'<span class="rarity">([^<]*)</span>')
_NAME_RE = re.compile(r'<h3 class="name">(.*?)</h3>', re.S)
_COST_RE = re.compile(r'<dd class="costVal">\s*([^<\s]*)\s*</dd>')
_REDUCE_RE = re.compile(r'<dd class="alleviationVal">(.*?)</dd>', re.S)
_ALT_RE = re.compile(r'alt="([^"]*)"')
_ATTR_RE = re.compile(r'<span class="attribute">([^<]*)</span>')
_CATEGORY_RE = re.compile(r'<span class="category">([^<]*)</span>')
_SYSTEM_RE = re.compile(r'<span class="system">([^<]*)</span>')
_IMAGE_RE = re.compile(r'data-src="/images/cardlist/([^"?]+)\.webp')
_TAG_RE = re.compile(r"<[^>]+>")
_CODE_RE = re.compile(r"^\[([A-Za-z0-9]+)\]")


@dataclass
class ProductSet:
    """収録弾 1 件。"""

    prodid: str
    title: str

    @property
    def code(self) -> str:
        m = _CODE_RE.match(self.title)
        return m.group(1) if m else ""


@dataclass
class ListedCard:
    """一覧ページの 1 項目 (画像 1 枚)。同じ cardNo が絵違いで複数現れることがある。"""

    no: str
    name: str
    rarity: str = ""
    cost: int | None = None
    reduction: list[str] = field(default_factory=list)
    colors: list[str] = field(default_factory=list)
    category: str = ""
    system: str = ""
    image_id: str = ""


def _clean(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text)).strip()


def parse_products(page: str) -> list[ProductSet]:
    """カードリストのトップページから収録弾の一覧を取り出す。"""
    out: list[ProductSet] = []
    seen: set[str] = set()
    for _data_id, value, title in _OPTION_RE.findall(page):
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(ProductSet(prodid=value, title=html.unescape(title).strip()))
    return out


def parse_listing(page: str) -> list[ListedCard]:
    """収録弾の検索結果ページからカード項目を取り出す。"""
    cards: list[ListedCard] = []
    for item in _ITEM_RE.findall(page):
        num = _NUM_RE.search(item)
        name = _NAME_RE.search(item)
        if not num or not name:
            continue
        cost_m = _COST_RE.search(item)
        cost: int | None = None
        if cost_m and cost_m.group(1).isdigit():
            cost = int(cost_m.group(1))
        red_m = _REDUCE_RE.search(item)
        attr_m = _ATTR_RE.search(item)
        cat_m = _CATEGORY_RE.search(item)
        sys_m = _SYSTEM_RE.search(item)
        rar_m = _RARITY_RE.search(item)
        img_m = _IMAGE_RE.search(item)
        colors = [c for c in re.split(r"[・/／\s]+", _clean(attr_m.group(1))) if c] if attr_m else []
        cards.append(
            ListedCard(
                no=_clean(num.group(1)),
                name=_clean(name.group(1)),
                rarity=_clean(rar_m.group(1)) if rar_m else "",
                cost=cost,
                reduction=_ALT_RE.findall(red_m.group(1)) if red_m else [],
                colors=colors,
                category=_clean(cat_m.group(1)) if cat_m else "",
                system=_clean(sys_m.group(1)) if sys_m else "",
                image_id=img_m.group(1) if img_m else "",
            )
        )
    return cards


def merge_cards(listings: list[tuple[ProductSet, list[ListedCard]]]) -> list[dict]:
    """複数の収録弾の項目を cardNo ごとにまとめる。絵違いは images に並べる。"""
    merged: dict[str, dict] = {}
    for product, cards in listings:
        for c in cards:
            entry = merged.get(c.no)
            if entry is None:
                entry = {
                    "no": c.no,
                    "name": c.name,
                    "rarity": c.rarity,
                    "cost": c.cost,
                    "reduction": c.reduction,
                    "colors": c.colors,
                    "category": c.category,
                    "system": c.system,
                    "images": [],
                    "sets": [],
                }
                merged[c.no] = entry
            if c.image_id and c.image_id not in entry["images"]:
                entry["images"].append(c.image_id)
            label = product.code or product.prodid
            if label not in entry["sets"]:
                entry["sets"].append(label)
    return sorted(merged.values(), key=lambda e: e["no"])
