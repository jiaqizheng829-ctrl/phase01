from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from app.application.realtime.connection_manager import ConnectionManager
from app.domain.events.events import (
    ActuatorStateChanged,
    AlertCreated,
    ReadingCreated,
)


def json_value(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    return value


class DashboardSubscriber:
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager

    def on_reading(self, event: ReadingCreated) -> None:
        self.manager.publish({
            "type": "reading.created",
            "payload": json_value(asdict(event)),
        })

    def on_state(self, event: ActuatorStateChanged) -> None:
        self.manager.publish({
            "type": "actuator.state_changed",
            "payload": json_value(asdict(event)),
        })

    def on_alert(self, event: AlertCreated) -> None:
        payload = json_value(asdict(event))

        # Match the REST AlertDto field name.
        payload["event_type"] = payload.pop("triggering_event_type")

        self.manager.publish({
            "type": "alert.created",
            "payload": payload,
        })