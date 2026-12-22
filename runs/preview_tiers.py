"""Temporary preview: seed 10 players across IQ tiers and screenshot the worst-case matrix result."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["ZOMI_MOCK"] = "1"

import uvicorn  # noqa: E402
from server.app import app  # noqa: E402
from server.quiz import Player  # noqa: E402

BASE = "http://127.0.0.1:8790"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
OUT = Path(__file__).resolve().parent / "preview"
OUT.mkdir(parents=True, exist_ok=True)

# (user_id, nickname, correct, wrong, best_streak, current_streak, score)
SEED = [
    ("nova", "Nova", 14, 0, 14, 14, 196),   # IQ 149 -> Genius
    ("pixel", "Pixel", 11, 0, 11, 11, 154), # IQ 138 -> Gifted
    ("mira", "Mira", 8, 0, 8, 8, 112),      # IQ 128 -> Superior
    ("kai", "Kai", 4, 1, 4, 4, 86),         # IQ 112 -> Average
    ("luna", "Luna", 5, 2, 5, 0, 74),       # IQ 114 -> Average
    ("zed", "Zed", 3, 2, 3, 0, 61),         # IQ 108 -> Average
    ("orion", "Orion", 2, 2, 2, 0, 44),     # IQ 104 -> Average
    ("echo", "Echo", 1, 2, 1, 0, 32),       # IQ 100 -> Average
    ("rune", "Rune", 0, 2, 0, 0, 21),       # IQ 97 -> Getting There
    ("ivy", "Ivy", 0, 4, 0, 0, 12),         # IQ 94 -> Getting There
]


def api(path: str, body: dict | None = None) -> dict:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    method = "POST" if body is not None or path.startswith("/api/control/") else "GET"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def state() -> dict:
    return api("/api/state")["state"]


def wait_state(pred, timeout=20.0) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = state()
        if pred(last):
            return last
        time.sleep(0.1)
    raise RuntimeError(f"timed out: {last}")


def shot(name: str, url: str = BASE + "/quiz", size: str = "1080,1920") -> None:
    path = OUT / f"{name}.png"
    cmd = [
        CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--force-device-scale-factor=1", f"--window-size={size}",
        f"--screenshot={path}", "--virtual-time-budget=2500", url,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    with Image.open(path) as img:
        img = img.convert("RGB")
        target_w = 648 if size.startswith("1080") else 1100
        target_h = round(img.height * target_w / img.width)
        img.resize((target_w, target_h), Image.LANCZOS).save(path.with_suffix(".jpg"), quality=88)
    print("saved", path.name)


def seed(manager) -> None:
    manager.players.clear()
    for uid, nick, correct, wrong, best, streak, score in SEED:
        manager.players[uid] = Player(
            user_id=uid, nickname=nick, score=score, correct=correct, wrong=wrong,
            streak=streak, best_streak=best, answered=correct + wrong,
        )
    manager.alltime.clear()
    for uid, nick, correct, wrong, best, streak, score in SEED[:3]:
        manager.alltime[uid] = {
            "user_id": uid, "nickname": nick, "score": score,
            "correct": correct, "wrong": wrong, "best_streak": best,
        }


def main() -> None:
    config = uvicorn.Config(app, host="127.0.0.1", port=8790, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(120):
        if getattr(app.state, "rounds", None):
            break
        time.sleep(0.1)
    manager = app.state.rounds
    api("/api/control/reset")
    seed(manager)
    api("/api/control/start")
    wait_state(lambda s: s["state"] == "question")

    for _ in range(120):
        s = state()
        if s.get("paused"):
            api("/api/control/resume")
            time.sleep(0.12)
            continue
        if s["state"] == "question" and (s.get("question") or {}).get("category") == "matrix":
            break
        api("/api/control/skip")
        time.sleep(0.12)
    s = state()
    print("matrix round:", s["round_id"], "players:", s["player_count"], "prompt:", s["question"]["prompt"])
    seed(manager)
    answer = int(manager.current["answer"])
    picks = [
        ("nova", "Nova", answer),
        ("pixel", "Pixel", answer),
        ("mira", "Mira", (answer + 1) % 4),
        ("kai", "Kai", answer),
        ("luna", "Luna", (answer + 2) % 4),
        ("zed", "Zed", (answer + 3) % 4),
    ]
    for uid, nick, choice in picks:
        api("/api/mock/comment", {"user_id": uid, "nickname": nick, "text": f"!{choice + 1}"})
    time.sleep(0.5)
    shot("09-matrix-10players-question")

    api("/api/control/skip")
    wait_state(lambda x: x["state"] == "result")
    seed(manager)  # keep the staged tier examples after the reveal updates records
    time.sleep(0.2)
    shot("10-matrix-10players-result")

    server.should_exit = True
    thread.join(timeout=5)


if __name__ == "__main__":
    main()
