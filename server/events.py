"""Small event objects shared by the bridge, round manager, and web UI."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class ChatEvent:
    kind: str  # "comment" | "question" | "gift" | "follow" | "like" | "connect" | "disconnect" | "error"
    user_id: str = ""
    nickname: str = ""
    text: str = ""
    gift_name: Optional[str] = None
    gift_count: int = 1
    like_count: int = 0
    like_total: Optional[int] = None
    force_priority: bool = False
    timestamp: float = field(default_factory=time.time)
    # Profile-picture data for the PFP branch. The round manager ignores these
    # fields; the PFP manager downloads/normalizes the image when needed.
    avatar_url: Optional[str] = None
    avatar_bytes: Optional[bytes] = None
    # Optional profile details for follow profile reviews (bio, counts, recent videos).
    profile: Dict = field(default_factory=dict)

    def safe_user_id(self) -> str:
        return self.user_id or "anonymous"

    def display_name(self) -> str:
        return self.nickname or self.user_id or "viewer"
