import asyncio
import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

import server.app as app_module
from server.app import app
from server.quiz import QuizManager
from server.spotify import (
    CURRENTLY_PLAYING_URL,
    DEFAULT_SCOPES,
    TOKEN_URL,
    SpotifyNowPlaying,
    _parse_track,
)

TRACK_PAYLOAD = {
    "is_playing": True,
    "progress_ms": 42000,
    "item": {
        "type": "track",
        "id": "t1",
        "name": "Test Song",
        "duration_ms": 210000,
        "explicit": False,
        "external_urls": {"spotify": "https://open.spotify.com/track/t1"},
        "artists": [{"name": "Artist One"}, {"name": "Artist Two"}],
        "album": {
            "name": "Test Album",
            "images": [
                {"url": "https://img/big.jpg", "width": 640},
                {"url": "https://img/mid.jpg", "width": 320},
                {"url": "https://img/small.jpg", "width": 160},
            ],
        },
    },
}


def test_parse_track_reads_spotify_metadata_and_requires_playback():
    track = _parse_track(TRACK_PAYLOAD)
    assert track is not None
    assert track["source"] == "spotify"
    assert track["id"] == "t1"
    assert track["title"] == "Test Song"
    assert track["artist"] == "Artist One, Artist Two"
    assert track["album"] == "Test Album"
    assert track["cover"] == "https://img/mid.jpg"
    assert track["progress"] == 42.0

    paused = dict(TRACK_PAYLOAD, is_playing=False)
    assert _parse_track(paused) is None
    episode = dict(
        TRACK_PAYLOAD,
        item=dict(TRACK_PAYLOAD["item"], type="episode"),
    )
    assert _parse_track(episode) is None


def test_spotify_login_callback_poll_and_logout(tmp_path, monkeypatch):
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    unconfigured = SpotifyNowPlaying(
        {"enabled": True, "client_id": ""},
        token_path=tmp_path / "unused.json",
    )
    assert unconfigured.status()["configured"] is False
    with pytest.raises(RuntimeError):
        unconfigured.login_url()

    token_path = tmp_path / "spotify_token.json"
    events = []

    async def on_track(track):
        events.append(track)

    tracker = SpotifyNowPlaying(
        {
            "enabled": True,
            "client_id": "client-abc",
            "redirect_uri": "http://127.0.0.1:8789/api/spotify/callback",
            "poll_seconds": 4,
        },
        token_path=token_path,
        on_track=on_track,
    )
    status = tracker.status()
    assert status["enabled"] is True
    assert status["configured"] is True
    assert status["connected"] is False
    assert "can_play" not in status

    login_url = tracker.login_url()
    parsed = urlparse(login_url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.spotify.com"
    assert query["client_id"] == ["client-abc"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8789/api/spotify/callback"]
    assert query["scope"] == [DEFAULT_SCOPES]
    assert "user-modify-playback-state" not in query["scope"][0]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"][0]
    state = query["state"][0]

    calls = []

    def fake_request(url, method="GET", headers=None, form=None, timeout=12.0):
        calls.append((url, method, form))
        if url == TOKEN_URL:
            return 200, {
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "expires_in": 3600,
                "token_type": "Bearer",
                "scope": DEFAULT_SCOPES,
            }
        if url == CURRENTLY_PLAYING_URL:
            return 200, TRACK_PAYLOAD
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(tracker, "_request_json", fake_request)
    result = asyncio.run(tracker.handle_callback("auth-code", state))
    assert result["connected"] is True
    assert result["track"]["title"] == "Test Song"
    assert token_path.exists()
    saved = json.loads(token_path.read_text(encoding="utf-8"))
    assert saved["access_token"] == "access-1"
    assert saved["refresh_token"] == "refresh-1"
    assert calls[0][0] == TOKEN_URL
    assert calls[0][2]["code_verifier"]
    assert calls[0][2]["client_id"] == "client-abc"
    assert len(events) == 1 and events[0]["title"] == "Test Song"

    # Pausing or stopping playback clears the overlay track once.
    def paused_request(url, method="GET", headers=None, form=None, timeout=12.0):
        return 200, dict(TRACK_PAYLOAD, is_playing=False)

    monkeypatch.setattr(tracker, "_request_json", paused_request)
    assert asyncio.run(tracker.poll_once()) is None
    assert events[-1] is None
    asyncio.run(tracker.poll_once())
    assert len(events) == 2

    asyncio.run(tracker.logout())
    assert tracker.status()["connected"] is False
    assert tracker.status()["track"] is None
    assert not token_path.exists()
    assert events[-1] is None


def test_quiz_manager_mirrors_spotify_track_without_progress_spam():
    async def scenario():
        sent = []

        async def broadcast(message):
            sent.append(message)

        manager = QuizManager(show={"quiz": {}}, broadcast=broadcast)
        assert manager.state_dict()["spotify"] is None

        track = {
            "source": "spotify",
            "id": "t1",
            "title": "Test Song",
            "artist": "Artist One",
            "album": "Test Album",
            "cover": "https://img/mid.jpg",
            "progress": 12.0,
            "is_playing": True,
        }
        await manager.set_spotify_track(track)
        public = manager.state_dict()["spotify"]
        assert public["title"] == "Test Song"
        assert public["artist"] == "Artist One"
        assert "progress" not in public
        assert sent == [{"type": "spotify", "track": public}]

        # A progress update for the same song must not replay the notification.
        await manager.set_spotify_track(dict(track, progress=30.0))
        assert len(sent) == 1

        await manager.set_spotify_track(None)
        assert manager.state_dict()["spotify"] is None
        assert sent[-1] == {"type": "spotify", "track": None}
        await manager.set_spotify_track(None)
        assert len(sent) == 2

    asyncio.run(scenario())


class FakeSpotify:
    enabled = True

    def __init__(self):
        self.connected = False

    def status(self):
        return {
            "enabled": True,
            "configured": True,
            "connected": self.connected,
            "redirect_uri": "http://127.0.0.1:8789/api/spotify/callback",
            "poll_seconds": 4,
            "error": None,
            "track": None,
            "last_fetch_ok": None,
        }

    def login_url(self):
        return "https://accounts.spotify.com/authorize?client_id=client-abc"

    async def handle_callback(self, code, state, error=""):
        if error or state != "good" or not code:
            raise ValueError("Spotify login expired or state does not match.")
        self.connected = True

    async def logout(self):
        self.connected = False


def test_spotify_endpoints_and_no_song_requests(monkeypatch):
    monkeypatch.setenv("ZOMI_MOCK", "1")
    monkeypatch.setattr(app_module.SpotifyNowPlaying, "_load_tokens", lambda self: None)

    with TestClient(app) as client:
        fake = FakeSpotify()
        app.state.spotify = fake

        status = client.get("/api/spotify/status")
        assert status.status_code == 200
        data = status.json()
        assert data["enabled"] is True and data["connected"] is False
        assert "can_play" not in data

        login = client.get("/api/spotify/login", follow_redirects=False)
        assert login.status_code in (302, 307)
        assert login.headers["location"] == fake.login_url()

        bad = client.get(
            "/api/spotify/callback?state=bad&code=x", follow_redirects=False
        )
        assert bad.status_code in (302, 307)
        assert bad.headers["location"] == "/control?spotify=error"

        good = client.get(
            "/api/spotify/callback?state=good&code=abc", follow_redirects=False
        )
        assert good.status_code in (302, 307)
        assert good.headers["location"] == "/control?spotify=connected"
        assert client.get("/api/spotify/status").json()["connected"] is True

        # Song requests are not part of this read-only integration.
        requests = client.post(
            "/api/spotify/song-requests", json={"enabled": True}
        )
        assert requests.status_code == 404

        out = client.post("/api/spotify/disconnect")
        assert out.status_code == 200
        assert out.json()["ok"] is True
        assert client.get("/api/spotify/status").json()["connected"] is False
