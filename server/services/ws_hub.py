"""Per-shop WebSocket connection hub for real-time Print Agent job push."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class AgentWebSocketHub:
    """Tracks live print agent WebSocket connections scoped by `shop_id`."""

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register(self, shop_id: int, ws: WebSocket) -> None:
        async with self._lock:
            self._connections[shop_id].add(ws)

    async def unregister(self, shop_id: int, ws: WebSocket) -> None:
        async with self._lock:
            bucket = self._connections.get(shop_id)
            if bucket and ws in bucket:
                bucket.discard(ws)

    async def broadcast_shop(self, shop_id: int, event_type: str, data: dict[str, Any] | None = None) -> None:
        async with self._lock:
            targets = list(self._connections.get(shop_id, ()))
        if not targets:
            return
        payload = json.dumps({"type": event_type, "data": data or {}})
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(payload)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                bucket = self._connections.get(shop_id)
                if bucket:
                    for ws in stale:
                        bucket.discard(ws)
