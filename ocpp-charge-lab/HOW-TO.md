# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

# 📋 How-To Guide — v3.0

## Start the Ecosystem

```bash
# Fastest: web launcher
python3 web-launcher.py    # http://localhost:7000 → Start All

# CLI
bash launch.sh             # option 3: Start All

# PowerShell
.\launch.ps1 -All

# Docker
docker compose up -d
```

## Run a Complete Charging Session

1. Start all simulators (CSMS → Station → EV)
2. Open EV UI (http://localhost:8081)
3. Select a preset (e.g. tesla_model3_lr)
4. Set starting SoC to 20%, target to 80%
5. Click **Plug In (DC)** — bridge auto-triggers StartTransaction on Station
6. Watch battery fill, power, temperature in real-time
7. Click **Unplug** — bridge auto-triggers StopTransaction
8. Open CSMS UI → CDRs tab to see the Charge Detail Record

## Use the EV↔Station Bridge

The bridge connects EV and Station so plug-in/unplug on the EV automatically starts/stops OCPP transactions.

```bash
# Enable bridge (on by default)
curl -X POST http://localhost:8081/api/bridge -d '{"enabled":true}'

# Plug in → auto StartTransaction
curl -X POST http://localhost:8081/api/plug-in -d '{"type":"DC"}'

# Unplug → auto StopTransaction + CDR
curl -X POST http://localhost:8081/api/unplug
```

The Station reads real SoC from the EV for MeterValues, so the CSMS sees accurate energy data.

## Set Charging Profiles

Profiles control power limits. The CSMS pushes them, the Station enforces them.

```bash
# Set a 16A limit on all connectors
curl -X POST http://localhost:9001/api/set-profile -H 'Content-Type: application/json' \
  -d '{"cpId":"CS001","connectorId":0,"csChargingProfiles":{
    "chargingProfileId":1,"stackLevel":0,
    "chargingProfilePurpose":"ChargePointMaxProfile",
    "chargingProfileKind":"Recurring",
    "chargingSchedule":{"chargingRateUnit":"A",
      "chargingSchedulePeriod":[{"startPeriod":0,"limit":16}]}}}'

# Get composite schedule
curl -X POST http://localhost:9001/api/composite-schedule \
  -d '{"cpId":"CS001","connectorId":1,"duration":86400}'

# Clear profile
curl -X POST http://localhost:9001/api/clear-profile -d '{"cpId":"CS001","id":1}'
```

Or use the CSMS UI → Profiles tab for a visual interface.

## Make Reservations

```bash
# Reserve connector 1 for 30 minutes
curl -X POST http://localhost:9001/api/reserve -H 'Content-Type: application/json' \
  -d '{"cpId":"CS001","connectorId":1,"idTag":"VIP_TAG",
       "expiryDate":"2026-01-01T12:00:00Z"}'

# Cancel
curl -X POST http://localhost:9001/api/cancel-reservation \
  -d '{"cpId":"CS001","reservationId":1}'
```

Reserved connectors show purple in the Station UI. Only the reserved tag can start charging.

## Push a Local Auth List

Local auth lists let the Station authorize tags offline when the CSMS is unreachable.

```bash
curl -X POST http://localhost:9001/api/send-local-list -H 'Content-Type: application/json' \
  -d '{"cpId":"CS001","listVersion":1,"updateType":"Full",
       "localAuthorizationList":[
         {"idTag":"TAG001","idTagInfo":{"status":"Accepted"}},
         {"idTag":"TAG002","idTagInfo":{"status":"Accepted"}},
         {"idTag":"BLOCKED","idTagInfo":{"status":"Blocked"}}
       ]}'
```

## Trigger Firmware Updates

```bash
# Push firmware
curl -X POST http://localhost:9001/api/update-firmware \
  -d '{"cpId":"CS001","location":"https://firmware.example.com/v2.bin",
       "retrieveDate":"2026-01-01T00:00:00Z"}'

# Request diagnostics
curl -X POST http://localhost:9001/api/get-diagnostics \
  -d '{"cpId":"CS001","location":"ftp://diag.example.com/upload"}'
```

The Station simulates download/upload progress and sends status notifications.

## Inject Faults

### Station Faults
```bash
curl -X POST http://localhost:8080/api/fault -d '{"fault":"ground_fault"}'
curl -X POST http://localhost:8080/api/fault -d '{"fault":"over_current"}'
curl -X POST http://localhost:8080/api/fault -d '{"fault":"ev_communication"}'
curl -X POST http://localhost:8080/api/fault -d '{"fault":"power_meter"}'
curl -X POST http://localhost:8080/api/fault -d '{"fault":"reader_failure"}'
curl -X POST http://localhost:8080/api/fault -d '{"fault":"clear"}'
```

### EV Faults
```bash
curl -X POST http://localhost:8081/api/fault -d '{"fault":"cable_fault"}'
curl -X POST http://localhost:8081/api/fault -d '{"fault":"over_temp"}'
curl -X POST http://localhost:8081/api/fault -d '{"fault":"comm_loss"}'
curl -X POST http://localhost:8081/api/fault -d '{"fault":"bms_error"}'
curl -X POST http://localhost:8081/api/fault -d '{"fault":"clear"}'
```

Faults stop charging, set connector to Faulted, and send StatusNotification with the error code.

## Create Custom EV Presets

```bash
curl -X POST http://localhost:8081/api/add-custom-preset -H 'Content-Type: application/json' \
  -d '{"key":"my_ev","name":"My Custom EV","capacityKwh":75,
       "maxAcKw":11,"maxDcKw":150,"nominalVoltage":400}'
curl -X POST http://localhost:8081/api/set-preset -d '{"preset":"my_ev"}'
```

## Generate Protocol Captures

```bash
# Via CLI launcher
bash launch.sh   # option 13

# Direct
python3 -m protocol_common.generate_captures

# Via web launcher
curl -X POST http://localhost:7000/api/captures
```

Open `.pcap` files in Wireshark. CSV files contain IEC 61851 pilot waveforms.

## Run Tests

```bash
# Quick smoke test (9 steps, ~40s)
python3 tests/smoke_test.py

# Full integration (11 tests)
python3 tests/multi_cp_test.py
```

## Use the Live OCPP Viewer

Open Charge Lab → Live OCPP tab → set URL to `ws://localhost:9002` → Connect. All OCPP messages between Station and CSMS appear in real-time with color-coded call/result/error types.

## Send Commands from Charge Lab

Open Charge Lab → Composer tab → select an operation (e.g. RemoteStartTransaction) → fill fields → click **Send to Real CSMS**. The command routes to the CSMS HTTP API and executes against the live Station.

*بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ*
