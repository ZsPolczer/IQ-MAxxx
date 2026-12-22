"""FastAPI server for ZOMI // IQ MOG."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import secrets
import sys
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from .bridge.base import Bridge
from .bridge.mock import MockBridge
from .bridge.tikfinity import TikFinityBridge
from .bridge.tiktok import TikTokBridge
from .config import LIVE_ROOT, load_show, public_quiz_config
from .events import ChatEvent
from .quiz import QuizManager
from .spotify import SpotifyNowPlaying

LOGGER = logging.getLogger("live.app")
WEB_DIR = LIVE_ROOT / "web"
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/svg+xml", ".svg")

# Windows consoles often default to cp1252; quiz text contains emoji.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def setup_logging(show: dict) -> None:
    root = logging.getLogger("live")
    root.setLevel(logging.INFO)
    if root.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)
    try:
        log_dir = LIVE_ROOT / str(show.get("server", {}).get("log_dir", "runs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "live.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(fmt)
        root.addHandler(handler)
    except Exception:
        root.exception("could not create file logger")


class ConnectionManager:
    def __init__(self):
        self.active: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, message: dict) -> None:
        if not self.active:
            return
        data = json.dumps(message, ensure_ascii=False, default=str)
        async with self._lock:
            dead = []
            for ws in list(self.active):
                try:
                    await asyncio.wait_for(ws.send_text(data), timeout=2.0)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.active.discard(ws)


def _public_config(show: dict) -> dict:
    quiz_cfg = public_quiz_config(show)
    bridge_cfg = show.get("bridge", {}) or {}
    return {
        "quiz_mode": True,
        "quiz": quiz_cfg,
        "bridge_mode": str(bridge_cfg.get("mode", "mock")).lower(),
        "tiktok_unique_id": str(bridge_cfg.get("tiktok_unique_id", "")),
        "disclaimer": quiz_cfg["disclaimer"],
    }


def _make_bridge(show: dict, publish, force_mock: bool = False) -> Bridge:
    bridge_cfg = show.get("bridge", {})
    mode = str(bridge_cfg.get("mode", "mock")).lower()
    # ZOMI_MOCK=1 is a local/scripted run: never connect to a real live chat.
    if mode == "tiktok" and not force_mock:
        return TikTokBridge(bridge_cfg, publish)
    if mode == "tikfinity" and not force_mock:
        return TikFinityBridge(bridge_cfg, publish)
    return MockBridge(bridge_cfg, publish)


def _spotify_status(app_state) -> dict:
    tracker = getattr(app_state, "spotify", None)
    if tracker is None:
        return {
            "enabled": False,
            "configured": False,
            "connected": False,
            "redirect_uri": "",
            "poll_seconds": 0,
            "error": None,
            "track": None,
            "last_fetch_ok": None,
        }
    return tracker.status()


def _require_control(request: Request, show: dict) -> None:
    token = str(show.get("server", {}).get("control_token", "") or "")
    if token:
        supplied = request.headers.get("X-Control-Token") or request.query_params.get("token")
        if not secrets.compare_digest(token, supplied or ""):
            raise HTTPException(status_code=401, detail="invalid control token")
        return
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(
            status_code=403,
            detail="control panel is localhost-only; set server.control_token to expose it",
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    show = load_show()
    setup_logging(show)
    LOGGER.info("starting IQ MOG quiz server")

    manager = ConnectionManager()
    event_queue: asyncio.Queue[ChatEvent] = asyncio.Queue(maxsize=500)
    loop = asyncio.get_running_loop()

    def _put_event(ev: ChatEvent) -> None:
        try:
            event_queue.put_nowait(ev)
        except asyncio.QueueFull:
            LOGGER.warning("event queue full; dropping event")

    def publish(event: ChatEvent) -> None:
        try:
            loop.call_soon_threadsafe(_put_event, event)
        except RuntimeError:
            LOGGER.debug("event after loop closed")

    mock_mode = os.environ.get("ZOMI_MOCK") == "1"
    bridge = _make_bridge(show, publish, force_mock=mock_mode)
    rounds = QuizManager(
        show=show,
        broadcast=manager.broadcast,
        bridge_status=bridge.status,
        mock_mode=mock_mode,
        storage_path=(
            None if mock_mode else (LIVE_ROOT / "runs" / "quiz_alltime.json")
        ),
    )
    spotify = SpotifyNowPlaying(
        show.get("spotify", {}) or {},
        token_path=LIVE_ROOT / "runs" / "spotify_token.json",
        on_track=rounds.set_spotify_track,
    )

    app.state.show = show
    app.state.manager = manager
    app.state.rounds = rounds
    app.state.bridge = bridge
    app.state.spotify = spotify
    app.state.mock_mode = mock_mode
    app.state.quiz_mode = True

    async def consume_events():
        while True:
            event = await event_queue.get()
            try:
                await rounds.on_event(event)
            except Exception:
                LOGGER.exception("failed to handle chat event")
            finally:
                event_queue.task_done()

    consumer_task = asyncio.create_task(consume_events(), name="chat-consumer")
    app.state.consumer_task = consumer_task

    try:
        await bridge.start()
    except Exception:
        LOGGER.exception("bridge failed to start; falling back to mock")
        await bridge.stop()
        bridge = MockBridge(show.get("bridge", {}), publish)
        app.state.bridge = bridge
        rounds.bridge_status = bridge.status
        try:
            await bridge.start()
        except Exception:
            LOGGER.exception("mock bridge failed")

    spotify.start()

    if bool((show.get("server") or {}).get("auto_start", True)):
        await rounds.start()

    try:
        yield
    finally:
        LOGGER.info("shutting down IQ MOG quiz server")
        consumer_task.cancel()
        try:
            await spotify.stop()
        except Exception:
            LOGGER.exception("spotify stop failed")
        try:
            await bridge.stop()
        except Exception:
            LOGGER.exception("bridge stop failed")
        try:
            await rounds.kill()
        except Exception:
            LOGGER.exception("quiz kill failed")


app = FastAPI(title="ZOMI IQ MOG", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(WEB_DIR / "quiz.html")


@app.get("/quiz")
async def quiz_page():
    return FileResponse(WEB_DIR / "quiz.html")


@app.get("/control")
async def control_page():
    return FileResponse(WEB_DIR / "control.html")


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@app.get("/api/health")
async def health(request: Request):
    rounds: QuizManager = request.app.state.rounds
    return {
        "ok": True,
        "state": rounds.state,
        "bridge": request.app.state.bridge.status(),
        "mock_mode": bool(getattr(request.app.state, "mock_mode", False)),
        "quiz_mode": True,
    }


@app.get("/api/config")
async def config(request: Request):
    return _public_config(request.app.state.show)


@app.get("/api/state")
async def state(request: Request):
    rounds: QuizManager = request.app.state.rounds
    return {"state": rounds.state_dict()}


@app.get("/api/spotify/status")
async def spotify_status(request: Request):
    return _spotify_status(request.app.state)


@app.get("/api/spotify/login")
async def spotify_login(request: Request):
    spotify = getattr(request.app.state, "spotify", None)
    if spotify is None or not spotify.enabled:
        raise HTTPException(
            status_code=404, detail="Spotify is disabled in config/show.yaml"
        )
    try:
        url = spotify.login_url()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return RedirectResponse(url)


@app.get("/api/spotify/callback")
async def spotify_callback(
    request: Request, code: str = "", state: str = "", error: str = ""
):
    spotify = getattr(request.app.state, "spotify", None)
    if spotify is None or not spotify.enabled:
        raise HTTPException(
            status_code=404, detail="Spotify is disabled in config/show.yaml"
        )
    try:
        await spotify.handle_callback(code, state, error)
    except Exception as exc:
        LOGGER.warning("Spotify callback failed: %s", exc)
        return RedirectResponse("/control?spotify=error")
    return RedirectResponse("/control?spotify=connected")


@app.post("/api/spotify/disconnect")
async def spotify_disconnect(request: Request):
    _require_control(request, request.app.state.show)
    spotify = getattr(request.app.state, "spotify", None)
    if spotify is None:
        raise HTTPException(status_code=404, detail="Spotify is not available")
    await spotify.logout()
    return {"ok": True, "spotify": spotify.status()}


@app.post("/api/control/{action}")
async def control(action: str, request: Request):
    _require_control(request, request.app.state.show)
    rounds: QuizManager = request.app.state.rounds
    actions = {
        "start": rounds.start,
        "pause": rounds.pause,
        "resume": rounds.resume,
        "skip": rounds.skip,
        "reset": rounds.reset,
        "kill": rounds.kill,
    }
    if action not in actions:
        raise HTTPException(status_code=404, detail=f"unknown action: {action}")
    await actions[action]()
    return {"ok": True, "action": action, "state": rounds.state}


@app.post("/api/mock/comment")
async def mock_comment(request: Request):
    _require_control(request, request.app.state.show)
    body = await request.json()
    text = str(body.get("text", "")).strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    event = ChatEvent(
        kind="comment",
        user_id=str(body.get("user_id", "mock_viewer")),
        nickname=str(body.get("nickname", "Mock Viewer")),
        text=text,
    )
    rounds: QuizManager = request.app.state.rounds
    await rounds.on_event(event)
    return {"ok": True}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    manager: ConnectionManager = app.state.manager
    rounds: QuizManager = app.state.rounds
    show = app.state.show
    await manager.connect(ws)
    try:
        await ws.send_text(
            json.dumps(
                {
                    "type": "hello",
                    "config": _public_config(show),
                    "state": rounds.state_dict(),
                    "health": {
                        "bridge": app.state.bridge.status(),
                        "mock_mode": bool(getattr(app.state, "mock_mode", False)),
                        "quiz_mode": True,
                        "spotify": _spotify_status(app.state),
                    },
                },
                ensure_ascii=False,
                default=str,
            )
        )
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)
        LOGGER.debug("websocket closed", exc_info=True)


if __name__ == "__main__":
    import uvicorn

    cfg = load_show()
    server = cfg.get("server", {})
    uvicorn.run(
        "server.app:app",
        host=str(server.get("host", "127.0.0.1")),
        port=int(server.get("port", 8789)),
        reload=False,
    )
