# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# ⚡ OCPP Charge Lab v8.0.0

> Interactive educational platform for EV charging protocols — part of the OCPP Ecosystem

## What is it?

A **single HTML file** (417KB, 5,059 lines) that teaches OCPP, ISO 15118, IEC 61851, smart charging, security, and roaming — running entirely in your browser with zero dependencies.

## Quick Start

| Platform | Launcher | Alternative |
|----------|----------|-------------|
| Windows | Double-click `launch.bat` | Open `index.html` in browser |
| macOS | Double-click `launch.command` | Open `index.html` in browser |
| Linux | Run `./launch.sh` | Open `index.html` in browser |

No installation. No internet. No server. Just open and learn.

## Content

| Category | Count |
|----------|-------|
| Animated Demos | 58 (OCPP 1.6J message flows) |
| Interactive Diagrams | 8 (state machines, DC curves, topology) |
| FAQ Questions | 240 (searchable, categorized) |
| Quiz Questions | 294 (with spaced repetition) |
| Glossary Terms | 119 (instant lookup) |
| Learning Tracks | 5 (39 steps, beginner → expert) |
| Badges | 12 (achievement system) |
| Themes | 9 (6 dark + 3 light + auto) |
| Languages | 3 (English, French, Arabic+RTL) |

## Part of the Ecosystem

Charge Lab is bundled with a full simulation environment:

| Component | What |
|-----------|------|
| 3 Python Simulators | CSMS (:9001), Station (:8080), EV (:8081) |
| Protocol Stack | IEC 61851, SLAC, ISO 15118-2 (1,661 lines) |
| Wireshark Captures | 5 pcap + 2 CSV pre-generated traces |
| CLI Launcher | 18-option interactive menu (`launch.sh`) |
| Web Dashboard | Browser-based control panel (`web-launcher.py` → :7000) |

To use the simulators, run from the parent directory:

```bash
./launch.sh          # CLI — choose 3 to start all
# or
python3 web-launcher.py   # Web — http://localhost:7000
```

See **ECOSYSTEM.md** for full details.

## Documentation

| Doc | What |
|-----|------|
| [USER-GUIDE](USER-GUIDE.md) | All features explained section by section |
| [HOW-TO](HOW-TO.md) | Step-by-step tutorials |
| [INSTALL](INSTALL.md) | Platform-specific install for ecosystem |
| [ECOSYSTEM](ECOSYSTEM.md) | Simulators, protocol stack, API reference |
| [CHANGES](CHANGES.md) | Version history |

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| 1-9 | Navigate to section |
| ← → | Step through demos |
| Space | Play/pause demo |
| / | Global search |
| ? | Help |
| T | Change theme |
| L | Change language |

---

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
