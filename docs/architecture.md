# Architecture

## High-level design

```mermaid
flowchart LR
  FPGA[FPGA on USB serial] -->|221-byte packets, 13/s| Ingest
  Sim[Simulator or recorded file] --> Ingest
  subgraph Ingest process
    Ingest[Reader thread] --> Queue --> Writer
  end
  Writer --> DB[(SQLite, WAL)]
  subgraph API process
    Worker[Inference worker, 1/s] --> Detector[Detector: S1 bundle or built-in]
    API[FastAPI]
  end
  DB --> Worker --> DB
  DB --> API -->|JSON, CSV| Web[TypeScript dashboard]
```

| Choice | Reason |
|---|---|
| Ingest is its own process | Restarting the API or a slow request never loses packets |
| Reader thread and queue | A slow disk write cannot overflow the serial port |
| SQLite in WAL mode | One writer and many readers, one file to copy after a campaign |
| Inference in a worker, not in requests | The verdict does not depend on who has the dashboard open |
| Polling, not WebSockets | 2 requests/s on localhost is cheap and recovers by itself |
| API serves the built frontend | The demo is one address and works offline |

Run exactly one API process. Each one has an inference worker, so two would
record every alert twice. `host.api` takes care of this.

The API has no login and listens on 127.0.0.1 only. Add authentication before
making it reachable from other computers.

## Low-level design: backend

Dependencies point inwards only.

```
api, host  ->  application  ->  domain
                    ^
infrastructure -----'   (implements application/ports.py)
container.py wires everything together
```

| Layer | Contains | Knows about |
|---|---|---|
| `domain/` | ICD constants, packet codec, stream parser, state machine, entities | Nothing else |
| `application/` | Use cases: sessions, ingest, inference, monitoring; the ports | `domain` |
| `infrastructure/` | SQLite, serial port, model adapters, simulator | `domain`, ports |
| `api/` | Routes, HTTP schemas, unit conversion, error mapping | `application` |
| `host/` | Command line tools with the names the handbook uses | everything |

How the principles show up:

- **Single responsibility.** `StreamParser` finds packets, `SequenceTracker` counts
  losses, `PacketReader` owns the port, `_IngestRun` applies the flag rules.
- **Open/closed.** A new model or packet source is a new class; use cases stay as they are.
- **Liskov and interface segregation.** Ports are small `Protocol`s. Tests swap in a
  scripted source and a fake clock without mocks.
- **Dependency inversion.** Only `container.py` names concrete classes.

| Pattern | Where |
|---|---|
| Strategy | `AnomalyDetector`: `BundleDetector` or `BaselineDeviationDetector` |
| Adapter | `BundleDetector`, `SerialSource` |
| Decorator | `CapturingSource` saves raw bytes around any source |
| Repository | `persistence/repositories.py` |
| Observer | `TransitionListener`: `AlertRecorder` turns state changes into alerts |
| State machine | `HysteresisMachine` |

### Rules that are easy to break

- Raw integers are stored unchanged. Units are applied in `api/schemas.py` only.
- SAT, OVR and TEST windows never reach a detector. TEST packets are refused
  outside sessions of kind `test`.
- `TS_MS` returns to 0 when BTN0 is pressed. Live charts handle this. Within a
  whole-session view or a label, times are ambiguous after a reset: the session's
  "Device resets" count shows it, and such a session should be recorded again.
- Schema changes are new functions appended to `MIGRATIONS`. Never edit an old one.

### State timing (IT-6)

One evaluation per second. Watch after 3 abnormal in a row, Alarm after 6,
Normal after 8 clean ones. Limits: 10 s to react, 20 s to return.

### When there is no verdict

The dashboard never shows an old verdict as current:

| Shown | Meaning |
|---|---|
| Unknown | The browser has had no answer from the API for 3 s |
| Link lost | No valid packet for 2 s |
| No verdict | Packets arrive, but the model failed 3 times in a row |
| Commissioning | A baseline is being recorded; the machine is taken as healthy and not judged |
| Not commissioned | This machine has no baseline yet |

## Low-level design: frontend

| Folder | Contains |
|---|---|
| `src/api/` | Generated types, the one network module, one hook per endpoint |
| `src/components/` | Charts and controls that know nothing about pages |
| `src/features/` | One folder per page |
| `src/lib/` | Pure functions: formatting and colour ramp |
| `src/styles/` | Design tokens |

API types are generated from the backend's OpenAPI description (`make types`). A
changed field therefore fails the build instead of the demo; CI checks both files.
Interactive API documentation is at `/api/docs`.
