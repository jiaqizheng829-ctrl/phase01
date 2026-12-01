from app.application.realtime.connection_manager import ConnectionManager
from app.application.realtime.ws_subscriber import DashboardSubscriber
from app.domain.events.events import (
    ActuatorStateChanged,
    AlertCreated,
    ReadingCreated,
)
from app.infrastructure.event_bus import event_bus


connection_manager = ConnectionManager()
dashboard_subscriber = DashboardSubscriber(connection_manager)

event_bus.subscribe(ReadingCreated, dashboard_subscriber.on_reading)
event_bus.subscribe(ActuatorStateChanged, dashboard_subscriber.on_state)
event_bus.subscribe(AlertCreated, dashboard_subscriber.on_alert)