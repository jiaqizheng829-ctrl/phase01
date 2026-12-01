import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.domain.events.bus import EventBus
from app.domain.events.events import ReadingCreated
from app.infrastructure.models import DeviceRow, ReadingRow
from app.infrastructure.mqtt.subscriber import MqttDeviceSubscriber


@pytest.fixture
def mqtt_context():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is required")

    if make_url(url).database != "greenhouse_phase3_test":
        pytest.fail("Tests must use greenhouse_phase3_test")

    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            bus = EventBus()
            received = []
            bus.subscribe(ReadingCreated, received.append)

            def session_factory():
                return Session(
                    bind=connection,
                    join_transaction_mode="create_savepoint",
                )

            subscriber = MqttDeviceSubscriber(
                broker_url="",
                session_factory=session_factory,
                bus=bus,
            )
            try:
                yield subscriber, connection, received
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def add_sensor(connection, tracking=True, protocol="mqtt"):
    device_id = uuid4()
    connection.execute(
        DeviceRow.__table__.insert().values(
            id=device_id,
            device_type="light_sensor",
            role="sensor",
            device_family="edge",
            display_name="MQTT test sensor",
            default_config={"protocol": protocol},
            sampling_interval_seconds=30,
            tracking_enabled=tracking,
        )
    )
    return device_id


def reading_count(connection, device_id):
    return connection.scalar(
        select(func.count())
        .select_from(ReadingRow)
        .where(ReadingRow.device_id == device_id)
    )


@pytest.mark.parametrize("tracking", [True, False])
def test_storage_and_tracking(mqtt_context, tracking):
    subscriber, connection, received = mqtt_context
    device_id = add_sensor(connection, tracking=tracking)

    result = subscriber.handle_message(
        f"greenhouse/devices/{device_id}/reading",
        b'{"value": 2345.67, "unit": "lux"}',
    )

    assert result is True
    stored = connection.execute(
        select(ReadingRow.__table__).where(
            ReadingRow.device_id == device_id
        )
    ).mappings().one()

    assert stored["source"] == "mqtt"
    assert float(stored["value"]) == pytest.approx(2345.67)
    assert stored["unit"] == "lux"
    assert stored["recorded_at"].tzinfo is not None
    assert len(received) == (1 if tracking else 0)

    if tracking:
        event = received[0]
        assert event.device_id == device_id
        assert event.source == "mqtt"
        assert event.value == pytest.approx(2345.67)


def test_unknown_device_is_logged_and_dropped(mqtt_context, caplog):
    subscriber, connection, received = mqtt_context
    device_id = uuid4()

    result = subscriber.handle_message(
        f"greenhouse/devices/{device_id}/reading",
        b'{"value": 500, "unit": "lux"}',
    )

    assert result is False
    assert str(device_id) in caplog.text
    assert reading_count(connection, device_id) == 0
    assert received == []


def test_non_mqtt_sensor_is_rejected(mqtt_context):
    subscriber, connection, received = mqtt_context
    device_id = add_sensor(connection, protocol="http")

    result = subscriber.handle_message(
        f"greenhouse/devices/{device_id}/reading",
        b'{"value": 500, "unit": "lux"}',
    )

    assert result is False
    assert reading_count(connection, device_id) == 0
    assert received == []


@pytest.mark.parametrize(
    "payload",
    [
        b"not-json",
        b'{"value": true, "unit": "lux"}',
        b'{"value": 500, "unit": "vwc"}',
    ],
)
def test_invalid_message_does_not_prevent_next_reading(
    mqtt_context, payload, caplog
):
    from types import SimpleNamespace

    subscriber, connection, received = mqtt_context
    device_id = add_sensor(connection)
    topic = f"greenhouse/devices/{device_id}/reading"

    subscriber._on_message(
        None,
        None,
        SimpleNamespace(topic=topic, payload=payload),
    )

    assert reading_count(connection, device_id) == 0
    assert received == []
    assert "Failed to process MQTT reading" in caplog.text

    assert subscriber.handle_message(
        topic, b'{"value": 500, "unit": "lux"}'
    ) is True
    assert reading_count(connection, device_id) == 1
    assert len(received) == 1