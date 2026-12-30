# 🤖 AI 作成 (Claude Fable 5.2): モデルファイルの取得 (config/models.json の files に従う)
"""認識に使うモデルを models/ へ取得する。取得後はオフラインで動く。

    python tools/fetch_models.py            埋め込みモデル (既定のハイブリッド仕様に必要)
    python tools/fetch_models.py --llm      Local LLM (視覚言語モデル、約 1.6 GB) も取得
    python tools/fetch_models.py --check    取得せず、有無と大きさだけ確認

途中で切れた場合は再実行すると続きから取得する。取得後に大きさと SHA-256 を照合する。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "BSCardScouter-setup/1.0"
CHUNK = 1 << 20


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def file_state(dest: Path, size: int | None, sha256: str | None, verify: bool) -> str:
    """ok / missing / size-mismatch / hash-mismatch"""
    if not dest.exists():
        return "missing"
    if size is not None and dest.stat().st_size != size:
        return "size-mismatch"
    if verify and sha256 and sha256_of(dest) != sha256.lower():
        return "hash-mismatch"
    return "ok"


def download(url: str, dest: Path, size: int | None, sha256: str | None, retries: int = 5) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last_report = 0.0
    for attempt in range(1, retries + 1):
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have > size:
            part.unlink()
            have = 0
        if size is not None and have == size:
            break
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        if have:
            req.add_header("Range", f"bytes={have}-")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                if have and resp.status != 206:
                    have = 0  # サーバが続きからの取得に対応していない
                mode = "ab" if have else "wb"
                with part.open(mode) as out:
                    while True:
                        block = resp.read(CHUNK)
                        if not block:
                            break
                        out.write(block)
                        have += len(block)
                        now = time.time()
                        if now - last_report > 10:
                            last_report = now
                            total = f"/{size / 1e6:.0f}" if size else ""
                            print(f"    {have / 1e6:.0f}{total} MB", flush=True)
            if size is None or have == size:
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            print(f"    中断 ({attempt}/{retries}): {exc}", flush=True)
            time.sleep(min(30, 3 * attempt))
    got = part.stat().st_size if part.exists() else 0
    if size is not None and got != size:
        raise RuntimeError(f"大きさが一致しません: {got} != {size} ({dest.name})")
    if sha256:
        digest = sha256_of(part)
        if digest != sha256.lower():
            part.unlink()
            raise RuntimeError(f"SHA-256 が一致しません: {dest.name}")
    part.replace(dest)


def collect(doc: dict, want_embed: bool, want_llm: bool, only: str | None) -> list[tuple[str, dict]]:
    items: list[tuple[str, dict]] = []
    groups = []
    if want_embed:
        groups.append(doc.get("embedModels", {}))
    if want_llm:
        groups.append(doc.get("llmModels", {}))
    for group in groups:
        for key, model in group.items():
            if only and key != only:
                continue
            for f in model.get("files", []):
                items.append((key, f))
    return items


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llm", action="store_true", help="Local LLM のモデルも取得")
    ap.add_argument("--no-embed", action="store_true", help="埋め込みモデルを取得しない")
    ap.add_argument("--model", help="このキーのモデルだけ取得")
    ap.add_argument("--check", action="store_true", help="確認のみ (取得しない)")
    ap.add_argument("--verify", action="store_true", help="既存ファイルの SHA-256 も照合")
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    ap.add_argument("--config", default=str(ROOT / "config" / "models.json"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    doc = json.loads(Path(args.config).read_text(encoding="utf-8"))
    models_dir = Path(args.models_dir)
    items = collect(doc, not args.no_embed, args.llm, args.model)
    if not items:
        print("対象のモデルがありません")
        return 1
    failed = 0
    for key, f in items:
        dest = models_dir / f["path"]
        size, digest = f.get("size"), f.get("sha256")
        state = file_state(dest, size, digest, args.verify)
        label = f"{key}: {f['path']} ({(size or 0) / 1e6:.0f} MB)"
        if state == "ok":
            print(f"既存 {label}")
            continue
        if args.check:
            print(f"不足 {label} [{state}]")
            failed += 1
            continue
        print(f"取得 {label}", flush=True)
        t0 = time.time()
        try:
            download(f["url"], dest, size, digest)
            print(f"  完了 {time.time() - t0:.0f} 秒")
        except Exception as exc:  # noqa: BLE001
            print(f"  失敗: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
