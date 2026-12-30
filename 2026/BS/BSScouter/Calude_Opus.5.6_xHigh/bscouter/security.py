# 🤖 AI生成 (Claude Opus 5.6): 権限 (役割別トークン) と自己署名証明書
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
from pathlib import Path

ROLES = ("camera", "viewer", "admin")            # 後ろほど強い
LEVEL = {r: i for i, r in enumerate(ROLES)}


class Tokens:
    """camera: 送信と自分の結果だけ / viewer: 閲覧・訂正・合否入力 / admin: 設定変更と診断。"""

    def __init__(self, path: Path):
        self.path = path
        if path.exists():
            self.t = json.loads(path.read_text("utf-8"))
        else:
            self.t = {r: secrets.token_urlsafe(18) for r in ROLES}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.t, indent=1), "utf-8")

    def role(self, token: str | None) -> str | None:
        found = None
        for r in ROLES:
            if token and hmac.compare_digest(self.t[r].encode(), token.encode()):
                found = r
        return found


def allowed(role: str | None, need: str) -> bool:
    return role is not None and LEVEL[role] >= LEVEL[need]


def lan_ips() -> list[str]:
    ips = set()
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # 送信はしない。既定経路の自分の IP を得るだけ
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith(("127.", "169.254.")))


def ensure_cert(d: Path) -> tuple[Path, Path, str]:
    """自己署名証明書を用意し、(証明書, 秘密鍵, SHA-256 指紋) を返す。IP が変わったら作り直す。"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    crt, key = d / "server.crt", d / "server.key"
    want = {"127.0.0.1", *lan_ips()}
    if crt.exists() and key.exists():
        c = x509.load_pem_x509_certificate(crt.read_bytes())
        have = {str(i) for i in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)}
        if want <= have and c.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7):
            return crt, key, hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()
    d.mkdir(parents=True, exist_ok=True)
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BSCardScouter")])
    now = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
         .not_valid_after(now + dt.timedelta(days=397))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), *[x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(want)]]), False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
         .sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    crt.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    return crt, key, hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()
