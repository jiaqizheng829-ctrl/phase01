import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.domain.events.bus import EventBus
from app.infrastructure.mqtt.subscriber import MqttDeviceSubscriber


def make_subscriber():
    return MqttDeviceSubscriber(
        broker_url="",
        session_factory=Mock(),
        bus=EventBus(),
    )


def test_disabled_mqtt_does_not_create_client(monkeypatch):
    client_factory = Mock()
    monkeypatch.setattr(
        "app.infrastructure.mqtt.subscriber.mqtt.Client",
        client_factory,
    )
    subscriber = make_subscriber()

    subscriber.start()
    subscriber.stop()

    client_factory.assert_not_called()
    subscriber.session_factory.assert_not_called()
    assert subscriber.client is None


@pytest.mark.parametrize(
    "topic",
    [
        "wrong/devices/example/reading",
        "greenhouse/devices/not-a-uuid/reading",
        f"greenhouse/devices/{uuid4()}/config",
    ],
)
def test_invalid_topic_does_not_access_database(topic):
    subscriber = make_subscriber()

    assert subscriber.handle_message(topic, b"{}") is False
    subscriber.session_factory.assert_not_called()


def test_sampling_config_uses_retained_message():
    subscriber = make_subscriber()
    client = Mock()
    client.publish.return_value = SimpleNamespace(rc=0)
    subscriber.client = client
    device_id = uuid4()

    assert subscriber.publish_sampling(device_id, 45, True) is True

    args, kwargs = client.publish.call_args
    assert args == (f"greenhouse/devices/{device_id}/config",)
    assert kwargs["qos"] == 1
    assert kwargs["retain"] is True
    assert json.loads(kwargs["payload"]) == {
        "sampling_interval_seconds": 45,
        "tracking_enabled": True,
    }


def test_sampling_config_without_client_returns_false():
    subscriber = make_subscriber()

    assert subscriber.publish_sampling(uuid4(), 30, False) is False


def test_sampling_config_reports_delivery_rejection():
    subscriber = make_subscriber()
    client = Mock()
    client.publish.return_value = SimpleNamespace(rc=4)
    subscriber.client = client

    assert subscriber.publish_sampling(uuid4(), 30, True) is False


def test_message_failure_does_not_block_next_message(caplog):
    subscriber = make_subscriber()
    subscriber.handle_message = Mock(
        side_effect=[ValueError("Invalid reading"), True]
    )
    message = SimpleNamespace(
        topic=f"greenhouse/devices/{uuid4()}/reading",
        payload=b'{"value": 500, "unit": "lux"}',
    )

    subscriber._on_message(None, None, message)
    subscriber._on_message(None, None, message)

    assert subscriber.handle_message.call_count == 2
    assert "Failed to process MQTT reading" in caplog.text