# 🤖 AI 作成 (Claude Fable 5.2): コマンドライン (サーバ起動・索引作成・単発認識)
"""使い方:
    python -m bscs serve            認識サーバを起動 (HTTP 8105 / HTTPS 8505)
    python -m bscs index            照合用の索引を作成 (色配置 + 埋め込み)
    python -m bscs recognize FILE   画像 1 枚を認識して結果を JSON で表示
    python -m bscs specs            モデル仕様の一覧を表示
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .config import AppConfig, load_config


def _progress(label: str):
    state = {"last": 0.0}

    def report(done: int, total: int) -> None:
        now = time.time()
        if done == total or now - state["last"] > 5:
            state["last"] = now
            print(f"  {label}: {done}/{total}", flush=True)

    return report


def cmd_index(cfg: AppConfig, args: argparse.Namespace) -> int:
    from .catalog import Catalog, index_path
    from .embedder import OnnxEmbedder
    from .matchers import EmbedMatcher, LayoutMatcher
    from .pipeline import ModelRegistry

    catalog = Catalog(cfg.catalog_path).load()
    registry = ModelRegistry(cfg.config_dir / "models.json")
    print(f"カタログ: {len(catalog)} 番号 / 画像 {len(catalog.image_ids())} 枚")
    if args.spec in ("all", "layout"):
        t0 = time.time()
        index = LayoutMatcher.build(catalog, _progress("色配置"))
        path = index_path(catalog.root, LayoutMatcher.key)
        index.save(path)
        print(f"色配置の索引: {len(index)} 枚 {time.time() - t0:.1f} 秒 → {path} ({path.stat().st_size / 1024:.0f} KB)")
    if args.spec in ("all", "embed"):
        for key, model in registry.embed_models.items():
            if args.model and key != args.model:
                continue
            try:
                embedder = OnnxEmbedder(model, cfg.models_dir, threads=cfg.threads)
            except FileNotFoundError as exc:
                print(f"埋め込みモデル {key} を読めません: {exc}", file=sys.stderr)
                if args.spec == "embed":
                    return 2
                continue
            t0 = time.time()
            index = EmbedMatcher.build(catalog, embedder, _progress(f"埋め込み {key}"))
            path = index_path(catalog.root, EmbedMatcher.index_key(model))
            index.save(path)
            print(f"埋め込みの索引 ({key}): {len(index)} 枚 {time.time() - t0:.1f} 秒 → {path} "
                  f"({path.stat().st_size / 1024:.0f} KB)")
    return 0


def _make_engine(cfg: AppConfig, spec: str | None):
    from .catalog import Catalog
    from .pipeline import Engine, EngineConfig, ModelRegistry

    catalog = Catalog(cfg.catalog_path).load()
    registry = ModelRegistry(cfg.config_dir / "models.json")
    engine = Engine(catalog, registry, cfg.models_dir, EngineConfig(threads=cfg.threads))
    engine.set_spec(spec or cfg.spec or registry.default)
    return engine


def cmd_recognize(cfg: AppConfig, args: argparse.Namespace) -> int:
    import threading

    import cv2
    import numpy as np

    path = Path(args.file)
    bgr = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:
        print(f"画像を読めません: {path}", file=sys.stderr)
        return 2
    engine = _make_engine(cfg, args.spec)
    done = threading.Event()
    updates: dict[int, dict] = {}
    result = engine.process_still(bgr, on_update=lambda i, card: updates.__setitem__(i, card), on_done=done.set,
                                  with_breakdown=args.breakdown)
    done.wait(timeout=args.timeout)
    for i, card in updates.items():
        result["cards"][i] = card
    result["pending"] = [] if done.is_set() else result.get("pending", [])
    result["slow"] = engine.stats().get("slow", {})
    engine.close()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


def cmd_specs(cfg: AppConfig, _args: argparse.Namespace) -> int:
    from .pipeline import ModelRegistry

    registry = ModelRegistry(cfg.config_dir / "models.json")
    sys.stdout.reconfigure(encoding="utf-8")
    for spec in registry.specs.values():
        mark = "*" if spec.key == registry.default else " "
        print(f"{mark} {spec.key:11s} {spec.label}")
    return 0


def cmd_serve(cfg: AppConfig, args: argparse.Namespace) -> int:
    from .server import run_server

    return run_server(cfg, open_browser=args.open)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bscs", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="設定ファイル (既定 config/default.json)")
    ap.add_argument("--data-dir", help="実行時データの置き場所 (既定 data)")
    ap.add_argument("--catalog-dir", help="カタログの置き場所 (既定 data/catalog)")
    ap.add_argument("--threads", type=int, help="推論スレッド数")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="認識サーバを起動")
    s.add_argument("--http-host")
    s.add_argument("--http-port", type=int)
    s.add_argument("--https-host")
    s.add_argument("--https-port", type=int)
    s.add_argument("--spec", help="起動時のモデル仕様")
    s.add_argument("--no-save-images", action="store_true", help="スナップショットに画像を保存しない")
    s.add_argument("--open", action="store_true", help="起動後に確認 UI をブラウザで開く")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("index", help="照合用の索引を作成")
    s.add_argument("--spec", choices=["all", "layout", "embed"], default="all")
    s.add_argument("--model", help="埋め込みモデルのキー (省略時は全て)")
    s.set_defaults(fn=cmd_index)

    s = sub.add_parser("recognize", help="画像 1 枚を認識")
    s.add_argument("file")
    s.add_argument("--spec")
    s.add_argument("--breakdown", action="store_true", help="解析内訳も出力")
    s.add_argument("--timeout", type=float, default=600.0, help="重い認識の待ち時間 (秒)")
    s.set_defaults(fn=cmd_recognize)

    s = sub.add_parser("specs", help="モデル仕様の一覧")
    s.set_defaults(fn=cmd_specs)

    args = ap.parse_args(argv)
    overrides = {
        "data_dir": args.data_dir, "catalog_dir": args.catalog_dir, "threads": args.threads,
        "http_host": getattr(args, "http_host", None), "http_port": getattr(args, "http_port", None),
        "https_host": getattr(args, "https_host", None), "https_port": getattr(args, "https_port", None),
        "spec": getattr(args, "spec", None) if args.cmd == "serve" else None,
    }
    if getattr(args, "no_save_images", False):
        overrides["save_images"] = False
    cfg = load_config(Path(args.config) if args.config else None, overrides)
    return int(args.fn(cfg, args) or 0)
