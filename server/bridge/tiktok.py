"""TikTok LIVE bridge using the unofficial TikTokLive Python client.

This is intentionally an adapter, not a hard dependency:

- The rest of the show runs with the mock bridge or the manual control panel.
- TikTokLive is reverse-engineered and can break when TikTok changes its
  websocket schema. Pin the version and monitor the bridge status.
- Use a dedicated account and comply with TikTok's LIVE rules/ToS.

The client is run in a daemon thread because `TikTokLiveClient.run()` is
blocking. Events are handed to `publish`, which the FastAPI app wraps with a
thread-safe call into its asyncio queue.
"""

from __future__ import annotations

import logging
import threading
import time

from ..events import ChatEvent
from .base import Bridge

LOGGER = logging.getLogger("live.tiktok")


def _first_text(obj, names) -> str:
    if obj is None:
        return ""
    for name in names:
        try:
            value = getattr(obj, name, None)
        except Exception:
            value = None
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def user_handle(user) -> str:
    """Return a stable user handle across TikTokLive schema versions."""
    return _first_text(
        user, ("unique_id", "display_id", "username", "id_str", "id")
    )


def user_nickname(user) -> str:
    return _first_text(
        user, ("nickname", "nick_name", "unique_id", "display_id", "username")
    )


def comment_text(event) -> str:
    """Read comment text from v7 ``content`` or the older ``comment`` alias."""
    return _first_text(event, ("content", "comment"))


def _first_int(obj, names):
    if obj is None:
        return None
    for name in names:
        try:
            value = getattr(obj, name, None)
        except Exception:
            value = None
        if value is None or isinstance(value, bool):
            continue
        try:
            number = int(float(str(value).replace(",", "")))
        except (TypeError, ValueError):
            continue
        if number >= 0:
            return number
    return None


def profile_from_user(user) -> dict:
    """Best-effort public profile details from a TikTokLive user object."""
    if user is None:
        return {}
    profile = {}
    bio = _first_text(user, ("bio_description", "signature", "bio"))
    if bio:
        profile["bio"] = " ".join(bio.split())[:200]
    follow = getattr(user, "follow_info", None)
    followers = _first_int(follow, ("follower_count", "followers")) or _first_int(
        user, ("follower_count", "followers")
    )
    following = _first_int(follow, ("following_count", "following")) or _first_int(
        user, ("following_count", "following")
    )
    likes = _first_int(user, ("total_favorited", "heart_count", "likes")) or _first_int(
        follow, ("heart_count", "likes")
    )
    videos = _first_int(user, ("aweme_count", "video_count", "videos"))
    if followers is not None:
        profile["followers"] = followers
    if following is not None:
        profile["following"] = following
    if likes is not None:
        profile["likes"] = likes
    if videos is not None:
        profile["video_count"] = videos
    return profile


def avatar_url_from_user(user) -> str | None:
    """Best-effort profile-picture URL from a TikTokLive user object.

    Comment events usually populate only ``avatar_thumb``; gift and follow
    events may carry the larger variants. The first usable URL wins.
    """
    if user is None:
        return None
    for attr in ("avatar_thumb", "avatar_medium", "avatar_large", "avatar_jpg"):
        image = getattr(user, attr, None)
        if image is None:
            continue
        urls = getattr(image, "url_list", None) or []
        if isinstance(urls, str):
            urls = [urls]
        for url in urls:
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                return url
        single = getattr(image, "url", None)
        if isinstance(single, str) and single.startswith(("http://", "https://")):
            return single
    return None


class TikTokBridge(Bridge):
    name = "tiktok"

    def __init__(self, config: dict, publish):
        super().__init__(config, publish)
        self.unique_id = str(config.get("tiktok_unique_id", "@zombimate")).lstrip("@")
        self._thread = None
        self._stop = threading.Event()
        self._client = None
        self._connected = False
        self._last_error = None
        self._comments_seen = 0
        self._last_comment_at = 0.0
        self._likes_seen = 0
        self._like_total = None
        self._last_like_at = 0.0

    def _publish_safe(self, event: ChatEvent) -> None:
        try:
            self.publish(event)
        except Exception:
            LOGGER.exception("bridge publish failed")

    async def start(self) -> None:
        try:
            from TikTokLive import TikTokLiveClient
            from TikTokLive.client.logger import LogLevel
            from TikTokLive.events import CommentEvent, ConnectEvent, GiftEvent
        except Exception as exc:
            self._last_error = f"TikTokLive import failed: {exc}"
            LOGGER.warning(self._last_error)
            raise
        try:
            from TikTokLive.events import FollowEvent
        except Exception:
            FollowEvent = None
        try:
            from TikTokLive.events import LikeEvent
        except Exception:
            LikeEvent = None

        client = TikTokLiveClient(unique_id=self.unique_id)
        try:
            client.logger.setLevel(LogLevel.INFO.value)
        except Exception:
            pass
        self._client = client

        @client.on(ConnectEvent)
        async def on_connect(event):
            self._connected = True
            self._last_error = None
            LOGGER.info("connected to @%s", self.unique_id)
            self._publish_safe(
                ChatEvent(
                    kind="connect",
                    user_id="system",
                    nickname="TikTok",
                    text=f"Connected to @{self.unique_id}",
                )
            )

        if FollowEvent is not None:
            @client.on(FollowEvent)
            async def on_follow(event):
                try:
                    user = getattr(event, "user", None)
                    self._publish_safe(
                        ChatEvent(
                            kind="follow",
                            user_id=user_handle(user),
                            nickname=user_nickname(user),
                            text="follow",
                            avatar_url=avatar_url_from_user(user),
                            profile=profile_from_user(user),
                        )
                    )
                except Exception:
                    LOGGER.exception("failed to handle follow")

        @client.on(CommentEvent)
        async def on_comment(event):
            try:
                # Do not drop comments by create_time: local clock skew can
                # silently remove real chat messages. Every comment is passed on.
                text = comment_text(event)
                if not text:
                    return
                user = getattr(event, "user", None)
                self._comments_seen += 1
                self._last_comment_at = time.time()
                self._publish_safe(
                    ChatEvent(
                        kind="comment",
                        user_id=user_handle(user),
                        nickname=user_nickname(user),
                        text=text,
                        avatar_url=avatar_url_from_user(user),
                        profile=profile_from_user(user),
                    )
                )
            except Exception:
                LOGGER.exception("failed to handle comment")

        if LikeEvent is not None:
            @client.on(LikeEvent)
            async def on_like(event):
                try:
                    count = _first_int(event, ("count",)) or 0
                    total = _first_int(event, ("total",))
                    if count <= 0 and (total is None or total <= 0):
                        return
                    user = getattr(event, "user", None)
                    self._likes_seen += count
                    if total is not None:
                        self._like_total = total
                    self._last_like_at = time.time()
                    self._publish_safe(
                        ChatEvent(
                            kind="like",
                            user_id=user_handle(user),
                            nickname=user_nickname(user),
                            text="like",
                            like_count=count,
                            like_total=total,
                            avatar_url=avatar_url_from_user(user),
                        )
                    )
                except Exception:
                    LOGGER.exception("failed to handle like")

        @client.on(GiftEvent)
        async def on_gift(event):
            try:
                # For streakable gifts, only announce the completed streak.
                if getattr(event.gift, "streakable", False) and getattr(event, "streaking", False):
                    return
                count = int(getattr(event, "repeat_count", 1) or 1)
                user = getattr(event, "user", None)
                gift_name = str(getattr(event.gift, "name", "gift") or "gift")
                self._publish_safe(
                    ChatEvent(
                        kind="gift",
                        user_id=user_handle(user),
                        nickname=user_nickname(user),
                        gift_name=gift_name,
                        gift_count=count,
                        text=f"{gift_name} x{count}",
                        avatar_url=avatar_url_from_user(user),
                        profile=profile_from_user(user),
                    )
                )
            except Exception:
                LOGGER.exception("failed to handle gift")

        def run_client():
            while not self._stop.is_set():
                try:
                    client.run()
                except Exception as exc:
                    self._connected = False
                    self._last_error = str(exc)
                    LOGGER.warning("TikTok bridge disconnected: %s", exc)
                    self._publish_safe(
                        ChatEvent(
                            kind="error",
                            user_id="system",
                            nickname="TikTok",
                            text=f"Bridge error: {exc}",
                        )
                    )
                    if self._stop.is_set():
                        break
                    time.sleep(5)

        self._thread = threading.Thread(target=run_client, name="tiktok-bridge", daemon=True)
        self._thread.start()
        LOGGER.info("TikTok bridge thread started for @%s", self.unique_id)

    async def stop(self) -> None:
        self._stop.set()
        self._connected = False
        # TikTokLiveClient.disconnect() is async and belongs to the client's own
        # loop. The daemon thread will end with the process; this is intentional.

    def status(self) -> dict:
        return {
            "name": self.name,
            "connected": self._connected,
            "unique_id": f"@{self.unique_id}",
            "error": self._last_error,
            "thread_alive": bool(self._thread and self._thread.is_alive()),
            "comments_seen": self._comments_seen,
            "last_comment_at": self._last_comment_at or None,
            "likes_seen": self._likes_seen,
            "like_total": self._like_total,
            "last_like_at": self._last_like_at or None,
        }
