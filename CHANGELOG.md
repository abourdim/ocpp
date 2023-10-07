# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# Changelog

## v3.0.0
- **Major release**: all 84 files synchronized to v3.0.0
- GitHub-ready README with badges, quickstart, architecture, feature matrix
- Full version propagation: 20 Python, 12 HTML, 10 MD, shells, YAML, Docker, Makefile, captures
- Zero stale version references across entire codebase

## v2.6.0
- Launcher: version badge in header (auto-syncs from API)
- Launcher: platform badge populated from backend
- Launcher: env config passed to individual sim starts (not just Start All)
- Web launcher: `sims` key fix in API response (sim grid rendering bug)
- Web launcher: `ports_status` added to status response
- Web launcher: sim descriptions updated for v2.5 features

## v2.5.0
- CSMS: tariff API endpoint (GET + POST /api/set-tariff) — UI inputs now update backend
- CSMS: 6-panel aggregate stats (CPs, active tx, CDRs, total energy, revenue, avg session)
- CSMS: OCPP Messages tab — real-time structured viewer (Call/CallResult/CallError)
- Station: multi-measurand connector cards (energy, power, voltage, current, SoC, temperature)
- Station: reservation panel (auto-hides when empty)
- Station: heartbeat + registered status in info grid
- EV: temperature + battery health display (color-coded)
- Charge Lab: dark/light quick toggle
- Web launcher: environment config panel (CP_ID, connectors, tariff, speed, heartbeat)
- Makefile: `make bump V=x.y.z` target

## v2.4.0
- CHANGELOG.md — full version history
- Emoji favicons on all 4 UIs
- EV graceful shutdown (SIGTERM/SIGINT)
- CSMS tariff UI (rate + currency inputs in CDR tab)
- CDR CSV export button
- Station heartbeat visual in info grid
- EV session cost estimate display
- Smoke test expanded to 12 steps (health, billing, speed)
- Mobile responsive UIs (2 breakpoints per UI)
- Charge Lab PWA (manifest + service worker, installable offline)
- DC taper badge at >=80% SoC

## v2.3.0
- MIT LICENSE file
- CONTRIBUTING.md updated with Makefile commands, Docker, PR checklist
- EV UI: range estimation (km) + efficiency (Wh/km) display
- CSMS UI: meter history tab parses OCPP sampledValue correctly
- Docker: multi-station profile with CS002
- Station: CONNECTOR_TYPE env var, added to OCPP config + UI
- CSMS: billing tariffs (TARIFF_PER_KWH, TARIFF_CURRENCY) in CDRs
- Station: offline queue persistence (station_queue.json)

## v2.2.0
- API.md synced with new endpoints (/health, /api/meter-history, /api/set-speed, CORS)
- README badges (version, Python, OCPP, license, tests)
- .dockerignore (18 exclusions)
- Input sanitization (esc() in all 3 sim UIs)
- CDR/tag persistence (csms_cdrs.json, csms_tags.json)
- Makefile (12 targets)
- EV UI: live charge curve (SVG dual-line SoC + Power chart)
- OCPP message validation (required fields + CallError for unknown actions)

## v2.1.0
- Speed control (1x-50x) on EV sim with UI slider
- CORS middleware on all 3 simulators
- /health endpoints on all services, Docker healthchecks updated
- Graceful shutdown (SIGTERM/SIGINT) on CSMS + Station
- EV session history tracking + UI panel
- CSMS meter history endpoint + UI tab

## v2.0.0
- CSMS UI v2: 8-tab dashboard (Overview, Commands, Profiles, Reservations, Auth, Firmware, CDRs, Logs)
- Station UI v2: fault injection panel, live connector meters, info grid
- EV UI v2: battery visualization, bridge toggle, preset/SoC controls, fault buttons
- Docker Compose v2: env vars, healthchecks, depends_on chain, bridge network
- Charge Lab docs rewritten (ECOSYSTEM, INSTALL, HOW-TO, USER-GUIDE + HTML mirrors)
- Web launcher log streaming over WebSocket
- Charge Lab onboarding tour (5-step guided, first-visit auto-show)
- EV custom preset form in UI

## v1.0.0 - v1.5.0 (Phase 1-5)
- CSMS Simulator: multi-CP, auth, transactions, CDRs, profiles, reservations, local auth, firmware
- Station Simulator: auto-reconnect, EV bridge, composite schedules, offline queue, fault injection
- EV Simulator: 7 presets + custom, DC taper, thermal model, bridge auto-triggers
- Protocol Stack: SLAC, ISO 15118-2, DIN 70121, IEC 61851 (2,270 lines, 13 captures, 684 frames)
- Charge Lab: 5,345 lines, OCPP demos, composer, live viewer, EN/FR/AR, badges, quiz
- Launchers: Web (WS live updates, auth), CLI (18 options), PowerShell, Docker
- Tests: smoke + integration
- API.md, CONTRIBUTING.md, README
