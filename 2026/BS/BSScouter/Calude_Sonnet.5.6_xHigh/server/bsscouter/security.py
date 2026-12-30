# 🤖[AI 生成 (Claude)]
"""アクセス制御。

役割は 2 つ: camera (映像の送信と自分の結果の参照) と admin (利用者確認・設定・診断)。
ループバックからの接続は admin とみなす (--require-token で無効化)。
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import secrets
import socket
from pathlib import Path
from urllib.parse import urlsplit

COOKIE = "bsscouter_token"


def local_addresses() -> list[str]:
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:  # 既定経路の送信元アドレス (パケットは送らない)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith("127."))


def load_tokens(data_dir: Path | None) -> dict[str, str]:
    tokens: dict[str, str] = {}
    path = Path(data_dir) / "tokens.json" if data_dir else None
    if path and path.is_file():
        tokens = json.loads(path.read_text(encoding="utf-8"))
    for role in ("admin", "camera"):
        env = os.environ.get(f"BSSCOUTER_{role.upper()}_TOKEN")
        tokens[role] = env or tokens.get(role) or secrets.token_urlsafe(18)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(tokens), encoding="utf-8")
    return tokens


def is_loopback(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


class Guard:
    def __init__(self, tokens: dict[str, str], require_token: bool = False,
                 allowed_hosts: tuple[str, ...] = ()) -> None:
        self.tokens = tokens
        self.require_token = require_token
        name = socket.gethostname().lower()
        self.hosts = {"localhost", name, f"{name}.local", *(h.lower() for h in allowed_hosts)}

    def host_ok(self, header: str) -> bool:
        """IP アドレス直指定か既知の名前だけを通す (DNS リバインディング対策)。"""
        try:
            host = urlsplit("//" + header).hostname or ""
        except ValueError:
            return False
        if host in self.hosts:
            return True
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return False

    @staticmethod
    def origin_ok(origin: str | None, host: str) -> bool:
        if not origin:
            return True
        return urlsplit(origin).netloc.lower() == host.lower()

    def role(self, client: str, token: str | None) -> str | None:
        if token:
            for role in ("admin", "camera"):
                if hmac.compare_digest(token.encode(), self.tokens[role].encode()):
                    return role
        if not self.require_token and is_loopback(client):
            return "admin"
        return None
