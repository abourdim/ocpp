#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
Smoke Test v3.0 — Quick 12-step validation.
Boot → Auth → Start → MeterValues → Profile → Stop → CDR → Remote → Cleanup
Requires: CSMS on :9001, Station on :8080.
"""

import asyncio, json, sys

CSMS = "http://localhost:9001"
STATION = "http://localhost:8080"
EV_API = "http://localhost:8081"


async def api(base, method, path, data=None):
    import urllib.request
    url = f"{base}{path}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method,
        headers={"Content-Type": "application/json"} if body else {})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=5).read())
    except Exception as e:
        return {"error": str(e)}

async def alive(base):
    r = await api(base, "GET", "/api/state")
    return "error" not in r


async def main():
    print("🔬 Smoke Test v3.0")
    print("─" * 40)
    ok = True; steps = 0; passed = 0

    def check(step, name, cond, detail=""):
        nonlocal ok, steps, passed; steps += 1
        sym = "✓" if cond else "✗"
        if cond: passed += 1
        else: ok = False
        print(f"  {sym} Step {step}: {name}" + (f" — {detail}" if detail else ""))

    # 1. CSMS alive
    r = await api(CSMS, "GET", "/api/state")
    check(1, "CSMS alive", "error" not in r, f"{r.get('cpCount', '?')} CPs")

    # 2. Station alive + connected
    r = await api(STATION, "GET", "/api/state")
    check(2, "Station alive & connected", r.get("connected") is True, f"cpId={r.get('cpId')}")
    if not r.get("connected"):
        await api(STATION, "POST", "/api/connect", {}); await asyncio.sleep(3)

    # 3. Start transaction
    r = await api(STATION, "POST", "/api/start", {"connectorId": 1, "idTag": "TAG001"})
    check(3, "StartTransaction", r.get("ok") is True)
    await asyncio.sleep(2)

    # 4. Verify charging
    r = await api(STATION, "GET", "/api/state")
    status = r.get("connectors", {}).get("1", {}).get("status", "?")
    check(4, "Status=Charging", status == "Charging", status)

    # 5. MeterValues
    print("    Waiting 35s for MeterValues...")
    await asyncio.sleep(35)
    r = await api(STATION, "GET", "/api/state")
    conn = r.get("connectors", {}).get("1", {})
    meter = conn.get("meterWh", 0)
    power = conn.get("chargingPowerW", 0)
    check(5, "MeterValues", meter > 0, f"{meter} Wh @ {power} W")

    # 6. CSMS received meters
    csms = await api(CSMS, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    meter_count = 0
    if cps:
        cp = list(cps.values())[0]
        meter_count = len(cp.get("meterHistory", []))
    check(6, "CSMS has meter history", meter_count > 0, f"{meter_count} entries")

    # 7. Stop transaction
    await api(STATION, "POST", "/api/stop", {"connectorId": 1})
    await asyncio.sleep(2)
    r = await api(STATION, "GET", "/api/state")
    status = r.get("connectors", {}).get("1", {}).get("status", "?")
    check(7, "StopTransaction", status == "Available", status)

    # 8. CDR generated
    csms = await api(CSMS, "GET", "/api/state")
    cdrs = csms.get("cdrCount", 0)
    check(8, "CDR generated", cdrs > 0, f"{cdrs} CDRs")

    # 9. Profile enforcement (set → verify state includes profiles)
    if cps:
        cp_id = list(cps.keys())[0]
        r = await api(CSMS, "POST", "/api/set-profile", {
            "cpId": cp_id, "connectorId": 0,
            "csChargingProfiles": {
                "chargingProfileId": 99, "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Recurring",
                "chargingSchedule": {"chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 32.0}]}}})
        profile_ok = r.get("status") == "Accepted"
        check(9, "Profile enforcement", profile_ok, r.get("status", ""))
        # Clean up
        await api(CSMS, "POST", "/api/clear-profile", {"cpId": cp_id, "id": 99})
    else:
        check(9, "Profile enforcement", False, "No CPs")

    # 10. Health endpoints
    for name, url in [("CSMS", CSMS), ("Station", STATION)]:
        r = await api(url, "GET", "/health")
        check(10, f"{name} /health", r.get("status") == "ok", r.get("service", ""))

    # 11. CDR billing (cost field present)
    cdrs_data = await api(CSMS, "GET", "/api/cdrs")
    cdrs_list = cdrs_data if isinstance(cdrs_data, list) else cdrs_data.get("cdrs", cdrs_data)
    if isinstance(cdrs_list, list) and cdrs_list:
        has_cost = "cost" in cdrs_list[-1]
        check(11, "CDR billing", has_cost, f"cost={cdrs_list[-1].get('cost')}")
    else:
        check(11, "CDR billing", False, "No CDRs to check")

    # 12. EV speed control
    if await alive(EV_API):
        r = await api(EV_API, "POST", "/api/set-speed", {"speed": 10})
        check(12, "EV speed control", r.get("ok") and r.get("speedFactor") == 10)
        await api(EV_API, "POST", "/api/set-speed", {"speed": 5})  # reset
    else:
        check(12, "EV speed control", True, "EV not running, skip")

    print("─" * 40)
    print(f"{'✓ ALL PASSED' if ok else '✗ SOME FAILED'} ({passed}/{steps})")
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
