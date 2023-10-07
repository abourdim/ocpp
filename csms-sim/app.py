#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
OCPP CSMS Simulator v3.0.0
Central System — multi-CP, reservations, local list push, firmware/diagnostics initiation,
charging profiles, GetCompositeSchedule, billing/CDRs, multi-CP tested.
"""

import asyncio, json, logging, os, signal, sys, time, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "ocpp-common"))

import websockets
from aiohttp import web

from ocpp_common.enums import (
    Action16, RegistrationStatus, AuthorizationStatus,
    ChargePointStatus, StopReason
)
from ocpp_common.messages import OCPPMessage, Call, CallResult, CallError
from ocpp_common.models import IdTagInfo

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("csms-sim")

OCPP_PORT = int(os.environ.get("OCPP_PORT", "9000"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "9001"))
UI_WS_PORT = int(os.environ.get("UI_WS_PORT", "9002"))
HEARTBEAT_INTERVAL = int(os.environ.get("HEARTBEAT_INTERVAL", "60"))
TARIFF_PER_KWH = float(os.environ.get("TARIFF_PER_KWH", "0.30"))
TARIFF_CURRENCY = os.environ.get("TARIFF_CURRENCY", "EUR")


class ConnectedCP:
    def __init__(self, cp_id, ws):
        self.cp_id = cp_id; self.ws = ws; self.registered = False
        self.vendor = ""; self.model = ""; self.serial = ""; self.firmware = ""
        self.connectors = {}; self.transactions = {}; self.next_tx_id = 1000
        self.pending = {}; self.connected_at = datetime.now(timezone.utc).isoformat()
        self.last_heartbeat = None; self.config_cache = {}
        self.meter_history = []  # [{txId, connId, timestamp, sampledValue}]

    def state(self):
        return {"cpId": self.cp_id, "registered": self.registered,
            "vendor": self.vendor, "model": self.model, "serial": self.serial, "firmware": self.firmware,
            "connectors": self.connectors, "transactions": self.transactions,
            "connectedAt": self.connected_at, "lastHeartbeat": self.last_heartbeat,
            "meterHistory": self.meter_history[-20:]}


class CSMSSimulator:
    def __init__(self):
        self.charge_points = {}
        self.ui_clients = set()
        self.authorized_tags = {
            "TAG001": "Accepted", "TAG002": "Accepted", "TAG003": "Accepted",
            "FLEET01": "Accepted", "FLEET02": "Accepted",
            "BLOCKED1": "Blocked", "EXPIRED1": "Expired", "INVALID1": "Invalid",
        }
        self.log_entries = []
        # [#14] Reservation tracking
        self._next_reservation_id = 100
        # Billing / CDRs
        self.cdrs = []
        # Persistence
        self._data_dir = Path(os.environ.get("DATA_DIR", "."))
        self._load_persistent()

    def _load_persistent(self):
        """Load CDRs and tags from JSON files if they exist."""
        cdrs_file = self._data_dir / "csms_cdrs.json"
        tags_file = self._data_dir / "csms_tags.json"
        if cdrs_file.exists():
            try:
                self.cdrs = json.loads(cdrs_file.read_text())
                log.info(f"Loaded {len(self.cdrs)} CDRs from {cdrs_file}")
            except: pass
        if tags_file.exists():
            try:
                self.authorized_tags.update(json.loads(tags_file.read_text()))
                log.info(f"Loaded {len(self.authorized_tags)} tags from {tags_file}")
            except: pass

    def _save_cdrs(self):
        try: (self._data_dir / "csms_cdrs.json").write_text(json.dumps(self.cdrs, default=str))
        except: pass

    def _save_tags(self):
        try: (self._data_dir / "csms_tags.json").write_text(json.dumps(self.authorized_tags))
        except: pass

    async def handle_cp(self, ws, path=None):
        raw_path = path
        if not raw_path:
            try: raw_path = ws.request.path
            except AttributeError:
                try: raw_path = ws.path
                except AttributeError: raw_path = None
        cp_id = raw_path.strip("/").split("/")[-1] if raw_path else "UNKNOWN"
        self._log("INFO", f"CP connected: {cp_id}")
        cp = ConnectedCP(cp_id, ws)
        self.charge_points[cp_id] = cp
        await self._notify_ui({"type": "cp_connected", "cpId": cp_id})
        try:
            async for raw in ws:
                self._log("RX", f"[{cp_id}] {raw}")
                await self._notify_ui({"type": "message", "cpId": cp_id, "dir": "rx", "raw": raw})
                try:
                    msg = OCPPMessage.parse(raw)
                    if isinstance(msg, Call): await self._handle_cp_call(cp, msg)
                    elif isinstance(msg, (CallResult, CallError)):
                        fut = cp.pending.pop(msg.message_id, None)
                        if fut and not fut.done(): fut.set_result(msg)
                except Exception as e: self._log("ERROR", f"[{cp_id}] {e}")
        except websockets.ConnectionClosed: pass
        finally:
            self._log("INFO", f"CP disconnected: {cp_id}")
            if cp_id in self.charge_points: del self.charge_points[cp_id]
            await self._notify_ui({"type": "cp_disconnected", "cpId": cp_id})

    async def _send_to_cp(self, cp, msg):
        raw = msg.to_json()
        self._log("TX", f"[{cp.cp_id}] {raw}")
        await self._notify_ui({"type": "message", "cpId": cp.cp_id, "dir": "tx", "raw": raw})
        await cp.ws.send(raw)

    async def _call_cp(self, cp, action, payload, timeout=10.0):
        call = Call(action=action, payload=payload)
        fut = asyncio.get_event_loop().create_future()
        cp.pending[call.message_id] = fut
        await self._send_to_cp(cp, call)
        try: return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError: cp.pending.pop(call.message_id, None); return None

    # ═══ CP → CSMS HANDLERS ═══

    async def _handle_cp_call(self, cp, call):
        h = {"BootNotification": self._h_boot, "Heartbeat": self._h_hb,
             "Authorize": self._h_auth, "StartTransaction": self._h_start_tx,
             "StopTransaction": self._h_stop_tx, "StatusNotification": self._h_status,
             "MeterValues": self._h_meter, "DataTransfer": self._h_dt,
             "DiagnosticsStatusNotification": self._h_diag, "FirmwareStatusNotification": self._h_fw}
        handler = h.get(call.action)
        if not handler:
            # Unknown action → NotImplemented error
            err = CallError(message_id=call.message_id, error_code="NotImplemented", error_description=f"Unknown action: {call.action}")
            await self._send_to_cp(cp, err)
            self._log("WARN", f"[{cp.cp_id}] Unknown action: {call.action}")
            return
        # Validate required fields
        vr = self._validate(call.action, call.payload)
        if vr:
            err = CallError(message_id=call.message_id, error_code="FormationViolation", error_description=vr)
            await self._send_to_cp(cp, err)
            self._log("WARN", f"[{cp.cp_id}] Validation: {vr}")
            return
        result = await handler(cp, call)
        await self._send_to_cp(cp, result)
        await self._notify_ui({"type": "state", "state": self._get_state()})

    # OCPP 1.6 required field validation
    REQUIRED_FIELDS = {
        "BootNotification": ["chargePointVendor", "chargePointModel"],
        "StartTransaction": ["connectorId", "idTag", "meterStart", "timestamp"],
        "StopTransaction": ["meterStop", "timestamp", "transactionId"],
        "Authorize": ["idTag"],
        "StatusNotification": ["connectorId", "errorCode", "status"],
        "MeterValues": ["connectorId"],
    }

    def _validate(self, action, payload):
        required = self.REQUIRED_FIELDS.get(action, [])
        missing = [f for f in required if f not in payload]
        return f"Missing required fields: {', '.join(missing)}" if missing else None

    async def _h_boot(self, cp, c):
        cp.vendor = c.payload.get("chargePointVendor", "")
        cp.model = c.payload.get("chargePointModel", "")
        cp.serial = c.payload.get("chargePointSerialNumber", "")
        cp.firmware = c.payload.get("firmwareVersion", "")
        cp.registered = True
        self._log("INFO", f"[{cp.cp_id}] Boot: {cp.vendor} {cp.model} FW:{cp.firmware}")
        return c.create_result({"status": "Accepted", "currentTime": datetime.now(timezone.utc).isoformat(), "interval": HEARTBEAT_INTERVAL})

    async def _h_hb(self, cp, c):
        cp.last_heartbeat = datetime.now(timezone.utc).isoformat()
        return c.create_result({"currentTime": datetime.now(timezone.utc).isoformat()})

    async def _h_auth(self, cp, c):
        tag = c.payload.get("idTag", ""); status = self.authorized_tags.get(tag, "Invalid")
        self._log("INFO", f"[{cp.cp_id}] Auth: {tag} → {status}")
        return c.create_result({"idTagInfo": {"status": status}})

    async def _h_start_tx(self, cp, c):
        cid = c.payload.get("connectorId", 1); tag = c.payload.get("idTag", "")
        ms = c.payload.get("meterStart", 0)
        txid = cp.next_tx_id; cp.next_tx_id += 1
        auth = self.authorized_tags.get(tag, "Accepted")
        cp.transactions[str(txid)] = {"connId": cid, "idTag": tag, "meterStart": ms,
            "startTime": datetime.now(timezone.utc).isoformat(), "active": True}
        if cid not in cp.connectors: cp.connectors[cid] = {"status": "Charging", "errorCode": "NoError", "meterWh": ms, "txId": txid, "idTag": tag}
        else: cp.connectors[cid].update({"txId": txid, "idTag": tag, "status": "Charging"})
        self._log("INFO", f"[{cp.cp_id}] Tx {txid}: conn={cid} tag={tag}")
        return c.create_result({"transactionId": txid, "idTagInfo": {"status": auth}})

    async def _h_stop_tx(self, cp, c):
        txid = c.payload.get("transactionId"); tag = c.payload.get("idTag", "")
        ms = c.payload.get("meterStop", 0); reason = c.payload.get("reason", "Local")
        tx = cp.transactions.get(str(txid))
        if tx:
            tx["active"] = False; tx["meterStop"] = ms; tx["stopTime"] = datetime.now(timezone.utc).isoformat()
            tx["reason"] = reason
            energy = ms - tx.get("meterStart", 0)
            cost = round((energy / 1000) * TARIFF_PER_KWH, 2)
            # Generate CDR
            self.cdrs.append({"txId": txid, "cpId": cp.cp_id, "connId": tx["connId"], "idTag": tx["idTag"],
                "meterStart": tx["meterStart"], "meterStop": ms, "energyWh": energy,
                "startTime": tx["startTime"], "stopTime": tx["stopTime"], "reason": reason,
                "cost": cost, "currency": TARIFF_CURRENCY, "tariffPerKwh": TARIFF_PER_KWH})
            self._log("INFO", f"[{cp.cp_id}] Tx {txid} stopped: {energy}Wh, {cost} {TARIFF_CURRENCY} ({reason})")
            self._save_cdrs()
            # Update connector
            cid = tx["connId"]
            if cid in cp.connectors: cp.connectors[cid].update({"txId": None, "idTag": None})
        return c.create_result({"idTagInfo": {"status": self.authorized_tags.get(tag, "Accepted")}})

    async def _h_status(self, cp, c):
        cid = c.payload.get("connectorId", 0); st = c.payload.get("status", "Available")
        ec = c.payload.get("errorCode", "NoError"); info = c.payload.get("info", "")
        if cid > 0:
            if cid not in cp.connectors: cp.connectors[cid] = {}
            cp.connectors[cid].update({"status": st, "errorCode": ec, "info": info})
        self._log("INFO", f"[{cp.cp_id}] Status conn={cid}: {st} ({ec})" + (f" [{info}]" if info else ""))
        return c.create_result({})

    async def _h_meter(self, cp, c):
        cid = c.payload.get("connectorId"); txid = c.payload.get("transactionId")
        for mv in c.payload.get("meterValue", []):
            ts = mv.get("timestamp"); samples = mv.get("sampledValue", [])
            cp.meter_history.append({"txId": txid, "connId": cid, "timestamp": ts, "sampledValue": samples})
            if len(cp.meter_history) > 200: cp.meter_history = cp.meter_history[-200:]
            for s in samples:
                if s.get("measurand") == "Energy.Active.Import.Register" and cid in cp.connectors:
                    try: cp.connectors[cid]["meterWh"] = int(s["value"])
                    except: pass
        return c.create_result({})

    async def _h_dt(self, cp, c): return c.create_result({"status": "Accepted"})
    async def _h_diag(self, cp, c):
        self._log("INFO", f"[{cp.cp_id}] Diagnostics: {c.payload.get('status')}")
        return c.create_result({})
    async def _h_fw(self, cp, c):
        self._log("INFO", f"[{cp.cp_id}] Firmware: {c.payload.get('status')}")
        return c.create_result({})

    # ═══ CSMS → CP COMMANDS ═══

    async def remote_start(self, cp_id, cid, id_tag, profile=None):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        payload = {"idTag": id_tag, "connectorId": cid}
        if profile: payload["chargingProfile"] = profile
        r = await self._call_cp(cp, "RemoteStartTransaction", payload)
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def remote_stop(self, cp_id, tx_id):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "RemoteStopTransaction", {"transactionId": tx_id})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def reset_cp(self, cp_id, reset_type="Soft"):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "Reset", {"type": reset_type})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def get_config(self, cp_id, keys=None):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        payload = {"key": keys} if keys else {}
        r = await self._call_cp(cp, "GetConfiguration", payload)
        return r.payload if r and isinstance(r, CallResult) else {"error": "Failed"}

    async def change_config(self, cp_id, key, value):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "ChangeConfiguration", {"key": key, "value": value})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def trigger_message(self, cp_id, message, connector_id=None):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        payload = {"requestedMessage": message}
        if connector_id: payload["connectorId"] = connector_id
        r = await self._call_cp(cp, "TriggerMessage", payload)
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def unlock_connector(self, cp_id, cid):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "UnlockConnector", {"connectorId": cid})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    # [#12] Charging profiles
    async def set_charging_profile(self, cp_id, cid, profile):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "SetChargingProfile", {"connectorId": cid, "csChargingProfiles": profile})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def clear_charging_profile(self, cp_id, profile_id=None, cid=None):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        payload = {}
        if profile_id is not None: payload["id"] = profile_id
        if cid is not None: payload["connectorId"] = cid
        r = await self._call_cp(cp, "ClearChargingProfile", payload)
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    async def get_composite_schedule(self, cp_id, cid, duration=86400):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "GetCompositeSchedule", {"connectorId": cid, "duration": duration})
        return r.payload if r and isinstance(r, CallResult) else {"error": "Failed"}

    # [#14] Reservations
    async def reserve_now(self, cp_id, cid, id_tag, expiry_minutes=30):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        rid = self._next_reservation_id; self._next_reservation_id += 1
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=expiry_minutes)).isoformat()
        r = await self._call_cp(cp, "ReserveNow", {
            "connectorId": cid, "idTag": id_tag, "reservationId": rid, "expiryDate": expiry})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed", "reservationId": rid}

    async def cancel_reservation(self, cp_id, reservation_id):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "CancelReservation", {"reservationId": reservation_id})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    # [#15] Local auth list push
    async def send_local_list(self, cp_id, tags=None, version=1, update_type="Full"):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        entries = []
        src = tags if tags else self.authorized_tags
        for tag, status in (src.items() if isinstance(src, dict) else [(t, "Accepted") for t in src]):
            entries.append({"idTag": tag, "idTagInfo": {"status": status}})
        r = await self._call_cp(cp, "SendLocalList", {
            "listVersion": version, "updateType": update_type, "localAuthorizationList": entries})
        return {"status": r.payload.get("status") if r and isinstance(r, CallResult) else "Failed"}

    # [#16] Firmware / Diagnostics
    async def update_firmware(self, cp_id, location="https://firmware.example.com/v2.0.bin"):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "UpdateFirmware", {
            "location": location, "retrieveDate": datetime.now(timezone.utc).isoformat()})
        return {"ok": True}

    async def get_diagnostics(self, cp_id, location="https://logs.example.com/upload"):
        cp = self.charge_points.get(cp_id)
        if not cp: return {"error": "CP not connected"}
        r = await self._call_cp(cp, "GetDiagnostics", {"location": location})
        return r.payload if r and isinstance(r, CallResult) else {"error": "Failed"}

    # ═══ STATE ═══

    def _get_state(self):
        return {"chargePoints": {k: v.state() for k, v in self.charge_points.items()},
                "authorizedTags": self.authorized_tags, "cpCount": len(self.charge_points),
                "cdrs": self.cdrs[-50:], "cdrCount": len(self.cdrs)}

    def _log(self, level, msg):
        entry = {"time": datetime.now(timezone.utc).isoformat(), "level": level, "msg": msg}
        self.log_entries.append(entry)
        if len(self.log_entries) > 500: self.log_entries = self.log_entries[-500:]
        log.info(f"[{level}] {msg}")

    async def _notify_ui(self, data):
        if not self.ui_clients: return
        raw = json.dumps(data, default=str); dead = set()
        for ws in self.ui_clients:
            try: await ws.send(raw)
            except: dead.add(ws)
        self.ui_clients -= dead


csms = CSMSSimulator()

async def handle_index(r): return web.FileResponse(Path(__file__).parent / "static" / "index.html")
async def handle_api_state(r): return web.json_response(csms._get_state())
async def handle_api_logs(r): return web.json_response(csms.log_entries[-100:])

async def handle_api_remote_start(r):
    d = await r.json()
    return web.json_response(await csms.remote_start(d["cpId"], d.get("connectorId", 1), d.get("idTag", "TAG001"), d.get("chargingProfile")))
async def handle_api_remote_stop(r):
    d = await r.json(); return web.json_response(await csms.remote_stop(d["cpId"], d.get("transactionId", 0)))
async def handle_api_reset(r):
    d = await r.json(); return web.json_response(await csms.reset_cp(d["cpId"], d.get("type", "Soft")))
async def handle_api_get_config(r):
    d = await r.json(); return web.json_response(await csms.get_config(d["cpId"], d.get("keys")))
async def handle_api_change_config(r):
    d = await r.json(); return web.json_response(await csms.change_config(d["cpId"], d["key"], d["value"]))
async def handle_api_trigger(r):
    d = await r.json(); return web.json_response(await csms.trigger_message(d["cpId"], d["message"], d.get("connectorId")))
async def handle_api_unlock(r):
    d = await r.json(); return web.json_response(await csms.unlock_connector(d["cpId"], d.get("connectorId", 1)))
async def handle_api_add_tag(r):
    d = await r.json(); csms.authorized_tags[d["idTag"]] = d.get("status", "Accepted"); csms._save_tags(); return web.json_response({"ok": True})
# v2 endpoints
async def handle_api_set_profile(r):
    d = await r.json(); return web.json_response(await csms.set_charging_profile(d["cpId"], d.get("connectorId", 1), d["profile"]))
async def handle_api_clear_profile(r):
    d = await r.json(); return web.json_response(await csms.clear_charging_profile(d["cpId"], d.get("id"), d.get("connectorId")))
async def handle_api_composite(r):
    d = await r.json(); return web.json_response(await csms.get_composite_schedule(d["cpId"], d.get("connectorId", 1), d.get("duration", 86400)))
async def handle_api_reserve(r):
    d = await r.json(); return web.json_response(await csms.reserve_now(d["cpId"], d.get("connectorId", 1), d.get("idTag", "TAG001"), d.get("minutes", 30)))
async def handle_api_cancel_res(r):
    d = await r.json(); return web.json_response(await csms.cancel_reservation(d["cpId"], d["reservationId"]))
async def handle_api_local_list(r):
    d = await r.json(); return web.json_response(await csms.send_local_list(d["cpId"], d.get("tags"), d.get("version", 1), d.get("updateType", "Full")))
async def handle_api_fw_update(r):
    d = await r.json(); return web.json_response(await csms.update_firmware(d["cpId"], d.get("location", "")))
async def handle_api_diag(r):
    d = await r.json(); return web.json_response(await csms.get_diagnostics(d["cpId"], d.get("location", "")))
async def handle_api_cdrs(r): return web.json_response(csms.cdrs[-100:])

async def ui_ws_handler(ws, path=None):
    csms.ui_clients.add(ws)
    try:
        await ws.send(json.dumps({"type": "state", "state": csms._get_state()}, default=str))
        async for raw in ws:
            d = json.loads(raw); cmd = d.get("cmd")
            if cmd == "getState": await ws.send(json.dumps({"type": "state", "state": csms._get_state()}, default=str))
            elif cmd == "remoteStart": await csms.remote_start(d["cpId"], d.get("connectorId", 1), d.get("idTag", "TAG001"))
            elif cmd == "remoteStop": await csms.remote_stop(d["cpId"], d.get("transactionId", 0))
            elif cmd == "reset": await csms.reset_cp(d["cpId"], d.get("type", "Soft"))
    except websockets.ConnectionClosed: pass
    finally: csms.ui_clients.discard(ws)

async def handle_api_meter_history(r):
    cp_id = r.query.get("cpId", "")
    if cp_id and cp_id in csms.charge_points:
        cp = csms.charge_points[cp_id]
        return web.json_response(getattr(cp, "meter_history", []))
    return web.json_response([])

async def handle_health(r):
    return web.json_response({"status": "ok", "service": "csms-sim", "chargePoints": len(csms.charge_points)})

async def handle_api_set_tariff(r):
    global TARIFF_PER_KWH, TARIFF_CURRENCY
    d = await r.json()
    if "rate" in d: TARIFF_PER_KWH = float(d["rate"])
    if "currency" in d: TARIFF_CURRENCY = str(d["currency"])
    csms._log("INFO", f"Tariff updated: {TARIFF_PER_KWH} {TARIFF_CURRENCY}/kWh")
    return web.json_response({"ok": True, "rate": TARIFF_PER_KWH, "currency": TARIFF_CURRENCY})

async def handle_api_get_tariff(r):
    return web.json_response({"rate": TARIFF_PER_KWH, "currency": TARIFF_CURRENCY})

@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        return web.Response(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET,POST,OPTIONS", "Access-Control-Allow-Headers": "Content-Type"})
    resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp

async def main():
    ocpp_server = await websockets.serve(csms.handle_cp, "0.0.0.0", OCPP_PORT, subprotocols=["ocpp1.6"])
    log.info(f"🏢 CSMS v3.0 OCPP: ws://localhost:{OCPP_PORT}/ocpp/{{cpId}}")
    app = web.Application(middlewares=[cors_middleware])
    routes = [
        ("GET", "/", handle_index), ("GET", "/api/state", handle_api_state), ("GET", "/api/logs", handle_api_logs),
        ("GET", "/api/cdrs", handle_api_cdrs), ("GET", "/api/meter-history", handle_api_meter_history),
        ("GET", "/health", handle_health),
        ("POST", "/api/remote-start", handle_api_remote_start), ("POST", "/api/remote-stop", handle_api_remote_stop),
        ("POST", "/api/reset", handle_api_reset), ("POST", "/api/get-config", handle_api_get_config),
        ("POST", "/api/change-config", handle_api_change_config), ("POST", "/api/trigger", handle_api_trigger),
        ("POST", "/api/unlock", handle_api_unlock), ("POST", "/api/add-tag", handle_api_add_tag),
        ("POST", "/api/set-profile", handle_api_set_profile), ("POST", "/api/clear-profile", handle_api_clear_profile),
        ("POST", "/api/composite-schedule", handle_api_composite),
        ("POST", "/api/reserve", handle_api_reserve), ("POST", "/api/cancel-reservation", handle_api_cancel_res),
        ("POST", "/api/send-local-list", handle_api_local_list),
        ("POST", "/api/update-firmware", handle_api_fw_update), ("POST", "/api/get-diagnostics", handle_api_diag),
        ("GET", "/api/tariff", handle_api_get_tariff), ("POST", "/api/set-tariff", handle_api_set_tariff),
    ]
    for m, p, h in routes: getattr(app.router, f"add_{m.lower()}")(p, h)
    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", HTTP_PORT).start()
    log.info(f"🏢 CSMS v3.0 UI: http://localhost:{HTTP_PORT}")
    await websockets.serve(ui_ws_handler, "0.0.0.0", UI_WS_PORT)
    log.info(f"🏢 CSMS v3.0 WS: ws://localhost:{UI_WS_PORT}")

    # Graceful shutdown
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(_shutdown(runner, ocpp_server)))
        except NotImplementedError:
            pass  # Windows
    await asyncio.Future()

async def _shutdown(runner, ocpp_server):
    log.info("Shutting down...")
    ocpp_server.close(); await ocpp_server.wait_closed()
    await runner.cleanup()
    asyncio.get_event_loop().stop()

if __name__ == "__main__": asyncio.run(main())
