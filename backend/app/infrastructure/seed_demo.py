from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.dialects.postgresql import insert

from app.infrastructure.db import SessionLocal
from app.infrastructure.models import DeviceRow, LocationRow, ZoneRow


LOCATION_ID = uuid5(NAMESPACE_URL, "greenhouse/phase12/demo/location")
ZONE_ID = uuid5(NAMESPACE_URL, "greenhouse/phase12/demo/zone")
SENSOR_ID = uuid5(NAMESPACE_URL, "greenhouse/phase12/demo/light")


def seed_demo() -> None:
    with SessionLocal() as session:
        try:
            session.execute(
                insert(LocationRow)
                .values(
                    id=LOCATION_ID,
                    name="Phase 12 Demo",
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )

            session.execute(
                insert(ZoneRow)
                .values(
                    id=ZONE_ID,
                    location_id=LOCATION_ID,
                    name="Live sensors",
                    moisture_threshold_low=0.2,
                    moisture_threshold_high=0.8,
                    schedule={},
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )

            session.execute(
                insert(DeviceRow)
                .values(
                    id=SENSOR_ID,
                    device_type="light_sensor",
                    role="sensor",
                    device_family="simulation",
                    display_name="Phase 12 Live light",
                    default_config={
                        "protocol": "simulation",
                        "simulated": True,
                    },
                    location_id=LOCATION_ID,
                    zone_id=ZONE_ID,
                    sampling_interval_seconds=5,
                    tracking_enabled=True,
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )

            session.commit()
        except Exception:
            session.rollback()
            raise

        sensor = session.get(DeviceRow, SENSOR_ID)
        print("PASS: demo records exist; existing records were preserved.")
        print(f"Sensor ID: {SENSOR_ID}")
        print(f"Interval: {sensor.sampling_interval_seconds} seconds")
        print(f"Tracking: {sensor.tracking_enabled}")


if __name__ == "__main__":
    seed_demo()