# EdgeSentinel host software

Records feature packets from the EdgeSentinel FPGA (ICD v1.0), judges machine
health live, and shows it on a dashboard.

- `backend/`: Python 3.11+, FastAPI, SQLite
- `frontend/`: TypeScript, React, Vite
- `docs/`: [architecture](docs/architecture.md), [adding the ML model](docs/ml-integration.md),
  [decisions](docs/decisions.md)

## Start

You need Python 3.11 or newer and Node 22 or newer.

```sh
make setup
make build
make api      # terminal 1
make demo     # terminal 2: simulated FPGA, no hardware needed
```

Open http://127.0.0.1:8000. The demo records sample sessions first (about 30 s),
then streams live; the simulated machine develops an imbalance after one minute.

The handbook uses port 5000, but on a Mac AirPlay Receiver holds that port and
answers "access denied". To use another port, set `EDGESENTINEL_PORT` in
`backend/.env`; for `make web`, also set `EDGESENTINEL_API=http://127.0.0.1:<port>`.
The demo's data goes into `backend/data/edgesentinel.db`; set `EDGESENTINEL_DB_PATH` to keep
real recordings apart.

For frontend work, run `make web` next to `make api` and open http://127.0.0.1:5173.

On Windows without `make`, run the commands from the `Makefile`, with
`.venv\Scripts\python` in place of `.venv/bin/python`.

## Record from the board

1. Create a session on the History page. It shows the command to run.
2. In `backend/`, with the environment active:

```sh
python -m host.ingest --port /dev/cu.usbserial-XXXX1 --session-id 1
```

The UART is usually the second port of the FT2232H. Ingest reconnects by itself
after an unplug and ends when you stop the session.

| Tool | Use |
|---|---|
| `host.ingest` | Record from `--port` or `--file`; `--capture x.bin` also keeps raw bytes |
| `host.replay_serial` | Act as the FPGA on a serial port (`socat` or com0com) |
| `host.check_test_mode` | IT-1: bit-exact check against `fpga/vectors` |
| `host.demo` | Sample sessions and a live simulated stream |

## Test

`make test` runs linting, type checks and tests on both sides. The comparison with the
golden vectors is skipped until `fpga/vectors/` from repository package v1.2 is
present next to `backend/`.
# Edge-Sentinel
