from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import secrets
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"
CERTS_DIR = DATA_DIR / "certs"
LOGS_DIR = DATA_DIR / "logs"
REFERENCE_DIR = DATA_DIR / "reference"
CAPTURES_DIR = DATA_DIR / "captures"  # 🤖 不合格/未認識スチル自動採取バンドル保存先
DEFAULT_CONFIG_PATH = CONFIG_DIR / "default_config.json"
TOKEN_FILE_PATH = DATA_DIR / "access_tokens.json"
CATALOG_PATH = DATA_DIR / "catalog.json"

POWER_PRESETS: Dict[str, Dict[str, Any]] = {
    "performance": {
        "working_max_dim": 800,
        "frame_diff_threshold": 2.5,
        "max_crop_long": 1400,
        "recommended_camera_fps": 12.0,
        "recommended_jpeg_quality": 85,
        "recommended_threads": 6,
    },
    "balanced": {
        "working_max_dim": 720,
        "frame_diff_threshold": 4.5,
        "max_crop_long": 1200,
        "recommended_camera_fps": 10.0,
        "recommended_jpeg_quality": 78,
        "recommended_threads": 4,
    },
    "eco": {
        "working_max_dim": 560,
        "frame_diff_threshold": 8.0,
        "max_crop_long": 900,
        "recommended_camera_fps": 4.0,
        "recommended_jpeg_quality": 65,
        "recommended_threads": 2,
    },
}


def ensure_dirs() -> None:
    for p in (DATA_DIR, CERTS_DIR, LOGS_DIR, REFERENCE_DIR, CAPTURES_DIR):  # 🤖 CAPTURES_DIR 作成を追加
        p.mkdir(parents=True, exist_ok=True)


def detect_lan_ips() -> List[str]:
    ips = {"127.0.0.1"}
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ips)


def load_raw_config() -> Dict[str, Any]:
    with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    # Apply environment variable overrides cleanly
    if os.getenv("BSCS_HTTP_PORT"):
        cfg["server"]["http_port"] = int(os.environ["BSCS_HTTP_PORT"])
    if os.getenv("BSCS_HTTPS_PORT"):
        cfg["server"]["https_port"] = int(os.environ["BSCS_HTTPS_PORT"])
    if os.getenv("BSCS_ACTIVE_MODEL"):
        cfg["recognition"]["active_model"] = os.environ["BSCS_ACTIVE_MODEL"]
    if os.getenv("BSCS_POWER_MODE"):
        cfg["recognition"]["power_mode"] = os.environ["BSCS_POWER_MODE"]
    if os.getenv("BSCS_VLM_ENDPOINT"):
        cfg["recognition"]["local_vlm"]["endpoint"] = os.environ["BSCS_VLM_ENDPOINT"]
        cfg["recognition"]["local_vlm"]["enabled"] = True
    if os.getenv("BSCS_VLM_MODEL"):
        cfg["recognition"]["local_vlm"]["model"] = os.environ["BSCS_VLM_MODEL"]
    if os.getenv("BSCS_ENFORCE_AUTH"):
        cfg["security"]["enforce_auth"] = os.environ["BSCS_ENFORCE_AUTH"].lower() in ("1", "true", "yes")
    if os.getenv("BSCS_ALLOW_LOCALHOST_ADMIN"):
        cfg["security"]["allow_localhost_admin"] = os.environ["BSCS_ALLOW_LOCALHOST_ADMIN"].lower() in (
            "1",
            "true",
            "yes",
        )
    # Add detected LAN origins so mobile camera web app works out of the box
    http_p = cfg["server"]["http_port"]
    https_p = cfg["server"]["https_port"]
    origins = set(cfg["server"].get("cors_origins", []))
    for ip in detect_lan_ips():
        origins.add(f"http://{ip}:{http_p}")
        origins.add(f"https://{ip}:{https_p}")
    cfg["server"]["cors_origins"] = sorted(origins)
    return cfg


@dataclass
class AccessTokens:
    admin: str
    camera: str
    viewer: str

    def role_for(self, token: Optional[str]) -> Optional[str]:
        if not token:
            return None
        if secrets.compare_digest(token, self.admin):
            return "admin"
        if secrets.compare_digest(token, self.camera):
            return "camera"
        if secrets.compare_digest(token, self.viewer):
            return "viewer"
        return None


def load_or_create_tokens() -> AccessTokens:
    ensure_dirs()
    env_admin = os.getenv("BSCS_ADMIN_TOKEN")
    env_camera = os.getenv("BSCS_CAMERA_TOKEN")
    env_viewer = os.getenv("BSCS_VIEWER_TOKEN")
    if env_admin or env_camera or env_viewer:
        return AccessTokens(
            admin=env_admin or secrets.token_urlsafe(24),
            camera=env_camera or secrets.token_urlsafe(24),
            viewer=env_viewer or secrets.token_urlsafe(24),
        )

    if TOKEN_FILE_PATH.exists():
        try:
            data = json.loads(TOKEN_FILE_PATH.read_text(encoding="utf-8"))
            if all(k in data and data[k] for k in ("admin", "camera", "viewer")):
                return AccessTokens(
                    admin=str(data["admin"]),
                    camera=str(data["camera"]),
                    viewer=str(data["viewer"]),
                )
        except (OSError, json.JSONDecodeError):
            pass

    tokens = AccessTokens(
        admin=secrets.token_urlsafe(24),
        camera=secrets.token_urlsafe(24),
        viewer=secrets.token_urlsafe(24),
    )
    TOKEN_FILE_PATH.write_text(
        json.dumps(
            {"admin": tokens.admin, "camera": tokens.camera, "viewer": tokens.viewer},
            indent=2,
        ),
        encoding="utf-8",
    )
    try:
        os.chmod(TOKEN_FILE_PATH, 0o600)
    except OSError:
        pass
    return tokens


def ensure_self_signed_cert() -> tuple[Path, Path, str]:
    """Generate an offline self-signed X.509 cert with localhost + LAN IP SANs for HTTPS 8503."""
    ensure_dirs()
    cert_path = CERTS_DIR / "server.crt"
    key_path = CERTS_DIR / "server.key"
    fp_path = CERTS_DIR / "server.sha256"

    if cert_path.exists() and key_path.exists():
        try:
            cert_obj = x509.load_pem_x509_certificate(cert_path.read_bytes())
            now = dt.datetime.now(dt.timezone.utc)
            if cert_obj.not_valid_after_utc > now + dt.timedelta(days=7):
                fp = cert_obj.fingerprint(hashes.SHA256()).hex()
                return cert_path, key_path, fp
        except Exception:
            pass

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "BSCardScouter Local"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BSCardScouter Offline"),
        ]
    )
    san_entries: List[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName(socket.gethostname()),
    ]
    for ip in detect_lan_ips():
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            continue

    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)
    key_bytes = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_path.write_bytes(cert_bytes)
    key_path.write_bytes(key_bytes)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass

    fp = cert.fingerprint(hashes.SHA256()).hex()
    fp_path.write_text(fp, encoding="utf-8")
    return cert_path, key_path, fp


@dataclass
class RuntimeConfig:
    raw: Dict[str, Any]
    active_model: str = "hybrid"
    power_mode: str = "balanced"
    target_fps: float = 10.0
    target_infer_ms: float = 100.0
    frame_diff_threshold: float = 4.5
    working_max_dim: int = 720
    max_crop_long: int = 1200
    max_cards: int = 12
    auto_enroll: bool = True
    feature_match_threshold: float = 0.62
    ocr_reenroll_after_frames: int = 30
    vlm_enabled: bool = False
    vlm_endpoint: str = "http://127.0.0.1:8180/v1/chat/completions"
    vlm_model: str = "qwen2.5-vl-3b-instruct"
    vlm_timeout_sec: float = 12.0
    vlm_max_tokens: int = 128
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: Dict[str, Any]) -> "RuntimeConfig":
        rec = raw["recognition"]
        vlm = rec["local_vlm"]
        cfg = cls(
            raw=raw,
            active_model=rec["active_model"],
            power_mode=rec["power_mode"],
            target_fps=float(rec["target_fps"]),
            target_infer_ms=float(rec["target_infer_ms"]),
            frame_diff_threshold=float(rec["frame_diff_threshold"]),
            working_max_dim=int(rec["working_max_dim"]),
            max_crop_long=int(rec["max_crop_long"]),
            max_cards=int(rec["max_cards"]),
            auto_enroll=bool(rec["auto_enroll"]),
            feature_match_threshold=float(rec["feature_match_threshold"]),
            ocr_reenroll_after_frames=int(rec["ocr_reenroll_after_frames"]),
            vlm_enabled=bool(vlm["enabled"]),
            vlm_endpoint=str(vlm["endpoint"]),
            vlm_model=str(vlm["model"]),
            vlm_timeout_sec=float(vlm["timeout_sec"]),
            vlm_max_tokens=int(vlm["max_tokens"]),
        )
        cfg.apply_power_mode(cfg.power_mode)
        return cfg

    def apply_power_mode(self, mode: str) -> None:
        if mode not in POWER_PRESETS:
            raise ValueError(f"Unsupported power_mode: {mode}")
        preset = POWER_PRESETS[mode]
        self.power_mode = mode
        self.working_max_dim = int(preset["working_max_dim"])
        self.frame_diff_threshold = float(preset["frame_diff_threshold"])
        self.max_crop_long = int(preset["max_crop_long"])

    def public_dict(self) -> Dict[str, Any]:
        return {
            "active_model": self.active_model,
            "power_mode": self.power_mode,
            "power_preset": POWER_PRESETS[self.power_mode],
            "target_fps": self.target_fps,
            "target_infer_ms": self.target_infer_ms,
            "frame_diff_threshold": self.frame_diff_threshold,
            "working_max_dim": self.working_max_dim,
            "max_crop_long": self.max_crop_long,
            "max_cards": self.max_cards,
            "auto_enroll": self.auto_enroll,
            "feature_match_threshold": self.feature_match_threshold,
            "local_vlm": {
                "enabled": self.vlm_enabled,
                "endpoint": self.vlm_endpoint,
                "model": self.vlm_model,
                "timeout_sec": self.vlm_timeout_sec,
            },
        }
