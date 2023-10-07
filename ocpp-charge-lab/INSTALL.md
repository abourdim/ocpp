# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# 🔧 Installation Guide — v3.0

## Charge Lab Only (Zero Install)

Open `ocpp-charge-lab/index.html` in any browser. No server, no dependencies.

## Full Ecosystem

### Requirements

| Component | Required | Install |
|-----------|----------|---------|
| Python 3.9+ | Yes | See platform notes below |
| aiohttp | Yes | `pip install aiohttp` |
| websockets | Yes | `pip install websockets` |
| Docker | Optional | For `docker compose` mode |
| Wireshark | Optional | For viewing pcap captures |

### Quick Install

```bash
# Option A: Web launcher auto-install
python3 web-launcher.py    # → http://localhost:7000 → click Install

# Option B: CLI launcher
bash launch.sh             # → option 2: Install Dependencies

# Option C: PowerShell (Windows)
.\launch.ps1 -Install

# Option D: Manual
pip install aiohttp websockets

# Option E: Docker (no Python needed)
docker compose up -d
```

### Platform Notes

**Linux (Ubuntu/Debian)**
```bash
sudo apt install python3 python3-pip
pip install aiohttp websockets --break-system-packages
```

**macOS**
```bash
brew install python3
pip3 install aiohttp websockets
```

**Windows — PowerShell (recommended)**
```powershell
.\launch.ps1 -Install      # auto-installs deps
.\launch.ps1 -Web           # start web launcher
```

**Windows — MSYS2 UCRT64**
```bash
pacman -S mingw-w64-ucrt-x86_64-python mingw-w64-ucrt-x86_64-python-pip
pip install aiohttp websockets
```

**Windows — WSL**: Same as Linux. Launcher detects WSL and opens browser via `cmd.exe`.

**Windows — Native (no bash)**: Use `python web-launcher.py` directly.

### Docker Install

```bash
docker compose up -d
```

| Service | Port | UI |
|---------|------|----|
| CSMS | :9000 WS · :9001 HTTP | http://localhost:9001 |
| Station | :8080 HTTP | http://localhost:8080 |
| EV | :8081 HTTP | http://localhost:8081 |

Services start in order with healthchecks: CSMS → Station → EV. Station auto-connects to CSMS. EV bridges to Station. Environment variables in `docker-compose.yml` control CP_ID, NUM_CONNECTORS, METER_INTERVAL, AUTO_CONNECT, etc.

```bash
docker compose logs -f      # tail all logs
docker compose down          # stop all
```

## Verify Installation

```bash
bash launch.sh              # option 1: System Check
python3 tests/smoke_test.py  # 9-step OCPP flow test
python3 tests/multi_cp_test.py  # 11 integration tests
```

## File Structure

```
ecosystem/
├── launch.sh              ← CLI launcher (837 lines, 18 options)
├── launch.ps1             ← PowerShell launcher (144 lines)
├── web-launcher.py        ← Web dashboard backend (280 lines)
├── launcher.html          ← Web dashboard frontend (610 lines)
├── docker-compose.yml     ← Docker Compose with healthchecks
├── requirements.txt       ← aiohttp, websockets
├── VERSION                ← Semantic version
├── README.md / README.html
├── API.md                 ← Every endpoint with curl examples (315 lines)
├── CONTRIBUTING.md        ← Project structure, code style (114 lines)
├── csms-sim/
│   ├── app.py             ← CSMS (414 lines) — profiles, CDRs, reservations, auth
│   └── static/index.html  ← Dashboard UI (381 lines, 8 tabs)
├── station-sim/
│   ├── app.py             ← Station (570 lines) — bridge, faults, offline queue
│   └── static/index.html  ← Dashboard UI (182 lines)
├── ev-sim/
│   ├── app.py             ← EV (293 lines) — physics, presets, bridge, faults
│   └── static/index.html  ← Dashboard UI (206 lines)
├── protocol_common/       ← Protocol Stack (2,270 lines, 8 files)
├── captures/              ← 11 pcap + 2 CSV (684 frames)
├── tests/                 ← Smoke test + integration (380 lines)
└── ocpp-charge-lab/       ← Charge Lab v8.2 (5,254 lines) + docs
```

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
