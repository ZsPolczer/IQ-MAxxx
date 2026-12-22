import asyncio
import json
import random
import re
import time

from fastapi.testclient import TestClient

from server.app import app
from server.events import ChatEvent
from server.quiz import (
    QuizManager,
    clean_nickname,
    fake_iq,
    iq_public,
    parse_answer,
    score_answer,
)
from server.quiz_bank import CATEGORIES, QuizBank, public_question


class StubBank:
    """Always returns the same question with a known answer index."""

    def __init__(self, answer: int = 1):
        self.options = ["One", "Two", "Three", "Four"]
        self.answer = answer
        self.calls = []

    def next_question(self, boss: bool = False, category=None):
        self.calls.append({"boss": boss, "category": category})
        return {
            "id": f"stub-{len(self.calls)}",
            "category": "math",
            "category_label": "MATH",
            "category_emoji": "🧮",
            "category_color": "#60a5fa",
            "prompt": "Stub question?",
            "options": list(self.options),
            "answer": self.answer,
            "explanation": "Because.",
            "image": None,
            "boss": bool(boss),
            "hard": bool(boss),
        }


def make_manager(bank=None, storage_path=None, **config_overrides):
    cfg = {
        "question_seconds": 30,
        "result_seconds": 30,
        "boss_every": 0,
        "base_points": 10,
        "streak_bonus": 5,
        "streak_threshold": 3,
        "boss_multiplier": 2,
        "speed_bonus": [3, 2, 1],
        "speed_windows": [0.15, 0.35, 0.60],
        "leaderboard_size": 10,
    }
    cfg.update(config_overrides)
    sent = []

    async def broadcast(message):
        sent.append(message)

    manager = QuizManager(
        show={"quiz": cfg},
        broadcast=broadcast,
        bank=bank or StubBank(),
        storage_path=storage_path,
        rng=random.Random(1),
    )
    return manager, sent


def comment(user_id: str, text: str, nickname=None) -> ChatEvent:
    return ChatEvent(
        kind="comment",
        user_id=user_id,
        nickname=nickname or user_id,
        text=text,
    )


async def wait_until(predicate, timeout: float = 4.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out waiting for condition")


def wait_for(client: TestClient, predicate, timeout: float = 10.0) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = client.get("/api/state").json()["state"]
        if predicate(last):
            return last
        time.sleep(0.05)
    raise AssertionError(f"timed out; last state={last}")


# ------------------------------------------------------------------ pure logic
def test_parse_answer_accepts_numbers_and_letters():
    cases = {
        "!1": 0,
        "!2": 1,
        "!3": 2,
        "!4": 3,
        "!a": 0,
        "!B": 1,
        "!c": 2,
        "!D": 3,
        " !2 ": 1,
        "! 3": 2,
    }
    for text, expected in cases.items():
        assert parse_answer(text) == expected, text
    for text in ["", "1", "hello !1", "!5", "!e", "!10", "!1 extra", "!", "!!1"]:
        assert parse_answer(text) is None, text


def test_clean_nickname_strips_and_clamps():
    assert clean_nickname("@Alice\nBob") == "Alice Bob"
    assert clean_nickname("   ") == "viewer"
    assert len(clean_nickname("x" * 80)) == 24


def test_fake_iq_bands_are_fictional_and_monotonic():
    assert fake_iq(0, 0) == 100
    assert fake_iq(5, 0) > fake_iq(2, 0)
    assert fake_iq(0, 5) < 100
    assert 60 <= fake_iq(0, 100) <= 160
    assert 60 <= fake_iq(100, 0) <= 160
    band = iq_public(4, 0, 2)
    assert band["fictional"] is True
    assert band["low"] <= band["iq"] <= band["high"]
    assert band["range"] and band["band"]
    average = iq_public(5, 0, 0)  # 115
    assert average["range"] == "100–115" and average["band"] == "Average"
    superior = iq_public(6, 0, 0)  # 118
    assert superior["range"] == "116–129" and superior["band"] == "Superior"
    gifted = iq_public(10, 0, 0)  # 130
    assert gifted["range"] == "130–139" and gifted["band"] == "Gifted"
    genius = iq_public(14, 0, 0)  # 142
    assert genius["range"] == "140+" and genius["band"] == "Genius"
    assert "⚡" in genius["icon"] and "🧠" in genius["icon"]


def test_score_answer_points_speed_streak_and_boss():
    fast = score_answer(True, 0.5, 10, 0)
    assert fast["points"] == 13
    assert fast["speed_bonus"] == 3
    assert fast["streak_after"] == 1

    mid = score_answer(True, 3.0, 10, 0)  # 30% of the timer -> +2
    assert mid["speed_bonus"] == 2
    assert mid["points"] == 12

    slow = score_answer(True, 9.5, 10, 0)
    assert slow["speed_bonus"] == 0
    assert slow["points"] == 10

    streak = score_answer(True, 9.5, 10, 2)
    assert streak["streak_after"] == 3
    assert streak["streak_bonus"] == 5
    assert streak["points"] == 15

    boss = score_answer(True, 0.5, 10, 0, boss=True)
    assert boss["points"] == 23  # 10 * 2 + 3 speed

    wrong = score_answer(False, 0.2, 10, 5, boss=True)
    assert wrong["points"] == 0
    assert wrong["streak_after"] == 0
    assert wrong["streak_bonus"] == 0


# --------------------------------------------------------------- question bank
def test_bank_generates_valid_varied_questions():
    bank = QuizBank(random.Random(7))
    seen_categories = set()
    signatures = []
    categories = []
    for i in range(120):
        boss = i % 10 == 9
        q = bank.next_question(boss=boss)
        seen_categories.add(q["category"])
        categories.append(q["category"])
        signatures.append(bank._signature(q))
        assert len(q["options"]) == 4, q
        assert len(set(q["options"])) == 4, q
        assert 0 <= q["answer"] < 4, q
        assert q["prompt"], q
        assert q["boss"] is boss
        assert q["category_label"]
        assert q["explanation"], q
        if q["image"] is not None:
            assert q["image"].startswith("<svg"), q["category"]
        if q.get("option_images"):
            assert len(q["option_images"]) == 4, q["category"]
            assert len(set(q["option_images"])) == 4, q["category"]
            assert all(img.startswith("<svg") for img in q["option_images"])
        pub = public_question(q)
        assert "answer" not in pub
        assert "explanation" not in pub
        assert pub["prompt"] == q["prompt"]
        assert pub["options"] == q["options"]
        assert pub["option_images"] == q.get("option_images")
    assert seen_categories == set(CATEGORIES)
    assert all(a != b for a, b in zip(categories, categories[1:]))
    assert len(set(signatures)) > 80
    # No question repeats inside any 25-question window.
    for start in range(0, len(signatures) - 25, 5):
        window = signatures[start : start + 25]
        assert len(set(window)) == len(window), (start, window)


def test_bank_math_answers_are_correct():
    bank = QuizBank(random.Random(3))
    checked = 0
    for _ in range(120):
        q = bank.next_question(category="math")
        correct = q["options"][q["answer"]]
        match = re.fullmatch(r"(\d+) ([+−×÷]) (\d+) = \?", q["prompt"])
        if not match:
            continue
        a, op, b = int(match.group(1)), match.group(2), int(match.group(3))
        if op == "+":
            expected = a + b
        elif op == "−":
            expected = a - b
        elif op == "×":
            expected = a * b
        else:
            assert a % b == 0
            expected = a // b
        assert int(correct) == expected, q
        checked += 1
    assert checked >= 20


def test_bank_boss_pool_exists_for_every_category():
    bank = QuizBank(random.Random(11))
    for cat in CATEGORIES:
        for _ in range(25):
            q = bank.next_question(boss=True, category=cat)
            assert q["category"] == cat
            assert q["boss"] is True
            assert len(set(q["options"])) == 4
            assert 0 <= q["answer"] < 4
    assert all(item["image"] for item in bank._spatial[:3])


def test_bank_raven_matrices_have_visual_tiles():
    bank = QuizBank(random.Random(5))
    for _ in range(40):
        q = bank.next_question(boss=True, category="matrix")
        assert q["category"] == "matrix"
        assert q["category_label"] == "RAVEN MATRIX"
        assert q["prompt"] and q["explanation"]
        assert q["image"].startswith("<svg")
        assert "matrix" in q["image"].lower()
        assert "?" in q["image"]
        assert len(q["option_images"]) == 4
        assert len(set(q["option_images"])) == 4
        assert all(img.startswith("<svg") for img in q["option_images"])
        assert 0 <= q["answer"] < 4
        assert q["options"][q["answer"]] == f"Tile {'ABCD'[q['answer']]}"
        pub = public_question(q)
        assert pub["option_images"] == q["option_images"]
        assert "answer" not in pub


# ------------------------------------------------------------- manager flow
def test_manager_round_scoring_streak_boss_and_leaderboard():
    async def scenario():
        bank = StubBank(answer=1)
        manager, sent = make_manager(bank=bank, boss_every=3)
        assert manager.state == "waiting"
        assert any(m.get("type") == "state" for m in sent) is False

        await manager.start()
        assert manager.state == "question" and manager.round_id == 1
        state = manager.state_dict()
        assert state["question"]["prompt"] == "Stub question?"
        assert "answer" not in state["question"]
        assert state["deadline"] and state["deadline"] > state["now"]
        assert state["leaderboard"] == []
        assert bank.calls[-1]["boss"] is False

        await manager.on_event(comment("alice", "!2", "Alice"))  # correct
        await manager.on_event(comment("alice", "!3", "Alice"))  # ignored (first counts)
        await manager.on_event(comment("bob", "!a", "Bob"))  # wrong
        await manager.on_event(comment("cara", "hello", "Cara"))  # not an answer
        await manager.on_event(comment("dan", "!3", "Dan"))  # wrong
        state = manager.state_dict()
        assert state["answers_count"] == 3
        assert [a["nickname"] for a in state["recent_answers"]] == ["Alice", "Bob", "Dan"]
        assert manager.answers["alice"]["choice"] == 1
        # Leaderboard stays empty until the reveal.
        assert state["leaderboard"] == []

        await manager.skip()
        assert manager.state == "result"
        result = manager.state_dict()["result"]
        assert result["correct_index"] == 1
        assert result["correct_label"] == "B"
        assert result["correct_text"] == "Two"
        assert result["answered"] == 3
        assert result["correct_count"] == 1
        awards = {a["user_id"]: a for a in result["awards"]}
        assert awards["alice"]["correct"] is True
        assert awards["alice"]["points"] >= 13
        assert awards["bob"]["points"] == 0 and awards["dan"]["points"] == 0
        assert awards["bob"]["correct"] is False

        board = manager.state_dict()["leaderboard"]
        assert [row["user_id"] for row in board] == ["alice", "bob", "dan"]
        assert board[0]["score"] == awards["alice"]["points"]
        assert board[0]["iq"]["fictional"] is True
        assert board[0]["iq"]["range"] == iq_public(1, 0, 1)["range"]

        # Round 2: second correct answer, streak is 2, no streak bonus yet.
        await manager.start()
        assert manager.round_id == 2 and bank.calls[-1]["boss"] is False
        await manager.on_event(comment("alice", "!2", "Alice"))
        await manager.skip()
        r2 = {a["user_id"]: a for a in manager.result["awards"]}["alice"]
        assert r2["streak"] == 2 and r2["streak_bonus"] == 0
        assert r2["points"] == 10 + r2["speed_bonus"]

        # Round 3 is a boss round: alice reaches streak 3, bob gets first correct.
        await manager.start()
        assert manager.round_id == 3 and bank.calls[-1]["boss"] is True
        assert manager.state_dict()["question"]["boss"] is True
        await manager.on_event(comment("alice", "!2", "Alice"))
        await manager.on_event(comment("bob", "!2", "Bob"))
        await manager.skip()
        r3 = {a["user_id"]: a for a in manager.result["awards"]}
        assert r3["alice"]["streak"] == 3 and r3["alice"]["streak_bonus"] == 5
        assert r3["alice"]["points"] == (10 + 5) * 2 + r3["alice"]["speed_bonus"]
        assert r3["bob"]["correct"] is True
        assert r3["bob"]["points"] == 10 * 2 + r3["bob"]["speed_bonus"]
        board = manager.state_dict()["leaderboard"]
        assert board[0]["user_id"] == "alice"
        assert board[0]["correct"] == 3 and board[0]["best_streak"] == 3

        # A wrong answer resets the streak.
        await manager.start()
        await manager.on_event(comment("alice", "!1", "Alice"))
        await manager.skip()
        r4 = {a["user_id"]: a for a in manager.result["awards"]}["alice"]
        assert r4["correct"] is False and r4["streak"] == 0
        assert manager.players["alice"].streak == 0
        assert manager.players["alice"].best_streak == 3
        await manager.kill()

    asyncio.run(scenario())


def test_manager_pause_kill_reset_and_alltime_storage(tmp_path):
    async def scenario():
        path = tmp_path / "quiz_alltime.json"
        manager, sent = make_manager(storage_path=path)

        await manager.start()
        await manager.pause()
        assert manager.paused is True and manager.state == "question"
        await manager.on_event(comment("alice", "!2", "Alice"))
        assert manager.state_dict()["answers_count"] == 0
        await manager.skip()
        assert manager.state == "question"  # paused: skip does nothing
        await manager.resume()
        assert manager.paused is False and manager.deadline is not None
        await manager.on_event(comment("alice", "!2", "Alice"))
        assert manager.state_dict()["answers_count"] == 1
        await manager.skip()
        assert manager.state == "result"
        await manager.skip()  # from result -> next question
        assert manager.state == "question" and manager.round_id == 2
        await manager.kill()

        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["players"]["alice"]["correct"] == 1
        assert data["players"]["alice"]["score"] > 0

        # A new manager loads the all-time board from disk.
        manager2, _ = make_manager(storage_path=path)
        alltime = manager2.state_dict()["alltime"]
        assert alltime and alltime[0]["user_id"] == "alice"

        # Emergency stop halts the session; reset clears scores and keeps all-time.
        await manager.reset()
        assert manager.state == "waiting" and manager.players == {} and manager.round_id == 0
        assert manager.killed is False
        assert manager.alltime  # all-time record survives reset
        manager3, _ = make_manager(storage_path=path)
        await manager3.start()
        await manager3.kill()
        assert manager3.state == "emergency" and manager3.killed is True
        await manager3.on_event(comment("bob", "!2", "Bob"))
        assert manager3.state_dict()["answers_count"] == 0
        await manager3.start()  # blocked while killed
        assert manager3.state == "emergency"
        await manager3.reset()
        assert manager3.state == "waiting" and not manager3.killed
        await manager3.kill()

    asyncio.run(scenario())


def test_manager_auto_advances_through_timers():
    async def scenario():
        manager, _ = make_manager(question_seconds=0.15, result_seconds=0.15)
        await manager.start()
        assert manager.state == "question" and manager.round_id == 1
        await wait_until(lambda: manager.state == "result", timeout=3.0)
        assert manager.result["answered"] == 0
        assert "Nobody" not in manager.result["explanation"]  # explanation is the question's
        await wait_until(
            lambda: manager.state == "question" and manager.round_id == 2, timeout=3.0
        )
        assert manager.players == {}  # nobody answered, so no players yet
        await manager.pause()
        await manager.kill()
        assert manager.state == "emergency"

    asyncio.run(scenario())


