"""Mock bridge: no platform connection.

The control panel and /api/mock/* endpoints inject events directly into the
same queue, so the entire show can be exercised without TikTok.
"""

from __future__ import annotations

from .base import Bridge


class MockBridge(Bridge):
    name = "mock"

    def status(self) -> dict:
        return {"name": self.name, "connected": True, "note": "local control panel"}
