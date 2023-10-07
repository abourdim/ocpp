# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# 📖 User Guide — v3.0

## CSMS Simulator (Central System)

The CSMS is the brain of the charging network. It handles authentication, transaction management, and sends commands to charge points.

### Features
- **Multi-CP support**: Multiple stations connect simultaneously
- **Authorization**: ID tag database with Accepted/Blocked/Expired/Invalid states
- **Transactions**: Start/stop tracking with meter values and timestamps
- **CDRs**: Charge Detail Records generated on every StopTransaction — energy, duration, cost data
- **Charging Profiles**: Push TxDefaultProfile, TxProfile, ChargePointMaxProfile with schedule periods
- **Reservations**: Reserve connectors for specific tags with expiry times
- **Local Auth Lists**: Push tag lists (Full/Differential) so stations can authorize offline
- **Firmware/Diagnostics**: Trigger firmware updates and diagnostic uploads
- **Remote Commands**: RemoteStart, RemoteStop, Reset (Soft/Hard), UnlockConnector, TriggerMessage
- **Configuration**: Get/Change any OCPP configuration key

### UI (http://localhost:9001)
8-tab dashboard: Overview (stats + CP cards), Commands, Profiles, Reservations, Auth & Local List, Firmware & Diag, CDRs, Logs. All operations have dedicated forms. WebSocket live updates on port 9002.

### Key Endpoints
| Endpoint | Method | Purpose |
|----------|--------|---------|
| /api/state | GET | All CPs, connectors, transactions |
| /api/remote-start | POST | Start charging remotely |
| /api/remote-stop | POST | Stop charging remotely |
| /api/set-profile | POST | Push charging profile |
| /api/clear-profile | POST | Remove profile |
| /api/composite-schedule | POST | Get effective schedule |
| /api/reserve | POST | Reserve connector |
| /api/cancel-reservation | POST | Cancel reservation |
| /api/send-local-list | POST | Push local auth list |
| /api/update-firmware | POST | Trigger firmware update |
| /api/get-diagnostics | POST | Request diagnostics upload |
| /api/cdrs | GET | All charge detail records |
| /api/meter-history | GET | Meter value history per CP |
| /api/add-tag | POST | Add/modify auth tag |
| /api/logs | GET | OCPP message log |

---

## Station Simulator (Charge Point)

The Station is an OCPP 1.6J client that connects to the CSMS and manages physical connectors.

### Features
- **2 Connectors**: Independent state machines (Available → Preparing → Charging → Finishing)
- **Auto-Reconnect**: Exponential backoff (1s → 60s max) with offline message queue
- **EV Bridge**: Reads real SoC from EV Simulator for accurate MeterValues
- **Composite Schedules**: Enforces power limits from stacked charging profiles
- **Offline Queue**: Queues StartTransaction, StopTransaction, MeterValues when disconnected; replays on reconnect
- **Fault Injection**: 5 fault types → sets connector to Faulted, sends StatusNotification with error code
- **Reservations**: Handles ReserveNow/CancelReservation, enforces reserved tag on StartTransaction
- **Local Auth**: Caches SendLocalList for offline authorization
- **Firmware**: Simulates download/install cycle with status notifications
- **Diagnostics**: Simulates upload with status notifications

### UI (http://localhost:8080)
Two-column layout: connectors + info grid on left, controls on right. Fault injection panel with 5 faults + clear. Live connector status with meter readings during charging. WebSocket updates on port 8083.

### Key Endpoints
| Endpoint | Method | Purpose |
|----------|--------|---------|
| /api/state | GET | CP ID, connection, connectors, faults, queue size |
| /api/connect | POST | Connect to CSMS |
| /api/disconnect | POST | Disconnect |
| /api/start | POST | Start transaction {connectorId, idTag} |
| /api/stop | POST | Stop transaction {connectorId} |
| /api/fault | POST | Inject/clear fault |
| /api/logs | GET | Message log |

---

## EV Simulator

The EV simulates a real electric vehicle with battery physics and optional bridge to the Station.

### Features
- **7 Built-in Presets**: tesla_model3_lr (75kWh/250kW), nissan_leaf_40 (40kWh/50kW), bmw_ix3 (74kWh/150kW), vw_id4 (77kWh/135kW), renault_zoe (52kWh/50kW), hyundai_ioniq5 (72.6kWh/220kW), byd_atto3 (60.5kWh/88kW)
- **Custom Presets**: Add any vehicle via API with name, capacity, maxAc, maxDc, voltage
- **Battery Physics**: DC taper curve (full power to 80% SoC, then linear taper to target), voltage/current simulation, thermal model
- **Thermal Model**: Temperature rises during charging, affects max accept power at extremes
- **Health Degradation**: Battery health decreases slightly over charge cycles
- **Station Bridge**: Plug-in auto-sends StartTransaction to Station, unplug auto-sends StopTransaction. Station reads real SoC for MeterValues.
- **Fault Injection**: cable_fault, over_temp, comm_loss, bms_error — stops charging, reports to Station

### UI (http://localhost:8081)
Battery visualization with fill level, SoC %, power bar. Stats grid (power kW, temp °C, health %). Detailed info: voltage, current, max accept, energy stored, session energy, capacity. Controls: plug AC/DC, presets dropdown, SoC/target sliders, bridge toggle, fault injection. WebSocket updates on port 8084.

### Key Endpoints
| Endpoint | Method | Purpose |
|----------|--------|---------|
| /api/state | GET | Battery state, charging, bridge, faults |
| /api/plug-in | POST | Plug in {type: "AC"|"DC"} |
| /api/unplug | POST | Unplug (auto-stop if bridge) |
| /api/set-preset | POST | Switch vehicle model |
| /api/set-soc | POST | Set starting SoC % |
| /api/set-target | POST | Set target SoC % |
| /api/add-custom-preset | POST | Add custom vehicle |
| /api/fault | POST | Inject/clear fault |
| /api/bridge | POST | Enable/disable bridge |

---

## Charge Lab (Educational App)

Interactive single-file HTML app for learning OCPP and EV charging protocols.

### Sections
- **Dashboard**: Progress tracking, quick links, welcome
- **Demos**: Step-through OCPP message flows (1.6 and 2.0.1) with payload inspection
- **Connector States**: Interactive state machine with transition details
- **Reference**: OCPP message catalog with field descriptions
- **FAQ**: Searchable, filtered by topic
- **Glossary**: EV/OCPP term definitions
- **Quiz**: Randomized multiple-choice with spaced review
- **Learning Tracks**: Guided paths (Beginner → Advanced → Expert)
- **Diagrams**: State machines, security profiles, topology
- **Composer**: Build OCPP messages, format JSON, send to real CSMS
- **Live OCPP**: WebSocket viewer for real-time CSMS messages
- **Bookmarks**: Save any item for quick access
- **Badges**: Achievement system based on progress

### i18n
English, French (Français), Arabic (العربية) with RTL support.

### Accessibility
ARIA labels on navigation, search, language selector, editor. Role attributes on nav, main, tabs.

---

## Launchers

### Web Launcher (http://localhost:7000)
Browser dashboard with WebSocket live updates (port 7001). Start/stop/restart individual sims or all. Log viewer with streaming. Install dependencies button. Optional auth token via `AUTH_TOKEN` env var.

### CLI Launcher (launch.sh)
18-option interactive menu: system check, install, start/stop sims, open UIs, view logs, smoke test, protocol captures, docs. Platform detection (Linux/macOS/WSL/MSYS2/Git Bash). `--version` flag.

### PowerShell Launcher (launch.ps1)
Windows-native: `-Web`, `-All`, `-CSMS`, `-Station`, `-EV`, `-Captures`, `-Version`, `-Install`, `-Help`.

### Docker Compose
`docker compose up -d` starts CSMS → Station → EV with healthchecks and auto-connect. Environment variables in `docker-compose.yml`.

---

## Protocol Stack

Library for generating Wireshark-compatible EV charging protocol captures.

### Modules
- **slac.py** (342 lines): HomePlug AV SLAC handshake with CM_SET_KEY
- **iso15118.py** (757 lines): ISO 15118-2 V2GTP — SDP discovery, TLS 1.2, AC/DC sessions, Plug & Charge, error scenarios (cable, EVSE shutdown, auth failure)
- **din70121.py** (325 lines): DIN 70121 DC protocol — 12 message types, pre-ISO CCS
- **iec61851.py** (346 lines): IEC 61851-1 pilot signal states A-F, PWM duty cycles
- **frames.py** (269 lines): Ethernet, IPv4/IPv6, TCP, UDP, HomePlug, SDP, TLS frame builders

### Captures (684 frames)
11 pcap files + 2 CSV files. Regenerate with `python3 -m protocol_common.generate_captures`.

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
