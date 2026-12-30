# 🤖 AI 作成 (Claude Fable 5.2): 全カタログに対する識別精度の評価 (公式画像に撮影の劣化を加えた合成画像)
"""カタログの公式画像に撮影の劣化 (bscs/synth.py) を加え、画像による識別の正しさを数える。

    python tools/evaluate.py [--samples 600] [--specs classic,embed,hybrid] [--seed 1] [--level 1.0]

数えるもの (仕様ごと):
    閉集合 (カタログにあるカード)
        正解   : 正しい cardNo で確定
        誤り   : 別の cardNo で確定 (カード名が同じ別番号は「同名別番号」として内訳に出す)
        未確定 : UNK または確認待ち
    開集合 (カタログにないカードの模擬: 正解のカードと同名のカードを照合対象から外す)
        誤確定 : 何かの cardNo で確定 (本来は UNK になるべき)

文字の読み取り (OCR / LLM) は含めない (合成画像は低解像度で、文字の評価には向かない)。
合成画像は実写の代わりにはならない。実写 (samples) での結果は tools/bench.py で測る。
結果は標準出力 (要約) と results/evaluate.json (詳細) に出す。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CARD_W, CARD_H = 252, 352


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=int, default=600, help="評価する画像の数 (0 で全画像)")
    ap.add_argument("--specs", default="classic,embed,hybrid")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--level", type=float, default=1.0, help="劣化の強さ (1.0 が標準)")
    ap.add_argument("--out", default=str(ROOT / "results"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    from bscs.catalog import Catalog, normalize_name
    from bscs.config import load_config
    from bscs.decide import decide
    from bscs.detect import warp_card
    from bscs.pipeline import Engine, EngineConfig, ModelRegistry, SpecError
    from bscs.synth import degrade

    cfg = load_config()
    catalog = Catalog(cfg.catalog_path).load()
    registry = ModelRegistry(cfg.config_dir / "models.json")
    engine = Engine(catalog, registry, cfg.models_dir, EngineConfig(threads=cfg.threads))
    if engine.layout is None:
        print("色配置の索引がありません (python -m bscs index で作成)", file=sys.stderr)
        return 2
    specs = []
    for key in args.specs.split(","):
        spec = registry.specs.get(key.strip())
        if spec is None:
            print(f"未定義のモデル仕様: {key}", file=sys.stderr)
            return 2
        if not spec.layout and not spec.embed:
            print(f"[{spec.key}] 画像の証拠を使わない仕様 (文字のみ) のため対象外")
            continue
        specs.append(spec)
    notes: list[str] = []
    need_embed = next((s for s in specs if s.embed), None)
    if need_embed is not None:
        try:
            engine.set_spec(next(k for k, s in registry.specs.items() if s.embed == need_embed.embed and s.ocr == "off" and s.llm == "off"))
        except (SpecError, StopIteration) as exc:
            notes.append(f"埋め込みを使えないため、埋め込みを使う仕様は対象外: {exc}")
            specs = [s for s in specs if not s.embed]
    if not specs:
        print("評価できる仕様がありません", file=sys.stderr)
        return 2

    rng = np.random.default_rng(args.seed)
    ids = [i for i in catalog.image_ids() if catalog.image_path(i).exists()]
    if 0 < args.samples < len(ids):
        ids = [ids[i] for i in sorted(rng.choice(len(ids), size=args.samples, replace=False))]
    names = {no: normalize_name(card.name) for no, card in catalog.cards.items()}
    same_name: dict[str, list[int]] = {}
    for no, name in names.items():
        same_name.setdefault(name, []).append(engine.card_index[no])
    quad = np.float32([[0, 0], [CARD_W - 1, 0], [CARD_W - 1, CARD_H - 1], [0, CARD_H - 1]])
    th = engine.cfg.thresholds
    tally = {s.key: {"closed": {"correct": 0, "wrong": 0, "wrongSameName": 0, "notConfirmed": 0},
                     "open": {"falseConfirm": 0, "notConfirmed": 0}, "examples": []} for s in specs}
    orient_ok = 0
    layout_ms = embed_ms = 0.0
    t_start = time.perf_counter()
    for n, image_id in enumerate(ids, 1):
        true_no = catalog.image_to_no[image_id.split("#")[0]]
        shot = degrade(catalog.load_image(image_id, size=(CARD_W, CARD_H)), rng, args.level)
        rotated = bool(rng.random() < 0.5)                  # 半分は上下逆さまに置かれたカード
        if rotated:
            shot = cv2.rotate(shot, cv2.ROTATE_180)
        t0 = time.perf_counter()
        sims, _ = engine._layout_evidence(shot, [quad])     # 認識パイプラインと同じ手順で証拠を集める
        flip = bool(int(sims.max(axis=1).argmax()))
        layout_vec = sims[int(flip)]
        t1 = time.perf_counter()
        embed_vec = None
        if engine.embed is not None:
            embed_vec = engine._embed_job(engine.embed, [warp_card(shot, quad, 224, 312, flip=flip)])
        t2 = time.perf_counter()
        layout_ms += (t1 - t0) * 1000
        embed_ms += (t2 - t1) * 1000
        orient_ok += int(flip == rotated)
        hidden = same_name[names[true_no]]
        for spec in specs:
            lay = layout_vec if spec.layout else None
            emb = embed_vec if spec.embed else None
            r = decide(catalog, engine.card_nos, engine.card_index, th, layout=lay, embed=emb)
            closed = tally[spec.key]["closed"]
            if r.state != "confirmed":
                closed["notConfirmed"] += 1
            elif r.card_no == true_no:
                closed["correct"] += 1
            else:
                closed["wrong"] += 1
                if names.get(r.card_no) == names[true_no]:
                    closed["wrongSameName"] += 1
                if len(tally[spec.key]["examples"]) < 20:
                    tally[spec.key]["examples"].append({"image": image_id, "true": true_no, "got": r.card_no,
                                                        "score": round(r.score, 3), "margin": round(r.margin, 3)})
            lay2 = emb2 = None
            if lay is not None:
                lay2 = lay.copy()
                lay2[hidden] = -1.0
            if emb is not None:
                emb2 = emb.copy()
                emb2[hidden] = -1.0
            r2 = decide(catalog, engine.card_nos, engine.card_index, th, layout=lay2, embed=emb2)
            tally[spec.key]["open"]["falseConfirm" if r2.state == "confirmed" else "notConfirmed"] += 1
        if n % 100 == 0 or n == len(ids):
            print(f"  {n} / {len(ids)} 枚 ({time.perf_counter() - t_start:.0f} 秒)", flush=True)
    engine.close()

    total = len(ids)

    def pct(v: int) -> float:
        return round(100.0 * v / total, 2)

    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "samples": total, "seed": args.seed, "level": args.level,
           "catalog": {"cards": len(catalog), "images": len(catalog.image_to_no)},
           "orientationCorrectPct": pct(orient_ok),
           "msPerCard": {"layout": round(layout_ms / total, 2), "embed": round(embed_ms / total, 2)},
           "notes": notes, "specs": {}}
    print(f"合成劣化 {total} 枚 (カタログ {len(catalog)} 種 / 画像 {len(catalog.image_to_no)} 枚, 劣化の強さ {args.level}, seed {args.seed})")
    print(f"  上下の向きの判定 正解 {out['orientationCorrectPct']} % / 1 枚あたり 色配置 {out['msPerCard']['layout']} ms, "
          f"埋め込み {out['msPerCard']['embed']} ms")
    for spec in specs:
        c, o = tally[spec.key]["closed"], tally[spec.key]["open"]
        used = " + ".join(x for x in ("色配置" if spec.layout else "", "埋め込み" if spec.embed else "") if x)
        out["specs"][spec.key] = {"evidence": used,
                                  "closedPct": {k: pct(v) for k, v in c.items()}, "closed": c,
                                  "openPct": {k: pct(v) for k, v in o.items()}, "open": o,
                                  "wrongExamples": tally[spec.key]["examples"]}
        print(f"[{spec.key}] {used}")
        print(f"  閉集合: 正解 {pct(c['correct'])} % / 誤り {pct(c['wrong'])} % (うち同名別番号 {pct(c['wrongSameName'])} %) / "
              f"未確定 {pct(c['notConfirmed'])} %")
        print(f"  開集合: 誤確定 {pct(o['falseConfirm'])} % / UNK・確認待ち {pct(o['notConfirmed'])} %")
    for note in notes:
        print("注:", note)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "evaluate.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"詳細: {out_dir / 'evaluate.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
