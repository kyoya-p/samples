# 🤖[AI 生成 (Claude)]
"""起動: python -m bsscouter [--host 0.0.0.0] [--http-port 8101] [--https-port 8501]"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
from pathlib import Path

import uvicorn

from .certs import ensure_cert, fingerprint
from .pipeline import ENGINES, Config, Scout
from .security import Guard, load_tokens, local_addresses
from .server import create_app

ROOT = Path(__file__).resolve().parents[2]


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="bsscouter", description="BSCardScouter 認識サーバ")
    p.add_argument("--host", default="0.0.0.0", help="待ち受けアドレス (この PC のみなら 127.0.0.1)")
    p.add_argument("--http-port", type=int, default=8101)
    p.add_argument("--https-port", type=int, default=8501, help="0 で HTTPS なし")
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--models", type=Path, default=ROOT / "models")
    p.add_argument("--certs", type=Path, default=ROOT / "certs")
    p.add_argument("--engine", choices=ENGINES, default="hybrid")
    p.add_argument("--ocr-model", choices=("small", "medium"), default="small")
    p.add_argument("--llm-model", help="models/llm 配下のディレクトリ名")
    p.add_argument("--llm-url", help="起動済みの OpenAI 互換サーバ (例 http://127.0.0.1:1234)")
    p.add_argument("--llama-server", help="llama-server 実行ファイル")
    p.add_argument("--no-llm-fallback", action="store_true", help="hybrid で LLM を使わない")
    p.add_argument("--require-token", action="store_true", help="この PC からの接続にもトークンを要求")
    p.add_argument("--allow-host", action="append", default=[], help="追加で許可する Host 名")
    p.add_argument("--low-memory", action="store_true", help="保持フレームとカメラ数を絞る")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = Config(engine=args.engine, ocr_model=args.ocr_model, llm_model=args.llm_model,
                    llm_fallback=not args.no_llm_fallback)
    if args.low_memory:
        config.history_frames, config.max_cameras = 5, 1
    scout = Scout(args.data, args.models, config, llm_url=args.llm_url, llama_server=args.llama_server)
    tokens = load_tokens(args.data)
    app = create_app(scout, Guard(tokens, args.require_token, tuple(args.allow_host)))

    common = dict(host=args.host, log_level="warning", access_log=False, server_header=False,
                  timeout_graceful_shutdown=3)
    secure = thread = None
    urls = local_addresses() if args.host in ("0.0.0.0", "::") else [args.host]
    if args.https_port:
        cert, key = ensure_cert(args.certs, local_addresses())
        secure = uvicorn.Server(uvicorn.Config(app, port=args.https_port, ssl_certfile=str(cert),
                                               ssl_keyfile=str(key), **common))
        thread = threading.Thread(target=secure.run, name="https", daemon=True)
        thread.start()

    out = sys.stdout
    out.write(f"BSCardScouter\n  この PC: http://127.0.0.1:{args.http_port}/viewer\n")
    for addr in urls:
        if args.https_port:
            out.write(f"  スマホ カメラ: https://{addr}:{args.https_port}/camera?token={tokens['camera']}\n")
            out.write(f"  利用者確認  : https://{addr}:{args.https_port}/viewer?token={tokens['admin']}\n")
    if args.https_port:
        out.write(f"  証明書 SHA-256 (Android アプリの指紋欄): {fingerprint(args.certs / 'server.crt')}\n")
    out.flush()

    pid_file = args.data / "server.pid"
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()), encoding="ascii")
    try:
        uvicorn.Server(uvicorn.Config(app, port=args.http_port, **common)).run()
    except KeyboardInterrupt:
        pass
    finally:
        if secure:
            secure.should_exit = True
            thread.join(timeout=5)
        scout.close()
        pid_file.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
