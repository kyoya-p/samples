# 🤖 AI 作成 (Claude Fable 5.2): アクセス制御の部品 (トークン・自己署名証明書・Host/Origin 検査・流量制限・画像の事前検査)
"""認識サーバを LAN へ公開するための安全策。

- 接続トークン: 起動時に乱数で作り data/secrets.json に保存。PC 本体 (127.0.0.1) 以外は必須
- HTTPS: 自己署名証明書を data/certs に作る。公開鍵の SHA-256 を QR に載せ、Android アプリはそれだけを信頼する
- Host / Origin / Sec-Fetch-Site の検査: 別サイトを開いたブラウザからの操作 (CSRF、DNS リバインディング) を拒否
- 流量制限と認証失敗の締め出し
- 画像の大きさをヘッダーだけで調べ、巨大画像の展開によるメモリ枯渇を防ぐ
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import struct
import time
from dataclasses import dataclass
from pathlib import Path

TOKEN_BYTES = 24


# ---------------------------------------------------------------------------- トークン

def load_or_create_token(data_dir: Path) -> str:
    path = Path(data_dir) / "secrets.json"
    if path.exists():
        try:
            token = json.loads(path.read_text(encoding="utf-8")).get("token", "")
            if isinstance(token, str) and len(token) >= 24:
                return token
        except (json.JSONDecodeError, OSError):
            pass
    token = secrets.token_urlsafe(TOKEN_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"token": token, "createdAt": _now_iso()}), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    return token


def token_matches(expected: str, given: str | None) -> bool:
    if not given:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8"))


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------- アドレス

def is_loopback(addr: str | None) -> bool:
    if not addr:
        return False
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def local_addresses() -> list[str]:
    """この PC の LAN 側 IPv4 アドレス (外部へは通信しない)。家庭内 LAN らしいものを先に並べる。"""
    found: list[str] = []
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        infos = []
    for info in infos:
        addr = info[4][0]
        if addr not in found:
            found.append(addr)
    out = []
    for addr in found:
        ip = ipaddress.ip_address(addr)
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            continue
        out.append(addr)

    def rank(addr: str) -> int:
        if addr.startswith("192.168."):
            return 0
        if addr.startswith("10."):
            return 1
        if ipaddress.ip_address(addr).is_private:
            return 2
        return 3

    return sorted(out, key=rank)


def allowed_hosts(extra: list[str] | None = None) -> set[str]:
    hosts = {"localhost", "127.0.0.1", "[::1]", "::1", socket.gethostname().lower()}
    hosts.update(local_addresses())
    hosts.update(h.lower() for h in (extra or []))
    return hosts


def host_only(value: str) -> str:
    """Host ヘッダーや Origin からホスト名だけを取り出す (ポートを除く)。"""
    value = (value or "").strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[: end + 1] if end > 0 else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def origin_host_port(origin: str) -> str | None:
    """Origin (scheme://host:port) から host:port を取り出す。形式が違えば None。"""
    origin = (origin or "").strip().lower()
    for scheme, default in (("https://", "443"), ("http://", "80")):
        if origin.startswith(scheme):
            rest = origin[len(scheme):]
            if "/" in rest or not rest:
                return None
            if rest.startswith("["):
                return rest if "]:" in rest else f"{rest}:{default}"
            return rest if ":" in rest else f"{rest}:{default}"
    return None


# ---------------------------------------------------------------------------- 証明書

@dataclass
class TlsMaterial:
    cert_path: Path
    key_path: Path
    spki_sha256: str          # 公開鍵 (SubjectPublicKeyInfo) の SHA-256、base64url (= を除く)
    cert_sha256_hex: str      # 証明書全体の SHA-256 (ブラウザの証明書表示と見比べる用)
    hosts: list[str]
    not_after: str


def _spki_pin(cert) -> str:
    from cryptography.hazmat.primitives import serialization

    der = cert.public_key().public_bytes(serialization.Encoding.DER,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode("ascii").rstrip("=")


def ensure_certificate(cert_dir: Path, hosts: list[str] | None = None, days: int = 365) -> TlsMaterial:
    """自己署名証明書を用意する。鍵は使い回し、IP が変わったときは証明書だけ作り直す (公開鍵のピンは変わらない)。"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    cert_dir = Path(cert_dir)
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path, key_path = cert_dir / "server.crt", cert_dir / "server.key"
    wanted = ["localhost", "127.0.0.1", "::1", socket.gethostname()] + local_addresses() + list(hosts or [])
    wanted = list(dict.fromkeys(h for h in wanted if h))

    key = None
    if key_path.exists():
        try:
            key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        except (ValueError, TypeError):
            key = None
    if key is not None and cert_path.exists():
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have = {str(v) for v in san.get_values_for_type(x509.DNSName)}
            have |= {str(v) for v in san.get_values_for_type(x509.IPAddress)}
            remaining = cert.not_valid_after_utc - dt.datetime.now(dt.timezone.utc)
            same_key = cert.public_key().public_numbers() == key.public_key().public_numbers()
            if same_key and remaining > dt.timedelta(days=7) and all(_san_text(h) in have for h in wanted):
                return TlsMaterial(cert_path, key_path, _spki_pin(cert),
                                   cert.fingerprint(hashes.SHA256()).hex(), sorted(have),
                                   cert.not_valid_after_utc.isoformat(timespec="seconds"))
        except (ValueError, x509.ExtensionNotFound):
            pass
    if key is None:
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        tmp = key_path.with_suffix(".tmp")
        tmp.write_bytes(pem)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(key_path)

    names: list[x509.GeneralName] = []
    for h in wanted:
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(h)))
        except ValueError:
            names.append(x509.DNSName(h))
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BSCardScouter local server")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject).issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return TlsMaterial(cert_path, key_path, _spki_pin(cert), cert.fingerprint(hashes.SHA256()).hex(),
                       sorted(_san_text(h) for h in wanted), cert.not_valid_after_utc.isoformat(timespec="seconds"))


def _san_text(host: str) -> str:
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return host


# ---------------------------------------------------------------------------- 流量制限

class RateLimiter:
    """クライアントごとのトークンバケット。"""

    def __init__(self, rate_per_s: float, burst: float | None = None, max_keys: int = 2048):
        self.rate = float(rate_per_s)
        self.burst = float(burst if burst is not None else max(rate_per_s * 2, 1.0))
        self.max_keys = max_keys
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str, now: float | None = None, cost: float = 1.0) -> bool:
        now = time.monotonic() if now is None else now
        tokens, last = self._buckets.get(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        ok = tokens >= cost
        if ok:
            tokens -= cost
        if len(self._buckets) >= self.max_keys and key not in self._buckets:
            # 古い順に半分捨てる (大量のアドレスからの要求でメモリを使い切らないように)
            for old in sorted(self._buckets, key=lambda k: self._buckets[k][1])[: self.max_keys // 2]:
                del self._buckets[old]
        self._buckets[key] = (tokens, now)
        return ok


class AuthGuard:
    """認証失敗が続いたクライアントを一定時間締め出す。"""

    def __init__(self, max_failures: int = 10, window_s: float = 60.0, lock_s: float = 60.0):
        self.max_failures = max_failures
        self.window_s = window_s
        self.lock_s = lock_s
        self._fails: dict[str, list[float]] = {}
        self._locked: dict[str, float] = {}

    def locked(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        until = self._locked.get(key)
        if until is None:
            return False
        if now >= until:
            del self._locked[key]
            return False
        return True

    def failure(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        fails = [t for t in self._fails.get(key, []) if now - t <= self.window_s]
        fails.append(now)
        if len(fails) >= self.max_failures:
            self._locked[key] = now + self.lock_s
            fails = []
        if len(self._fails) > 4096:
            self._fails.clear()
        self._fails[key] = fails

    def success(self, key: str) -> None:
        self._fails.pop(key, None)


# ---------------------------------------------------------------------------- 画像の事前検査

def sniff_image_size(data: bytes) -> tuple[str, int, int] | None:
    """画像のヘッダーだけを読み (形式, 幅, 高さ) を返す。JPEG / PNG / WebP 以外や壊れたデータは None。"""
    n = len(data)
    if n >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return ("png", w, h) if w > 0 and h > 0 else None
    if n >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        while i + 4 <= n:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker == 0xFF:
                i += 1
                continue
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            if marker == 0xD9 or marker == 0xDA:
                return None
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            if seg < 2:
                return None
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 9 > n:
                    return None
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return ("jpeg", w, h) if w > 0 and h > 0 else None
            i += 2 + seg
        return None
    if n >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return ("webp", w, h)
        if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", data[26:30])
            return ("webp", w & 0x3FFF, h & 0x3FFF)
        if chunk == b"VP8L" and data[20] == 0x2F:
            bits = int.from_bytes(data[21:25], "little")
            return ("webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    return None
