# 🤖[AI 生成 (Claude)]
import os
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = Path(os.environ.get("BSSCOUTER_SAMPLES", ROOT.parent / "Gemini_Herium" / "samples"))
MODELS = ROOT / "models"

# 読み順 (左上→右下) の正解。拡大画像の目視で読んだ値で、人の確認が必要。
TRUTH = ["26RBS01-116", "BS72-063", "26RBS01-039", "BS72-CX03", "26RSD03-002", "BS72-084"]


@pytest.fixture(scope="session")
def still():
    image = cv2.imread(str(SAMPLES / "sample_still.jpg"))
    if image is None:
        pytest.skip(f"サンプル静止画がありません: {SAMPLES}")
    return image


@pytest.fixture(scope="session")
def video_frames():
    cap = cv2.VideoCapture(str(SAMPLES / "sample_video.mp4"))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        pytest.skip(f"サンプル動画がありません: {SAMPLES}")
    return frames
