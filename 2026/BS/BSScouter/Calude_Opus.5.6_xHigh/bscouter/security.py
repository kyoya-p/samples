# 🤖 AI生成 (Claude Opus 5.6): 権限 (役割別トークン) と自己署名証明書
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import re      # 🤖 AI 追記 (2026-12-30)
import secrets
import socket
from pathlib import Path

ROLES = ("camera", "viewer", "admin")            # 後ろほど強い
LEVEL = {r: i for i, r in enumerate(ROLES)}
# 🤖 AI 追記 (2026-12-30): 無認証時の App 用 QR に入れる文字列。App (PairInfo.kt) は t を 16 文字以上必須とする。
# 秘密ではなく、無認証では照合もしない。--require-auth へ切り替えると 401 になり、App は QR の読み直しを案内する
NO_AUTH_TOKEN = "no-auth-required"


# 🤖 AI 追記 (2026-12-31)
def write_all(path: Path, data: bytes):
    """途中で終了しても半端な内容を残さないよう、別名で書いてから置き換える。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


class Tokens:
    """camera: 送信と自分の結果だけ / viewer: 閲覧・訂正・合否入力 / admin: 設定変更と診断。"""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.t = {r: str(json.loads(path.read_text("utf-8"))[r]) for r in ROLES}
        except FileNotFoundError:
            self.t = self.new()
        except (ValueError, KeyError, TypeError):      # 🤖 AI 修正 (2026-12-31): 書き込み中の強制終了で壊れると、以後起動できなかった
            path.replace(path.with_suffix(".bad"))
            self.t = self.new()

    def new(self) -> dict:
        t = {r: secrets.token_urlsafe(18) for r in ROLES}
        write_all(self.path, json.dumps(t, indent=1).encode())
        return t

    def role(self, token: str | None) -> str | None:
        found = None
        for r in ROLES:
            if token and hmac.compare_digest(self.t[r].encode(), token.encode()):
                found = r
        return found


def allowed(role: str | None, need: str) -> bool:
    return role is not None and LEVEL[role] >= LEVEL[need]


# 🤖 AI 追記 (2026-12-30): 無認証では届いた要求が全て admin になるため、別サイトのページが利用者のブラウザに送らせた要求を見分ける
def own_names() -> set[str]:
    """この PC を指す名前。IP アドレスの直指定は foreign() が常に認める。"""
    n = socket.gethostname().lower()
    return {"localhost", n, n + ".local"}


def foreign(method: str, path: str, scheme: str, h, names: set[str]) -> str:
    """別サイトからの要求なら断る理由、そうでなければ空文字。Origin も Sec-Fetch-* も送らない Android App・curl は通す。"""
    host = h.get("Host") or ""
    name = re.sub(r":\d*$", "", host).strip("[]").lower()
    if name and name not in names:
        try:
            ipaddress.ip_address(name)
        except ValueError:                        # DNS リバインディング: 攻撃者の名前がこの PC を指す。IP アドレスの直指定では起こせない
            return f"この名前では接続不可: {host[:80]}。PC の IP アドレス・PC 名・localhost で開く"
    if method == "GET" and not path.startswith("/api/") and h.get("Sec-Fetch-Dest") == "document":
        return ""                                 # 別サイトのリンクから画面を開くだけの遷移。データは含まない
    origin, site = h.get("Origin"), h.get("Sec-Fetch-Site")      # site は http の LAN アドレス宛てでは付かない
    if site in ("same-site", "cross-site") or origin is not None and origin.lower() != f"{scheme}://{host}".lower():
        return "別サイトからの要求は不可"
    return ""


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
    """自己署名証明書を用意し、(証明書, 秘密鍵, SHA-256 指紋) を返す。LAN の IP が全て変わったら作り直す。"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    crt, key = d / "server.crt", d / "server.key"
    lan = set(lan_ips()); want = {"127.0.0.1", *lan}
    if crt.exists() and key.exists():
        # 🤖 AI 修正 (2026-12-31): 書き込み中の強制終了で壊れた・証明書と鍵が合わない時は作り直す (以前は「ポートを開けない」と表示して起動できなかった)
        try:
            c = x509.load_pem_x509_certificate(crt.read_bytes())
            have = {str(i) for i in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)}
            same = serialization.load_pem_private_key(key.read_bytes(), None).public_key() == c.public_key()
        except (ValueError, TypeError, x509.ExtensionNotFound):
            same = False
        # 🤖 AI 修正 (2026-12-31): 仮想アダプタの IP が 1 つ増えただけで作り直すと、App の再登録とブラウザの警告の再承認が必要になった
        if same and (want <= have or lan & have) and c.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7):
            return crt, key, hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BSCardScouter")])
    now = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
         .not_valid_after(now + dt.timedelta(days=397))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), *[x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(want)]]), False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
         .sign(k, hashes.SHA256()))
    write_all(key, k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    write_all(crt, c.public_bytes(serialization.Encoding.PEM))
    return crt, key, hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()
