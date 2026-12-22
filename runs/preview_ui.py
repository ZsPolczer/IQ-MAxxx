"""Temporary UI preview helper: drives mock API and takes Chrome screenshots."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

from PIL import Image

BASE = "http://127.0.0.1:8789"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
OUT = Path(__file__).resolve().parent / "preview"
OUT.mkdir(parents=True, exist_ok=True)


def api(path: str, body: dict | None = None) -> dict:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method="POST" if body is not None or path.startswith("/api/control/") else "GET")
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
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        f"--window-size={size}",
        f"--screenshot={path}",
        "--virtual-time-budget=2500",
        url,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    with Image.open(path) as img:
        img = img.convert("RGB")
        target_w = 648 if size.startswith("1080") else 1100
        target_h = round(img.height * target_w / img.width)
        img.resize((target_w, target_h), Image.LANCZOS).save(
            path.with_suffix(".jpg"), quality=88
        )
    print("saved", path.name, "and", path.with_suffix(".jpg").name)


def comment(uid: str, name: str, text: str) -> None:
    api("/api/mock/comment", {"user_id": uid, "nickname": name, "text": text})


def main() -> None:
    wait_state(lambda s: s.get("quiz_mode"))
    api("/api/control/reset")

    # 1) Waiting state (wait for the reset toast to fade)
    api("/api/control/reset")
    time.sleep(3.9)
    shot("01-waiting")

    # 2) Normal question state
    api("/api/control/start")
    wait_state(lambda s: s["state"] == "question")
    time.sleep(0.2)
    shot("02-question")
    api("/api/control/skip")
    time.sleep(0.2)
    shot("03-result-empty")

    # 3) Build a small leaderboard over a few rounds
    players = [
        ("p1", "Nova", 0), ("p2", "Kai", 1), ("p3", "Mira", 2), ("p4", "Pixel", 3),
        ("p5", "Zed", 0), ("p6", "Luna", 1), ("p7", "Orion", 2), ("p8", "Echo", 3),
    ]
    for round_no in range(4):
        if state()["state"] == "result":
            api("/api/control/skip")
        wait_state(lambda s: s["state"] == "question")
        for i, (uid, name, choice) in enumerate(players[: 4 + round_no]):
            # Vary choices so some are right and some are wrong.
            comment(uid, name, f"!{((choice + round_no) % 4) + 1}")
        time.sleep(0.5)
        if state()["state"] == "question":
            # Force reveal only when we are still on the same round.
            api("/api/control/skip")
            wait_state(lambda s: s["state"] == "result")
        time.sleep(0.2)

    # 4) Final result screen with awards + leaderboard
    if state()["state"] == "result":
        api("/api/control/skip")
    wait_state(lambda s: s["state"] == "question")
    for uid, name, choice in [
        ("p1", "Nova", 1), ("p2", "Kai", 2), ("p3", "Mira", 3),
        ("p4", "Pixel", 4), ("p5", "Zed", 1), ("p6", "Luna", 2),
    ]:
        comment(uid, name, f"!{choice}")
    time.sleep(0.5)
    api("/api/control/skip")
    wait_state(lambda s: s["state"] == "result")
    time.sleep(0.2)
    shot("04-result")
    api("/api/control/pause")

    def cycle_to(pred, max_steps=200):
        seen = []
        for step in range(max_steps):
            s = state()
            if s.get("paused"):
                api("/api/control/resume")
                time.sleep(0.15)
                continue
            cat = (s.get("question") or {}).get("category")
            item = (s["state"], s["round_id"], cat, s["paused"])
            if not seen or seen[-1] != item:
                seen.append(item)
            if s["state"] == "question" and pred(s):
                print("found after", step, "steps:", item)
                return s
            api("/api/control/skip")
            time.sleep(0.15)
        print("cycle history:", seen[-25:])
        raise RuntimeError("target question not found")

    # 5) Raven matrix question + result
    s = cycle_to(lambda x: x.get("question", {}).get("category") == "matrix")
    print("matrix state:", s["state"], s["question"]["category"], s["question"]["prompt"])
    comment("p1", "Nova", "!1")
    comment("p7", "Orion", "!3")
    time.sleep(0.5)
    shot("05-matrix-question")
    api("/api/control/skip")
    wait_state(lambda x: x["state"] == "result")
    time.sleep(0.2)
    shot("06-matrix-result")

    # 6) Normal figure question (spatial with image)
    s = cycle_to(
        lambda x: x.get("question", {}).get("category") == "spatial"
        and x["question"].get("image")
        and not x["question"].get("option_images")
    )
    comment("p2", "Kai", "!2")
    time.sleep(0.5)
    shot("07-spatial-question")

    # 7) Control panel screenshot
    shot("08-control", BASE + "/control", "1440,1150")


if __name__ == "__main__":
    main()
