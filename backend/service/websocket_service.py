from datetime import datetime
from typing import Dict, Set

from fastapi import WebSocket

from observability.logging_config import get_logger


logger = get_logger(__name__)


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, user_id: str):
        """Accept and store a new WebSocket connection."""
        await websocket.accept()
        user_key = str(user_id)
        self.active_connections.setdefault(user_key, set()).add(websocket)
        logger.info(
            "websocket_connected",
            extra={"user_id": user_key, "connection_count": len(self.active_connections[user_key])},
        )

    async def disconnect(self, user_id: str, websocket: WebSocket):
        """Remove a WebSocket connection."""
        user_key = str(user_id)
        connections = self.active_connections.get(user_key)
        if not connections:
            return

        connections.discard(websocket)
        if not connections:
            del self.active_connections[user_key]

        logger.info("websocket_disconnected", extra={"user_id": user_key})

    async def broadcast_to_user(self, user_id: str, message: dict):
        """Send a message to every open connection for a user."""
        user_key = str(user_id)
        connections = list(self.active_connections.get(user_key, set()))
        stale_connections = []

        for connection in connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.warning(
                    "websocket_send_failed",
                    extra={"user_id": user_key, "error": str(e)},
                )
                stale_connections.append(connection)

        for connection in stale_connections:
            await self.disconnect(user_key, connection)

    async def broadcast_to_all(self, message: dict):
        """Send a message to every connected user."""
        for user_id in list(self.active_connections.keys()):
            await self.broadcast_to_user(user_id, message)

    def get_active_users(self) -> list:
        """Get IDs for users with at least one active connection."""
        return list(self.active_connections.keys())

    def get_user_connection_count(self, user_id: str) -> int:
        """Get the number of active connections for a user."""
        return len(self.active_connections.get(str(user_id), set()))


manager = ConnectionManager()


async def send_agent_response(user_id: str, response_data: dict):
    """Send an agent response to a user via WebSocket."""
    message = {
        "type": "agent_response",
        "timestamp": datetime.now().isoformat(),
        "data": response_data,
    }
    await manager.broadcast_to_user(user_id, message)


async def send_agent_status(user_id: str, status: str, details: dict = None):
    """Send an agent status update to a user via WebSocket."""
    message = {
        "type": "agent_status",
        "timestamp": datetime.now().isoformat(),
        "status": status,
        "details": details or {},
    }
    await manager.broadcast_to_user(user_id, message)


async def send_rag_update(user_id: str, rag_data: dict):
    """Send a RAG/document update to a user via WebSocket."""
    message = {
        "type": "rag_update",
        "timestamp": datetime.now().isoformat(),
        "data": rag_data,
    }
    await manager.broadcast_to_user(user_id, message)
