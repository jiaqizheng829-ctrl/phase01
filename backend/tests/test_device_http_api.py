import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.domain.events.bus import EventBus
from app.domain.events.events import ReadingCreated
from app.infrastructure.models import DeviceRow, ReadingRow


@pytest.fixture
def api():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is required")

    if make_url(url).database != "greenhouse_phase3_test":
        pytest.fail("Tests must use greenhouse_phase3_test")

    from app.infrastructure.db import get_session
    from app.interfaces.api.event_dependencies import get_event_bus
    from app.main import app

    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            bus = EventBus()
            received = []
            bus.subscribe(ReadingCreated, received.append)

            def test_session():
                with Session(
                    bind=connection,
                    join_transaction_mode="create_savepoint",
                ) as session:
                    yield session

            previous = app.dependency_overrides.copy()
            app.dependency_overrides[get_session] = test_session
            app.dependency_overrides[get_event_bus] = lambda: bus

            try:
                with TestClient(app) as client:
                    yield client, connection, received
            finally:
                app.dependency_overrides.clear()
                app.dependency_overrides.update(previous)
                transaction.rollback()
    finally:
        engine.dispose()


def add_http_sensor(connection):
    device_id = uuid4()
    connection.execute(
        DeviceRow.__table__.insert().values(
            id=device_id,
            device_type="moisture_sensor",
            role="sensor",
            device_family="edge",
            display_name="HTTP test sensor",
            default_config={"protocol": "http"},
            sampling_interval_seconds=30,
            tracking_enabled=True,
        )
    )
    return device_id


@pytest.mark.parametrize("tracking", [True, False])
def test_http_reading_storage_and_tracking(api, tracking):
    client, connection, received = api
    device_id = add_http_sensor(connection)

    settings = {
        "sampling_interval_seconds": 15,
        "tracking_enabled": tracking,
    }
    response = client.patch(
        f"/api/devices/{device_id}/sampling",
        json=settings,
    )
    assert response.status_code == 200, response.text

    response = client.get(f"/api/devices/{device_id}/sampling")
    assert response.status_code == 200, response.text
    assert response.json()["sampling_interval_seconds"] == 15
    assert response.json()["tracking_enabled"] is tracking

    response = client.post(
        f"/api/devices/{device_id}/readings",
        json={"value": 0.41, "unit": "vwc"},
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["source"] == "http"
    assert result["value"] == 0.41
    assert result["device_id"] == str(device_id)

    stored = connection.execute(
        select(ReadingRow.__table__).where(
            ReadingRow.device_id == device_id
        )
    ).mappings().one()

    assert stored["source"] == "http"
    assert float(stored["value"]) == 0.41
    assert stored["recorded_at"].tzinfo is not None

    assert len(received) == (1 if tracking else 0)
    if tracking:
        event = received[0]
        assert event.device_id == device_id
        assert event.source == "http"
        assert event.value == 0.41
        assert event.zone_id is None
        assert event.location_id is None


@pytest.mark.parametrize(
    "payload",
    [
        {"value": True, "unit": "vwc"},
        {"value": "0.41", "unit": "vwc"},
        {"value": -0.1, "unit": "vwc"},
        {"value": 1.1, "unit": "vwc"},
        {"value": 0.41, "unit": "lux"},
        {"unit": "vwc"},
    ],
)
def test_invalid_reading_is_not_stored(api, payload):
    client, connection, received = api
    device_id = add_http_sensor(connection)

    response = client.post(
        f"/api/devices/{device_id}/readings",
        json=payload,
    )
    assert response.status_code == 400, response.text

    count = connection.scalar(
        select(func.count())
        .select_from(ReadingRow)
        .where(ReadingRow.device_id == device_id)
    )
    assert count == 0
    assert received == []


def test_unknown_device_is_logged_and_dropped(api, caplog):
    client, connection, received = api
    device_id = uuid4()

    response = client.get(f"/api/devices/{device_id}/sampling")
    assert response.status_code == 404

    response = client.post(
        f"/api/devices/{device_id}/readings",
        json={"value": 0.41, "unit": "vwc"},
    )
    assert response.status_code == 404
    assert str(device_id) in caplog.text
    assert received == []

    count = connection.scalar(
        select(func.count())
        .select_from(ReadingRow)
        .where(ReadingRow.device_id == device_id)
    )
    assert count == 0