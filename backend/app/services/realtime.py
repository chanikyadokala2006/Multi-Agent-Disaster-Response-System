"""WebSocket hub. Messages only name what changed; browsers then fetch data they may see."""
import asyncio

from fastapi import WebSocket


class Hub:
    def __init__(self):
        self.clients: dict[WebSocket, tuple[int, str]] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    def publish(self, topic: str, roles: set[str] | None = None, user_ids: set[int] | None = None) -> None:
        """Safe to call from any thread. With no roles and no user_ids, everyone is told."""
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._send(topic, roles, user_ids), self.loop)

    async def _send(self, topic, roles, user_ids):
        everyone = roles is None and user_ids is None
        for socket, (user_id, role) in list(self.clients.items()):
            if everyone or role in (roles or ()) or user_id in (user_ids or ()):
                try:
                    await asyncio.wait_for(socket.send_json({"changed": topic}), 5)
                except Exception:
                    self.clients.pop(socket, None)


hub = Hub()
