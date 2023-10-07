# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# 📋 Changelog

## v8.2.0 — Charge Lab Enhancements

**Live OCPP Viewer** (#21): Real-time WebSocket viewer connects to CSMS UI port (9002). Shows call/result/error messages color-coded, with auto-scroll, filtering, and message count. Connect/disconnect toggle.

**Composer → Real CSMS** (#20): "Send to Real CSMS" button maps composed messages to CSMS HTTP API endpoints. Supports RemoteStart, RemoteStop, Reset, Unlock, GetConfig, ChangeConfig, TriggerMessage, SetChargingProfile, ReserveNow, CancelReservation.

**Accessibility** (#24): ARIA labels on navigation, search, language selector, message editor. Role attributes on nav and main content areas. 20 ARIA/role references added.

**i18n** (#22): Live OCPP nav key translated to FR ("OCPP en direct") and AR ("OCPP مباشر"). All 3 languages now cover 22 UI keys.


---

## v8.1.0 — Ecosystem Release (2026-02-22)

### Protocol Stack (NEW — 1,661 lines)
- **IEC 61851 engine** (346 lines) — Control Pilot states A-F, PWM ↔ amps, both EV and EVSE sides, AC basic and DC HLC session generators
- **SLAC engine** (292 lines) — Real HomePlug AV MME frames, 6 message types, full 17-frame handshake with 10 sound pulses
- **ISO 15118-2 engine** (625 lines) — V2GTP framing, 13 V2G message pairs, DC/AC/Plug & Charge sessions, TCP handshake/teardown
- **Frame builder** (162 lines) — Ethernet, IPv4 with checksums, TCP with flags, HomePlug MME headers
- **pcap writer** (61 lines) — Standard Wireshark pcap format (magic 0xA1B2C3D4, version 2.4, LINKTYPE_ETHERNET)
- **Capture generator** (172 lines) — Produces all 7 capture files

### Pre-Generated Captures (NEW — 7 files)
- `slac_handshake.pcap` — 17 frames: PARM → SOUND×10 → ATTEN → MATCH
- `iso15118_dc_session.pcap` — 35 frames: TCP + 13 V2G message pairs
- `iso15118_ac_session.pcap` — 29 frames: AC with ChargingStatus loop
- `iso15118_pnc_session.pcap` — 37 frames: DC + Plug & Charge certificates
- `full_dc_session.pcap` — 52 frames: SLAC → ISO 15118 combined
- `iec61851_ac_pilot.csv` — 17 events: A→B→C→B→A with PWM
- `iec61851_dc_hlc_pilot.csv` — 19 events: 5% duty → digital comm mode

### Web Launcher (NEW — 950 lines)
- **web-launcher.py** (394 lines) — Python backend on port 7000
- **launcher.html** (556 lines) — Dashboard frontend with live status
- Real-time simulator status cards with port indicators
- Start/Stop individual or all sims from browser
- Smoke Test button — 7-step OCPP flow verification
- Generate Captures from browser
- System Check panel — Python, packages, apps
- Live Logs viewer — tabbed CSMS / Station / EV
- Architecture diagram panel
- 7 REST API endpoints

### CLI Launcher Overhaul (828 lines, was 500)
- **OS-agnostic** — Linux, macOS, WSL, MSYS2 UCRT64, Git Bash
- Platform auto-detection with per-OS adapters for Python, browser, ports, kill, pip
- **Option 17: Web Launcher** — start/stop/restart/open submenu
- Web Launcher status in banner (●/○ Web(:7000))
- Stop All (10) and Exit (0) also stop web launcher
- Cleanup trap kills web launcher on Ctrl+C
- Color output disabled on dumb terminals
- `sleep 0.5` fallback to `sleep 1` for limited shells
- `LAUNCHER_PORT` env var for custom web launcher port

### Simulator Fixes
- **CP ID bug fixed** — CSMS now correctly identifies Charge Points from WebSocket path (was showing "UNKNOWN" due to websockets 16.0 API change)
- All 3 sims validated: start, connect, full OCPP flow (BootNotification → Authorize → StartTransaction → StopTransaction)

### Documentation (complete rewrite)
- All 6 docs rewritten with correct ports, protocol stack, web launcher, OS support
- **ECOSYSTEM.md** — full simulator + protocol stack + API reference
- **INSTALL.md** — per-platform install (Linux, macOS, WSL, MSYS2, Git Bash, Docker)
- **HOW-TO.md** — tutorials for OCPP learning, simulators, protocol stack, captures
- **USER-GUIDE.md** — all Charge Lab features + simulator integration section
- **README.md** — updated with ecosystem references
- **CHANGES.md** — this file

---

## v8.0.0 — Content Complete (2026-02-22)

### Content Targets Hit
- **FAQ**: 240 questions (target: 240) ✅
- **Quiz**: 294 questions (target: 290) ✅
- **Glossary**: 119 terms (target: 80+) ✅

### New Features
- **i18n** — English, French (FR), Arabic (AR) with full RTL support
- **Language switcher** in header
- **+111 quiz questions** (from 183 → 294)
- **+77 FAQ** (from 163 → 240)
- **Full documentation suite** — 6 docs × 2 formats (md + html)
- **Platform launchers** — launch.bat (Windows), launch.command (macOS), launch.sh (Linux)

---

## v7.0.0 (2026-02-22)

### Major Content Expansion
- **FAQ**: 163 → 239 (+76)
- **Quiz**: 133 → 183 (+50)

### New Features
- 8 animated interactive diagrams (Protocol Stack, Session Timeline, DC Curve, etc.)
- Spaced repetition algorithm for quiz
- Learning tracks (5 tracks, 39 steps)
- 12 achievement badges
- Activity log
- Bookmark system

---

## v6.0.0 (2026-02-22)

### Features
- Global search across all content
- Print-optimized CSS
- Message Composer
- 9 themes (6 dark + 3 light + auto)
- Keyboard shortcuts
- Progress export/import

---

## v5.0.0 (2026-02-22)

### Foundation
- 58 animated demos (all OCPP 1.6J actions)
- Interactive connector state machine
- Quiz system (initial 133 questions)
- FAQ system (initial 87 questions)
- Glossary (119 terms)
- Single-file HTML architecture (zero dependencies)
- Dark theme default

---

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
