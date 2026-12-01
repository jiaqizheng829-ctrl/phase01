import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.application.realtime.connection_manager import ConnectionManager
from app.application.realtime.ws_subscriber import DashboardSubscriber
from app.domain.events.events import (
    ActuatorStateChanged,
    AlertCreated,
    ReadingCreated,
)


class FakeConnection:
    def __init__(self, broken=False):
        self.broken = broken
        self.messages = []
        self.received = asyncio.Event()
        self.closed = False
        self.attempts = 0

    async def accept(self):
        pass

    async def send_json(self, data):
        self.attempts += 1
        if self.broken:
            raise RuntimeError("Client disconnected")
        self.messages.append(data)
        self.received.set()

    async def close(self, code=1000):
        self.closed = True


def test_worker_thread_delivery_and_shutdown():
    async def run():
        manager = ConnectionManager()
        client = FakeConnection()
        await manager.start()

        try:
            await manager.connect(client)
            message = {"type": "test", "payload": {"value": 42}}

            await asyncio.to_thread(manager.publish, message)
            await asyncio.wait_for(client.received.wait(), timeout=2)

            assert client.messages == [message]
        finally:
            await manager.stop()

        assert client.closed

    asyncio.run(run())


def test_failed_and_disconnected_clients_do_not_receive_later_messages():
    async def run():
        manager = ConnectionManager()
        good = FakeConnection()
        broken = FakeConnection(broken=True)
        removed = FakeConnection()

        await manager.start()
        try:
            await manager.connect(good)
            await manager.connect(broken)
            await manager.connect(removed)
            manager.disconnect(removed)

            first = {"type": "first", "payload": {}}
            second = {"type": "second", "payload": {}}

            await manager.broadcast(first)
            await manager.broadcast(second)

            assert good.messages == [first, second]
            assert broken.attempts == 1
            assert broken.closed
            assert removed.messages == []
        finally:
            await manager.stop()

    asyncio.run(run())


class RecordingManager:
    def __init__(self):
        self.messages = []

    def publish(self, message):
        self.messages.append(message)


@pytest.mark.parametrize("kind", ["reading", "state", "alert"])
def test_dashboard_event_contract(kind):
    manager = RecordingManager()
    subscriber = DashboardSubscriber(manager)

    device_id = uuid4()
    location_id = uuid4()
    zone_id = uuid4()
    now = datetime.now(timezone.utc)

    common = {
        "device_id": device_id,
        "location_id": location_id,
        "zone_id": zone_id,
    }

    if kind == "reading":
        subscriber.on_reading(
            ReadingCreated(
                **common,
                value=123.45,
                unit="lux",
                source="http",
                recorded_at=now,
            )
        )
        expected_type = "reading.created"
    elif kind == "state":
        subscriber.on_state(
            ActuatorStateChanged(**common, state="running")
        )
        expected_type = "actuator.state_changed"
    else:
        subscriber.on_alert(
            AlertCreated(
                **common,
                id=uuid4(),
                severity="warning",
                message="Test failure",
                triggering_event_type="command.failed",
                status="active",
                created_at=now,
            )
        )
        expected_type = "alert.created"

    assert len(manager.messages) == 1

    # UUIDs and timestamps must already be JSON serializable.
    message = json.loads(json.dumps(manager.messages[0]))
    assert message["type"] == expected_type

    payload = message["payload"]
    assert payload["device_id"] == str(device_id)
    assert payload["location_id"] == str(location_id)
    assert payload["zone_id"] == str(zone_id)

    if kind == "reading":
        assert payload["value"] == 123.45
        assert payload["unit"] == "lux"
        assert payload["source"] == "http"
        assert payload["recorded_at"] == now.isoformat()
    elif kind == "state":
        assert payload["state"] == "running"
    else:
        assert payload["event_type"] == "command.failed"
        assert payload["created_at"] == now.isoformat()
        assert payload["status"] == "active"
        assert "triggering_event_type" not in payload