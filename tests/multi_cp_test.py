#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
Multi-CP Integration Test v3.0
Tests: connectivity, concurrent connectors, MeterValues, profiles, reservations,
local auth, firmware/diagnostics, fault injection, EV bridge, CDRs.
Requires: CSMS on :9001, Station on :8080, EV on :8081 (optional).
"""

import asyncio, json, sys, time
from datetime import datetime, timezone, timedelta

CSMS_API = "http://localhost:9001"
STATION_API = "http://localhost:8080"
EV_API = "http://localhost:8081"


class TestResult:
    def __init__(self):
        self.passed = 0; self.failed = 0; self.skipped = 0; self.results = []
    def ok(self, name, detail=""):
        self.passed += 1; self.results.append(("✓", name, detail)); print(f"  ✓ {name}" + (f" — {detail}" if detail else ""))
    def fail(self, name, detail=""):
        self.failed += 1; self.results.append(("✗", name, detail)); print(f"  ✗ {name}" + (f" — {detail}" if detail else ""))
    def skip(self, name, detail=""):
        self.skipped += 1; print(f"  ⊘ {name} (skipped)" + (f" — {detail}" if detail else ""))
    def check(self, name, cond, detail=""):
        self.ok(name, detail) if cond else self.fail(name, detail)
    def summary(self):
        total = self.passed + self.failed
        print(f"\n{'='*60}")
        s = f"Results: {self.passed}/{total} passed"
        if self.failed: s += f" ({self.failed} failed)"
        if self.skipped: s += f" ({self.skipped} skipped)"
        if not self.failed: s += " — ALL PASSED ✓"
        print(s); return self.failed == 0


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


# ─── Tests ───

async def test_1_basic(t):
    """Station + CSMS alive and connected."""
    print("\n─── 1. Basic Connectivity ───")
    r = await api(CSMS_API, "GET", "/api/state")
    t.check("CSMS alive", "chargePoints" in r or "cpCount" in r)
    r = await api(STATION_API, "GET", "/api/state")
    t.check("Station alive", "cpId" in r, f"cpId={r.get('cpId')}")
    t.check("Station connected", r.get("connected") is True)

async def test_2_concurrent_connectors(t):
    """2 connectors charging simultaneously."""
    print("\n─── 2. Concurrent Connectors ───")
    r1 = await api(STATION_API, "POST", "/api/start", {"connectorId": 1, "idTag": "TAG001"})
    t.check("Start conn=1", r1.get("ok") is True)
    await asyncio.sleep(1)
    r2 = await api(STATION_API, "POST", "/api/start", {"connectorId": 2, "idTag": "TAG002"})
    t.check("Start conn=2", r2.get("ok") is True)
    await asyncio.sleep(2)
    state = await api(STATION_API, "GET", "/api/state")
    conns = state.get("connectors", {})
    t.check("Conn 1 charging", conns.get("1", {}).get("status") == "Charging")
    t.check("Conn 2 charging", conns.get("2", {}).get("status") == "Charging")
    await api(STATION_API, "POST", "/api/stop", {"connectorId": 1})
    await api(STATION_API, "POST", "/api/stop", {"connectorId": 2})
    await asyncio.sleep(2)
    state = await api(STATION_API, "GET", "/api/state")
    conns = state.get("connectors", {})
    t.check("Conn 1 available", conns.get("1", {}).get("status") == "Available")
    t.check("Conn 2 available", conns.get("2", {}).get("status") == "Available")

async def test_3_meter_values(t):
    """MeterValues flow with real data reaching CSMS."""
    print("\n─── 3. MeterValues ───")
    await api(STATION_API, "POST", "/api/start", {"connectorId": 1, "idTag": "TAG001"})
    print("    Waiting 35s for meter cycle...")
    await asyncio.sleep(35)
    state = await api(STATION_API, "GET", "/api/state")
    conn = state.get("connectors", {}).get("1", {})
    t.check("Meter > 0", conn.get("meterWh", 0) > 0, f"{conn.get('meterWh')} Wh")
    t.check("Power > 0", conn.get("chargingPowerW", 0) > 0, f"{conn.get('chargingPowerW')} W")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if cps:
        cp = list(cps.values())[0]
        history = cp.get("meterHistory", [])
        t.check("CSMS received meters", len(history) > 0, f"{len(history)} entries")
    await api(STATION_API, "POST", "/api/stop", {"connectorId": 1})
    await asyncio.sleep(2)

async def test_4_profiles(t):
    """Charging profile set/clear/composite schedule via CSMS."""
    print("\n─── 4. Charging Profiles ───")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if not cps: t.fail("No CPs"); return
    cp_id = list(cps.keys())[0]
    profile = {"cpId": cp_id, "connectorId": 0, "csChargingProfiles": {
        "chargingProfileId": 100, "stackLevel": 0,
        "chargingProfilePurpose": "TxDefaultProfile", "chargingProfileKind": "Recurring",
        "chargingSchedule": {"chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0}]}}}
    r = await api(CSMS_API, "POST", "/api/set-profile", profile)
    t.check("Profile set", r.get("status") == "Accepted", r.get("status", ""))
    r = await api(CSMS_API, "POST", "/api/composite-schedule",
        {"cpId": cp_id, "connectorId": 1, "duration": 3600})
    t.check("Composite schedule", r.get("status") == "Accepted" or "chargingSchedule" in r)
    r = await api(CSMS_API, "POST", "/api/clear-profile", {"cpId": cp_id, "id": 100})
    t.check("Profile cleared", r.get("status") == "Accepted", r.get("status", ""))

async def test_5_reservations(t):
    """Reserve → verify on station → cancel."""
    print("\n─── 5. Reservations ───")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if not cps: t.fail("No CPs"); return
    cp_id = list(cps.keys())[0]
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    r = await api(CSMS_API, "POST", "/api/reserve",
        {"cpId": cp_id, "connectorId": 1, "idTag": "RES_TAG", "expiryDate": expiry})
    t.check("Reservation accepted", r.get("status") == "Accepted", r.get("status", ""))
    res_id = r.get("reservationId", -1)
    t.check("Reservation ID", res_id > 0, f"id={res_id}")
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Station shows reservation", len(state.get("reservations", [])) > 0)
    if res_id > 0:
        r = await api(CSMS_API, "POST", "/api/cancel-reservation", {"cpId": cp_id, "reservationId": res_id})
        t.check("Cancelled", r.get("status") == "Accepted")

async def test_6_local_auth(t):
    """Push local auth list to station."""
    print("\n─── 6. Local Auth List ───")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if not cps: t.fail("No CPs"); return
    cp_id = list(cps.keys())[0]
    r = await api(CSMS_API, "POST", "/api/send-local-list", {
        "cpId": cp_id, "listVersion": 1, "updateType": "Full",
        "localAuthorizationList": [
            {"idTag": "LOCAL001", "idTagInfo": {"status": "Accepted"}},
            {"idTag": "BLOCKED", "idTagInfo": {"status": "Blocked"}}]})
    t.check("Local list sent", r.get("status") == "Accepted", r.get("status", ""))
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Auth list version updated", state.get("localAuthListVersion", -1) >= 1)

async def test_7_firmware_diag(t):
    """Firmware update + diagnostics trigger from CSMS."""
    print("\n─── 7. Firmware & Diagnostics ───")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if not cps: t.fail("No CPs"); return
    cp_id = list(cps.keys())[0]
    r = await api(CSMS_API, "POST", "/api/update-firmware",
        {"cpId": cp_id, "location": "https://fw.example.com/v2.1.bin",
         "retrieveDate": datetime.now(timezone.utc).isoformat()})
    t.check("Firmware triggered", "error" not in r)
    await asyncio.sleep(2)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Firmware status set", state.get("firmwareStatus", "") != "", state.get("firmwareStatus"))
    r = await api(CSMS_API, "POST", "/api/get-diagnostics",
        {"cpId": cp_id, "location": "ftp://diag.example.com/upload"})
    t.check("Diagnostics triggered", "error" not in r)

async def test_8_faults(t):
    """Fault injection → blocked start → clear → recovery."""
    print("\n─── 8. Fault Injection ───")
    await api(STATION_API, "POST", "/api/fault", {"fault": "ground_fault"})
    await asyncio.sleep(1)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Fault active", state.get("faultMode") == "ground_fault")
    t.check("Connector faulted", state.get("connectors", {}).get("1", {}).get("status") == "Faulted")
    await api(STATION_API, "POST", "/api/start", {"connectorId": 1, "idTag": "TAG001"})
    await asyncio.sleep(1)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Start blocked during fault", state.get("connectors", {}).get("1", {}).get("status") == "Faulted")
    await api(STATION_API, "POST", "/api/fault", {"fault": "clear"})
    await asyncio.sleep(1)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Fault cleared", state.get("faultMode") is None)
    t.check("Recovered", state.get("connectors", {}).get("1", {}).get("status") == "Available")

async def test_9_ev_bridge(t):
    """EV plug-in → auto-start → unplug → auto-stop → CDR."""
    print("\n─── 9. EV-Station Bridge ───")
    if not await alive(EV_API):
        t.skip("EV bridge", "EV sim not running"); return
    await api(EV_API, "POST", "/api/set-soc", {"soc": 70})
    await api(EV_API, "POST", "/api/set-target", {"target": 73})
    await api(EV_API, "POST", "/api/plug-in", {"type": "DC"})
    await asyncio.sleep(4)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Auto-started", state.get("connectors", {}).get("1", {}).get("status") in ("Charging", "Preparing"))
    await asyncio.sleep(6)
    await api(EV_API, "POST", "/api/unplug", {})
    await asyncio.sleep(3)
    state = await api(STATION_API, "GET", "/api/state")
    t.check("Auto-stopped", state.get("connectors", {}).get("1", {}).get("status") == "Available")

async def test_10_csms_remote(t):
    """CSMS remote start/stop."""
    print("\n─── 10. Remote Start/Stop ───")
    csms = await api(CSMS_API, "GET", "/api/state")
    cps = csms.get("chargePoints", {})
    if not cps: t.fail("No CPs"); return
    cp_id = list(cps.keys())[0]
    r = await api(CSMS_API, "POST", "/api/remote-start",
        {"cpId": cp_id, "connectorId": 1, "idTag": "TAG001"})
    t.check("Remote start", r.get("status") == "Accepted")
    await asyncio.sleep(3)
    csms = await api(CSMS_API, "GET", "/api/state")
    txs = csms.get("chargePoints", {}).get(cp_id, {}).get("transactions", {})
    active = [tid for tid, tx in txs.items() if tx.get("active")]
    if active:
        r = await api(CSMS_API, "POST", "/api/remote-stop",
            {"cpId": cp_id, "transactionId": int(active[0])})
        t.check("Remote stop", r.get("status") == "Accepted")
    else:
        t.fail("No active tx for remote stop")
    await asyncio.sleep(2)

async def test_11_cdrs(t):
    """CDR validation."""
    print("\n─── 11. CDR Verification ───")
    r = await api(CSMS_API, "GET", "/api/cdrs")
    cdrs = r if isinstance(r, list) else r.get("cdrs", [])
    if not cdrs:
        csms = await api(CSMS_API, "GET", "/api/state")
        t.check("CDRs exist", csms.get("cdrCount", 0) > 0, f"{csms.get('cdrCount')} CDRs"); return
    t.check("CDRs exist", len(cdrs) > 0, f"{len(cdrs)}")
    cdr = cdrs[-1]
    t.check("CDR has energy", cdr.get("energyWh", 0) >= 0, f"{cdr.get('energyWh')} Wh")
    t.check("CDR has timestamps", bool(cdr.get("startTime") and cdr.get("stopTime")))
    t.check("CDR has idTag", bool(cdr.get("idTag")))


async def run_all():
    t = TestResult()
    print("=" * 60)
    print("OCPP Ecosystem v3.0 — Integration Test Suite")
    print(f"  CSMS: {CSMS_API}  Station: {STATION_API}  EV: {EV_API}")
    print("=" * 60)
    for fn in [test_1_basic, test_2_concurrent_connectors, test_3_meter_values,
               test_4_profiles, test_5_reservations, test_6_local_auth,
               test_7_firmware_diag, test_8_faults, test_9_ev_bridge,
               test_10_csms_remote, test_11_cdrs]:
        try: await fn(t)
        except Exception as e: t.fail(fn.__name__, f"Exception: {e}")
    return t.summary()

if __name__ == "__main__":
    ok = asyncio.run(run_all())
    sys.exit(0 if ok else 1)
