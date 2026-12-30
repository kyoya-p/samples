from __future__ import annotations

import asyncio
import signal
import sys

import uvicorn

from server.config import (
    detect_lan_ips,
    ensure_self_signed_cert,
    load_or_create_tokens,
    load_raw_config,
)


async def _serve_dual() -> None:
    cfg = load_raw_config()
    host = cfg["server"]["host"]
    http_port = int(cfg["server"]["http_port"])
    https_port = int(cfg["server"]["https_port"])

    cert_path, key_path, sha256_fp = ensure_self_signed_cert()
    tokens = load_or_create_tokens()
    ips = detect_lan_ips()
    lan_ip = next((ip for ip in ips if ip != "127.0.0.1"), "127.0.0.1")

    print("=" * 68)
    print("  BSCardScouter Recognition Server")
    print(f"  HTTP  UI     : http://127.0.0.1:{http_port}/")
    print(f"  HTTPS UI     : https://{lan_ip}:{https_port}/")
    print(f"  Mobile Camera: https://{lan_ip}:{https_port}/camera?token={tokens.camera}")
    print(f"  TLS SHA-256  : {sha256_fp}")
    print(f"  Tokens file  : data/access_tokens.json")
    print("=" * 68)
    sys.stdout.flush()

    http_cfg = uvicorn.Config(
        "server.main:app",
        host=host,
        port=http_port,
        log_level="warning",
        access_log=False,
        limit_concurrency=64,
    )
    https_cfg = uvicorn.Config(
        "server.main:app",
        host=host,
        port=https_port,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
        log_level="warning",
        access_log=False,
        limit_concurrency=64,
    )

    http_server = uvicorn.Server(http_cfg)
    https_server = uvicorn.Server(https_cfg)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: _stop(http_server, https_server))
        except NotImplementedError:
            pass

    await asyncio.gather(http_server.serve(), https_server.serve())


def _stop(s1: uvicorn.Server, s2: uvicorn.Server) -> None:
    s1.should_exit = True
    s2.should_exit = True


if __name__ == "__main__":
    try:
        asyncio.run(_serve_dual())
    except KeyboardInterrupt:
        pass
