# 🤖 AI 作成 (Claude Fable 5.2): セキュリティ部品の単体試験 (トークン・アドレス判定・証明書・流量制限・画像の事前検査)
from __future__ import annotations

import base64
import hashlib
import json

import cv2
import numpy as np
import pytest

from bscs import security


def test_token_is_created_once_and_reused(tmp_path):
    token = security.load_or_create_token(tmp_path)
    assert len(token) >= 32
    assert security.load_or_create_token(tmp_path) == token
    saved = json.loads((tmp_path / "secrets.json").read_text(encoding="utf-8"))
    assert saved["token"] == token
    assert not (tmp_path / "secrets.tmp").exists()
    other = tmp_path / "other"
    assert security.load_or_create_token(other) != token        # 置き場ごとに別のトークン


def test_short_or_broken_token_file_is_replaced(tmp_path):
    (tmp_path / "secrets.json").write_text('{"token": "short"}', encoding="utf-8")
    token = security.load_or_create_token(tmp_path)
    assert token != "short" and len(token) >= 32
    (tmp_path / "secrets.json").write_text("{broken", encoding="utf-8")
    assert len(security.load_or_create_token(tmp_path)) >= 32


def test_token_matches_only_exact_value():
    assert security.token_matches("abcDEF123", "abcDEF123")
    assert not security.token_matches("abcDEF123", "abcDEF124")
    assert not security.token_matches("abcDEF123", "abcDEF12")
    assert not security.token_matches("abcDEF123", "")
    assert not security.token_matches("abcDEF123", None)
    assert not security.token_matches("abcDEF123", "あ")        # ASCII 以外でも例外にしない


@pytest.mark.parametrize("addr, expected", [
    ("127.0.0.1", True), ("127.5.6.7", True), ("::1", True), ("::ffff:127.0.0.1", True),
    ("192.168.11.10", False), ("10.0.0.1", False), ("::ffff:192.168.1.5", False), ("fe80::1%eth0", False),
    ("", False), (None, False), ("localhost", False), ("not-an-address", False),
])
def test_loopback_detection(addr, expected):
    assert security.is_loopback(addr) is expected


def test_host_and_origin_parsing():
    assert security.host_only("192.168.11.10:8505") == "192.168.11.10"
    assert security.host_only("LocalHost:8105") == "localhost"
    assert security.host_only("[::1]:8505") == "[::1]"
    assert security.host_only("example.com") == "example.com"
    assert security.origin_host_port("https://192.168.11.10:8505") == "192.168.11.10:8505"
    assert security.origin_host_port("http://localhost") == "localhost:80"
    assert security.origin_host_port("https://pc.local") == "pc.local:443"
    assert security.origin_host_port("https://[::1]:8505") == "[::1]:8505"
    assert security.origin_host_port("https://evil.example/path") is None
    assert security.origin_host_port("null") is None
    assert security.origin_host_port("file://") is None
    assert security.origin_host_port("") is None
    hosts = security.allowed_hosts(["My-PC.local"])
    assert {"localhost", "127.0.0.1", "my-pc.local"} <= hosts
    assert "evil.example" not in hosts


def test_rate_limiter_allows_burst_then_refills():
    rl = security.RateLimiter(rate_per_s=10, burst=5)
    assert [rl.allow("a", now=100.0) for _ in range(6)] == [True] * 5 + [False]
    assert rl.allow("b", now=100.0)                       # 別のクライアントは影響を受けない
    assert not rl.allow("a", now=100.05)                  # 0.05 秒では 0.5 個しか戻らない
    assert rl.allow("a", now=100.2)                       # 合計 2 個戻った
    assert rl.allow("a", now=100.2)
    assert not rl.allow("a", now=100.2)
    assert [rl.allow("a", now=200.0) for _ in range(6)] == [True] * 5 + [False]    # 上限 (burst) を超えては溜まらない


def test_rate_limiter_does_not_grow_without_bound():
    rl = security.RateLimiter(rate_per_s=1, burst=1, max_keys=100)
    for i in range(1000):
        rl.allow(f"client-{i}", now=float(i))
    assert len(rl._buckets) <= 100


def test_auth_guard_locks_after_repeated_failures():
    guard = security.AuthGuard(max_failures=3, window_s=60, lock_s=30)
    guard.failure("x", now=0.0)
    guard.failure("x", now=1.0)
    assert not guard.locked("x", now=1.5)
    guard.failure("x", now=2.0)
    assert guard.locked("x", now=2.5)
    assert not guard.locked("y", now=2.5)
    assert guard.locked("x", now=31.9)
    assert not guard.locked("x", now=32.1)                # 30 秒で解除
    # 間隔の空いた失敗は数えない (window_s)
    guard.failure("z", now=0.0)
    guard.failure("z", now=1.0)
    guard.failure("z", now=100.0)
    assert not guard.locked("z", now=100.5)
    # 成功すると失敗の数を忘れる
    guard.failure("w", now=0.0)
    guard.failure("w", now=1.0)
    guard.success("w")
    guard.failure("w", now=2.0)
    assert not guard.locked("w", now=2.5)


def _encode(ext: str, w: int, h: int) -> bytes:
    img = np.random.default_rng(1).integers(0, 255, (h, w, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(ext, img)
    assert ok
    return buf.tobytes()


@pytest.mark.parametrize("ext, kind", [(".jpg", "jpeg"), (".png", "png"), (".webp", "webp")])
def test_sniff_image_size_reads_header_only(ext, kind):
    data = _encode(ext, 321, 123)
    assert security.sniff_image_size(data) == (kind, 321, 123)
    assert security.sniff_image_size(data[:200] if kind != "jpeg" else data[:700]) in ((kind, 321, 123), None)


def test_sniff_image_size_progressive_jpeg():
    img = np.zeros((40, 70, 3), np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_PROGRESSIVE, 1])
    assert ok
    assert security.sniff_image_size(buf.tobytes()) == ("jpeg", 70, 40)


@pytest.mark.parametrize("data", [
    b"", b"\xff", b"\xff\xd8", b"\xff\xd8\xff\xd9", b"GIF89a" + b"\0" * 40, b"<html>" + b"x" * 40,
    b"\x89PNG\r\n\x1a\n" + b"\0" * 4, b"RIFF\0\0\0\0WEBP", b"\xff\xd8\xff\xe0\x00\x01zz", b"\xff\xd8" + b"\xff" * 50,
    b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0\0\0\0\0\0",
])
def test_sniff_rejects_garbage_and_truncated_data(data):
    assert security.sniff_image_size(data) is None


def test_certificate_is_reused_and_pin_survives_address_change(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    first = security.ensure_certificate(tmp_path, hosts=["10.9.8.7"])
    assert first.cert_path.exists() and first.key_path.exists()
    assert len(first.spki_sha256) == 43 and "=" not in first.spki_sha256
    assert "10.9.8.7" in first.hosts and "127.0.0.1" in first.hosts and "localhost" in first.hosts

    cert = x509.load_pem_x509_certificate(first.cert_path.read_bytes())
    der = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    assert first.spki_sha256 == base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")
    assert cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    usage = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert [u.dotted_string for u in usage] == ["1.3.6.1.5.5.7.3.1"]          # サーバ認証のみ
    assert b"PRIVATE KEY" in first.key_path.read_bytes()

    again = security.ensure_certificate(tmp_path, hosts=["10.9.8.7"])
    assert again.cert_sha256_hex == first.cert_sha256_hex                      # そのまま使い回す

    moved = security.ensure_certificate(tmp_path, hosts=["10.9.8.7", "10.20.30.40"])
    assert moved.cert_sha256_hex != first.cert_sha256_hex                      # 証明書は作り直す
    assert moved.spki_sha256 == first.spki_sha256                              # 鍵は同じ → QR のピンはそのまま有効
    assert "10.20.30.40" in moved.hosts

    first.key_path.write_text("broken", encoding="utf-8")                      # 鍵が壊れていたら作り直す
    fresh = security.ensure_certificate(tmp_path, hosts=["10.9.8.7"])
    assert fresh.spki_sha256 != first.spki_sha256
