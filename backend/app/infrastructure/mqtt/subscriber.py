import json
import logging
from collections.abc import Callable
from urllib.parse import unquote, urlparse
from uuid import UUID

import paho.mqtt.client as mqtt
from sqlalchemy.orm import Session

from app.domain.events.bus import EventBus
from app.infrastructure.adapters.sensors.mqtt import MqttSensorAdapter
from app.infrastructure.device_repository import DeviceRepository
from app.infrastructure.reading_dependencies import build_reading_ingest


logger = logging.getLogger(__name__)


class MqttDeviceSubscriber:
    def __init__(
        self,
        broker_url: str,
        session_factory: Callable[[], Session],
        bus: EventBus,
    ) -> None:
        self.broker_url = broker_url.strip()
        self.session_factory = session_factory
        self.bus = bus
        self.client: mqtt.Client | None = None

    def start(self) -> None:
        if not self.broker_url or self.client is not None:
            return

        url = urlparse(self.broker_url)
        if url.scheme not in {"mqtt", "mqtts"} or not url.hostname:
            raise ValueError(
                "MQTT_BROKER_URL must use mqtt://host or mqtts://host."
            )

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.on_connect = self._on_connect
        client.on_connect_fail = self._on_connect_fail
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=30)

        if url.username is not None:
            client.username_pw_set(
                unquote(url.username),
                unquote(url.password) if url.password is not None else None,
            )

        if url.scheme == "mqtts":
            client.tls_set()

        port = url.port or (8883 if url.scheme == "mqtts" else 1883)
        client.connect_async(url.hostname, port, keepalive=60)
        self.client = client

        result = client.loop_start()
        if result != mqtt.MQTT_ERR_SUCCESS:
            self.client = None
            raise RuntimeError("Could not start MQTT network loop.")

    def stop(self) -> None:
        client = self.client
        self.client = None

        if client is not None:
            client.disconnect()
            client.loop_stop()

    def _on_connect(
        self,
        client,
        userdata,
        flags,
        reason_code,
        properties,
    ) -> None:
        if reason_code.is_failure:
            logger.warning("MQTT connection rejected: %s", reason_code)
            return

        # Register again after each reconnect.
        result, _ = client.subscribe(
            "greenhouse/devices/+/reading",
            qos=1,
        )
        if result != mqtt.MQTT_ERR_SUCCESS:
            logger.error("MQTT reading subscription could not be sent.")
            return

        logger.info("MQTT connected; device reading subscription requested.")

    def _on_connect_fail(self, client, userdata) -> None:
        logger.warning("MQTT broker unavailable; reconnect will be retried.")

    def _on_message(self, client, userdata, message) -> None:
        try:
            self.handle_message(message.topic, message.payload)
        except Exception:
            # One bad payload or database failure must not stop the loop.
            logger.exception(
                "Failed to process MQTT reading on topic %s",
                message.topic,
            )

    def handle_message(self, topic: str, raw_payload: bytes) -> bool:
        parts = topic.split("/")
        if (
            len(parts) != 4
            or parts[:2] != ["greenhouse", "devices"]
            or parts[3] != "reading"
        ):
            logger.warning("Dropped MQTT message with unexpected topic.")
            return False

        try:
            device_id = UUID(parts[2])
        except ValueError:
            logger.warning("Dropped MQTT reading with invalid device ID.")
            return False

        with self.session_factory() as session:
            try:
                device = DeviceRepository(session).get(device_id)
                if device is None:
                    logger.warning(
                        "Dropped MQTT reading for unknown device %s",
                        device_id,
                    )
                    return False

                if (
                    device.role != "sensor"
                    or device.default_config.get("protocol") != "mqtt"
                ):
                    logger.warning(
                        "Dropped MQTT reading for non-MQTT sensor %s",
                        device_id,
                    )
                    return False

                # Decode the transport envelope; the translator validates
                # the actual reading fields.
                payload = json.loads(raw_payload.decode("utf-8"))
                reading = MqttSensorAdapter().translate(
                    device,
                    payload,
                    source="mqtt",
                )

                ingest = build_reading_ingest(session, self.bus)
                ingest.record(device_id, reading)
                return True
            except Exception:
                session.rollback()
                raise

    def publish_sampling(
        self,
        device_id: UUID,
        sampling_interval_seconds: int,
        tracking_enabled: bool,
    ) -> bool:
        client = self.client
        if client is None:
            return False

        payload = json.dumps({
            "sampling_interval_seconds": sampling_interval_seconds,
            "tracking_enabled": tracking_enabled,
        })

        result = client.publish(
            f"greenhouse/devices/{device_id}/config",
            payload=payload,
            qos=1,
            retain=True,
        )

        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            logger.warning(
                "MQTT sampling config was not accepted for delivery: %s",
                device_id,
            )
            return False

        return True