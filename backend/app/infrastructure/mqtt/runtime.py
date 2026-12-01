import logging
import os

from sqlalchemy.orm import Session

from app.application.readings.dto import SamplingDto
from app.application.readings.sampling_service import SamplingService
from app.infrastructure.db import SessionLocal
from app.infrastructure.device_repository import DeviceRepository
from app.infrastructure.event_bus import event_bus
from app.infrastructure.mqtt.subscriber import MqttDeviceSubscriber
from app.infrastructure.sampling_repository import SamplingRepository


logger = logging.getLogger(__name__)

# Automated API tests must not connect to the real broker.
broker_url = (
    ""
    if os.environ.get("TEST_DATABASE_URL")
    else os.environ.get("MQTT_BROKER_URL", "")
)

mqtt_subscriber = MqttDeviceSubscriber(
    broker_url,
    SessionLocal,
    event_bus,
)


def build_sampling_service(session: Session) -> SamplingService:
    def after_save(saved: SamplingDto) -> None:
        if not mqtt_subscriber.broker_url:
            return

        try:
            device = DeviceRepository(session).get(saved.device_id)
            if (
                device is None
                or device.role != "sensor"
                or device.default_config.get("protocol") != "mqtt"
            ):
                return

            mqtt_subscriber.publish_sampling(
                saved.device_id,
                saved.sampling_interval_seconds,
                saved.tracking_enabled,
            )
        except Exception:
            # Settings are already committed. Broker failure must not
            # turn a successful database update into an HTTP failure.
            logger.exception(
                "Sampling settings saved, but MQTT delivery failed for %s",
                saved.device_id,
            )

    return SamplingService(
        SamplingRepository(session),
        after_save=after_save,
    )