import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.application.readings.dto import ReadingDto, SamplingDto
from app.application.readings.service import DeviceNotFoundError
from app.domain.events.bus import EventBus
from app.domain.sensors.reading import ReadingError
from app.infrastructure.adapters.sensors.mqtt import MqttSensorAdapter
from app.infrastructure.db import get_session
from app.infrastructure.device_repository import DeviceRepository
from app.infrastructure.models import DeviceRow
from app.infrastructure.reading_dependencies import build_reading_ingest
from app.interfaces.api.event_dependencies import get_event_bus


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/devices",
    tags=["device HTTP"],
)


@router.get(
    "/{id}/sampling",
    response_model=SamplingDto,
    responses={
        400: {"description": "Device is not a sensor"},
        404: {"description": "Device not found"},
    },
)
def get_device_sampling(
    id: UUID,
    session: Session = Depends(get_session),
) -> SamplingDto:
    device = session.get(DeviceRow, id)

    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")

    if device.role != "sensor":
        raise HTTPException(
            status_code=400,
            detail="Sampling settings are only available for sensors.",
        )

    return SamplingDto(
        device_id=device.id,
        sampling_interval_seconds=device.sampling_interval_seconds,
        tracking_enabled=device.tracking_enabled,
    )


@router.post(
    "/{id}/readings",
    response_model=ReadingDto,
    status_code=201,
    responses={
        400: {"description": "Invalid sensor reading"},
        404: {"description": "Unknown device; reading was not stored"},
    },
)
def receive_device_reading(
    id: UUID,
    payload: dict[str, Any] = Body(
        ...,
        description="Device reading: numeric value and unit (vwc or lux).",
        examples=[{"value": 0.41, "unit": "vwc"}],
    ),
    session: Session = Depends(get_session),
    bus: EventBus = Depends(get_event_bus),
) -> ReadingDto:
    device = DeviceRepository(session).get(id)

    if device is None:
        logger.warning("Dropped HTTP reading for unknown device %s", id)
        raise HTTPException(status_code=404, detail="Device not found.")

    try:
        # The existing translator validates the payload.
        reading = MqttSensorAdapter().translate(
            device,
            payload,
            source="http",
        )

        # Ingest stores the reading and decides whether to publish.
        ingest = build_reading_ingest(session, bus)
        return ingest.record(id, reading)
    except DeviceNotFoundError as error:
        logger.warning("Dropped HTTP reading for missing device %s", id)
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ReadingError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error