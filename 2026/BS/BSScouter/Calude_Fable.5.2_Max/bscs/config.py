# 🤖 AI 作成 (Claude Fable 5.2): サーバ設定の読み込み (config/default.json + コマンドライン)
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class AppConfig:
    root: Path = ROOT
    http_host: str = "127.0.0.1"      # HTTP は既定で PC 本体からのみ (トークンを平文で LAN に流さない)
    http_port: int = 8105
    https_host: str = "0.0.0.0"       # HTTPS は LAN へ公開 (スマホのカメラ利用には HTTPS が必須)
    https_port: int = 8505
    data_dir: Path = ROOT / "data"
    models_dir: Path = ROOT / "models"
    web_dir: Path = ROOT / "web"
    config_dir: Path = ROOT / "config"
    catalog_dir: Path | None = None    # None なら root/data/catalog (試験用 data_dir とは独立)
    spec: str | None = None            # None なら models.json の default
    threads: int = 4
    trust_loopback: bool = True        # PC 本体 (127.0.0.1) からの要求はトークン不要
    max_frame_bytes: int = 12 * 1024 * 1024
    max_frame_pixels: int = 40_000_000
    live_long_side: int = 960          # ライブで受け取ったフレームをこの長辺まで縮小して処理
    rate_limit_per_s: float = 40.0     # 1 クライアントあたりの要求数上限 (トークンバケット)
    auth_max_failures: int = 10        # トークン違いがこの回数続いたアドレスを締め出す (60 秒以内の回数)
    auth_lock_s: float = 60.0          # 締め出す時間 (秒)
    snapshot_max: int = 200            # 自動採取スナップショットの保持数 (古い順に削除)
    snapshot_max_mb: int = 300
    save_images: bool = True           # False で画像を保存しない (解析内訳のみ記録)
    unk_snapshot_frames: int = 12      # 同じカードがこのフレーム数 UNK のままなら自動採取
    target_fps: float = 10.0
    idle_fps: float = 2.0              # 画面に変化がないときカメラ側が落とす送信レート
    engine: dict = field(default_factory=dict)

    @property
    def catalog_path(self) -> Path:
        return self.catalog_dir or (self.root / "data" / "catalog")


_PATH_KEYS = {"data_dir", "models_dir", "web_dir", "config_dir", "catalog_dir"}


def load_config(path: Path | None = None, overrides: dict | None = None) -> AppConfig:
    cfg = AppConfig()
    path = path or (cfg.config_dir / "default.json")
    doc: dict = {}
    if path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
    merged = {k: v for k, v in doc.items() if not k.startswith("_")}
    merged.update({k: v for k, v in (overrides or {}).items() if v is not None})
    for key, value in merged.items():
        if not hasattr(cfg, key):
            continue
        if key in _PATH_KEYS and value is not None:
            value = Path(value)
            if not value.is_absolute():
                value = cfg.root / value
        setattr(cfg, key, value)
    return cfg
