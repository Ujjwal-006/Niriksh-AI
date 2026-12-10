from collections import defaultdict
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConversationWSManager:
    """In-memory WebSocket connection hub scoped by conversation_id."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._stream_clients: set[WebSocket] = set()

    async def connect(
        self, conversation_id: str, websocket: WebSocket, stream_copilot: bool = False
    ) -> None:
        await websocket.accept()
        self._rooms[conversation_id].add(websocket)
        if stream_copilot:
            self._stream_clients.add(websocket)
        logger.debug(
            "WS connected to room %s (active=%d)",
            conversation_id,
            len(self._rooms[conversation_id]),
        )

    def disconnect(self, conversation_id: str, websocket: WebSocket) -> None:
        room = self._rooms.get(conversation_id)
        if room and websocket in room:
            room.discard(websocket)
        self._stream_clients.discard(websocket)
        if room is not None and len(room) == 0:
            self._rooms.pop(conversation_id, None)

    async def broadcast(
        self, conversation_id: str, payload: dict[str, Any], stream_only: bool = False
    ) -> None:
        room = list(self._rooms.get(conversation_id, set()))
        if not room:
            return
        stale: list[WebSocket] = []
        for ws in room:
            if stream_only and ws not in self._stream_clients:
                continue
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001
                stale.append(ws)
        for ws in stale:
            self.disconnect(conversation_id, ws)

    def stats(self) -> dict[str, int]:
        return {
            "active_rooms": len(self._rooms),
            "active_connections": sum(len(v) for v in self._rooms.values()),
        }


ws_manager = ConversationWSManager()
