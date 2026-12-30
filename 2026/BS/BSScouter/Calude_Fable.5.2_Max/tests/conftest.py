# 🤖 AI 作成 (Claude Fable 5.2): 試験の共通部品 (標本画像・カタログ・試験用サーバの起動と停止)
"""試験の方針:

- 待ち受けるポートは割り当てられた HTTP 8105 / HTTPS 8505 だけを使う (ほかのサーバと競合させない)。
  すでに使われている場合は、サーバを使う試験を飛ばす (ほかのプロセスは止めない)。
- サーバは試験専用のデータ置き場で起動する (実運用の data/ のスナップショットや合否記録を汚さない)。
- 一時ファイルはプロジェクト内 (work/pytest) に置く (pyproject.toml の --basetemp)。
- 起動したサーバは試験の終わりに必ず止める (POST /api/shutdown、だめなら自分が起動したプロセスだけを終了)。
"""
from __future__ import annotations

import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HTTP_PORT = 8105
HTTPS_PORT = 8505
AUTH_LOCK_S = 4.0
SAMPLES = ROOT / "samples"


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # 一時ファイルは、どこから実行してもこのプロジェクトの work/pytest に置く
    if not config.option.basetemp:
        base = ROOT / "work" / "pytest"
        base.parent.mkdir(parents=True, exist_ok=True)   # work/ は Git の管理対象外で、取得直後は無い (pytest は親を作らない)
        config.option.basetemp = str(base)


def make_catalog(root: Path, cards: list[dict]):
    """試験用の小さなカタログを作る (画像なし)。"""
    from bscs.catalog import Catalog

    root.mkdir(parents=True, exist_ok=True)
    doc = {"version": 1, "source": "test", "sets": [], "cards": cards}
    (root / "cards.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return Catalog(root).load()


@pytest.fixture(scope="session")
def truth() -> list[dict]:
    doc = json.loads((ROOT / "tests" / "sample_truth.json").read_text(encoding="utf-8"))
    return doc["cards"]


@pytest.fixture(scope="session")
def sample_still() -> Path:
    path = SAMPLES / "sample_still.jpg"
    if not path.exists():
        pytest.skip(f"標本画像がありません: {path} (python tools/fetch_samples.py で取得)")
    return path


@pytest.fixture(scope="session")
def sample_video() -> Path:
    path = SAMPLES / "sample_video.mp4"
    if not path.exists():
        pytest.skip(f"標本動画がありません: {path} (python tools/fetch_samples.py で取得)")
    return path


@pytest.fixture(scope="session")
def real_catalog():
    from bscs.catalog import Catalog

    root = ROOT / "data" / "catalog"
    if not (root / "cards.json").exists():
        pytest.skip(f"カタログがありません: {root} (python tools/build_catalog.py で作成)")
    return Catalog(root).load()


@pytest.fixture(scope="session")
def registry():
    from bscs.pipeline import ModelRegistry

    return ModelRegistry(ROOT / "config" / "models.json")


def _port_in_use(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


@dataclass
class ServerInfo:
    http: str
    https: str
    token: str
    pin: str
    data_dir: Path
    cert: Path
    lan: list[str]
    proc: subprocess.Popen
    log: Path
    pid: int | None = None          # サーバ自身が server.json に書いた PID
    _ctx: ssl.SSLContext | None = field(default=None, repr=False)

    @property
    def ssl_context(self) -> ssl.SSLContext:
        """サーバの自己署名証明書だけを信頼する (名前の検証も行う)。"""
        if self._ctx is None:
            self._ctx = ssl.create_default_context(cafile=str(self.cert))
        return self._ctx

    def lan_https(self) -> str:
        if not self.lan:
            pytest.skip("LAN 側のアドレスがないため、トークン認証の試験を飛ばします")
        return f"https://{self.lan[0]}:{HTTPS_PORT}"

    def request(self, method: str, url: str, body: bytes | None = None, headers: dict | None = None,
                timeout: float = 30.0) -> tuple[int, dict, bytes]:
        """HTTP の要求を送り (状態, ヘッダー, 本文) を返す。4xx / 5xx でも例外にしない。"""
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        ctx = self.ssl_context if url.startswith("https://") else None
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as res:
                return res.status, dict(res.headers.items()), res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers.items()), exc.read()

    def get_json(self, path: str, base: str | None = None, headers: dict | None = None):
        status, _h, body = self.request("GET", (base or self.http) + path, headers=headers)
        assert status == 200, f"GET {path} → {status}: {body[:200]!r}"
        return json.loads(body)

    def post_json(self, path: str, payload: dict | None = None, base: str | None = None, headers: dict | None = None,
                  expect: int = 200):
        head = {"Content-Type": "application/json", **(headers or {})}
        status, _h, body = self.request("POST", (base or self.http) + path,
                                        json.dumps(payload or {}).encode("utf-8"), head)
        assert status == expect, f"POST {path} → {status}: {body[:300]!r}"
        return json.loads(body) if body else {}


def _tail(path: Path, n: int = 30) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def _server_pid(data_dir: Path) -> int | None:
    """サーバ自身が書いた PID。venv の python.exe が実体を子プロセスとして起動する環境では、Popen の PID と別になる。"""
    try:
        return int(json.loads((data_dir / "server.json").read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _force_stop(proc: subprocess.Popen, pid: int | None) -> None:
    """自分が起動したプロセスだけを終了する (起動時に控えた Popen と、そのサーバが書いた PID を指定)。"""
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    if pid and pid != proc.pid and (_port_in_use(HTTP_PORT) or _port_in_use(HTTPS_PORT)):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass                    # すでに終了している
        for _ in range(50):
            if not (_port_in_use(HTTP_PORT) or _port_in_use(HTTPS_PORT)):
                break
            time.sleep(0.2)


@pytest.fixture(scope="session")
def server(tmp_path_factory, real_catalog) -> ServerInfo:
    """試験専用のデータ置き場で認識サーバを起動する (8105 / 8505)。"""
    for port in (HTTP_PORT, HTTPS_PORT):
        if _port_in_use(port):
            pytest.skip(f"ポート {port} は使用中です。稼働中のサーバを止めてから試験してください (試験側では止めません)")
    data_dir = tmp_path_factory.mktemp("server-data")
    log = data_dir / "server.log"
    # 設定は既定のまま。認証失敗による締め出しの時間だけ短くする (締め出しと解除を短時間で確かめるため)
    conf = json.loads((ROOT / "config" / "default.json").read_text(encoding="utf-8"))
    conf.update({"auth_lock_s": AUTH_LOCK_S})
    conf_path = data_dir / "test-config.json"
    conf_path.write_text(json.dumps(conf, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with log.open("wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", "bscs", "--config", str(conf_path), "--data-dir", str(data_dir), "serve"],
                                cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT, env=env)
    http = f"http://127.0.0.1:{HTTP_PORT}"
    deadline = time.time() + 120
    info = None
    while time.time() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"サーバが起動せずに終了しました (code {proc.returncode}):\n{_tail(log)}")
        try:
            with urllib.request.urlopen(http + "/api/connect", timeout=2) as res:
                info = json.loads(res.read())
            break
        except (OSError, ValueError):
            time.sleep(0.5)
    if info is None:
        _force_stop(proc, _server_pid(data_dir))
        pytest.fail(f"サーバが 120 秒以内に起動しませんでした:\n{_tail(log)}")
    srv = ServerInfo(http=http, https=f"https://127.0.0.1:{HTTPS_PORT}", token=info["token"], pin=info["spkiPin"],
                     data_dir=data_dir, cert=data_dir / "certs" / "server.crt", lan=list(info.get("addresses") or []),
                     proc=proc, log=log, pid=_server_pid(data_dir))
    yield srv
    try:
        urllib.request.urlopen(urllib.request.Request(http + "/api/shutdown", data=b"{}", method="POST",
                                                      headers={"Content-Type": "application/json"}), timeout=5).read()
    except OSError:
        pass
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        _force_stop(proc, srv.pid)
    assert not _port_in_use(HTTP_PORT), "試験用サーバを止めたのに 8105 が待ち受けたままです"
    assert not _port_in_use(HTTPS_PORT), "試験用サーバを止めたのに 8505 が待ち受けたままです"
