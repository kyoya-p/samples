# 🤖 AI 作成 (Claude Fable 5.2): サンプル画像・動画での実測 (検出数・識別結果・処理時間・fps)
"""samples/sample_still.jpg と samples/sample_video.mp4 を使って実測する。

    python tools/bench.py engine [--specs classic,hybrid]      認識エンジン単体 (同じプロセス内)
    python tools/bench.py server [--url http://127.0.0.1:8105]  起動中のサーバへカメラ役として動画を流す (結合)

結果は標準出力 (要約) と results/bench_<種類>.json (詳細) に出す。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import struct
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_truth() -> list[dict]:
    return json.loads((ROOT / "tests" / "sample_truth.json").read_text(encoding="utf-8"))["cards"]


def load_video(path: Path) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames, float(fps)


def load_probe() -> dict:
    """PC の混み具合の目安: 決まった計算の実時間と CPU 時間の比 (1 に近いほど空いている)。"""
    best = None
    for _ in range(3):
        w0, c0 = time.perf_counter(), time.process_time()
        x = 0
        for i in range(1_500_000):
            x += i * i
        w, c = time.perf_counter() - w0, time.process_time() - c0
        if best is None or w < best[0]:
            best = (w, c)
    return {"wallMs": round(best[0] * 1000, 1), "cpuMs": round(best[1] * 1000, 1),
            "ratio": round(best[0] / max(best[1], 1e-6), 2)}


def row_major(cards: list[dict]) -> list[dict]:
    """カードを上の段から、段の中では左から並べる (2 列を想定)。"""
    def center(c):
        q = np.array(c["quad"], np.float32)
        return float(q[:, 0].mean()), float(q[:, 1].mean())

    by_y = sorted(cards, key=lambda c: center(c)[1])
    out = []
    for i in range(0, len(by_y), 2):
        out.extend(sorted(by_y[i:i + 2], key=lambda c: center(c)[0]))
    return out


class Tally:
    """フレームごとの結果を正解と突き合わせて数える。"""

    def __init__(self, truth: list[dict]):
        self.truth = [t["cardNo"] for t in truth]
        self.truth_set = set(self.truth)
        self.frames = 0
        self.overlays = 0
        self.correct = 0
        self.wrong = 0
        self.pending = 0
        self.unknown = 0
        self.count_hist: dict[int, int] = {}
        self.full_frames = 0          # 6 枚すべて確定し、位置と番号が正解と一致したフレーム
        self.position_errors = 0
        self.wrong_examples: list[dict] = []

    def add(self, cards: list[dict], frame_no: int = -1) -> None:
        self.frames += 1
        self.count_hist[len(cards)] = self.count_hist.get(len(cards), 0) + 1
        for c in cards:
            self.overlays += 1
            if c["state"] == "confirmed":
                if c["cardNo"] in self.truth_set:
                    self.correct += 1
                else:
                    self.wrong += 1
                    if len(self.wrong_examples) < 10:
                        self.wrong_examples.append({"frame": frame_no, "cardNo": c["cardNo"], "name": c.get("name"),
                                                    "score": c.get("score")})
            elif c["state"] == "pending":
                self.pending += 1
            else:
                self.unknown += 1
        if len(cards) == len(self.truth) and all(c["state"] == "confirmed" for c in cards):
            got = [c["cardNo"] for c in row_major(cards)]
            if got == self.truth:
                self.full_frames += 1
            else:
                self.position_errors += 1

    def to_dict(self) -> dict:
        return {"frames": self.frames, "overlays": self.overlays, "correct": self.correct, "wrong": self.wrong,
                "pending": self.pending, "unknown": self.unknown,
                "detectedPerFrame": dict(sorted(self.count_hist.items())),
                "framesAllSixCorrectInPosition": self.full_frames, "positionErrors": self.position_errors,
                "wrongExamples": self.wrong_examples}


def pct(values: list[float]) -> dict:
    if not values:
        return {}
    arr = np.array(values, np.float64)
    return {"p50": round(float(np.percentile(arr, 50)), 1), "p95": round(float(np.percentile(arr, 95)), 1),
            "mean": round(float(arr.mean()), 1), "max": round(float(arr.max()), 1)}


def still_summary(cards: list[dict], truth: list[dict]) -> dict:
    want = [t["cardNo"] for t in truth]
    got = [c["cardNo"] for c in row_major(cards)] if len(cards) == len(want) else [c["cardNo"] for c in cards]
    return {"detected": len(cards), "cardNos": got, "names": [c.get("name") for c in (row_major(cards) if len(cards) == len(want) else cards)],
            "correctInPosition": sum(1 for a, b in zip(got, want) if a == b) if len(got) == len(want) else None,
            "correctAnyPosition": len(set(got) & set(want)), "rules": [c.get("rule") for c in cards]}


# ---------------------------------------------------------------------------- エンジン単体

def bench_engine(args: argparse.Namespace) -> dict:
    from bscs import sysload
    from bscs.catalog import Catalog
    from bscs.config import load_config
    from bscs.pipeline import Engine, EngineConfig, ModelRegistry, SpecError

    cfg = load_config()
    truth = load_truth()
    frames, fps = load_video(Path(args.video))
    still = cv2.imdecode(np.fromfile(args.still, np.uint8), cv2.IMREAD_COLOR)
    catalog = Catalog(cfg.catalog_path).load()
    registry = ModelRegistry(cfg.config_dir / "models.json")
    out: dict = {"kind": "engine", "video": {"frames": len(frames), "fps": fps, "size": [frames[0].shape[1], frames[0].shape[0]]},
                 "still": {"size": [still.shape[1], still.shape[0]]}, "threads": cfg.threads, "loadProbe": load_probe(),
                 "specs": {}}
    for spec in args.specs.split(","):
        engine = Engine(catalog, registry, cfg.models_dir, EngineConfig(threads=cfg.threads))
        try:
            info = engine.set_spec(spec)
        except SpecError as exc:
            out["specs"][spec] = {"error": str(exc)}
            engine.close()
            continue
        res: dict = {"loadMs": info["loadMs"]}
        # (1) 実時間再生: 動画の fps どおりに渡す (重い認識が別スレッドで追いつく、実際の使い方に近い条件)
        tally = Tally(truth)
        det, ident, total = [], [], []
        first_all = None
        t_start = time.perf_counter()
        cpu0 = time.process_time()
        load0 = sysload.snapshot()
        for i, frame in enumerate(frames):
            wait = t_start + i / fps - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            r = engine.process_live(frame)
            det.append(r["timing"]["detectMs"])
            ident.append(r["timing"]["identifyMs"])
            total.append(r["timing"]["totalMs"])
            tally.add(r["cards"], i)
            if first_all is None and r["cards"] and all(c["state"] == "confirmed" for c in r["cards"]):
                first_all = i
        wall = time.perf_counter() - t_start
        res["live"] = {"achievedFps": round(len(frames) / wall, 2), "detectMs": pct(det), "identifyMs": pct(ident),
                       "totalMs": pct(total), "cpuMsPerFrame": round((time.process_time() - cpu0) * 1000 / len(frames), 1),
                       "firstFrameAllConfirmed": first_all, "result": tally.to_dict(),
                       "slow": engine.stats().get("slow", {}),
                       # 測定中の CPU 使用率 (全コアの合計を 100% とする): PC 全体 / この測定 / ほかの処理。
                       # Local LLM (llama-server は別プロセス) の分は「ほかの処理」に入る
                       "cpu": sysload.between(load0, sysload.snapshot())}
        engine.slow.wait_idle(120)
        # (2) 連続処理: 待たずに次々渡したときの処理能力 (fps の上限の目安)
        engine.reset_tracks()
        t0 = time.perf_counter()
        load0 = sysload.snapshot()
        n = 0
        tot2 = []
        for frame in frames[:90]:
            r = engine.process_live(frame)
            tot2.append(r["timing"]["totalMs"])
            n += 1
        res["throughput"] = {"fps": round(n / (time.perf_counter() - t0), 1), "totalMs": pct(tot2),
                             "cpu": sysload.between(load0, sysload.snapshot())}
        engine.slow.wait_idle(120)
        # (3) スチル
        done = threading.Event()
        updates: dict[int, dict] = {}
        t0 = time.perf_counter()
        load0 = sysload.snapshot()
        r = engine.process_still(still, on_update=lambda i, c: updates.__setitem__(i, c), on_done=done.set)
        fast_ms = (time.perf_counter() - t0) * 1000
        fast = still_summary(r["cards"], truth)
        done.wait(args.slow_timeout)
        slow_s = time.perf_counter() - t0
        still_cpu = sysload.between(load0, sysload.snapshot())                # 最初の結果から最終結果までの全体
        cards = list(r["cards"])
        for i, c in updates.items():
            cards[i] = c
        res["still"] = {"fastMs": round(fast_ms, 1), "timing": r["timing"], "fast": fast,
                        "finalAfterS": round(slow_s, 2), "final": still_summary(cards, truth),
                        "finished": done.is_set(), "slow": engine.stats().get("slow", {}), "cpu": still_cpu}
        out["specs"][spec] = res
        engine.close()
        print_spec(spec, res)
    return out


def _cpu_text(cpu: dict | None) -> str:
    return "不明" if not cpu else f"{cpu['busyPct']}% / {cpu['ownPct']}% / {cpu['othersPct']}%"


def print_spec(spec: str, res: dict) -> None:
    live, still = res["live"], res["still"]
    r = live["result"]
    print(f"[{spec}] 読み込み {res['loadMs']:.0f} ms")
    print(f"  ライブ: {live['achievedFps']} fps / 検出 {live['detectMs']} / 識別 {live['identifyMs']} / 合計 {live['totalMs']}")
    print(f"          表示 {r['overlays']} 枚: 正解 {r['correct']} 誤り {r['wrong']} 確認待ち {r['pending']} UNK {r['unknown']} / "
          f"検出数の分布 {r['detectedPerFrame']} / 6 枚すべて位置も正解 {r['framesAllSixCorrectInPosition']} フレーム")
    print(f"          連続処理の上限 {res['throughput']['fps']} fps / 重い認識 {live['slow']}")
    print(f"          測定中の CPU 使用率 (PC 全体 / この測定 / ほかの処理): ライブ {_cpu_text(live.get('cpu'))}、"
          f"連続処理 {_cpu_text(res['throughput'].get('cpu'))}、スチル {_cpu_text(still.get('cpu'))}")
    print(f"  スチル: 速い判定 {still['fastMs']} ms {still['timing']} → {still['fast']['cardNos']}")
    print(f"          最終 ({still['finalAfterS']} 秒後) {still['final']['cardNos']} 位置も正解 {still['final']['correctInPosition']}/6 "
          f"根拠 {still['final']['rules']} / 重い認識 {still['slow']}", flush=True)


# ---------------------------------------------------------------------------- サーバ結合

async def bench_server(args: argparse.Namespace) -> dict:
    import aiohttp

    from bscs import sysload

    truth = load_truth()
    frames, fps = load_video(Path(args.video))
    send_fps = args.fps or fps
    still_bytes = Path(args.still).read_bytes()
    jpegs = [cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes() for f in frames]
    base = args.url.rstrip("/")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
    out: dict = {"kind": "server", "url": base, "sendFps": send_fps, "frames": len(frames),
                 "jpegKb": round(float(np.mean([len(j) for j in jpegs])) / 1024, 1), "loadProbe": load_probe()}
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
        if args.spec:
            async with session.post(f"{base}/api/config", json={"spec": args.spec}) as resp:
                body = await resp.json()
                if resp.status != 200:
                    raise RuntimeError(f"仕様を切り替えられません: {body}")
                out["specLoadMs"] = body.get("loadMs")
        await session.post(f"{base}/api/live")
        async with session.get(f"{base}/api/state") as resp:
            state = await resp.json()
        out["spec"] = state["spec"]
        cam = await session.ws_connect(f"{ws_base}/ws?role=camera&app=bench", max_msg_size=0)
        viewer = await session.ws_connect(f"{ws_base}/ws?role=viewer", max_msg_size=0)
        tally = Tally(truth)
        sent: dict[int, float] = {}
        rtts: list[float] = []
        totals: list[float] = []
        detects: list[float] = []
        identifies: list[float] = []
        viewer_frames = 0
        results = 0
        still_event = asyncio.Event()
        still_info: dict = {}

        async def read_cam() -> None:
            nonlocal results
            async for msg in cam:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue
                m = json.loads(msg.data)
                if m.get("type") == "result" and m.get("mode") == "live":
                    t = sent.pop(m["seq"], None)
                    if t is not None:
                        rtts.append((time.perf_counter() - t) * 1000)
                    results += 1

        async def read_viewer() -> None:
            nonlocal viewer_frames
            async for msg in viewer:
                if msg.type == aiohttp.WSMsgType.BINARY:
                    n = struct.unpack(">I", msg.data[:4])[0]
                    head = json.loads(msg.data[4:4 + n].decode("utf-8"))
                    if head["type"] == "frame":
                        viewer_frames += 1
                        tally.add(head["cards"], head["seq"])
                        totals.append(head["timing"]["totalMs"])
                        detects.append(head["timing"]["detectMs"])
                        identifies.append(head["timing"]["identifyMs"])
                    elif head["type"] == "still":
                        still_info["first"] = head
                        still_info["firstAt"] = time.perf_counter()
                elif msg.type == aiohttp.WSMsgType.TEXT:
                    m = json.loads(msg.data)
                    if m.get("type") == "stillUpdate" and "first" in still_info:
                        still_info["first"]["cards"][m["index"]] = m["card"]
                    elif m.get("type") == "stillDone":
                        still_info["doneAt"] = time.perf_counter()
                        still_event.set()

        tasks = [asyncio.create_task(read_cam()), asyncio.create_task(read_viewer())]
        await asyncio.sleep(0.3)
        loops = max(1, args.loops)
        t_start = time.perf_counter()
        load0, wall0 = sysload.snapshot(), time.time()
        n_sent = 0
        for i in range(len(jpegs) * loops):
            wait = t_start + i / send_fps - time.perf_counter()
            if wait > 0:
                await asyncio.sleep(wait)
            seq = i + 1
            sent[seq] = time.perf_counter()
            await cam.send_bytes(struct.pack(">BIQ", 0x46, seq, int(time.time() * 1000)) + jpegs[i % len(jpegs)])
            n_sent += 1
        bench_cpu, wall1 = sysload.between(load0, sysload.snapshot()), time.time()
        await asyncio.sleep(1.0)
        wall = time.perf_counter() - t_start - 1.0
        out["live"] = {"sent": n_sent, "seconds": round(wall, 2), "processedFps": round(viewer_frames / wall, 2),
                       "resultsToCamera": results, "framesToViewer": viewer_frames,
                       "dropped": n_sent - viewer_frames, "roundTripMs": pct(rtts), "detectMs": pct(detects),
                       "identifyMs": pct(identifies), "totalMs": pct(totals), "result": tally.to_dict()}
        # スチル: カメラ役から静止画を送る
        t0 = time.perf_counter()
        still_load0, still_wall0 = sysload.snapshot(), time.time()
        await cam.send_bytes(struct.pack(">BIQ", 0x53, 999999, int(time.time() * 1000)) + still_bytes)
        try:
            await asyncio.wait_for(still_event.wait(), timeout=args.slow_timeout)
        except asyncio.TimeoutError:
            pass
        still_bench_cpu, still_wall1 = sysload.between(still_load0, sysload.snapshot()), time.time()
        if "first" in still_info:
            head = still_info["first"]
            out["still"] = {"firstResultMs": round((still_info["firstAt"] - t0) * 1000, 1), "timing": head["timing"],
                            "doneAfterS": round((still_info.get("doneAt", time.perf_counter()) - t0), 2),
                            "finished": "doneAt" in still_info, "final": still_summary(head["cards"], truth)}
        async with session.post(f"{base}/api/live") as resp:
            await resp.read()
        async with session.get(f"{base}/api/diag/summary") as resp:
            summary = await resp.json()
        out["serverStats"] = summary.get("stats")
        out["serverCounters"] = {k: summary["counters"].get(k) for k in ("framesReceived", "framesProcessed", "framesDropped",
                                                                         "cardsConfirmed", "cardsPending", "cardsUnknown")}
        out["rssMb"] = summary["system"].get("rssMb")
        # 測定中の CPU 使用率 (全コアの合計を 100% とする)。PC 全体とサーバ自身はサーバの診断 (1 秒ごとの記録) から、
        # この測定プログラムの分は自分で測り、残りを「ほかの処理」とする
        history = (summary["system"].get("load") or {}).get("history") or []

        def window_cpu(w0: float, w1: float, own: dict | None) -> dict | None:
            rows = [r for r in history if w0 + 0.5 < r[0] <= w1 + 0.5]
            if not rows or not own:
                return None
            busy, server = sum(r[1] for r in rows) / len(rows), sum(r[2] for r in rows) / len(rows)
            return {"busyPct": round(busy, 1), "serverPct": round(server, 1), "benchPct": own["ownPct"],
                    "othersPct": round(max(0.0, busy - server - own["ownPct"]), 1)}

        live_cpu = window_cpu(wall0, wall1, bench_cpu)
        if live_cpu:
            out["live"]["cpu"] = live_cpu
        still_cpu = window_cpu(still_wall0, still_wall1, still_bench_cpu)
        if still_cpu and "still" in out:
            out["still"]["cpu"] = still_cpu
        for t in tasks:
            t.cancel()
        await cam.close()
        await viewer.close()
    live = out["live"]
    r = live["result"]
    print(f"[server/{out['spec']}] 送信 {live['sent']} 枚 @ {send_fps:.1f} fps → 処理 {live['processedFps']} fps (間引き {live['dropped']})")
    print(f"  往復 {live['roundTripMs']} / 検出 {live['detectMs']} / 識別 {live['identifyMs']} / 合計 {live['totalMs']}")
    print(f"  表示 {r['overlays']} 枚: 正解 {r['correct']} 誤り {r['wrong']} 確認待ち {r['pending']} UNK {r['unknown']} / "
          f"6 枚すべて位置も正解 {r['framesAllSixCorrectInPosition']} フレーム")
    if "still" in out:
        s = out["still"]
        print(f"  スチル: 最初の結果 {s['firstResultMs']} ms {s['timing']} / 完了 {s['doneAfterS']} 秒 / {s['final']['cardNos']} "
              f"位置も正解 {s['final']['correctInPosition']}/6 根拠 {s['final']['rules']}")
    for label, cpu in (("ライブ送信中", live.get("cpu")), ("スチル中", (out.get("still") or {}).get("cpu"))):
        if cpu:
            print(f"  {label}の CPU 使用率: PC 全体 {cpu['busyPct']}% / サーバ {cpu['serverPct']}% / この測定 {cpu['benchPct']}% / "
                  f"ほかの処理 {cpu['othersPct']}%")
    print(f"  サーバ使用メモリ {out['rssMb']} MB / 混み具合 {out['loadProbe']}", flush=True)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", choices=["engine", "server"])
    ap.add_argument("--video", default=str(ROOT / "samples" / "sample_video.mp4"))
    ap.add_argument("--still", default=str(ROOT / "samples" / "sample_still.jpg"))
    ap.add_argument("--specs", default="classic,embed,hybrid", help="engine: 測る仕様 (カンマ区切り)")
    ap.add_argument("--spec", help="server: 測る前に切り替える仕様")
    ap.add_argument("--url", default="http://127.0.0.1:8105")
    ap.add_argument("--token", default="")
    ap.add_argument("--fps", type=float, default=0.0, help="server: 送信 fps (既定は動画の fps)")
    ap.add_argument("--loops", type=int, default=1)
    ap.add_argument("--slow-timeout", type=float, default=600.0)
    ap.add_argument("--out", default=str(ROOT / "results"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for path in (args.video, args.still):
        if not Path(path).exists():
            print(f"サンプルがありません: {path} (python tools/fetch_samples.py で取得)", file=sys.stderr)
            return 2
    result = bench_engine(args) if args.kind == "engine" else asyncio.run(bench_server(args))
    result["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"bench_{args.kind}" + (f"_{result.get('spec')}" if args.kind == "server" else "") + ".json"
    (out_dir / name).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"詳細: {out_dir / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
