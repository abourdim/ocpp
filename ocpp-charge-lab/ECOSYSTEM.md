# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# 🔌 OCPP Ecosystem v3.0 — Full Guide

## Components

| Component | Ports | Description |
|-----------|-------|-------------|
| CSMS Simulator | :9000 (OCPP WS) · :9001 (HTTP/UI) · :9002 (UI WS) | OCPP 1.6J server — auth, transactions, CDRs, charging profiles, reservations, local auth lists, firmware/diagnostics, multi-CP |
| Station Simulator | :8080 (HTTP/UI) · :8083 (UI WS) | OCPP 1.6J client — auto-reconnect with backoff, EV bridge, composite schedules, offline queue, fault injection, 2 connectors |
| EV Simulator | :8081 (HTTP/UI) · :8084 (UI WS) | Battery physics — 7 presets + custom, DC taper curve, thermal model, Station bridge auto-triggers transactions |
| Protocol Stack | library | SLAC (CM_SET_KEY), ISO 15118-2 (SDP, TLS, errors), DIN 70121, IEC 61851-1 — 2,270 lines |
| Captures | files | 11 pcap + 2 CSV — 684 frames, Wireshark-compatible |
| Web Launcher | :7000 (HTTP) · :7001 (WS) | Dashboard — WebSocket live status, log streaming, install, auth |
| CLI Launcher | terminal | 18-option menu — 837 lines |
| PowerShell Launcher | terminal | Windows-native launcher with flags |
| Charge Lab v8.2 | file:// | Educational app — 5,254 lines, OCPP demos, live viewer, composer, EN/FR/AR |

## Quick Start

```bash
# Option A: Web Dashboard (recommended)
python3 web-launcher.py      # → http://localhost:7000

# Option B: CLI
bash launch.sh

# Option C: PowerShell (Windows)
.\launch.ps1 -Web

# Option D: Docker
docker compose up -d

# Option E: Manual
pip install aiohttp websockets
python3 csms-sim/app.py &
python3 station-sim/app.py &
python3 ev-sim/app.py &
```

## Architecture

```
┌─────────┐   Bridge HTTP   ┌───────────┐  OCPP 1.6J WS  ┌──────────┐
│  EV Sim │◄──────────────►│Station Sim │◄──────────────►│ CSMS Sim │
│  :8081  │                 │   :8080    │                 │  :9001   │
└─────────┘                 └────────────┘                 └──────────┘
```

The EV Simulator bridges to the Station via HTTP: plug-in auto-triggers StartTransaction, unplug auto-triggers StopTransaction. The Station sends real SoC-based MeterValues to the CSMS. The CSMS pushes charging profiles, reservations, local auth lists, and firmware updates back to the Station.

## v3.0 Features

### Simulator Features

**EV↔Station Bridge**: Plug-in on the EV triggers a StartTransaction on the Station. Real battery SoC feeds into MeterValues. Unplug auto-stops and generates a CDR on the CSMS.

**Charging Profiles**: CSMS pushes TxDefaultProfile, TxProfile, or ChargePointMaxProfile. Station enforces power limits from composite schedule.

**Reservations**: CSMS sends ReserveNow → Station marks connector Reserved. CancelReservation clears it. Reserved tags get priority.

**Local Auth**: CSMS pushes SendLocalListRequest (Full/Differential). Station caches tags for offline auth when CSMS is unreachable.

**Firmware/Diagnostics**: CSMS triggers UpdateFirmware or GetDiagnostics. Station simulates download/upload with status notifications.

**Fault Injection**: Station faults (ground_fault, over_current, ev_communication, power_meter, reader_failure). EV faults (cable_fault, over_temp, comm_loss, bms_error). Both block charging and report via StatusNotification.

**Auto-Reconnect**: Station uses exponential backoff (1s → 60s) with persistent offline queue (survives restart via JSON). Queued messages replay on reconnect.

**CDRs & Billing**: CSMS generates Charge Detail Records on StopTransaction with energy, timestamps, idTag, stop reason, cost, and currency. Configurable tariff (€/kWh) via API and UI. CSV export from dashboard. CDRs + auth tags persist across restarts.

**Speed Control**: EV simulation speed adjustable 1x–50x via UI slider or API. Default 5x.

**CORS & Health**: All 3 services include CORS middleware (cross-origin Charge Lab integration) and `/health` endpoints with Docker healthchecks.

**Graceful Shutdown**: All 3 services handle SIGTERM/SIGINT — clean WebSocket disconnect, queue flush, state save.

**OCPP Validation**: CSMS validates required fields on 6 message types. Unknown actions → NotImplemented. Missing fields → FormationViolation.

**Connector Types**: Configurable via CONNECTOR_TYPE env var (CCS2/Type2, CHAdeMO/Type1, etc.). Exposed in Station OCPP config keys.

### UI Features

**CSMS Dashboard**: 10 tabs — Overview (6 aggregate stat panels: CPs, active tx, CDRs, total energy, revenue, avg session), Commands, Profiles, Reservations, Auth, Firmware, CDRs (tariff config + CSV export), Meter History, OCPP Messages (real-time structured viewer), System Logs.

**Station UI**: Multi-measurand connector cards (energy, power, voltage, current, SoC, temperature), reservation panel (auto-hides when empty), heartbeat + registered status, connector type display, info grid.

**EV UI**: Live charge curve (SVG dual-line SoC + Power), temperature display (color-coded), battery health %, range estimation (km), session cost estimate, DC taper badge ("📉 DC Tapering" at ≥80% SoC), session history, speed slider.

**All UIs**: Mobile-responsive (2 breakpoints per UI), emoji favicons, input sanitization, dark theme.

**Charge Lab**: PWA (installable offline via service worker), dark/light quick toggle (🌙/☀️), 9 themes, onboarding tour, 5,300+ lines.

### Protocol Stack

| Module | Lines | What |
|--------|-------|------|
| slac.py | 342 | HomePlug AV: PARM, SOUND×10, ATTEN, MATCH + CM_SET_KEY |
| iso15118.py | 757 | V2GTP + ISO 15118-2: SDP discovery, TLS 1.2, AC/DC/PnC, error scenarios |
| din70121.py | 325 | DIN 70121 DC: 12 message types, pre-ISO CCS protocol |
| iec61851.py | 346 | Pilot states A-F, PWM, EV+EVSE sides, DC HLC |
| frames.py | 269 | Ethernet, IPv4/IPv6, TCP, UDP, HomePlug, SDP, TLS builders |
| pcap_writer.py | 61 | Wireshark pcap format writer |
| generate_captures.py | 167 | Generates all 13 captures |

### Captures (13 files, 684 frames)

| File | Frames | Content |
|------|--------|---------|
| slac_handshake.pcap | 21 | Full SLAC with CM_SET_KEY |
| iso15118_dc_session.pcap | 131 | Extended DC: 50 CurrentDemand with SoC taper |
| iso15118_ac_session.pcap | 31 | AC session with SDP |
| iso15118_pnc_session.pcap | 41 | DC + TLS 1.2 + Plug & Charge |
| iso15118_error_cable.pcap | 23 | Cable check isolation fault |
| iso15118_error_shutdown.pcap | 53 | EVSE emergency shutdown |
| iso15118_error_auth.pcap | 19 | Authorization FAILED |
| din70121_dc_session.pcap | 100 | DIN 70121: 30 demand loops |
| din70121_error_cable.pcap | 16 | DIN cable check fault |
| full_dc_session.pcap | 101 | SLAC + DIN 70121 combined |
| full_iso_dc_session.pcap | 112 | SLAC + ISO 15118-2 combined |
| iec61851_ac_pilot.csv | 17 | AC pilot waveform |
| iec61851_dc_hlc_pilot.csv | 19 | DC HLC pilot |

## Tests

**Smoke Test** (9 steps): Boot → Auth → Start → Charging → MeterValues → CSMS meters → Stop → CDR → Profile enforcement.

**Integration Test** (11 tests): Connectivity, concurrent connectors, MeterValues, profiles, reservations, local auth, firmware/diagnostics, faults, EV bridge, remote start/stop, CDR verification.

```bash
python3 tests/smoke_test.py           # Quick validation
python3 tests/multi_cp_test.py        # Full integration
```

## Documentation

| File | Content |
|------|---------|
| API.md | 315 lines — every endpoint with curl examples |
| CONTRIBUTING.md | 114 lines — project structure, code style, PR checklist |
| README.md / README.html | Project overview |
| INSTALL.md | Installation guide |
| HOW-TO.md | Common workflows |
| USER-GUIDE.md | Feature reference |

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
