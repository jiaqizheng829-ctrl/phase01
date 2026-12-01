# Greenhouse Dashboard — Phase 11: Observer

## Phase 11 submission

- [Questions and answers](phases/phase-11/questions.md)
- [Observer pattern notes](docs/patterns/observer.md)
- [Requirements](phases/phase-11/requirements.md)
- [Guided check](phases/phase-11/guided-check.md)

## Phase 11 implementation

An in-process EventBus connects publishers to subscribers.
Handlers run synchronously in registration order.
A handler exception is logged, and later handlers still run.

ReadingIngest saves readings and publishes reading.created only when
tracking_enabled is true. Manual reads and automatic sampling share
this ingest path. Explicitly ingested readings are still saved when
tracking is disabled, but no reading event is published.

MoistureThresholdSubscriber publishes threshold.crossed when a vwc
reading is strictly below its assigned zone's low threshold.
Equal or higher readings and unassigned readings do not trigger it.

CommandService publishes command.failed after persisting an execution
failure. Rejected commands do not produce command-failure alerts.
Successful saved state changes publish state.changed.

Publishers do not import the alerts repository or the UI.
Alert persistence is connected through subscribers in the composition root.

## Persistent alerts

AlertPersistenceSubscriber stores these alerts:

| Event | Severity | Message |
| --- | --- | --- |
| threshold.crossed | warning | Moisture below zone low |
| command.failed | warning | Original execution failure message |
| state.changed, only for error | critical | Actuator entered error |

Alerts are stored in PostgreSQL and survive browser refreshes.
Device, location, and zone references are nullable.
Foreign keys use ON DELETE SET NULL.

Migration d84312726da4 follows 4008dc9f648c and creates the alerts table.

## Alerts API and dashboard

GET /api/alerts returns alerts newest first.

Supported query parameters:

- status: active (default), resolved, or all. Invalid values return 400.
- location_id and zone_id: optional UUID filters.
- since: optional inclusive creation-time filter.
- limit: 1–200, default 50.

[Open Events](http://localhost:5173/dashboard#events)

The Events panel polls every five seconds and provides location and
zone filters, severity badges, a Refresh button, and a last-updated time.

services/realtime.ts is a no-op stub for Phase 12.
WebSocket delivery and AlertCreated publication are not implemented here.

## Delivery and transaction limits

Events are published after the originating data is committed.
Alert persistence uses a separate session and transaction.

The bus is local to one backend process. It does not provide a durable
queue, retries, replay, or an outbox. A subscriber failure does not undo
the original action, and an alert can be missed if delivery fails.

Every qualifying low-moisture reading can create an alert.
Deduplication and automatic alert resolution are not implemented.
Actuator execution remains simulated.

## Phase 11 verification

- Full backend suite: 232 passed, 1 dependency deprecation warning.
- Event bus tests: 6 passed.
- Reading event tests: 5 passed.
- Alerts API and integration tests: 16 passed.
- Frontend TypeScript checking and production build passed.
- A tracked low-moisture reading produced a persistent warning alert.
- An actuator error transition produced a critical alert through the API.
- A runtime-limited command produced a warning with null assignments.
- Failed execution preserved actuator state and timestamp.
- Temporary actuator changes were restored after manual checks.

The dependency warning did not fail the tests.

frontend/.dockerignore excludes node_modules and dist from the build
context to avoid copying local dependency files into the Docker build.

## Historical phase documentation

The sections below retain earlier implementation notes and test counts.
Phase 11 behavior and verification are described above.

## Phase 10: Command

## Phase 10 submission

- [Questions and answers](phases/phase-10/questions.md)
- [Command pattern notes](docs/patterns/command.md)
- [Requirements](phases/phase-10/requirements.md)
- [Guided check](phases/phase-10/guided-check.md)

## Phase 10 implementation

StartPumpCommand, StopPumpCommand, and SetLightLevelCommand represent
actuator requests. CommandInvoker creates commands through a registry.

CommandService locks and checks the saved actuator state before execution.
Illegal commands are logged as rejected without reaching the adapter.
Allowed commands execute through the Phase 9 logging and runtime decorators.

Successful execution updates state through ActuatorContext.transition
only when the target differs. Updating a running light does not reset
its state timestamp.

Command logs, execution logs, and state changes share one transaction.
Runtime failures preserve both failure logs without changing state.

Actuation is simulated. Commands execute synchronously.
Queues, undo, automatic retries, and hardware control are not implemented.

## Command API

POST /api/commands accepts command_type, device_id, and optional payload.

Supported types:
- start_pump
- stop_pump
- set_light_level, with a payload such as {"level": 1}

Responses:
- 200: success or failed, with the command log row.
- 409: rejected, with the same log row shape.
- 400: unknown command type; no command log is written.
- 404: missing device or non-actuator device.

GET /api/commands?limit=50 lists history newest first.
The limit must be between 1 and 200.

[Scalar API documentation](http://localhost:8000/scalar)

## Controls and history

[Open Controls](http://localhost:5173/dashboard#controls)

Buttons respect allowed_commands. The light level defaults to 1.
After each attempt, actuator states and command history are refreshed.
The history table displays the latest 50 attempts.

The runtime guard blocks attempts after at least 30 minutes of running,
including stop attempts under the current policy.
It does not automatically stop an actuator.

Device DTOs expose Phase 10 command names. Existing Phase 8 state
endpoints retain their lifecycle command names.

## Database and verification

Migration 4008dc9f648c follows 9258538de3ba and creates command_log.

The backend suite passed: 205 tests, one dependency deprecation warning.
This includes six command-object tests and twelve command API tests.

Frontend TypeScript checking and production build passed in Docker.
Pump start/stop and history were checked through the UI.

## Previous phase documentation

The following sections describe earlier phase behavior.
The sections above describe the current command execution and controls.

## Phase 9: Decorator

## Phase 9 submission

- [Phase 9 questions and answers](phases/phase-09/questions.md)
- [Decorator pattern notes](docs/patterns/decorator.md)
- [Phase 9 requirements](phases/phase-09/requirements.md)
- [Phase 9 guided check](phases/phase-09/guided-check.md)

## Phase 9 features

I added two decorators around the simulation actuator adapter:

LoggingDecorator -> MaxRunTimeDecorator -> SimulationActuatorAdapter

ActuatorExecutionService builds this chain.

- Logging saves successful and failed attempts in PostgreSQL.
- MaxRunTime checks the saved Phase 8 state and updated_at.
- Requests are blocked when the actuator has been running for at least 30 minutes.
- Blocked requests do not reach the simulation adapter.
- The dashboard shows the latest 20 execution records.

This phase uses simulation only. Applying a command does not change
the lifecycle state or control real hardware. Command names are not
checked against allowed_commands in this phase.

The runtime check runs when apply is called. It does not automatically
stop a device after 30 minutes.

## Phase 9 database

The migration is `9258538de3ba`, following Phase 8 revision
`16dd3ce021ac`.

It adds actuator_execution_log with:

- id
- device_id
- success
- policy_applied
- message
- created_at

Upgrade and check:

```powershell
docker compose -f compose.yml exec backend alembic upgrade head
docker compose -f compose.yml exec backend alembic current
```

## Execution log API and UI

GET /api/actuators/executions?limit=20 returns records newest first.
The limit must be between 1 and 100.

Open [Execution log](http://localhost:5173/dashboard#executions)
and click Refresh to load current records.

A successful attempt shows:

- Success
- Policies: logging
- Message: 鈥?

A runtime-blocked attempt shows:

- Failed
- Policies: maxRunTime, logging
- Message: Max run time exceeded

The panel also shows the device ID and local time.
With no records, it shows "No execution attempts yet."

Execution is currently triggered through ActuatorExecutionService
in scripts and tests. The dashboard displays logs; it does not
provide an execution button.

## Phase 9 verification

I manually checked that a successful simulated execution saves a log.

I also temporarily set a simulated actuator to running with an
updated_at timestamp 30 minutes earlier. The request was blocked,
the inner adapter was not called, and the failure log was saved.
The original state and timestamp were restored after the check.

Both records appeared through the API and on the dashboard.

Test results:

- Decorator tests: 13 passed.
- Execution database and API tests: 10 passed.
- Full backend suite: 187 passed, 1 warning.
- Container frontend TypeScript check and production build passed.

The warning concerns a deprecated TestClient dependency.
The editor's separate frontend diagnostics have not yet been resolved.

Run the full backend suite against the test database:

```powershell
docker compose -f compose.yml exec -e DATABASE_URL=postgresql+psycopg2://greenhouse:greenhouse@db:5432/greenhouse_phase3_test backend alembic upgrade head

docker compose -f compose.yml exec -e TEST_DATABASE_URL=postgresql+psycopg2://greenhouse:greenhouse@db:5432/greenhouse_phase3_test backend python -m pytest -q
```

Build the frontend:

```powershell
docker compose -f compose.yml exec frontend npm run build
```

## Previous implementation and operating instructions

The following sections describe the existing Phase 8 functionality
and shared application setup. Phase 8 revision and test results are
historical; the current Phase 9 results are listed above.


A greenhouse coursework project using React, FastAPI, and PostgreSQL.

## Phase 8 submission

- [Phase 8 questions and answers](phases/phase-08/questions.md)
- [State pattern notes](docs/patterns/state.md)
- [Phase 8 requirements](phases/phase-08/requirements.md)
- [Phase 8 guided check](phases/phase-08/guided-check.md)

## Phase 8 features

- Five actuator states: idle, running, off, error, and maintenance.
- Transition rules in the backend domain.
- Saved actuator states in PostgreSQL.
- Idle states for existing and newly created actuators.
- State and allowed commands in device responses.
- State badges and allowed-command labels on device cards.
- A demo API for changing lifecycle state.
- Tests for legal transitions, rejected transitions, and persistence.

The demo transition API changes the saved lifecycle state only. It does not send commands to physical devices.

## Start the application

Requirements:

- Docker Desktop with its engine running.
- Ports 5173, 8000, and 5432 available.

Run from the project root:

```powershell
docker compose -f compose.yml up -d --build
docker compose -f compose.yml ps
```

The backend applies migrations before starting.

Check the database revision:

```powershell
docker compose -f compose.yml exec backend alembic current
```

The Phase 8 revision is `16dd3ce021ac`.

Open:

- [Dashboard](http://localhost:5173/dashboard)
- [Overview](http://localhost:5173/dashboard#overview)
- [Automation](http://localhost:5173/dashboard#automation)
- [Health check](http://localhost:8000/health)
- [Scalar API documentation](http://localhost:8000/scalar)
- [OpenAPI JSON](http://localhost:8000/openapi.json)

## Using actuator states

1. Open the Dashboard.
2. Find the Devices section.
3. Select a device family.
4. View the state badge and allowed commands on actuator cards.
5. Click Refresh after changing a state through the API.

Sensors do not display actuator state badges.

The allowed commands are informational labels, not clickable command buttons.

For an idle actuator, the allowed commands are:

- start
- turn_off
- enter_maintenance
- report_error

For a running actuator, only `stop` and `report_error` are allowed.

## State transitions

| Current state | Command | Next state |
| --- | --- | --- |
| idle | start | running |
| idle | turn_off | off |
| idle | enter_maintenance | maintenance |
| idle | report_error | error |
| running | stop | idle |
| running | report_error | error |
| off | turn_on | idle |
| off | enter_maintenance | maintenance |
| off | report_error | error |
| error | reset | idle |
| error | enter_maintenance | maintenance |
| maintenance | finish_maintenance | idle |
| maintenance | report_error | error |

Other transitions are rejected, including transitions to the same state.

For example, a running actuator must stop before entering maintenance.

## State design and persistence

`ActuatorContext` holds the current state and delegates command checks to an `ActuatorState` object.

The five state objects use immutable transition maps. State rules do not contain HTTP handling or database commits.

`ActuatorStateService` loads the saved state, checks the transition, and saves the result through `ActuatorStateRepository`.

The `actuator_states` table contains:

- `device_id`: primary key and foreign key to the device.
- `state`: current lifecycle state.
- `updated_at`: latest update time.

The migration creates idle state rows for existing actuators. New actuators and their initial states are saved in the same transaction. Sensors do not receive state rows.

Transition requests lock the actuator and state rows before checking the current state. Illegal transitions roll back without changing the saved state.

State survives a backend restart.

## Actuator state API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/devices/{device_id}/state` | Read state and allowed commands |
| POST | `/api/devices/{device_id}/transition` | Request a lifecycle transition |

Example transition body:

```json
{
  "target": "running"
}
```

This target is legal when the actuator is idle.

Example response:

```json
{
  "device_id": "cb92c162-932e-46cb-ac4b-4bd67a5a3eb5",
  "state": "running",
  "allowed_commands": [
    "stop",
    "report_error"
  ]
}
```

Use an actuator ID from your own device list when testing.

- Illegal transitions return HTTP 409.
- Missing devices and sensors passed to these endpoints return HTTP 404.
- Invalid request bodies return HTTP 422.

Device list and zone-assignment responses also include `state` and `allowed_commands`. Sensors return null state and an empty command list.

Phase 10 can use these rules when adding command execution. The backend must still check the current state before executing a command.

## Overview from Phase 7

The Overview panel shows:

- Assigned sensor and actuator counts.
- All zones, including empty zones.
- Assigned devices and their latest saved readings.
- Tracking status and sampling intervals.
- Saved strategy and a calculated recommendation.

Select a location and click Refresh to load current data. The panel does not poll automatically.

```text
GET /api/locations/{location_id}/overview
```

Main response fields are `location`, `device_counts`, `zones`, `strategy_key`, and `last_recommendation`.

Unassigned devices are excluded. Devices without readings remain listed. A location without a saved strategy returns null strategy and recommendation fields.

The facade combines repositories and the existing automation service. Recommendations are calculated during the request, and no pump commands are sent.

## Automation from Phase 6

Each location can save a conservative or aggressive strategy.

- Conservative recommends irrigation below the lower moisture threshold.
- Aggressive recommends irrigation below the midpoint of the lower and upper thresholds.
- Equality with the policy threshold returns `wait`.
- Missing moisture sensors or readings return `wait` with a reason.

In Automation, select a location and strategy, click Save strategy, then Evaluate.

| Method | Path |
| --- | --- |
| GET | `/api/locations/{location_id}/automation` |
| PUT | `/api/locations/{location_id}/automation` |
| POST | `/api/locations/{location_id}/automation/evaluate` |

Evaluation uses the latest saved readings. It does not control actuator lifecycle or send physical commands.

## Sensors and sampling from Phase 5

- Simulation sensors generate readings.
- Vendor adapters translate stub data.
- MQTT adapters translate payloads without connecting to a broker.
- Readings are saved in `sensor_readings`.
- Enabled simulation sensors are sampled automatically.

Moisture uses `vwc` on a 0鈥? scale. Light uses `lux`.

On sensor cards:

1. Click Read now to save a simulated reading.
2. Set a sampling interval of at least 5 seconds.
3. Choose whether tracking is enabled.
4. Click Save settings.

Turning tracking off stops automatic sampling. Manual reads remain available for simulation sensors.

Sensor cards fetch the latest saved reading every five seconds.

| Method | Path |
| --- | --- |
| GET | `/api/sensors` |
| POST | `/api/sensors` |
| POST | `/api/sensors/{id}/read` |
| GET | `/api/sensors/{id}/readings?limit=20` |
| PATCH | `/api/devices/{id}/sampling` |

History limits range from 1 to 100.

Run one backend worker. Automatic sampling is disabled when `TEST_DATABASE_URL` is set. It can also be disabled with `SIMULATION_SAMPLER_ENABLED=false`.

## Devices and location configuration

Earlier features remain available:

- Create simulation or edge device kits.
- Create locations and zones.
- Edit zone thresholds and schedules.
- Assign or unassign devices.
- Delete zones while keeping at least one per location.
- Delete locations while retaining devices.

Moisture thresholds must satisfy `0 <= low < high <= 1`.

Device assignment updates both `location_id` and `zone_id`. Deleting a zone or location clears affected assignments.

Use Configuration to manage locations and zones. Use the device cards' zone selectors to assign devices.

## Backend tests

API tests use a separate database named `greenhouse_phase3_test`. The name is retained from earlier phases.

Create it once if it does not exist:

```powershell
docker compose -f compose.yml exec db createdb -U greenhouse greenhouse_phase3_test
```

Apply migrations to the test database:

```powershell
docker compose -f compose.yml exec -e DATABASE_URL=postgresql+psycopg2://greenhouse:greenhouse@db:5432/greenhouse_phase3_test backend alembic upgrade head
```

Run all tests:

```powershell
docker compose -f compose.yml exec -e TEST_DATABASE_URL=postgresql+psycopg2://greenhouse:greenhouse@db:5432/greenhouse_phase3_test backend python -m pytest -q
```

Run state domain tests:

```powershell
docker compose -f compose.yml exec backend python -m pytest tests/test_actuator_states.py -q
```

Run actuator state API tests:

```powershell
docker compose -f compose.yml exec -e TEST_DATABASE_URL=postgresql+psycopg2://greenhouse:greenhouse@db:5432/greenhouse_phase3_test backend python -m pytest tests/test_actuator_states_api.py -q
```

API tests roll back temporary data. Database API tests are skipped when `TEST_DATABASE_URL` is missing.

## Frontend check

```powershell
docker compose -f compose.yml exec frontend npm run build
```

This runs TypeScript checking and the production build.

## Verification performed

- Full backend suite: **164 passed, 1 warning**.
- State domain tests: **55 passed**.
- Actuator state API tests: **10 passed**.
- Frontend TypeScript checking and production build passed.
- Existing actuators had saved idle states.
- Illegal transitions returned HTTP 409 and preserved the database state.
- The running state survived a backend restart.
- Device cards showed running with only `stop` and `report_error`.
- The pump was restored to idle after the manual checks.
- Scalar displayed the GET state response fields.

The warning is a Starlette TestClient dependency deprecation warning. It did not fail the tests.

## Troubleshooting

Inspect logs:

```powershell
docker compose -f compose.yml logs backend db frontend
```

If the frontend shows an old page:

```powershell
docker compose -f compose.yml restart frontend
```

Then refresh the browser.

Click the Devices Refresh button after changing an actuator state through the API.

If a transition returns 409, read the current state and allowed commands. Choose a legal transition.

If Overview shows old data, click its Refresh button. If devices are missing, check their zone assignments.

If Docker cannot connect to its engine, start Docker Desktop and wait until it is running.

## Stop the application

```powershell
docker compose -f compose.yml down
```

This stops services and retains the database volume.

## Earlier phases

- [Phase 7 questions](phases/phase-07/questions.md)
- [Facade notes](docs/patterns/facade.md)
- [Phase 6 questions](phases/phase-06/questions.md)
- [Strategy notes](docs/patterns/strategy.md)
- [Phase 5 questions](phases/phase-05/questions.md)
- [Adapter notes](docs/patterns/adapter.md)
- [Phase 4 questions](phases/phase-04/questions.md)
- [Builder notes](docs/patterns/builder.md)
- [Phase 3 questions](phases/phase-03/questions.md)
- [Abstract Factory notes](docs/patterns/abstract-factory.md)
- [Phase 1 answers](questions.md)

## References and assistance

The teacher's example projects were used as references. They are separate from this implementation:

- [Phase 3 example](https://github.com/xamk-mire/DesignPatterns-Example-Project/tree/phase-3)
- [Phase 4 example](https://github.com/xamk-mire/DesignPatterns-Example-Project/tree/phase-4)

The Phase 1 foundation was compared with the course example, and some corrections were adapted from it.


# Phase 12 — API, WebSocket and schema hardening

This section describes the current implementation. Earlier phase sections
below are historical and may describe polling or adapter-only behavior
that Phase 12 has replaced.

## Start the simulation demo without MQTT

Run these commands in PowerShell from the project root:

```powershell
$env:MQTT_BROKER_URL = ""
docker compose -f compose.yml up -d --build
docker compose -f compose.yml exec backend alembic upgrade head
docker compose -f compose.yml exec backend python -m app.infrastructure.seed_demo
```

If the optional broker was previously started, stop it:

```powershell
docker compose -f compose.yml --profile mqtt stop mosquitto
```

Open:

- Dashboard: http://localhost:5173/dashboard
- Overview: http://localhost:5173/dashboard#overview
- REST documentation: http://localhost:8000/scalar
- Health: http://localhost:8000/health

Select **Phase 12 Demo** in Overview. The seed creates an assigned
simulation light sensor with a five-second sampling interval and tracking
enabled. Running the seed again preserves existing records and settings.

With `WS: connected`, readings update without clicking Read now or
refreshing the page. Simulation needs neither hardware nor a broker.

## Dashboard WebSocket

Dashboard endpoint: `ws://localhost:8000/api/ws`.

The frontend derives the WebSocket URL from `VITE_API_BASE_URL`, switching
HTTP to WS and HTTPS to WSS. REST clients share the API base URL defined
in `frontend/src/services/api.ts`. Feature routes use `/api`; `/health`
is the health-check endpoint.

Messages use this envelope:

```json
{
  "type": "reading.created",
  "payload": {
    "device_id": "UUID string",
    "location_id": "UUID string or null",
    "zone_id": "UUID string or null",
    "value": 500.0,
    "unit": "lux",
    "source": "simulation",
    "recorded_at": "ISO timestamp"
  }
}
```

The server also sends `actuator.state_changed` and `alert.created`.
Alert payloads include the persisted alert ID, assignment IDs, severity,
message, triggering `event_type`, status and creation timestamp.

The dashboard subscriber forwards events from the existing EventBus.
It does not duplicate reading ingestion, alert rules or command logic.
This is a dashboard channel; controllers use HTTP or MQTT instead.

Sensor cards apply reading messages directly. Sensor-history polling
stops while connected and resumes every five seconds when disconnected.
EventFeed uses live alert messages with the same polling fallback.
Initial loads and reconnections fetch current data.

Overview refreshes its REST snapshot after relevant location/zone events,
including readings and alerts. It does not use a periodic readings poll.

The header displays connected, connecting or down. The client reconnects
with bounded backoff. Tracking-disabled HTTP/MQTT readings are stored but
do not publish reading events.

## Device HTTP

Controllers use:

- `GET /api/devices/{id}/sampling`
- `POST /api/devices/{id}/readings`
- `PATCH /api/devices/{id}/sampling`

Example reading body:

```json
{"value": 500.0, "unit": "lux"}
```

POST calls the existing translator with `source="http"`, then
ReadingIngest. Unknown devices return 404 and are logged.

An HTTP controller reads its saved sampling settings and applies the
interval locally. Sampling PATCH updates those settings; the backend
does not poll the controller or push configuration to it.

## Optional MQTT

Start the optional broker and enable the subscriber:

```powershell
$env:MQTT_BROKER_URL = "mqtt://mosquitto:1883"
docker compose -f compose.yml --profile mqtt up -d mosquitto backend
```

The subscriber starts only when a broker URL is configured.
Normal simulation startup does not require the MQTT profile.

For a registered sensor with `default_config.protocol="mqtt"`:

- Publish readings to `greenhouse/devices/{id}/reading`.
- Use the same reading body as HTTP.
- The subscriber translates with `source="mqtt"` and calls ReadingIngest.
- Unknown devices are logged and dropped.
- Sampling PATCH publishes retained configuration to
  `greenhouse/devices/{id}/config` when the broker is configured.

Configuration payload:

```json
{"sampling_interval_seconds": 30, "tracking_enabled": true}
```

A controller should subscribe to its config topic and apply the retained
settings. HTTP controllers use GET sampling instead.

## Schema and verification

The hardening revision is `44afb0c34533`, following `d84312726da4`.
It adds indexes for command history and alert status/location/zone
queries ordered by creation time. Earlier migrations are preserved.

An empty PostgreSQL database was migrated to head successfully.
`alembic check` reported no new upgrade operations.

Verification results:

- Complete backend suite: **261 passed, 1 warning**.
- Frontend TypeScript check and production build passed.
- WebSocket connection and all three event types checked.
- Simulation readings and Overview updated without page refresh.
- Connected sensor-history polling was checked as stopped.
- Disconnect and reconnect behavior checked manually.
- HTTP reading storage and live display checked.
- A real MQTT reading was stored and returned by the API.
- A new MQTT subscriber received retained sampling configuration.
- Repeated demo seeding preserved existing records.

The warning is a Starlette TestClient dependency deprecation warning.

## Operational limits

Run one backend worker: the EventBus and WebSocket connections are
process-local. WebSocket delivery has no durable replay or outbox.
The connection manager has a bounded queue and removes failed clients;
REST snapshots recover current dashboard data after reconnection.

Course-mode WebSocket connections are accepted without authentication.
The local MQTT broker allows anonymous access and exposes its host port
on loopback. Authentication and deployment security require additional
work before public deployment.


## Reproducible HTTP and MQTT smoke checks

Run from the project root in PowerShell after starting the application
and applying migrations.

### Create dedicated smoke-test sensors

This creates two unassigned light sensors. Repeating the command preserves
existing records. It does not modify the simulation demo sensor.

```powershell
@'
from uuid import NAMESPACE_URL, uuid5
from sqlalchemy.dialects.postgresql import insert
from app.infrastructure.db import SessionLocal
from app.infrastructure.models import DeviceRow

with SessionLocal() as session:
    for protocol in ("http", "mqtt"):
        device_id = uuid5(
            NAMESPACE_URL, f"greenhouse/phase12/smoke/{protocol}"
        )
        session.execute(
            insert(DeviceRow).values(
                id=device_id,
                device_type="light_sensor",
                role="sensor",
                device_family="edge",
                display_name=f"Phase 12 {protocol.upper()} smoke",
                default_config={"protocol": protocol},
                sampling_interval_seconds=30,
                tracking_enabled=True,
            ).on_conflict_do_nothing(index_elements=["id"])
        )
        print(f"{protocol}: {device_id}")
    session.commit()
'@ | docker compose -f compose.yml exec -T backend python -
```

These are persistent demo records, not rollback-only test data.

### HTTP smoke check

```powershell
$api = "http://localhost:8000"
$sensors = Invoke-RestMethod "$api/api/sensors"
$httpSensor = @($sensors | Where-Object display_name -eq "Phase 12 HTTP smoke")
if ($httpSensor.Count -ne 1) { throw "Create the smoke sensors first." }
$httpId = $httpSensor[0].id

Invoke-RestMethod "$api/api/devices/$httpId/sampling"

$reading = Invoke-RestMethod `
    -Method Post `
    -Uri "$api/api/devices/$httpId/readings" `
    -ContentType "application/json" `
    -Body '{"value":1234.56,"unit":"lux"}'

if ($reading.source -ne "http") { throw "Unexpected source." }
if ($reading.value -ne 1234.56) { throw "Unexpected value." }
$reading

Invoke-RestMethod "$api/api/sensors/$httpId/readings?limit=1"
```

Expected: a saved reading with source `http`. With tracking enabled and
the dashboard connected, the sensor card updates without page refresh.

### MQTT smoke check

Enable the broker and recreate the backend with the configured URL:

```powershell
$env:MQTT_BROKER_URL = "mqtt://mosquitto:1883"
docker compose -f compose.yml --profile mqtt up -d mosquitto backend
```

Keep the dashboard open with `WS: connected`. In browser developer tools,
select the `/api/ws` connection in Network and inspect its messages.

Publish a reading from the backend container:

```powershell
@'
from uuid import NAMESPACE_URL, uuid5
from paho.mqtt.publish import single

device_id = uuid5(
    NAMESPACE_URL, "greenhouse/phase12/smoke/mqtt"
)
single(
    f"greenhouse/devices/{device_id}/reading",
    payload='{"value":2345.67,"unit":"lux"}',
    hostname="mosquitto",
    port=1883,
    qos=1,
    retain=False,
)
print(f"Published reading for {device_id}")
'@ | docker compose -f compose.yml exec -T backend python -
```

After allowing a few seconds for delivery, inspect the saved reading:

```powershell
$api = "http://localhost:8000"
$sensors = Invoke-RestMethod "$api/api/sensors"
$mqttSensor = @($sensors | Where-Object display_name -eq "Phase 12 MQTT smoke")
if ($mqttSensor.Count -ne 1) { throw "Create the smoke sensors first." }
$mqttId = $mqttSensor[0].id

$history = @(Invoke-RestMethod "$api/api/sensors/$mqttId/readings?limit=1")
if ($history.Count -eq 0) { throw "No MQTT reading received." }
if ($history[0].source -ne "mqtt") { throw "Unexpected source." }
if ($history[0].value -ne 2345.67) { throw "Unexpected value." }
$history
```

Expected: the saved row has source `mqtt`, and a `reading.created`
WebSocket message contains the same device ID and value when tracking
is enabled. These unassigned smoke sensors have null location and zone
IDs, so they do not appear in a location's Overview.

For a new payload, use a different value and update the assertion.
An old saved row alone does not prove a new delivery.

### Retained sampling configuration

For the dedicated MQTT smoke sensor:

```powershell
Invoke-RestMethod `
    -Method Patch `
    -Uri "$api/api/devices/$mqttId/sampling" `
    -ContentType "application/json" `
    -Body '{"sampling_interval_seconds":30,"tracking_enabled":true}'

docker compose -f compose.yml --profile mqtt exec -T mosquitto mosquitto_sub -h localhost -t "greenhouse/devices/$mqttId/config" -C 1 -W 10
```

Expected: the new subscriber immediately receives the saved interval and
tracking flag. The configuration is published with retain enabled.

Return to simulation-only operation:

```powershell
$env:MQTT_BROKER_URL = ""
docker compose -f compose.yml up -d backend
docker compose -f compose.yml --profile mqtt stop mosquitto
```

## Foreign-key deletion policies

Phase 12 preserves the existing foreign-key policies.

| Reference | On parent deletion |
| --- | --- |
| Zone → location | CASCADE |
| Device → location or zone | SET NULL |
| Sensor reading → device | CASCADE |
| Automation settings → location | CASCADE |
| Actuator state → device | CASCADE |
| Actuator execution log → device | CASCADE |
| Command log → device | NO ACTION: referenced devices cannot be deleted while command records remain |
| Alert → device, location or zone | SET NULL: retain the alert history |

The existing device/time readings index supports recent-reading queries.
The new hardening migration adds command creation-time and alert
status/location/zone plus creation-time indexes.