"""Bridge interface.

A bridge translates platform events into ChatEvent objects and calls `publish`.
`publish` must be safe to call from a background thread.
"""

from __future__ import annotations

from typing import Callable

from ..events import ChatEvent


class Bridge:
    name = "base"

    def __init__(self, config: dict, publish: Callable[[ChatEvent], None]):
        self.config = config or {}
        self.publish = publish

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    def status(self) -> dict:
        return {"name": self.name, "connected": False}
