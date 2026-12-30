# 🤖[AI 生成 (Claude)]
"""追加モデルを models/ に取得する (認識そのものはオフラインで動く)。

    python tools/fetch_models.py llm          # Qwen3.5-0.8B (約 0.74GB)
    python tools/fetch_models.py ocr-medium   # PP-OCRv6 medium (約 0.14GB)
中断しても再実行すれば続きから取得する。取得後に SHA-256 を照合する。
標準の OCR (small) は rapidocr パッケージに同梱されているため取得不要。
"""

from __future__ import annotations

import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path

MODELS = Path(__file__).resolve().parents[1] / "models"
HF = "https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/main/"
MS = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/"

SETS = {
    "llm": [
        (HF + "Qwen3.5-0.8B-Q4_K_M.gguf", "llm/qwen3.5-0.8b/Qwen3.5-0.8B-Q4_K_M.gguf",
         "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517"),
        (HF + "mmproj-F16.gguf", "llm/qwen3.5-0.8b/mmproj-F16.gguf",
         "56e4c6cfe73b0c82e3e82bc518d7591997e61d81f723fc41a586f4fa69ea2453"),
    ],
    "ocr-medium": [
        (MS + "det/PP-OCRv6_det_medium.onnx", "ocr/PP-OCRv6_det_medium.onnx",
         "92078b7355007ccfffcd4c8cd441a3afd4538904d06881b29a155e1e679907c2"),
        (MS + "rec/PP-OCRv6_rec_medium.onnx", "ocr/PP-OCRv6_rec_medium.onnx",
         "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b"),
    ],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def fetch(url: str, target: Path, digest: str) -> None:
    if target.is_file() and sha256(target) == digest:
        print(f"取得済み: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    request = urllib.request.Request(url, headers={"User-Agent": "bsscouter-fetch"})
    if have:
        request.add_header("Range", f"bytes={have}-")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            mode = "ab" if have and response.status == 206 else "wb"
            with open(part, mode) as f:
                done = have if mode == "ab" else 0
                while block := response.read(1 << 20):
                    f.write(block)
                    done += len(block)
                    print(f"\r{target.name}: {done / 1e6:.0f} MB", end="", flush=True)
        print()
    except urllib.error.HTTPError as exc:
        if exc.code != 416:  # 416 は .part が取得し終わっている場合
            raise
    if sha256(part) != digest:
        part.unlink()
        raise SystemExit(f"ハッシュが一致しません: {url}")
    part.replace(target)
    print(f"取得完了: {target}")


def main() -> int:
    names = sys.argv[1:]
    if not names or any(n not in SETS for n in names):
        print(__doc__)
        return 2
    for name in names:
        for url, relative, digest in SETS[name]:
            fetch(url, MODELS / relative, digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
