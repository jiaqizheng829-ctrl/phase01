import asyncio
import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class DashboardConnection(Protocol):
    async def accept(self) -> None: ...

    async def send_json(self, data: Any) -> None: ...

    async def close(self, code: int = 1000) -> None: ...


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: set[DashboardConnection] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[dict[str, Any]] | None = None
        self._worker: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._worker is not None:
            return

        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=256)
        self._worker = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._loop = None

        worker = self._worker
        self._worker = None

        if worker is not None:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass

        clients = tuple(self._clients)
        self._clients.clear()
        await asyncio.gather(
            *(self._close(client) for client in clients),
            return_exceptions=True,
        )
        self._queue = None

    async def connect(self, websocket: DashboardConnection) -> None:
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: DashboardConnection) -> None:
        self._clients.discard(websocket)

    def publish(self, message: dict[str, Any]) -> None:
        """Accept events from both the API and sampler worker threads."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        try:
            loop.call_soon_threadsafe(self._enqueue, message)
        except RuntimeError:
            # The application loop may have stopped during shutdown.
            logger.debug("Realtime loop is shutting down.")

    def _enqueue(self, message: dict[str, Any]) -> None:
        queue = self._queue
        if self._loop is None or queue is None:
            return

        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            logger.warning("Realtime queue is full; live message dropped.")

    async def _run(self) -> None:
        queue = self._queue
        assert queue is not None

        while True:
            message = await queue.get()
            try:
                await self.broadcast(message)
            finally:
                queue.task_done()

    async def broadcast(self, message: dict[str, Any]) -> None:
        # One worker processes messages in order. Each client receives
        # at most one send at a time; slow clients do not block forever.
        await asyncio.gather(
            *(self._send(client, message) for client in tuple(self._clients))
        )

    async def _send(
        self,
        client: DashboardConnection,
        message: dict[str, Any],
    ) -> None:
        try:
            await asyncio.wait_for(client.send_json(message), timeout=2)
        except Exception:
            self.disconnect(client)
            logger.debug("Removing unavailable dashboard connection.")
            await self._close(client)

    async def _close(self, client: DashboardConnection) -> None:
        try:
            await asyncio.wait_for(client.close(code=1001), timeout=1)
        except Exception:
            pass