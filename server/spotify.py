"""Spotify now-playing mirror for IQ MOG.

Spotify audio plays in the user's own Spotify app or device. This module handles
OAuth login with PKCE, stores tokens under runs/, polls the currently playing
track, and reports track changes to the quiz overlay.

It is read-only on purpose: song requests, playback control, and volume changes
are not included.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import json
import logging
import math
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional

LOGGER = logging.getLogger("live.spotify")

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
CURRENTLY_PLAYING_URL = (
    "https://api.spotify.com/v1/me/player/currently-playing?additional_types=track"
)
DEFAULT_SCOPES = "user-read-currently-playing user-read-playback-state"
DEFAULT_REDIRECT = "http://127.0.0.1:8789/api/spotify/callback"


def _track_from_item(item: dict) -> Optional[dict]:
    """Turn a Spotify track object into the small dict the overlay needs."""
    if not isinstance(item, dict) or item.get("type") not in (None, "track"):
        return None
    title = str(item.get("name") or "").strip()
    if not title:
        return None
    artists = [
        str(artist.get("name") or "").strip()
        for artist in (item.get("artists") or [])
        if isinstance(artist, dict)
    ]
    artist = ", ".join(name for name in artists if name)
    album_obj = item.get("album") or {}
    if not isinstance(album_obj, dict):
        album_obj = {}
    album = str(album_obj.get("name") or "").strip()
    images = [
        image
        for image in (album_obj.get("images") or [])
        if isinstance(image, dict) and image.get("url")
    ]
    cover = ""
    if images:
        small = [
            image for image in images if int(image.get("width") or 0) <= 400
        ]
        chosen = (
            max(small, key=lambda image: int(image.get("width") or 0))
            if small
            else images[-1]
        )
        cover = str(chosen.get("url") or "")
    return {
        "source": "spotify",
        "id": str(item.get("id") or ""),
        "title": title,
        "artist": artist,
        "album": album,
        "cover": cover,
        "url": str((item.get("external_urls") or {}).get("spotify") or ""),
    }


def _parse_track(payload: dict) -> Optional[dict]:
    """Turn a currently-playing payload into the small dict the overlay needs."""
    if not isinstance(payload, dict) or not payload.get("is_playing"):
        return None
    track = _track_from_item(payload.get("item") or {})
    if track is None:
        return None
    track["progress"] = round(float(payload.get("progress_ms") or 0) / 1000.0, 1)
    track["is_playing"] = True
    return track


class SpotifyNowPlaying:
    """OAuth PKCE login plus a background poller for current playback."""

    def __init__(
        self,
        config: dict,
        token_path: Path,
        on_track: Optional[Callable[[Optional[dict]], Any]] = None,
    ):
        config = config or {}
        self.enabled = bool(config.get("enabled", True))
        self.client_id = str(
            config.get("client_id") or os.environ.get("SPOTIFY_CLIENT_ID") or ""
        ).strip()
        self.redirect_uri = str(
            config.get("redirect_uri") or DEFAULT_REDIRECT
        ).strip()
        self.scopes = str(config.get("scopes") or DEFAULT_SCOPES).strip()
        try:
            poll = float(config.get("poll_seconds", 4) or 4)
            if not math.isfinite(poll):
                poll = 4.0
        except (TypeError, ValueError):
            LOGGER.warning("invalid spotify.poll_seconds; using 4 seconds")
            poll = 4.0
        self.poll_seconds = max(2.0, poll)
        self.token_path = Path(token_path)
        self.on_track = on_track
        self._pending: Dict[str, dict] = {}
        self._tokens: Dict[str, Any] = {}
        self._token_lock = threading.Lock()
        self._poll_lock: Optional[asyncio.Lock] = None
        self._task: Optional[asyncio.Task] = None
        self._track: Optional[dict] = None
        self._track_key: Optional[str] = None
        self._error: Optional[str] = None
        self._last_fetch_ok: Optional[float] = None
        self._load_tokens()

    # ------------------------------------------------------------- token store
    def _load_tokens(self) -> None:
        try:
            if self.token_path.exists():
                data = json.loads(self.token_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and (
                    data.get("access_token") or data.get("refresh_token")
                ):
                    self._tokens = dict(data)
        except Exception:
            LOGGER.warning("could not read Spotify token file", exc_info=True)
            self._tokens = {}

    def _save_tokens_locked(self) -> None:
        try:
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.token_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._tokens, indent=2), encoding="utf-8")
            tmp.replace(self.token_path)
        except Exception:
            LOGGER.exception("could not save Spotify token file")

    def _has_tokens(self) -> bool:
        with self._token_lock:
            return bool(
                self._tokens.get("access_token") or self._tokens.get("refresh_token")
            )

    def _clear_tokens(self) -> None:
        with self._token_lock:
            self._tokens = {}
            try:
                if self.token_path.exists():
                    self.token_path.unlink()
            except Exception:
                LOGGER.warning("could not remove Spotify token file", exc_info=True)

    # --------------------------------------------------------------- HTTP util
    @staticmethod
    def _request_json(
        url: str,
        method: str = "GET",
        headers: Optional[dict] = None,
        form: Optional[dict] = None,
        timeout: float = 12.0,
    ):
        data = None
        request_headers = dict(headers or {})
        if form is not None:
            data = urllib.parse.urlencode(form).encode("utf-8")
            request_headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = urllib.request.Request(
            url, data=data, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                if not raw:
                    return response.status, None
                return response.status, json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read() if hasattr(exc, "read") else b""
            try:
                payload = json.loads(raw.decode("utf-8")) if raw else None
            except Exception:
                payload = None
            return exc.code, payload

    # -------------------------------------------------------------- OAuth PKCE
    def login_url(self) -> str:
        if not self.enabled:
            raise RuntimeError("Spotify is disabled in config/show.yaml.")
        if not self.client_id:
            raise RuntimeError(
                "Spotify is not configured. Put your Spotify app Client ID in "
                "spotify.client_id (config/show.yaml)."
            )
        now = time.time()
        self._pending = {
            state: item
            for state, item in self._pending.items()
            if now - float(item.get("created", 0)) < 900
        }
        verifier = secrets.token_urlsafe(64)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        state = secrets.token_urlsafe(20)
        self._pending[state] = {"verifier": verifier, "created": now}
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": self.scopes,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"

    def _exchange_code_sync(self, code: str, verifier: str) -> None:
        status, payload = self._request_json(
            TOKEN_URL,
            method="POST",
            form={
                "client_id": self.client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": verifier,
            },
        )
        if status != 200 or not isinstance(payload, dict) or not payload.get(
            "access_token"
        ):
            detail = ""
            if isinstance(payload, dict):
                detail = str(
                    payload.get("error_description") or payload.get("error") or ""
                )
            raise RuntimeError(
                f"Spotify code exchange failed ({status}){': ' + detail if detail else ''}"
            )
        with self._token_lock:
            self._tokens = {
                "access_token": payload["access_token"],
                "refresh_token": payload.get("refresh_token")
                or self._tokens.get("refresh_token", ""),
                "expires_at": time.time() + int(payload.get("expires_in") or 3600) - 60,
                "token_type": payload.get("token_type", "Bearer"),
                "scope": payload.get("scope", self.scopes),
            }
            self._save_tokens_locked()

    async def handle_callback(
        self, code: str, state: str, error: str = ""
    ) -> dict:
        try:
            if error:
                raise ValueError(f"Spotify authorization failed: {error}")
            pending = self._pending.pop(state or "", None)
            if pending is None:
                raise ValueError("Spotify login expired or state does not match. Try again.")
            if not code:
                raise ValueError("Spotify did not return an authorization code.")
            await asyncio.to_thread(
                self._exchange_code_sync, code, str(pending.get("verifier") or "")
            )
        except Exception as exc:
            self._error = str(exc)
            raise
        self._error = None
        self._track_key = None
        await self.poll_once()
        return self.status()

    # ------------------------------------------------------------- token use
    def _ensure_token_sync(self, force: bool = False) -> str:
        with self._token_lock:
            tokens = self._tokens
            access = str(tokens.get("access_token") or "")
            expires = float(tokens.get("expires_at") or 0)
            if access and not force and expires > time.time() + 30:
                return access
            refresh = str(tokens.get("refresh_token") or "")
            if not refresh:
                return access if access and not force else ""
            status, payload = self._request_json(
                TOKEN_URL,
                method="POST",
                form={
                    "client_id": self.client_id,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh,
                },
            )
            if status != 200 or not isinstance(payload, dict) or not payload.get(
                "access_token"
            ):
                detail = ""
                if isinstance(payload, dict):
                    detail = str(
                        payload.get("error_description") or payload.get("error") or ""
                    )
                raise RuntimeError(
                    f"Spotify token refresh failed ({status}){': ' + detail if detail else ''}"
                )
            tokens["access_token"] = payload["access_token"]
            if payload.get("refresh_token"):
                tokens["refresh_token"] = payload["refresh_token"]
            tokens["expires_at"] = (
                time.time() + int(payload.get("expires_in") or 3600) - 60
            )
            self._save_tokens_locked()
            return str(tokens["access_token"])

    def _fetch_current_sync(self) -> Optional[dict]:
        access = self._ensure_token_sync()
        if not access:
            return None
        headers = {
            "Authorization": f"Bearer {access}",
            "Accept": "application/json",
        }
        status, payload = self._request_json(CURRENTLY_PLAYING_URL, headers=headers)
        if status == 401:
            access = self._ensure_token_sync(force=True)
            if access:
                headers["Authorization"] = f"Bearer {access}"
                status, payload = self._request_json(
                    CURRENTLY_PLAYING_URL, headers=headers
                )
        if status == 204:
            return None
        if status == 429:
            raise RuntimeError("Spotify rate limit; retrying soon.")
        if status != 200:
            detail = ""
            if isinstance(payload, dict):
                error = payload.get("error")
                if isinstance(error, dict):
                    detail = str(error.get("message") or "")
                else:
                    detail = str(error or payload.get("error_description") or "")
            raise RuntimeError(
                f"Spotify API error {status}{': ' + detail if detail else ''}"
            )
        return _parse_track(payload or {})

    # --------------------------------------------------------------- polling
    async def poll_once(self) -> Optional[dict]:
        if not self.enabled or not self._has_tokens():
            if self._track is not None:
                await self._apply_track(None)
            return self._track
        if self._poll_lock is None:
            self._poll_lock = asyncio.Lock()
        async with self._poll_lock:
            if not self._has_tokens():
                if self._track is not None:
                    await self._apply_track(None)
                return self._track
            try:
                track = await asyncio.to_thread(self._fetch_current_sync)
                self._error = None
                self._last_fetch_ok = time.time()
            except Exception as exc:
                LOGGER.warning("Spotify poll failed: %s", exc)
                self._error = str(exc)
                return self._track
            # Logout can run while the request is in flight. Clear the stale track.
            if not self._has_tokens():
                track = None
            await self._apply_track(track)
            return track

    async def _apply_track(self, track: Optional[dict]) -> None:
        key = None
        if track:
            key = (
                f"{track.get('id') or ''}:{track.get('title') or ''}:"
                f"{track.get('artist') or ''}"
            )
        self._track = track
        if key == self._track_key:
            return
        self._track_key = key
        if self.on_track is not None:
            try:
                result = self.on_track(track)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                LOGGER.exception("Spotify track callback failed")

    async def _poll_loop(self) -> None:
        try:
            while True:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    LOGGER.exception("Spotify poll loop error")
                await asyncio.sleep(self.poll_seconds)
        except asyncio.CancelledError:
            return

    def start(self) -> None:
        if not self.enabled:
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

    async def logout(self) -> None:
        self._clear_tokens()
        self._track = None
        self._track_key = None
        self._error = None
        if self.on_track is not None:
            try:
                result = self.on_track(None)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                LOGGER.exception("Spotify logout callback failed")

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "configured": bool(self.client_id),
            "connected": self._has_tokens(),
            "redirect_uri": self.redirect_uri,
            "poll_seconds": self.poll_seconds,
            "error": self._error,
            "track": self._track,
            "last_fetch_ok": self._last_fetch_ok,
        }
