"""Optional TikFinity Desktop bridge (local Event API WebSocket).

TikFinity Desktop can re-broadcast TikTok LIVE events on a local WebSocket
(default ``ws://127.0.0.1:21213/``). Each message is JSON shaped like
``{"event": "chat", "data": {...}}``. This adapter converts chat, gift, and
follow events into the same ChatEvent objects as the TikTokLive bridge.

The bridge is optional and read-only. If TikFinity is closed or the port is
wrong, it retries in the background and the show keeps running.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Dict, List, Optional

from ..events import ChatEvent
from .base import Bridge

LOGGER = logging.getLogger("live.tikfinity")

# Field aliases from different TikFinity / TikTok schema versions.
USER_FIELDS = ("uniqueId", "unique_id", "displayId", "username", "display_id")
ID_FIELDS = ("userId", "user_id", "id", "id_str")
NICK_FIELDS = ("nickname", "nickName", "nick_name", "display_name")
AVATAR_FIELDS = (
    "profilePictureUrl",
    "profilePictureURL",
    "profile_picture_url",
    "avatarUrl",
    "avatar_url",
    "avatar",
)
BIO_FIELDS = ("bio", "signature", "bioDescription", "bio_description")
FOLLOWER_FIELDS = ("followers", "followerCount", "follower_count")
FOLLOWING_FIELDS = ("following", "followingCount", "following_count")
LIKE_FIELDS = ("likes", "heartCount", "likesCount", "totalLikeCount", "heart_count")
VIDEO_COUNT_FIELDS = ("video_count", "videoCount", "awemeCount", "aweme_count", "videos")
RECENT_FIELDS = ("recent_videos", "recentVideos", "latestVideos", "videoList")


def _first(dicts: List[dict], names, default=None):
    for name in names:
        for mapping in dicts:
            if not isinstance(mapping, dict):
                continue
            value = mapping.get(name)
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return default


def _first_text(dicts: List[dict], names) -> str:
    value = _first(dicts, names)
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def _to_int(value) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _to_url(value) -> Optional[str]:
    if isinstance(value, str):
        url = value.strip()
        return url if url.startswith(("http://", "https://")) else None
    if isinstance(value, dict):
        urls = value.get("url_list") or value.get("urlList") or []
        if isinstance(urls, str):
            urls = [urls]
        for item in urls:
            if isinstance(item, str) and item.startswith(("http://", "https://")):
                return item
        single = value.get("url")
        if isinstance(single, str) and single.startswith(("http://", "https://")):
            return single
    if isinstance(value, list):
        for item in value:
            url = _to_url(item)
            if url:
                return url
    return None


def _avatar_from(dicts: List[dict]) -> Optional[str]:
    for name in AVATAR_FIELDS:
        for mapping in dicts:
            if not isinstance(mapping, dict):
                continue
            url = _to_url(mapping.get(name))
            if url:
                return url
    return None


def _recent_videos_from(dicts: List[dict]) -> List[str]:
    for name in RECENT_FIELDS:
        for mapping in dicts:
            if not isinstance(mapping, dict):
                continue
            value = mapping.get(name)
            if not value:
                continue
            items = value if isinstance(value, list) else [value]
            out: List[str] = []
            for item in items:
                if isinstance(item, dict):
                    text = item.get("desc") or item.get("title") or item.get("text") or ""
                else:
                    text = item
                text = " ".join(str(text or "").split())[:200]
                if text and text not in out:
                    out.append(text)
                if len(out) >= 3:
                    break
            if out:
                return out
    return []


def profile_from_dicts(dicts: List[dict]) -> Dict:
    profile: Dict = {}
    bio = " ".join(_first_text(dicts, BIO_FIELDS).split())[:200]
    if bio:
        profile["bio"] = bio
    for key, names in (
        ("followers", FOLLOWER_FIELDS),
        ("following", FOLLOWING_FIELDS),
        ("likes", LIKE_FIELDS),
        ("video_count", VIDEO_COUNT_FIELDS),
    ):
        value = _to_int(_first(dicts, names))
        if value is not None:
            profile[key] = value
    recent = _recent_videos_from(dicts)
    if recent:
        profile["recent_videos"] = recent
    return profile


def parse_tikfinity_event(payload) -> Optional[ChatEvent]:
    """Convert one TikFinity WebSocket JSON message into a ChatEvent."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except Exception:
            return None
    if not isinstance(payload, dict):
        return None
    event_name = str(
        payload.get("event") or payload.get("type") or payload.get("name") or ""
    ).strip().lower()
    data = payload.get("data")
    if not isinstance(data, dict):
        data = payload if event_name else {}
    if not data:
        return None

    nested = []
    for key in ("user", "sender", "from", "userInfo"):
        value = data.get(key)
        if isinstance(value, dict):
            nested.append(value)
    dicts = [data] + nested

    handle = _first_text(dicts, USER_FIELDS)
    numeric_id = _first_text(dicts, ID_FIELDS)
    user_id = handle or numeric_id
    nickname = _first_text(dicts, NICK_FIELDS) or handle or numeric_id
    avatar = _avatar_from(dicts)
    profile = profile_from_dicts(dicts)
    if handle and "handle" not in profile:
        profile["handle"] = handle

    if event_name in ("chat", "comment"):
        text = _first_text(dicts, ("comment", "message", "text"))
        if not text:
            return None
        return ChatEvent(
            kind="comment",
            user_id=user_id,
            nickname=nickname,
            text=text,
            avatar_url=avatar,
            profile=profile,
        )

    if event_name == "gift":
        gift_type = _to_int(_first([data], ("giftType", "gift_type")))
        repeat_end = _first([data], ("repeatEnd", "repeat_end", "streakEnded"))
        if repeat_end is None:
            repeat_end = _first([data], ("isFinal",))
        # For streakable gifts, only announce the completed streak.
        if gift_type == 1 and repeat_end is False:
            return None
        gift_obj = data.get("gift") if isinstance(data.get("gift"), dict) else {}
        gift_name = (
            _first_text([data, gift_obj], ("giftName", "gift_name", "name")) or "gift"
        )
        count = _to_int(_first([data], ("repeatCount", "repeat_count", "count"))) or 1
        return ChatEvent(
            kind="gift",
            user_id=user_id,
            nickname=nickname,
            gift_name=gift_name,
            gift_count=max(1, count),
            text=f"{gift_name} x{max(1, count)}",
            avatar_url=avatar,
            profile=profile,
        )

    if event_name == "follow":
        return ChatEvent(
            kind="follow",
            user_id=user_id,
            nickname=nickname,
            text="follow",
            avatar_url=avatar,
            profile=profile,
        )

    if event_name in ("like", "likes"):
        count = (
            _to_int(
                _first(
                    [data],
                    ("likeCount", "like_count", "count", "repeatCount", "repeat_count"),
                )
            )
            or 0
        )
        total = _to_int(
            _first(
                [data],
                ("totalLikeCount", "total_like_count", "totalLikes", "total"),
            )
        )
        if count <= 0 and total is None:
            return None
        return ChatEvent(
            kind="like",
            user_id=user_id,
            nickname=nickname,
            text="like",
            like_count=count,
            like_total=total,
            avatar_url=avatar,
            profile=profile,
        )

    return None


class TikFinityBridge(Bridge):
    name = "tikfinity"

    def __init__(self, config: dict, publish):
        super().__init__(config, publish)
        self.ws_url = str(
            config.get("tikfinity_ws_url") or "ws://127.0.0.1:21213/"
        ).strip()
        self.reconnect_seconds = max(
            1.0, float(config.get("tikfinity_reconnect_seconds", 5) or 5)
        )
        self._task: Optional[asyncio.Task] = None
        self._stop = False
        self._connected = False
        self._last_error: Optional[str] = None
        self._comments_seen = 0
        self._last_comment_at = 0.0
        self._gifts_seen = 0
        self._follows_seen = 0
        self._likes_seen = 0
        self._like_total = None
        self._last_like_at = 0.0

    def _publish_safe(self, event: ChatEvent) -> None:
        try:
            self.publish(event)
        except Exception:
            LOGGER.exception("bridge publish failed")

    def _handle_raw(self, raw) -> None:
        try:
            event = parse_tikfinity_event(raw)
        except Exception:
            LOGGER.debug("bad TikFinity payload", exc_info=True)
            return
        if event is None:
            return
        if event.kind == "comment":
            self._comments_seen += 1
            self._last_comment_at = time.time()
        elif event.kind == "gift":
            self._gifts_seen += 1
        elif event.kind == "follow":
            self._follows_seen += 1
        elif event.kind == "like":
            self._likes_seen += 1
            if event.like_total is not None:
                self._like_total = event.like_total
            self._last_like_at = time.time()
        self._publish_safe(event)

    async def _run(self) -> None:
        try:
            import websockets
        except Exception as exc:
            self._last_error = f"websockets import failed: {exc}"
            LOGGER.warning(self._last_error)
            return
        while not self._stop:
            try:
                async with websockets.connect(
                    self.ws_url,
                    open_timeout=5,
                    ping_interval=20,
                    ping_timeout=20,
                ) as socket:
                    self._connected = True
                    self._last_error = None
                    LOGGER.info("connected to TikFinity at %s", self.ws_url)
                    self._publish_safe(
                        ChatEvent(
                            kind="connect",
                            user_id="system",
                            nickname="TikFinity",
                            text="Connected to TikFinity local event API.",
                        )
                    )
                    async for raw in socket:
                        if self._stop:
                            break
                        self._handle_raw(raw)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = str(exc) or type(exc).__name__
                LOGGER.info("TikFinity bridge disconnected: %s", self._last_error)
            self._connected = False
            if self._stop:
                break
            try:
                await asyncio.sleep(self.reconnect_seconds)
            except asyncio.CancelledError:
                raise
        self._connected = False

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop = False
        self._task = asyncio.create_task(self._run(), name="tikfinity-bridge")

    async def stop(self) -> None:
        self._stop = True
        self._connected = False
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    def status(self) -> dict:
        return {
            "name": self.name,
            "connected": self._connected,
            "ws_url": self.ws_url,
            "error": self._last_error,
            "comments_seen": self._comments_seen,
            "last_comment_at": self._last_comment_at or None,
            "gifts_seen": self._gifts_seen,
            "follows_seen": self._follows_seen,
            "likes_seen": self._likes_seen,
            "like_total": self._like_total,
            "last_like_at": self._last_like_at or None,
            "task_alive": bool(self._task and not self._task.done()),
        }
