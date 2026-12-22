"""IQ MOG quiz: chat-answer quiz rounds, scoring, leaderboard, fake IQ.

Viewers answer in TikTok chat with ``!1`` .. ``!4`` or ``!a`` .. ``!d``. The
first answer from each viewer in a round counts. Rounds run automatically:
question -> countdown -> reveal -> next question.

The IQ range on the leaderboard is fictional and just for fun. It is not a
real IQ test.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Optional

from .events import ChatEvent
from .quiz_bank import OPTION_LETTERS, QuizBank, public_question

LOGGER = logging.getLogger("live.quiz")

ANSWER_RE = re.compile(r"^!\s*([1-4a-dA-D])$")

# (low, high, range label, tier title, emoji). Fictional only.
IQ_BANDS = (
    (60, 84, "60–84", "Warming Up", "🌱"),
    (85, 99, "85–99", "Getting There", "🌤️"),
    (100, 115, "100–115", "Average", "⚖️"),
    (116, 129, "116–129", "Superior", "🚀"),
    (130, 139, "130–139", "Gifted", "💎"),
    (140, 200, "140+", "Genius", "⚡🧠"),
)


def parse_answer(text: str, option_count: int = 4) -> Optional[int]:
    """Return the 0-based option index for ``!1``..``!4`` / ``!a``..``!d``."""
    match = ANSWER_RE.match((text or "").strip())
    if not match:
        return None
    token = match.group(1).lower()
    if token.isdigit():
        index = int(token) - 1
    else:
        index = "abcd".index(token)
    if 0 <= index < max(1, min(4, int(option_count))):
        return index
    return None


def clean_nickname(raw: str) -> str:
    text = re.sub(r"[\r\n\t]+", " ", str(raw or "")).strip().lstrip("@")
    text = re.sub(r"\s+", " ", text).strip()
    return (text or "viewer")[:24]


def fake_iq(correct: int, wrong: int, best_streak: int = 0) -> int:
    """Fictional IQ-like number from a player's record. Not a real test."""
    raw = 100 + 3 * int(correct) - 1.5 * int(wrong) + 0.5 * int(best_streak)
    return int(round(max(60, min(160, raw))))


def iq_public(correct: int, wrong: int, best_streak: int = 0) -> dict:
    iq = fake_iq(correct, wrong, best_streak)
    low, high, label, band, icon = IQ_BANDS[-1]
    for item in IQ_BANDS:
        if item[0] <= iq <= item[1]:
            low, high, label, band, icon = item
            break
    return {
        "iq": iq,
        "low": low,
        "high": high,
        "range": label,
        "band": band,
        "icon": icon,
        "fictional": True,
    }


def score_answer(
    correct: bool,
    elapsed: float,
    window: float,
    streak_before: int,
    boss: bool = False,
    base_points: int = 10,
    streak_bonus: int = 5,
    streak_threshold: int = 3,
    boss_multiplier: int = 2,
    speed_bonus: Optional[List[int]] = None,
    speed_windows: Optional[List[float]] = None,
) -> dict:
    """Points for one answer. Wrong answers score zero and reset the streak."""
    if not correct:
        return {
            "correct": False,
            "points": 0,
            "base": 0,
            "streak_bonus": 0,
            "speed_bonus": 0,
            "streak_after": 0,
        }
    bonus_table = list(speed_bonus if speed_bonus is not None else [3, 2, 1])
    windows = list(speed_windows if speed_windows is not None else [0.15, 0.35, 0.60])
    speed = 0
    if window > 0 and bonus_table:
        fraction = max(0.0, float(elapsed)) / float(window)
        for threshold, bonus in zip(windows, bonus_table):
            if fraction <= threshold:
                speed = int(bonus)
                break
    streak_after = int(streak_before) + 1
    streak_award = int(streak_bonus) if streak_after >= int(streak_threshold) else 0
    base = int(base_points) + streak_award
    if boss:
        base *= max(1, int(boss_multiplier))
    return {
        "correct": True,
        "points": base + speed,
        "base": base,
        "streak_bonus": streak_award,
        "speed_bonus": speed,
        "streak_after": streak_after,
    }


@dataclass
class Player:
    user_id: str
    nickname: str
    score: int = 0
    correct: int = 0
    wrong: int = 0
    streak: int = 0
    best_streak: int = 0
    answered: int = 0
    last_points: Optional[int] = None


class QuizManager:
    """Quiz loop for IQ MOG. Same operator API as other managers."""

    def __init__(
        self,
        show: dict,
        broadcast: Callable[[dict], Awaitable[None]],
        bridge_status: Optional[Callable[[], dict]] = None,
        mock_mode: bool = False,
        bank: Optional[QuizBank] = None,
        storage_path: Optional[Path | str] = None,
        rng: Optional[random.Random] = None,
    ):
        self.show = show
        self.cfg = show.get("quiz", {}) or {}
        self.broadcast = broadcast
        self.bridge_status = bridge_status or (lambda: {})
        self.mock_mode = bool(mock_mode)
        self.rng = rng or random.Random()
        self.bank = bank or QuizBank(self.rng)

        self.question_seconds = max(0.05, float(self.cfg.get("question_seconds", 20)))
        self.result_seconds = max(0.05, float(self.cfg.get("result_seconds", 6)))
        self.boss_every = max(0, int(self.cfg.get("boss_every", 10)))
        self.boss_multiplier = max(1, int(self.cfg.get("boss_multiplier", 2)))
        self.base_points = int(self.cfg.get("base_points", 10))
        self.streak_bonus = int(self.cfg.get("streak_bonus", 5))
        self.streak_threshold = int(self.cfg.get("streak_threshold", 3))
        self.speed_bonus = [int(x) for x in (self.cfg.get("speed_bonus") or [3, 2, 1])]
        self.speed_windows = [
            float(x) for x in (self.cfg.get("speed_windows") or [0.15, 0.35, 0.60])
        ]
        self.leaderboard_size = max(1, int(self.cfg.get("leaderboard_size", 10)))

        self.players: Dict[str, Player] = {}
        self.alltime: Dict[str, dict] = {}
        self._storage = Path(storage_path) if storage_path else None
        self._load_alltime()

        self.state = "waiting"
        self.phase: Optional[str] = None
        self.paused = False
        self.killed = False
        self.round_id = 0
        self.current: Optional[dict] = None
        self.answers: Dict[str, dict] = {}
        self.answer_order: List[str] = []
        self.result: Optional[dict] = None
        self.spotify_track: Optional[dict] = None
        self.deadline: Optional[float] = None
        self.started_at: float = 0.0
        self._remaining: Optional[float] = None
        self.last_notice = ""
        self.history: List[dict] = []
        self.audio_cache: Dict[int, tuple] = {}
        self._timer_task: Optional[asyncio.Task] = None
        self._answer_broadcast_task: Optional[asyncio.Task] = None

    # -------------------------------------------------------------- persistence
    def _load_alltime(self) -> None:
        if self._storage is None:
            return
        try:
            if not self._storage.exists():
                return
            data = json.loads(self._storage.read_text(encoding="utf-8"))
            players = data.get("players", {}) if isinstance(data, dict) else {}
            if isinstance(players, dict):
                for uid, rec in players.items():
                    if not isinstance(rec, dict):
                        continue
                    self.alltime[str(uid)] = {
                        "user_id": str(uid),
                        "nickname": clean_nickname(rec.get("nickname", uid)),
                        "score": max(0, int(rec.get("score", 0) or 0)),
                        "correct": max(0, int(rec.get("correct", 0) or 0)),
                        "wrong": max(0, int(rec.get("wrong", 0) or 0)),
                        "best_streak": max(0, int(rec.get("best_streak", 0) or 0)),
                    }
        except Exception:
            LOGGER.exception("could not load all-time quiz leaderboard")

    def _save_alltime(self) -> None:
        if self._storage is None:
            return
        try:
            ordered = sorted(
                self.alltime.values(), key=lambda r: (-int(r["score"]), -int(r["correct"]))
            )[:200]
            trimmed = {rec["user_id"]: rec for rec in ordered}
            self.alltime = trimmed
            self._storage.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._storage.with_suffix(self._storage.suffix + ".tmp")
            tmp.write_text(
                json.dumps({"players": trimmed}, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
            tmp.replace(self._storage)
        except Exception:
            LOGGER.exception("could not save all-time quiz leaderboard")

    # -------------------------------------------------------------- utilities
    def _ensure_player(self, user_id: str, nickname: str) -> Player:
        uid = str(user_id or "anonymous")
        name = clean_nickname(nickname or uid)
        player = self.players.get(uid)
        if player is None:
            player = Player(user_id=uid, nickname=name)
            self.players[uid] = player
        elif name:
            player.nickname = name
        return player

    def leaderboard(self, limit: Optional[int] = None) -> List[dict]:
        active = [p for p in self.players.values() if p.answered > 0]
        active.sort(
            key=lambda p: (-p.score, -p.correct, p.nickname.lower(), p.user_id)
        )
        size = limit if limit is not None else self.leaderboard_size
        rows: List[dict] = []
        for rank, player in enumerate(active[: max(0, int(size))], start=1):
            rows.append(
                {
                    "rank": rank,
                    "user_id": player.user_id,
                    "handle": player.user_id,
                    "nickname": player.nickname,
                    "score": player.score,
                    "correct": player.correct,
                    "wrong": player.wrong,
                    "streak": player.streak,
                    "best_streak": player.best_streak,
                    "iq": iq_public(player.correct, player.wrong, player.best_streak),
                }
            )
        return rows

    def alltime_board(self, limit: int = 3) -> List[dict]:
        recs = list(self.alltime.values())
        recs.sort(
            key=lambda r: (-int(r["score"]), -int(r["correct"]), str(r["nickname"]).lower())
        )
        rows: List[dict] = []
        for rank, rec in enumerate(recs[: max(0, int(limit))], start=1):
            rows.append(
                {
                    "rank": rank,
                    "user_id": rec["user_id"],
                    "handle": rec["user_id"],
                    "nickname": rec["nickname"],
                    "score": int(rec["score"]),
                    "correct": int(rec["correct"]),
                    "wrong": int(rec["wrong"]),
                    "best_streak": int(rec["best_streak"]),
                    "iq": iq_public(
                        int(rec["correct"]), int(rec["wrong"]), int(rec["best_streak"])
                    ),
                }
            )
        return rows

    def _update_alltime(self, player: Player, points: int, correct: bool) -> None:
        rec = self.alltime.get(player.user_id)
        if rec is None:
            rec = {
                "user_id": player.user_id,
                "nickname": player.nickname,
                "score": 0,
                "correct": 0,
                "wrong": 0,
                "best_streak": 0,
            }
            self.alltime[player.user_id] = rec
        rec["nickname"] = player.nickname
        rec["score"] = int(rec["score"]) + int(points)
        if correct:
            rec["correct"] = int(rec["correct"]) + 1
        else:
            rec["wrong"] = int(rec["wrong"]) + 1
        rec["best_streak"] = max(int(rec["best_streak"]), player.streak)

    def _summary_text(self) -> str:
        if self.result:
            return (
                f"Answer: {self.result['correct_label']} · "
                f"{self.result['correct_text']}"
            )
        if self.current and self.state == "question":
            return self.current["prompt"]
        return ""

    def state_dict(self) -> dict:
        now = time.time()
        question = public_question(self.current)
        deadline = None
        remaining = None
        if self.state in ("question", "result"):
            if self.paused:
                remaining = self._remaining
            else:
                deadline = self.deadline
        board = self.leaderboard()
        result = None
        if self.result and self.state == "result":
            result = self.result
        return {
            "quiz_mode": True,
            "state": self.state,
            "phase": self.phase,
            "paused": self.paused,
            "killed": self.killed,
            "round_id": self.round_id,
            "deadline": deadline,
            "remaining": remaining,
            "now": now,
            "question": question,
            "answers_count": len(self.answers),
            "recent_answers": [
                {
                    "user_id": uid,
                    "handle": uid,
                    "nickname": self.players[uid].nickname
                    if uid in self.players
                    else self.answers[uid].get("nickname", "viewer"),
                    "at": self.answers[uid]["at"],
                }
                for uid in self.answer_order[-8:]
            ],
            "result": result,
            "leaderboard": board,
            "player_count": len(board),
            "alltime": self.alltime_board(),
            "last_notice": self.last_notice,
            "history": self.history[-3:],
            "timing": {
                "question": self.question_seconds,
                "result": self.result_seconds,
                "boss_every": self.boss_every,
            },
            "engine": {
                "status": "quiz",
                "model": "quiz",
                "device": "cpu",
                "layers": 0,
                "error": None,
            },
            "bridge": self.bridge_status(),
            # Compatibility fields for the shared operator console.
            "selected_category": "quiz",
            "categories": [
                {
                    "id": "quiz",
                    "label": "IQ MOG",
                    "emoji": "🧠",
                    "color": "#f59e0b",
                    "description": "Live chat cognitive quiz.",
                }
            ],
            "category_votes": {},
            "severity_votes": {},
            "custom_questions": [],
            "regions": [
                {
                    "id": "quiz",
                    "label": "Quiz arena",
                    "emoji": "🧠",
                    "color": "#f59e0b",
                    "description": "Chat answers with !1-!4 or !a-!d.",
                    "hotspots": [],
                }
            ],
            "selected_region": "quiz",
            "selected_severity": None,
            "severity_labels": {},
            "severity_colors": {},
            "active_lesion": None,
            "queue_count": 0,
            "priority_count": 0,
            "music": None,
            "spotify": dict(self.spotify_track) if self.spotify_track else None,
            "answers": {"healthy": "", "patient": self._summary_text()},
            "answers_raw": {"healthy": "", "patient": self._summary_text()},
            "explanations": {"healthy": "", "patient": ""},
            "confidence": {"healthy": None, "patient": None},
            "score": {"healthy": None, "patient": None},
        }

    async def _broadcast_state(self) -> None:
        await self.broadcast({"type": "state", "state": self.state_dict()})

    async def _notice(self, text: str) -> None:
        self.last_notice = text
        LOGGER.info("quiz notice: %s", text)
        await self.broadcast({"type": "notice", "text": text, "ts": time.time()})

    async def set_spotify_track(self, track: Optional[dict]) -> None:
        """Mirror the Spotify track that is currently playing on the overlay."""
        normalized = None
        if isinstance(track, dict) and str(track.get("title") or "").strip():
            normalized = {
                "source": "spotify",
                "id": str(track.get("id") or ""),
                "title": str(track.get("title") or "").strip(),
                "artist": str(track.get("artist") or "").strip(),
                "album": str(track.get("album") or "").strip(),
                "cover": str(track.get("cover") or "").strip(),
                "url": str(track.get("url") or "").strip(),
            }

        def track_key(item: Optional[dict]):
            if not item:
                return None
            return (item.get("id"), item.get("title"), item.get("artist"))

        if track_key(normalized) == track_key(self.spotify_track):
            return
        self.spotify_track = normalized
        await self.broadcast({"type": "spotify", "track": normalized})

    # ------------------------------------------------------------------ timers
    def _cancel_timer(self) -> None:
        task, self._timer_task = self._timer_task, None
        if task is not None and not task.done():
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if task is not current:
                task.cancel()
        pending, self._answer_broadcast_task = self._answer_broadcast_task, None
        if pending is not None and not pending.done():
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if pending is not current:
                pending.cancel()
        self.deadline = None

    async def _start_timer(self, seconds: float, expected_state: str) -> None:
        self._cancel_timer()
        delay = max(0.05, float(seconds))
        self.deadline = time.time() + delay
        self._timer_task = asyncio.create_task(self._timer(delay, expected_state))

    async def _timer(self, delay: float, expected_state: str) -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        # This task is the timer. Clear the handle before continuing so a
        # later _cancel_timer call never cancels the running task itself.
        self._timer_task = None
        if self.killed or self.paused or self.state != expected_state:
            return
        if expected_state == "question":
            await self._reveal()
        elif expected_state == "result":
            self._deadline_clear()
            await self._begin_question()

    def _deadline_clear(self) -> None:
        self.deadline = None

    def _schedule_answer_broadcast(self) -> None:
        task = self._answer_broadcast_task
        if task is not None and not task.done():
            return
        self._answer_broadcast_task = asyncio.create_task(self._answer_broadcast_soon())

    async def _answer_broadcast_soon(self) -> None:
        try:
            await asyncio.sleep(0.3)
        except asyncio.CancelledError:
            return
        if self.state == "question" and not self.killed and not self.paused:
            await self._broadcast_state()

    # ------------------------------------------------------------ round control
    async def start(self) -> None:
        if self.killed:
            await self._notice("Safe mode is active. Reset before starting.")
            return
        if self.paused:
            return
        if self.state in ("waiting", "result"):
            await self._begin_question()

    async def pause(self) -> None:
        if self.killed or self.paused:
            return
        self.paused = True
        now = time.time()
        if self.deadline is not None:
            self._remaining = max(0.1, self.deadline - now)
        self._cancel_timer()
        await self._broadcast_state()

    async def resume(self) -> None:
        if self.killed or not self.paused:
            return
        self.paused = False
        if self.state in ("question", "result"):
            if self._remaining is not None:
                remaining = self._remaining
            else:
                remaining = (
                    self.question_seconds
                    if self.state == "question"
                    else self.result_seconds
                )
            self._remaining = None
            await self._start_timer(remaining, self.state)
        await self._broadcast_state()

    async def skip(self) -> None:
        if self.killed or self.paused:
            return
        if self.state == "question":
            await self._reveal()
        elif self.state in ("waiting", "result"):
            await self._begin_question()

    async def kill(self) -> None:
        self.killed = True
        self.paused = False
        self._cancel_timer()
        self.state = "emergency"
        self.phase = None
        self._remaining = None
        self.last_notice = "EMERGENCY STOP. Quiz halted."
        await self._broadcast_state()
        await self.broadcast({"type": "kill", "text": self.last_notice})

    async def reset(self) -> None:
        self._cancel_timer()
        self.killed = False
        self.paused = False
        self.state = "waiting"
        self.phase = None
        self.round_id = 0
        self.current = None
        self.result = None
        self.answers = {}
        self.answer_order = []
        self.players.clear()
        self.history = []
        self._remaining = None
        self.deadline = None
        self.last_notice = "Reset. New players can join."
        await self._broadcast_state()

    # -------------------------------------------------------------- game flow
    async def _begin_question(self) -> None:
        if self.killed or self.paused:
            return
        self._cancel_timer()
        self.round_id += 1
        boss = self.boss_every > 0 and self.round_id % self.boss_every == 0
        question = dict(self.bank.next_question(boss=boss))
        question["boss"] = boss
        self.current = question
        self.answers = {}
        self.answer_order = []
        self.result = None
        self.paused = False
        self._remaining = None
        self.state = "question"
        self.phase = "question"
        self.started_at = time.time()
        await self._start_timer(self.question_seconds, "question")
        LOGGER.info(
            "quiz round %s (%s%s): %s",
            self.round_id,
            question.get("category"),
            ", boss" if boss else "",
            question["prompt"],
        )
        await self._broadcast_state()

    async def _reveal(self) -> None:
        if self.killed or self.state != "question" or not self.current:
            return
        self._cancel_timer()
        question = self.current
        correct_index = int(question["answer"])
        boss = bool(question.get("boss"))
        window = self.question_seconds
        awards: List[dict] = []
        for uid in self.answer_order:
            answer = self.answers.get(uid)
            if not answer:
                continue
            player = self._ensure_player(uid, answer.get("nickname", uid))
            is_correct = int(answer["choice"]) == correct_index
            elapsed = max(0.0, min(window, float(answer["at"]) - self.started_at))
            outcome = score_answer(
                is_correct,
                elapsed,
                window,
                player.streak,
                boss=boss,
                base_points=self.base_points,
                streak_bonus=self.streak_bonus,
                streak_threshold=self.streak_threshold,
                boss_multiplier=self.boss_multiplier,
                speed_bonus=self.speed_bonus,
                speed_windows=self.speed_windows,
            )
            player.answered += 1
            if is_correct:
                player.correct += 1
                player.score += int(outcome["points"])
            else:
                player.wrong += 1
            player.streak = int(outcome["streak_after"])
            player.best_streak = max(player.best_streak, player.streak)
            player.last_points = int(outcome["points"])
            self._update_alltime(player, int(outcome["points"]), is_correct)
            awards.append(
                {
                    "user_id": uid,
                    "handle": uid,
                    "nickname": player.nickname,
                    "choice": int(answer["choice"]),
                    "correct": is_correct,
                    "points": int(outcome["points"]),
                    "base": int(outcome["base"]),
                    "streak_bonus": int(outcome["streak_bonus"]),
                    "speed_bonus": int(outcome["speed_bonus"]),
                    "streak": player.streak,
                    "total": player.score,
                }
            )
        awards.sort(
            key=lambda a: (-int(a["correct"]), -int(a["points"]), a["nickname"].lower())
        )
        answered = len(awards)
        correct_count = sum(1 for a in awards if a["correct"])
        option_images = question.get("option_images") or []
        correct_image = (
            option_images[correct_index]
            if 0 <= correct_index < len(option_images)
            else None
        )
        self.result = {
            "round_id": self.round_id,
            "correct_index": correct_index,
            "correct_label": OPTION_LETTERS[correct_index],
            "correct_text": question["options"][correct_index],
            "correct_image": correct_image,
            "explanation": question.get("explanation", ""),
            "boss": boss,
            "answered": answered,
            "correct_count": correct_count,
            "accuracy": round(100 * correct_count / answered) if answered else 0,
            "awards": awards[:12],
            "award_total": answered,
        }
        self.history.append(
            {
                "round_id": self.round_id,
                "prompt": question["prompt"],
                "correct": f"{OPTION_LETTERS[correct_index]} · {question['options'][correct_index]}",
                "answered": answered,
                "correct_count": correct_count,
            }
        )
        self.history = self.history[-5:]
        self._save_alltime()
        self.state = "result"
        self.phase = "result"
        self.paused = False
        self._remaining = None
        await self._start_timer(self.result_seconds, "result")
        await self._broadcast_state()

    # ------------------------------------------------------------ chat events
    async def _on_comment(self, event: ChatEvent) -> None:
        if self.killed or self.paused or self.state != "question" or not self.current:
            return
        choice = parse_answer(event.text, len(self.current.get("options", [])))
        if choice is None:
            return
        uid = event.safe_user_id()
        if uid in self.answers:
            return  # first answer counts
        nickname = clean_nickname(event.display_name())
        self._ensure_player(uid, nickname)
        self.answers[uid] = {
            "choice": choice,
            "at": time.time(),
            "nickname": nickname,
        }
        self.answer_order.append(uid)
        self._schedule_answer_broadcast()

    async def on_event(self, event: ChatEvent) -> None:
        if event.kind in ("comment", "question"):
            await self._on_comment(event)
            return
        if event.kind == "connect":
            LOGGER.info("quiz bridge connected: %s", event.text)
        elif event.kind == "error":
            LOGGER.warning("quiz bridge error: %s", event.text)

    async def mark_tts_finished(self) -> None:
        return None
