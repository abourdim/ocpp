# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# OCPP Ecosystem — API Reference v3.0

## Port Map

| Service | HTTP | WS (OCPP) | WS (UI) |
|---------|------|-----------|---------|
| CSMS Simulator | 9001 | 9000 | 9002 |
| Station Simulator | 8080 | — | 8083 |
| EV Simulator | 8081 | — | 8084 |
| Web Launcher | 7000 | 7001 | — |

---

## CSMS Simulator (`:9001`)

### GET `/api/state`
Returns all connected CPs, transactions, CDRs.
```bash
curl http://localhost:9001/api/state | jq
```

### GET `/api/logs`
Last 100 log entries.
```bash
curl http://localhost:9001/api/logs
```

### GET `/api/cdrs`
Charge Detail Records (billing data).
```bash
curl http://localhost:9001/api/cdrs | jq '.[0]'
```

### POST `/api/remote-start`
CSMS initiates charging session.
```bash
curl -X POST http://localhost:9001/api/remote-start \
  -H 'Content-Type: application/json' \
  -d '{"cpId":"CS001","connectorId":1,"idTag":"TAG001"}'
```

### POST `/api/remote-stop`
```bash
curl -X POST http://localhost:9001/api/remote-stop \
  -H 'Content-Type: application/json' \
  -d '{"cpId":"CS001","transactionId":1000}'
```

### POST `/api/reset`
```bash
curl -X POST http://localhost:9001/api/reset \
  -d '{"cpId":"CS001","type":"Soft"}'
```

### POST `/api/get-config`
```bash
curl -X POST http://localhost:9001/api/get-config \
  -d '{"cpId":"CS001","keys":["HeartbeatInterval"]}'
```

### POST `/api/change-config`
```bash
curl -X POST http://localhost:9001/api/change-config \
  -d '{"cpId":"CS001","key":"MeterValueSampleInterval","value":"15"}'
```

### POST `/api/trigger`
```bash
curl -X POST http://localhost:9001/api/trigger \
  -d '{"cpId":"CS001","message":"StatusNotification","connectorId":1}'
```

### POST `/api/unlock`
```bash
curl -X POST http://localhost:9001/api/unlock \
  -d '{"cpId":"CS001","connectorId":1}'
```

### POST `/api/add-tag`
Add/modify RFID tag authorization.
```bash
curl -X POST http://localhost:9001/api/add-tag \
  -d '{"idTag":"NEWTAG","status":"Accepted"}'
```

### POST `/api/set-profile`
Push a charging profile to Station.
```bash
curl -X POST http://localhost:9001/api/set-profile \
  -d '{"cpId":"CS001","connectorId":1,"profile":{
    "chargingProfileId":1,"stackLevel":0,
    "chargingProfilePurpose":"TxProfile",
    "chargingProfileKind":"Relative",
    "chargingSchedule":{"chargingRateUnit":"W",
      "chargingSchedulePeriod":[{"startPeriod":0,"limit":3000}]}}}'
```

### POST `/api/composite-schedule`
```bash
curl -X POST http://localhost:9001/api/composite-schedule \
  -d '{"cpId":"CS001","connectorId":1,"duration":86400}'
```

### POST `/api/reserve`
```bash
curl -X POST http://localhost:9001/api/reserve \
  -d '{"cpId":"CS001","connectorId":1,"idTag":"TAG001","minutes":30}'
```

### POST `/api/cancel-reservation`
```bash
curl -X POST http://localhost:9001/api/cancel-reservation \
  -d '{"cpId":"CS001","reservationId":100}'
```

### POST `/api/send-local-list`
Push local auth cache to Station.
```bash
curl -X POST http://localhost:9001/api/send-local-list \
  -d '{"cpId":"CS001","version":1,"updateType":"Full"}'
```

### POST `/api/update-firmware`
```bash
curl -X POST http://localhost:9001/api/update-firmware \
  -d '{"cpId":"CS001","location":"https://fw.example.com/v2.bin"}'
```

### POST `/api/get-diagnostics`
```bash
curl -X POST http://localhost:9001/api/get-diagnostics \
  -d '{"cpId":"CS001","location":"https://logs.example.com/upload"}'
```

---

## Station Simulator (`:8080`)

### GET `/api/state`
```bash
curl http://localhost:8080/api/state | jq '{connected,connectors,faultMode}'
```

### POST `/api/connect`
Connect to CSMS (auto-connect is on by default).
```bash
curl -X POST http://localhost:8080/api/connect
```

### POST `/api/disconnect`
```bash
curl -X POST http://localhost:8080/api/disconnect
```

### POST `/api/start`
Start a local transaction.
```bash
curl -X POST http://localhost:8080/api/start \
  -d '{"connectorId":1,"idTag":"TAG001"}'
```

### POST `/api/stop`
```bash
curl -X POST http://localhost:8080/api/stop \
  -d '{"connectorId":1,"reason":"Local"}'
```

### POST `/api/fault`
Inject or clear a fault condition.
```bash
# Inject ground fault
curl -X POST http://localhost:8080/api/fault -d '{"fault":"ground_fault"}'

# Options: ground_fault, over_current, ev_communication, power_meter, reader_failure
# Clear:
curl -X POST http://localhost:8080/api/fault -d '{"fault":"clear"}'
```

---

## EV Simulator (`:8081`)

### GET `/api/state`
```bash
curl http://localhost:8081/api/state | jq '{evName,pluggedIn,battery:{socPct,chargingKw}}'
```

### POST `/api/plug-in`
```bash
curl -X POST http://localhost:8081/api/plug-in -d '{"type":"DC"}'
```

### POST `/api/unplug`
```bash
curl -X POST http://localhost:8081/api/unplug
```

### POST `/api/set-preset`
```bash
# Options: tesla_model3_lr, nissan_leaf_40, bmw_ix3, vw_id4, renault_zoe, hyundai_ioniq5, byd_atto3
curl -X POST http://localhost:8081/api/set-preset -d '{"preset":"hyundai_ioniq5"}'
```

### POST `/api/set-soc`
```bash
curl -X POST http://localhost:8081/api/set-soc -d '{"soc":30}'
```

### POST `/api/set-target`
```bash
curl -X POST http://localhost:8081/api/set-target -d '{"target":90}'
```

### POST `/api/fault`
```bash
# Options: cable_fault, over_temp, comm_loss, bms_error, clear
curl -X POST http://localhost:8081/api/fault -d '{"fault":"over_temp"}'
```

### POST `/api/add-preset`
Add a custom EV.
```bash
curl -X POST http://localhost:8081/api/add-preset \
  -d '{"key":"custom_ev","name":"My EV","battery_kwh":100,"max_ac_kw":22,"max_dc_kw":350}'
```

### POST `/api/bridge`
Configure the EV↔Station bridge.
```bash
curl -X POST http://localhost:8081/api/bridge \
  -d '{"enabled":true,"connectorId":1,"idTag":"TAG001"}'
```

### POST `/api/set-speed`
Set simulation speed multiplier (1x–50x). Default is 5x.
```bash
curl -X POST http://localhost:8081/api/set-speed -d '{"speed":20}'
```

### POST `/api/add-custom-preset`
Add a custom EV preset (alias for `/api/add-preset`).
```bash
curl -X POST http://localhost:8081/api/add-custom-preset \
  -d '{"key":"my_ev","name":"My EV","capacityKwh":75,"maxAcKw":11,"maxDcKw":150,"nominalVoltage":400}'
```

### GET `/health`
Health check endpoint. Available on all services.
```bash
curl http://localhost:8081/health
# → {"status":"ok","service":"ev-sim"}
curl http://localhost:9001/health
# → {"status":"ok","service":"csms-sim","chargePoints":1}
curl http://localhost:8080/health
# → {"status":"ok","service":"station-sim","connected":true}
```

---

## CORS

All simulators include CORS headers (`Access-Control-Allow-Origin: *`). This allows the Charge Lab's "Send to Real CSMS" feature to work cross-origin from `file://` or any domain.

---

## CSMS Additional Endpoints

### GET `/api/meter-history`
Meter value history for a charge point. Returns OCPP `sampledValue` arrays (Energy, Power, Current, Voltage, SoC, Temperature).
```bash
curl 'http://localhost:9001/api/meter-history?cpId=CS001'
```

### GET `/api/tariff`
Current billing tariff configuration.
```bash
curl http://localhost:9001/api/tariff
# → {"rate": 0.30, "currency": "EUR"}
```

### POST `/api/set-tariff`
Update billing tariff at runtime. All subsequent CDRs use the new rate.
```bash
curl -X POST http://localhost:9001/api/set-tariff -d '{"rate":0.35,"currency":"USD"}'
# → {"ok": true, "rate": 0.35, "currency": "USD"}
```

---

## Web Launcher (`:7000`)

### GET `/api/status`
All simulator statuses + version.
```bash
curl http://localhost:7000/api/status | jq
```

### GET `/api/version`
```bash
curl http://localhost:7000/api/version
```

### POST `/api/start`
```bash
curl -X POST http://localhost:7000/api/start -d '{"sim":"csms"}'
curl -X POST http://localhost:7000/api/start -d '{"sim":"all"}'
```

### POST `/api/stop`
```bash
curl -X POST http://localhost:7000/api/stop -d '{"sim":"station"}'
```

### POST `/api/install`
Install Python dependencies.
```bash
curl -X POST http://localhost:7000/api/install
```

### POST `/api/captures`
Generate protocol capture files.
```bash
curl -X POST http://localhost:7000/api/captures
```

### POST `/api/smoke-test`
Run integration smoke test.
```bash
curl -X POST http://localhost:7000/api/smoke-test
```

### WebSocket `ws://localhost:7001`
Live status streaming.
```javascript
const ws = new WebSocket('ws://localhost:7001');
ws.onmessage = (e) => console.log(JSON.parse(e.data));
// Send: {"cmd":"getLogs","sim":"csms"}
```

---

## Authentication (Optional)

Set `LAUNCHER_AUTH_TOKEN` env var to require Bearer auth:
```bash
LAUNCHER_AUTH_TOKEN=mysecret python3 web-launcher.py

# Then:
curl -H 'Authorization: Bearer mysecret' http://localhost:7000/api/status
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CSMS_URL` | `ws://localhost:9000/ocpp` | CSMS WebSocket URL |
| `CP_ID` | `CS001` | Charge Point identity |
| `NUM_CONNECTORS` | `2` | Station connector count |
| `AUTO_CONNECT` | `true` | Station auto-connects on startup |
| `EV_SIM_URL` | `http://localhost:8081` | Station → EV bridge URL |
| `STATION_URL` | `http://localhost:8080` | EV → Station bridge URL |
| `LAUNCHER_PORT` | `7000` | Web launcher HTTP port |
| `LAUNCHER_WS_PORT` | `7001` | Web launcher WebSocket port |
| `LAUNCHER_AUTH_TOKEN` | _(empty)_ | Auth token (empty = no auth) |
| `HEARTBEAT_INTERVAL` | `60` | CSMS heartbeat interval (s) |
