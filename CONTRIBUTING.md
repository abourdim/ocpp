# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# Contributing to OCPP Ecosystem

## Project Structure

```
ecosystem/
├── csms-sim/          CSMS Simulator (OCPP 1.6J server)
│   ├── app.py         Main application
│   └── static/        Web UI
├── station-sim/       Station Simulator (OCPP 1.6J client)
│   ├── app.py
│   └── static/
├── ev-sim/            EV Battery Simulator
│   ├── app.py
│   └── static/
├── protocol_common/   Protocol stack library
│   ├── frames.py      Ethernet/IP/TCP/UDP frame builders
│   ├── slac.py        SLAC (HomePlug AV) engine
│   ├── iso15118.py    ISO 15118-2 session engine
│   ├── din70121.py    DIN 70121 DC engine
│   ├── iec61851.py    IEC 61851-1 pilot signal
│   ├── pcap_writer.py PCAP file writer
│   └── generate_captures.py  Capture file generator
├── ocpp-common/       Shared OCPP models/enums
├── ocpp-charge-lab/   Charge Lab learning app
├── captures/          Generated pcap/csv files
├── tests/             Integration tests
├── web-launcher.py    Web-based launcher
├── launcher.html      Web launcher frontend
├── launch.sh          CLI launcher (bash)
├── launch.ps1         CLI launcher (PowerShell)
└── VERSION            Current version
```

## Code Style

All Python files follow these conventions:

- Every file starts with `# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ`
- Python 3.8+ compatibility (no walrus operators in core code)
- Type hints encouraged but not required
- `asyncio` + `aiohttp` for HTTP servers
- `websockets` for WebSocket servers
- Logging via `logging` stdlib, not print
- Max line length: 120 chars (relaxed)
- Imports grouped: stdlib → third-party → local

## Running Tests

```bash
# Via Makefile (recommended)
make test          # Smoke + integration
make lint          # Syntax check all Python + HTML

# Or directly
python3 tests/smoke_test.py        # 9-step OCPP flow
python3 tests/multi_cp_test.py     # 11 integration tests

# Generate protocol captures
make captures
# or: python3 -m protocol_common.generate_captures
```

## Quick Commands (Makefile)

```bash
make help          # Show all targets
make install       # Install Python deps
make start         # Start all sims in background
make stop          # Stop all sims
make web           # Start web launcher
make docker        # Docker Compose up
make docker-down   # Docker Compose down
make lint          # Syntax check Python + HTML
make test          # Run all tests
make captures      # Regenerate pcap/csv
make clean         # Remove caches, logs
make package       # Build distribution zip
```

## Adding a New EV Preset

In `ev-sim/app.py`, add to `EV_PRESETS`:
```python
"my_ev": {
    "name": "My EV",
    "battery_kwh": 80,
    "max_ac_kw": 11,
    "max_dc_kw": 150,
    "efficiency_wh_km": 170,
    "connector": "CCS2/Type2",
},
```

Or at runtime via API:
```bash
curl -X POST http://localhost:8081/api/add-preset \
  -d '{"key":"my_ev","name":"My EV","battery_kwh":80,"max_ac_kw":11,"max_dc_kw":150}'
```

## Adding a New Protocol Engine

1. Create `protocol_common/your_protocol.py`
2. Follow the pattern in `din70121.py`:
   - Session class with `generate_session()` returning list of events
   - Each event has timestamp, direction, frame bytes
3. Add `generate_*_pcap()` function
4. Register in `generate_captures.py`
5. Update `__init__.py`

## Simulator Architecture

Each simulator follows the same pattern:
- `asyncio` event loop
- `aiohttp` HTTP API for control
- `websockets` for real-time UI updates
- State machine with JSON-serializable state via `/api/state`
- All state changes push to WebSocket UI clients

## Version Bumping

1. Update `VERSION` file
2. Update `protocol_common/__init__.py`
3. Update `ocpp-charge-lab/VERSION`
4. Run `python3 -m protocol_common.generate_captures` to regenerate

## Pull Request Checklist

- [ ] `make lint` passes (Python syntax + HTML tag balance)
- [ ] `make test` passes (smoke + integration)
- [ ] New API endpoints documented in `API.md`
- [ ] New captures regenerated if protocol stack changed
- [ ] `docker compose up -d --build` builds without errors
- [ ] CONTRIBUTING.md updated if project structure changed
