# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# ⚡ OCPP Ecosystem v3.0

![Version](https://img.shields.io/badge/version-3.0.0-blue)
![Python](https://img.shields.io/badge/python-3.9+-green)
![OCPP](https://img.shields.io/badge/OCPP-1.6J-orange)
![License](https://img.shields.io/badge/license-MIT-brightgreen)
![Tests](https://img.shields.io/badge/tests-23%20pass-success)

A complete, production-quality OCPP 1.6J simulation ecosystem for learning, testing, and development. Includes a CSMS, Charging Station, and EV Battery simulator — all with real-time web UIs — plus a protocol capture stack, interactive learning app, and full Docker support.

## Quick Start

```bash
# Clone
git clone https://github.com/your-username/ocpp-ecosystem.git
cd ocpp-ecosystem

# Install
pip install -r requirements.txt

# Start everything
make start
# or: python3 web-launcher.py → http://localhost:7000

# Run tests
make test
```

### Docker

```bash
docker compose up -d                          # 1 station
docker compose --profile multi up -d          # 2 stations (CS001 + CS002)
```

| Service | Port | UI |
|---------|------|----|
| CSMS Simulator | :9000 (WS) :9001 (HTTP) | [localhost:9001](http://localhost:9001) |
| Station Simulator | :8080 (HTTP) | [localhost:8080](http://localhost:8080) |
| EV Simulator | :8081 (HTTP) | [localhost:8081](http://localhost:8081) |
| Charge Lab | — | Open `ocpp-charge-lab/index.html` |
| Web Launcher | :7000 | [localhost:7000](http://localhost:7000) |

## Architecture

```
┌─────────────┐     OCPP 1.6J (WS)     ┌──────────────────┐     HTTP Bridge     ┌──────────────┐
│  CSMS Sim   │◄──────────────────────► │  Station Sim     │◄──────────────────► │  EV Sim      │
│  :9001 UI   │   BootNotification      │  :8080 UI        │   Plug/Unplug       │  :8081 UI    │
│  10 tabs    │   StartTransaction      │  Multi-measurand │   SoC/Power         │  Charge curve│
│  Billing    │   MeterValues           │  Offline queue   │   Thermal model     │  DC taper    │
│  OCPP viewer│   StopTransaction       │  Fault injection │   Bridge triggers   │  7+ presets  │
└─────────────┘                         └──────────────────┘                     └──────────────┘
       │
       ▼
┌─────────────────────────────────────────────────────────────────┐
│  Charge Lab (5,345 lines) — Interactive OCPP learning app      │
│  Demos · Composer · Live Viewer · Quiz · EN/FR/AR · PWA        │
└─────────────────────────────────────────────────────────────────┘
```

## Features

### CSMS Simulator (520 lines)
- **10-tab dashboard**: Overview (6 aggregate stats), Commands, Profiles, Reservations, Auth Tags, Firmware, CDRs, Meter History, OCPP Messages, System Logs
- **Billing**: configurable tariff (rate + currency), cost in CDRs, CSV export
- **OCPP message viewer**: real-time structured log (Call/CallResult/CallError with direction, CP ID, action)
- **Persistence**: CDRs + auth tags survive restarts (JSON)
- **Validation**: required fields on 6 message types, CallError for unknown/malformed

### Station Simulator (618 lines)
- **Multi-measurand connectors**: energy, power, voltage, current, SoC, temperature — all live in UI
- **OCPP features**: auto-reconnect (exponential backoff), composite charging schedules, local auth list, reservations, firmware/diagnostics
- **Offline queue**: persistent (survives restart), auto-flush on reconnect
- **Fault injection**: 5 fault types (ground, overcurrent, EV comm, power meter, reader)
- **Connector types**: configurable via `CONNECTOR_TYPE` env var, exposed in OCPP config

### EV Simulator (336 lines)
- **Battery physics**: DC taper curve, thermal model, degradation tracking
- **Live charge curve**: SVG dual-line chart (SoC + Power over time)
- **7+ presets**: Tesla Model 3, Nissan Leaf, BMW iX3, VW ID.4, Renault Zoe, Hyundai Ioniq 5, BYD Atto 3 + custom
- **Speed control**: 1x–50x simulation speed via UI slider or API
- **Display**: temperature (color-coded), health %, range estimation (km), session cost, DC taper badge

### Charge Lab (5,345 lines)
- **Interactive learning**: step-through OCPP demos (1.6 + 2.0.1), message composer, live OCPP viewer
- **Gamification**: progress tracking, badges, bookmarks, 60+ quiz questions
- **PWA**: installable offline (service worker + manifest)
- **Multilingual**: English, French, Arabic
- **Themes**: 9 themes + dark/light quick toggle

### Protocol Stack (2,270 lines)
- **SLAC** (342 lines): HomePlug AV PARM, SOUND×10, ATTEN, MATCH + CM_SET_KEY
- **ISO 15118-2** (757 lines): V2GTP + SDP discovery, TLS 1.2, AC/DC/PnC, error scenarios
- **DIN 70121** (325 lines): Pre-ISO CCS DC protocol, 12 message types
- **IEC 61851** (346 lines): Pilot states A–F, PWM, EV+EVSE sides, DC HLC
- **Output**: 13 pcap/csv captures, 684 frames, Wireshark-compatible

### Web Launcher
- **Environment config panel**: CP_ID, NUM_CONNECTORS, CONNECTOR_TYPE, TARIFF, SPEED_FACTOR, HEARTBEAT_INTERVAL
- **Live dashboard**: sim status cards, port indicators, WebSocket real-time updates
- **One-click**: Start All, Stop All, Smoke Test, Generate Captures, Install Deps

## API Reference

47 endpoints across 4 services. Full documentation in [API.md](API.md).

Key endpoints:
```bash
# Health (all services)
curl http://localhost:9001/health

# Start/stop transactions
curl -X POST http://localhost:9001/api/remote-start -d '{"cpId":"CS001","connectorId":1,"idTag":"TAG001"}'
curl -X POST http://localhost:9001/api/remote-stop -d '{"cpId":"CS001","transactionId":1}'

# Billing
curl http://localhost:9001/api/tariff
curl -X POST http://localhost:9001/api/set-tariff -d '{"rate":0.35,"currency":"USD"}'
curl http://localhost:9001/api/cdrs

# EV control
curl -X POST http://localhost:8081/api/set-soc -d '{"soc":20}'
curl -X POST http://localhost:8081/api/set-speed -d '{"speed":20}'
curl -X POST http://localhost:8081/api/plug -d '{"type":"dc"}'
```

## Project Structure

```
ocpp-ecosystem/
├── csms-sim/              CSMS Simulator (OCPP 1.6J server)
│   ├── app.py             520 lines — multi-CP, billing, validation
│   ├── static/index.html  501 lines — 10-tab dashboard UI
│   └── Dockerfile
├── station-sim/           Station Simulator (OCPP 1.6J client)
│   ├── app.py             618 lines — full OCPP client
│   ├── static/index.html  200 lines — multi-measurand UI
│   └── Dockerfile
├── ev-sim/                EV Battery Simulator
│   ├── app.py             336 lines — physics engine
│   ├── static/index.html  352 lines — charge curve UI
│   └── Dockerfile
├── protocol_common/       Protocol capture stack (2,270 lines)
├── ocpp-common/           Shared models, enums, messages
├── ocpp-charge-lab/       Interactive learning app (5,345 lines)
├── tests/                 Smoke (12 steps) + integration (11 tests)
├── captures/              Generated pcap/csv files
├── web-launcher.py        Web launcher backend (320 lines)
├── launcher.html          Web launcher UI (646 lines)
├── launch.sh / launch.ps1 CLI launchers
├── docker-compose.yml     Multi-service + multi-station profiles
├── Makefile               13 targets
├── API.md                 47 endpoints documented
├── CHANGELOG.md           9 versions documented
├── CONTRIBUTING.md        Code style, PR checklist, architecture
├── LICENSE                MIT
└── VERSION                3.0.0
```

## Make Targets

```bash
make help       # Show all targets
make install    # Install Python dependencies
make test       # Run smoke + integration tests
make lint       # Syntax check Python + HTML
make start      # Start all sims in background
make stop       # Stop all sims
make web        # Start web launcher
make docker     # Docker Compose up
make captures   # Regenerate protocol captures
make package    # Build distribution zip
make bump V=x.y # Bump version
make clean      # Remove caches, logs
```

## Environment Variables

| Variable | Default | Service | Description |
|----------|---------|---------|-------------|
| `CP_ID` | CS001 | Station | Charge point identity |
| `NUM_CONNECTORS` | 2 | Station | Number of connectors |
| `CONNECTOR_TYPE` | CCS2/Type2 | Station | Connector type label |
| `CSMS_URL` | ws://localhost:9000/ocpp | Station | CSMS WebSocket URL |
| `TARIFF_PER_KWH` | 0.30 | CSMS | Billing rate per kWh |
| `TARIFF_CURRENCY` | EUR | CSMS | Billing currency |
| `SPEED_FACTOR` | 5 | EV | Simulation speed (1x–50x) |
| `HEARTBEAT_INTERVAL` | 60 | CSMS | Heartbeat interval (seconds) |
| `METER_INTERVAL` | 30 | Station | MeterValues interval (seconds) |
| `AUTO_CONNECT` | true | Station | Auto-connect to CSMS on startup |

## Requirements

- Python 3.9+
- `aiohttp`, `websockets` (see `requirements.txt`)
- Docker (optional, for containerized deployment)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for code style, architecture, and PR checklist.

```bash
make lint    # Check before committing
make test    # Verify nothing broke
```

## License

MIT — see [LICENSE](LICENSE)

---

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
