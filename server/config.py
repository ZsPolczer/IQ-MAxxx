"""Configuration loading for ZOMI // IQ MAXXING."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import yaml

LIVE_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = LIVE_ROOT / "config"
DEFAULT_SHOW = CONFIG_DIR / "show.yaml"


def load_show(path: Path | str | None = None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_SHOW
    with target.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{target}: expected a YAML mapping")
    return data


def public_quiz_config(show: Dict[str, Any]) -> Dict[str, Any]:
    """Public settings for the quiz overlay page."""
    quiz = show.get("quiz", {}) or {}
    return {
        "question_seconds": max(0.05, float(quiz.get("question_seconds", 10))),
        "result_seconds": max(0.05, float(quiz.get("result_seconds", 6))),
        "boss_every": max(0, int(quiz.get("boss_every", 10))),
        "boss_multiplier": max(1, int(quiz.get("boss_multiplier", 2))),
        "base_points": int(quiz.get("base_points", 10)),
        "streak_bonus": int(quiz.get("streak_bonus", 5)),
        "streak_threshold": int(quiz.get("streak_threshold", 3)),
        "speed_bonus": [int(x) for x in (quiz.get("speed_bonus") or [3, 2, 1])],
        "speed_windows": [
            float(x) for x in (quiz.get("speed_windows") or [0.15, 0.35, 0.60])
        ],
        "leaderboard_size": max(1, int(quiz.get("leaderboard_size", 10))),
        "commands": ["!1", "!2", "!3", "!4", "!a", "!b", "!c", "!d"],
        "disclaimer": (
            "Fictional IQ ranges. This is a game for fun, not a real IQ test."
        ),
    }
