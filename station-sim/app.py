#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
OCPP Charging Station Simulator v3.0.0
OCPP 1.6J Charge Point — N connectors, auto-reconnect, EV bridge, composite schedules,
offline queue, reservations, local auth, firmware/diagnostics, fault injection.
"""

import asyncio, json, logging, math, os, random, signal, sys, time, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "ocpp-common"))

import websockets
from aiohttp import web

from ocpp_common.enums import (
    Action16, ChargePointStatus, ChargePointErrorCode,
    RegistrationStatus, AuthorizationStatus, Measurand, StopReason
)
from ocpp_common.messages import OCPPMessage, Call, CallResult, CallError
from ocpp_common.models import ChargePoint, Connector, Transaction, IdTagInfo, MeterValue

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("station-sim")

CSMS_URL = os.environ.get("CSMS_URL", "ws://localhost:9000/ocpp")
CP_ID = os.environ.get("CP_ID", "CS001")
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8080"))
UI_WS_PORT = int(os.environ.get("UI_WS_PORT", "8083"))
EV_SIM_URL = os.environ.get("EV_SIM_URL", "http://localhost:8081")
NUM_CONNECTORS = int(os.environ.get("NUM_CONNECTORS", "2"))
CONNECTOR_TYPE = os.environ.get("CONNECTOR_TYPE", "CCS2/Type2")
AUTO_CONNECT = os.environ.get("AUTO_CONNECT", "true").lower() == "true"


class StationSimulator:
    def __init__(self):
        self.cp = ChargePoint(cp_id=CP_ID)
        self.cp.connectors = {i: Connector(connector_id=i) for i in range(1, NUM_CONNECTORS + 1)}
        self.cp.config["ConnectorPhaseRotation"] = ",".join(f"{i}.RST" for i in range(1, NUM_CONNECTORS + 1))
        self.cp.config["ConnectorType"] = CONNECTOR_TYPE
        self.ws = None; self.ui_clients = set(); self.transactions = {}
        self.pending_calls = {}; self.connected = False
        self.heartbeat_task = None; self.meter_tasks = {}; self.log_entries = []
        self.reconnect_task = None; self._reconn_attempt = 0
        self._auto_connect = AUTO_CONNECT
        # [#15] Local auth cache
        self.local_auth_list = {}; self.local_auth_version = 0
        # [#12] Charging profiles
        self.charging_profiles = {}  # connId -> [profiles]
        # [#14] Reservations
        self.reservations = {}  # connId -> {reservationId, idTag, expiryDate}
        # [#16] Firmware/Diagnostics
        self._fw_status = "Idle"; self._diag_status = "Idle"
        # [#28] Offline queue
        self._offline_queue = []
        self._data_dir = Path(os.environ.get("DATA_DIR", "."))
        self._load_offline_queue()

    def _load_offline_queue(self):
        qf = self._data_dir / "station_queue.json"
        if qf.exists():
            try:
                self._offline_queue = json.loads(qf.read_text())
                if self._offline_queue:
                    log.info(f"Loaded {len(self._offline_queue)} queued messages from {qf}")
            except: pass

    def _save_offline_queue(self):
        try: (self._data_dir / "station_queue.json").write_text(json.dumps(self._offline_queue))
        except: pass
        # [#17] Fault injection
        self._fault_mode = None

    # ═══ CONNECTION ═══

    async def connect_csms(self):
        if self.connected: return
        url = f"{CSMS_URL}/{self.cp.cp_id}"
        self._log("INFO", f"Connecting to {url}...")
        try:
            self.ws = await websockets.connect(url, subprotocols=["ocpp1.6"])
            self.connected = True; self._reconn_attempt = 0
            self._log("INFO", "Connected to CSMS ✓")
            await self._notify_ui({"type": "connection", "connected": True})
            asyncio.create_task(self._recv_loop())
            await self.send_boot_notification()
            await self._flush_offline_queue()
        except Exception as e:
            self._log("ERROR", f"Connection failed: {e}")
            self.connected = False
            await self._notify_ui({"type": "connection", "connected": False, "error": str(e)})
            self._schedule_reconnect()

    def _schedule_reconnect(self):
        if self.reconnect_task and not self.reconnect_task.done(): return
        self._reconn_attempt += 1
        delay = min(2 ** self._reconn_attempt + random.uniform(0, 2), 60)
        self._log("INFO", f"Reconnect in {delay:.0f}s (attempt {self._reconn_attempt})")
        self.reconnect_task = asyncio.create_task(self._reconnect_after(delay))

    async def _reconnect_after(self, delay):
        await asyncio.sleep(delay)
        if not self.connected: await self.connect_csms()

    async def disconnect_csms(self):
        self.connected = False
        for t in [self.reconnect_task, self.heartbeat_task]:
            if t: t.cancel()
        for t in self.meter_tasks.values(): t.cancel()
        self.meter_tasks.clear()
        if self.ws: await self.ws.close(); self.ws = None
        self._log("INFO", "Disconnected")
        await self._notify_ui({"type": "connection", "connected": False})

    async def _recv_loop(self):
        try:
            async for raw in self.ws:
                self._log("RX", raw)
                await self._notify_ui({"type": "message", "dir": "rx", "raw": raw})
                try:
                    msg = OCPPMessage.parse(raw)
                    if isinstance(msg, Call): await self._handle_csms_call(msg)
                    elif isinstance(msg, (CallResult, CallError)):
                        fut = self.pending_calls.pop(msg.message_id, None)
                        if fut and not fut.done(): fut.set_result(msg)
                except Exception as e: self._log("ERROR", f"Parse: {e}")
        except websockets.ConnectionClosed:
            self._log("WARN", "Connection lost")
            self.connected = False
            await self._notify_ui({"type": "connection", "connected": False})
            self._schedule_reconnect()

    async def _send(self, msg):
        raw = msg.to_json()
        self._log("TX", raw)
        await self._notify_ui({"type": "message", "dir": "tx", "raw": raw})
        if self.ws and self.connected: await self.ws.send(raw)
        else: self._offline_queue.append(raw); self._save_offline_queue()
        return raw

    async def _call(self, action, payload, timeout=10.0):
        call = Call(action=action, payload=payload)
        if not self.connected:
            self._offline_queue.append(call.to_json()); self._save_offline_queue()
            return None
        fut = asyncio.get_event_loop().create_future()
        self.pending_calls[call.message_id] = fut
        await self._send(call)
        try: return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            self.pending_calls.pop(call.message_id, None)
            return None

    async def _flush_offline_queue(self):
        if not self._offline_queue: return
        self._log("INFO", f"Flushing {len(self._offline_queue)} queued messages")
        q = self._offline_queue[:]; self._offline_queue.clear(); self._save_offline_queue()
        for raw in q:
            if self.ws and self.connected:
                await self.ws.send(raw); await asyncio.sleep(0.1)

    # ═══ OCPP OPERATIONS ═══

    async def send_boot_notification(self):
        result = await self._call("BootNotification", {
            "chargePointVendor": self.cp.vendor, "chargePointModel": self.cp.model,
            "chargePointSerialNumber": self.cp.serial_number, "firmwareVersion": self.cp.firmware_version,
        })
        if result and isinstance(result, CallResult):
            status = result.payload.get("status", "Rejected")
            interval = result.payload.get("interval", 300)
            self.cp.heartbeat_interval = interval
            self.cp.config["HeartbeatInterval"] = str(interval)
            if status == "Accepted":
                self.cp.registered = True
                self.heartbeat_task = asyncio.create_task(self._heartbeat_loop())
                for cid in self.cp.connectors:
                    await self.send_status(cid, self.cp.connectors[cid].status)
            elif status == "Pending":
                await asyncio.sleep(interval); await self.send_boot_notification()
        await self._notify_ui({"type": "state", "state": self._get_state()})

    async def _heartbeat_loop(self):
        while self.connected:
            await asyncio.sleep(self.cp.heartbeat_interval)
            if self.connected: await self._call("Heartbeat", {})

    async def send_status(self, cid, status, ec=ChargePointErrorCode.NO_ERROR, info=""):
        if cid in self.cp.connectors:
            self.cp.connectors[cid].status = status
            self.cp.connectors[cid].error_code = ec
        payload = {"connectorId": cid, "timestamp": datetime.now(timezone.utc).isoformat(),
                   "status": status.value if hasattr(status, 'value') else status,
                   "errorCode": ec.value if hasattr(ec, 'value') else ec}
        if info: payload["info"] = info
        await self._call("StatusNotification", payload)
        await self._notify_ui({"type": "state", "state": self._get_state()})

    async def authorize(self, id_tag):
        # Local auth first
        local = self.local_auth_list.get(id_tag)
        if local: return local["status"]
        result = await self._call("Authorize", {"idTag": id_tag})
        if result and isinstance(result, CallResult):
            return result.payload.get("idTagInfo", {}).get("status", "Invalid")
        return "Invalid"

    async def start_transaction(self, cid, id_tag):
        conn = self.cp.connectors.get(cid)
        if not conn: return
        # Fault check
        if self._fault_mode:
            ec_map = {"ground_fault": ChargePointErrorCode.GROUND_FAILURE,
                      "over_current": ChargePointErrorCode.OVER_CURRENT_FAILURE,
                      "ev_communication": ChargePointErrorCode.EV_COMMUNICATION_ERROR,
                      "power_meter": ChargePointErrorCode.POWER_METER_FAILURE}
            await self.send_status(cid, ChargePointStatus.FAULTED,
                                   ec_map.get(self._fault_mode, ChargePointErrorCode.OTHER_ERROR), self._fault_mode)
            return
        # Reservation check
        res = self.reservations.get(cid)
        if res and res["idTag"] != id_tag: return
        if not conn.is_available and conn.status != ChargePointStatus.RESERVED: return

        await self.send_status(cid, ChargePointStatus.PREPARING)
        auth = await self.authorize(id_tag)
        if auth != "Accepted":
            await self.send_status(cid, ChargePointStatus.AVAILABLE); return
        if res: del self.reservations[cid]

        result = await self._call("StartTransaction", {
            "connectorId": cid, "idTag": id_tag,
            "meterStart": int(conn.meter_wh), "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        tx_id = result.payload.get("transactionId", self.cp.next_transaction_id) if result and isinstance(result, CallResult) else self.cp.next_transaction_id
        self.cp.next_transaction_id = tx_id + 1
        tx = Transaction(transaction_id=tx_id, connector_id=cid, id_tag=id_tag, meter_start=conn.meter_wh)
        self.transactions[tx_id] = tx; conn.transaction_id = tx_id; conn.id_tag = id_tag
        await self.send_status(cid, ChargePointStatus.CHARGING)
        self.meter_tasks[cid] = asyncio.create_task(self._meter_loop(cid, tx_id))
        await self._notify_ui({"type": "state", "state": self._get_state()})

    async def stop_transaction(self, cid, reason="Local"):
        conn = self.cp.connectors.get(cid)
        if not conn or not conn.transaction_id: return
        tx_id = conn.transaction_id; tx = self.transactions.get(tx_id)
        if not tx: return
        task = self.meter_tasks.pop(cid, None)
        if task: task.cancel()
        tx.meter_stop = conn.meter_wh; tx.stop_time = datetime.now(timezone.utc); tx.stop_reason = reason
        await self.send_status(cid, ChargePointStatus.FINISHING)
        await self._call("StopTransaction", {
            "transactionId": tx_id, "idTag": conn.id_tag or "",
            "meterStop": int(tx.meter_stop), "timestamp": datetime.now(timezone.utc).isoformat(), "reason": reason,
        })
        conn.transaction_id = None; conn.id_tag = None; conn.charging_power_w = 0
        await self.send_status(cid, ChargePointStatus.AVAILABLE)
        await self._notify_ui({"type": "state", "state": self._get_state()})

    # ═══ [#5] METER VALUES FROM EV SIM ═══

    async def _get_ev_state(self):
        try:
            import urllib.request
            return json.loads(urllib.request.urlopen(f"{EV_SIM_URL}/api/state", timeout=2).read())
        except Exception: return None

    def _power_limit(self, cid):
        profiles = self.charging_profiles.get(cid, [])
        if not profiles: return float("inf")
        best = max(profiles, key=lambda p: p.get("stackLevel", 0))
        periods = best.get("chargingSchedule", {}).get("chargingSchedulePeriod", [])
        if not periods: return float("inf")
        limit = periods[-1].get("limit", float("inf"))
        if best.get("chargingSchedule", {}).get("chargingRateUnit") == "A": limit *= 230
        return limit

    async def _meter_loop(self, cid, tx_id):
        interval = int(self.cp.config.get("MeterValueSampleInterval", "30"))
        conn = self.cp.connectors.get(cid)
        while conn and conn.transaction_id == tx_id:
            await asyncio.sleep(interval)
            if conn.transaction_id != tx_id: break
            ev = await self._get_ev_state()
            plimit = self._power_limit(cid)
            if ev and ev.get("battery", {}).get("charging"):
                bat = ev["battery"]
                pw = min(bat.get("chargingKw", 0) * 1000, plimit)
                conn.meter_wh += pw * (interval / 3600); conn.charging_power_w = pw
                conn._voltage = 230; conn._current_a = pw / 230; conn._soc_pct = bat.get("socPct", 0); conn._temp_c = bat.get("temperatureC", 25)
                sampled = [
                    {"value": str(int(conn.meter_wh)), "measurand": "Energy.Active.Import.Register", "unit": "Wh"},
                    {"value": str(int(pw)), "measurand": "Power.Active.Import", "unit": "W"},
                    {"value": f"{pw/230:.1f}", "measurand": "Current.Import", "unit": "A"},
                    {"value": "230", "measurand": "Voltage", "unit": "V"},
                    {"value": str(int(bat.get("socPct", 0))), "measurand": "SoC", "unit": "Percent"},
                    {"value": f"{bat.get('temperatureC', 25):.1f}", "measurand": "Temperature", "unit": "Celsius"},
                ]
            else:
                pw = min(7000, plimit); conn.meter_wh += pw * (interval / 3600); conn.charging_power_w = pw
                sampled = [
                    {"value": str(int(conn.meter_wh)), "measurand": "Energy.Active.Import.Register", "unit": "Wh"},
                    {"value": str(int(pw)), "measurand": "Power.Active.Import", "unit": "W"},
                    {"value": f"{pw/230:.1f}", "measurand": "Current.Import", "unit": "A"},
                    {"value": "230", "measurand": "Voltage", "unit": "V"},
                ]
            await self._call("MeterValues", {
                "connectorId": cid, "transactionId": tx_id,
                "meterValue": [{"timestamp": datetime.now(timezone.utc).isoformat(), "sampledValue": sampled}]
            })
            await self._notify_ui({"type": "state", "state": self._get_state()})

    # ═══ CSMS → CP HANDLERS ═══

    async def _handle_csms_call(self, call):
        h = {
            "RemoteStartTransaction": self._h_remote_start, "RemoteStopTransaction": self._h_remote_stop,
            "Reset": self._h_reset, "UnlockConnector": self._h_unlock,
            "ChangeAvailability": self._h_avail, "GetConfiguration": self._h_get_cfg,
            "ChangeConfiguration": self._h_set_cfg, "TriggerMessage": self._h_trigger,
            "SetChargingProfile": self._h_set_profile, "ClearChargingProfile": self._h_clear_profile,
            "GetCompositeSchedule": self._h_composite, "ClearCache": self._h_clear_cache,
            "ReserveNow": self._h_reserve, "CancelReservation": self._h_cancel_res,
            "SendLocalList": self._h_local_list, "GetLocalListVersion": self._h_local_ver,
            "UpdateFirmware": self._h_fw_update, "GetDiagnostics": self._h_diag,
        }
        handler = h.get(call.action)
        result = await handler(call) if handler else call.create_error("NotImplemented", f"{call.action}")
        await self._send(result)

    async def _h_remote_start(self, c):
        cid = c.payload.get("connectorId", 1); it = c.payload.get("idTag", "REMOTE")
        conn = self.cp.connectors.get(cid)
        prof = c.payload.get("chargingProfile")
        if prof: self.charging_profiles.setdefault(cid, []).append(prof)
        if conn and (conn.is_available or conn.status == ChargePointStatus.RESERVED):
            asyncio.create_task(self.start_transaction(cid, it))
            return c.create_result({"status": "Accepted"})
        return c.create_result({"status": "Rejected"})

    async def _h_remote_stop(self, c):
        tid = c.payload.get("transactionId"); tx = self.transactions.get(tid)
        if tx and tx.is_active:
            asyncio.create_task(self.stop_transaction(tx.connector_id, "Remote"))
            return c.create_result({"status": "Accepted"})
        return c.create_result({"status": "Rejected"})

    async def _h_reset(self, c):
        rt = c.payload.get("type", "Soft")
        async def do():
            await asyncio.sleep(2)
            for cid, cn in self.cp.connectors.items():
                if cn.transaction_id: await self.stop_transaction(cid, f"{rt}Reset")
            await self.disconnect_csms(); await asyncio.sleep(3); await self.connect_csms()
        asyncio.create_task(do())
        return c.create_result({"status": "Accepted"})

    async def _h_unlock(self, c):
        cid = c.payload.get("connectorId", 1); conn = self.cp.connectors.get(cid)
        if not conn: return c.create_result({"status": "NotSupported"})
        if conn.transaction_id: asyncio.create_task(self.stop_transaction(cid, "UnlockCommand"))
        return c.create_result({"status": "Unlocked"})

    async def _h_avail(self, c):
        cid = c.payload.get("connectorId", 0)
        ns = ChargePointStatus.AVAILABLE if c.payload.get("type") == "Operative" else ChargePointStatus.UNAVAILABLE
        if cid == 0:
            for i, cn in self.cp.connectors.items():
                if not cn.transaction_id: await self.send_status(i, ns)
        elif cid in self.cp.connectors:
            if self.cp.connectors[cid].transaction_id: return c.create_result({"status": "Scheduled"})
            await self.send_status(cid, ns)
        return c.create_result({"status": "Accepted"})

    async def _h_get_cfg(self, c):
        keys = c.payload.get("key", []); ck = []; uk = []
        for k in (keys or list(self.cp.config.keys())):
            if k in self.cp.config:
                ck.append({"key": k, "readonly": k in ("NumberOfConnectors",), "value": self.cp.config[k]})
            else: uk.append(k)
        return c.create_result({"configurationKey": ck, "unknownKey": uk})

    async def _h_set_cfg(self, c):
        k, v = c.payload.get("key", ""), c.payload.get("value", "")
        if k in ("NumberOfConnectors", "SupportedFeatureProfiles"): return c.create_result({"status": "Rejected"})
        if k in self.cp.config:
            self.cp.config[k] = v
            if k == "HeartbeatInterval": self.cp.heartbeat_interval = int(v)
            return c.create_result({"status": "Accepted"})
        return c.create_result({"status": "NotSupported"})

    async def _h_trigger(self, c):
        msg = c.payload.get("requestedMessage", ""); cid = c.payload.get("connectorId")
        if msg == "StatusNotification" and cid:
            cn = self.cp.connectors.get(cid)
            if cn: asyncio.create_task(self.send_status(cid, cn.status))
        elif msg == "Heartbeat": asyncio.create_task(self._call("Heartbeat", {}))
        elif msg == "BootNotification": asyncio.create_task(self.send_boot_notification())
        elif msg == "FirmwareStatusNotification":
            asyncio.create_task(self._call("FirmwareStatusNotification", {"status": self._fw_status}))
        elif msg == "DiagnosticsStatusNotification":
            asyncio.create_task(self._call("DiagnosticsStatusNotification", {"status": self._diag_status}))
        return c.create_result({"status": "Accepted"})

    async def _h_set_profile(self, c):
        cid = c.payload.get("connectorId", 0); p = c.payload.get("csChargingProfiles", {})
        self.charging_profiles.setdefault(cid, [])
        self.charging_profiles[cid] = [x for x in self.charging_profiles[cid]
            if not (x.get("stackLevel") == p.get("stackLevel") and x.get("chargingProfilePurpose") == p.get("chargingProfilePurpose"))]
        self.charging_profiles[cid].append(p)
        self._log("INFO", f"Profile set conn={cid} stack={p.get('stackLevel')}")
        return c.create_result({"status": "Accepted"})

    async def _h_clear_profile(self, c):
        pid = c.payload.get("id"); cid = c.payload.get("connectorId")
        if pid is not None:
            for k in self.charging_profiles: self.charging_profiles[k] = [p for p in self.charging_profiles[k] if p.get("chargingProfileId") != pid]
        elif cid is not None: self.charging_profiles.pop(cid, None)
        else: self.charging_profiles.clear()
        return c.create_result({"status": "Accepted"})

    async def _h_composite(self, c):
        cid = c.payload.get("connectorId", 1); profiles = self.charging_profiles.get(cid, [])
        if not profiles: return c.create_result({"status": "Rejected"})
        best = max(profiles, key=lambda p: p.get("stackLevel", 0))
        return c.create_result({"status": "Accepted", "connectorId": cid,
            "scheduleStart": datetime.now(timezone.utc).isoformat(),
            "chargingSchedule": best.get("chargingSchedule", {})})

    async def _h_clear_cache(self, c): self.local_auth_list.clear(); return c.create_result({"status": "Accepted"})

    async def _h_reserve(self, c):
        cid = c.payload.get("connectorId", 1); cn = self.cp.connectors.get(cid)
        if not cn: return c.create_result({"status": "Rejected"})
        if cn.transaction_id or cid in self.reservations: return c.create_result({"status": "Occupied"})
        self.reservations[cid] = {"reservationId": c.payload.get("reservationId", 0),
                                   "idTag": c.payload.get("idTag", ""), "expiryDate": c.payload.get("expiryDate", "")}
        cn.status = ChargePointStatus.RESERVED
        asyncio.create_task(self._notify_ui({"type": "state", "state": self._get_state()}))
        result = c.create_result({"status": "Accepted"})
        asyncio.create_task(self.send_status(cid, ChargePointStatus.RESERVED))
        return result

    async def _h_cancel_res(self, c):
        rid = c.payload.get("reservationId", -1)
        for cid, r in list(self.reservations.items()):
            if r["reservationId"] == rid:
                del self.reservations[cid]
                self.cp.connectors[cid].status = ChargePointStatus.AVAILABLE
                asyncio.create_task(self.send_status(cid, ChargePointStatus.AVAILABLE))
                return c.create_result({"status": "Accepted"})
        return c.create_result({"status": "Rejected"})

    async def _h_local_list(self, c):
        if c.payload.get("updateType") == "Full": self.local_auth_list.clear()
        for e in c.payload.get("localAuthorizationList", []):
            self.local_auth_list[e["idTag"]] = {"status": e.get("idTagInfo", {}).get("status", "Accepted"),
                                                  "expiryDate": e.get("idTagInfo", {}).get("expiryDate")}
        self.local_auth_version = c.payload.get("listVersion", 0)
        return c.create_result({"status": "Accepted"})

    async def _h_local_ver(self, c): return c.create_result({"listVersion": self.local_auth_version})

    async def _h_fw_update(self, c):
        self._log("INFO", f"Firmware: {c.payload.get('location', '')}")
        async def flow():
            for s in ["Downloading", "Downloaded", "Installing", "Installed"]:
                self._fw_status = s; await self._call("FirmwareStatusNotification", {"status": s}); await asyncio.sleep(3)
        asyncio.create_task(flow())
        return c.create_result({})

    async def _h_diag(self, c):
        async def flow():
            for s in ["Uploading", "Uploaded"]:
                self._diag_status = s; await self._call("DiagnosticsStatusNotification", {"status": s}); await asyncio.sleep(2)
            self._diag_status = "Idle"
        asyncio.create_task(flow())
        return c.create_result({"fileName": f"diag_{self.cp.cp_id}_{int(time.time())}.log"})

    # ═══ FAULT INJECTION ═══

    async def inject_fault(self, fault):
        if fault == "clear":
            self._fault_mode = None
            for cid, cn in self.cp.connectors.items():
                if cn.status == ChargePointStatus.FAULTED: await self.send_status(cid, ChargePointStatus.AVAILABLE)
        else:
            self._fault_mode = fault
            ec_map = {"ground_fault": ChargePointErrorCode.GROUND_FAILURE, "over_current": ChargePointErrorCode.OVER_CURRENT_FAILURE,
                      "ev_communication": ChargePointErrorCode.EV_COMMUNICATION_ERROR, "power_meter": ChargePointErrorCode.POWER_METER_FAILURE,
                      "reader_failure": ChargePointErrorCode.READER_FAILURE}
            ec = ec_map.get(fault, ChargePointErrorCode.OTHER_ERROR)
            for cid, cn in self.cp.connectors.items():
                if not cn.transaction_id: await self.send_status(cid, ChargePointStatus.FAULTED, ec, fault)

    # ═══ STATE ═══

    def _get_state(self):
        return {"cpId": self.cp.cp_id, "vendor": self.cp.vendor, "model": self.cp.model,
            "connected": self.connected, "registered": self.cp.registered,
            "heartbeatInterval": self.cp.heartbeat_interval, "autoConnect": self._auto_connect,
            "reconnectAttempt": self._reconn_attempt, "offlineQueueSize": len(self._offline_queue),
            "faultMode": self._fault_mode, "firmwareStatus": self._fw_status,
            "localAuthVersion": self.local_auth_version, "localAuthCount": len(self.local_auth_list),
            "profileCount": sum(len(v) for v in self.charging_profiles.values()),
            "reservations": {str(k): v for k, v in self.reservations.items()},
            "connectorType": CONNECTOR_TYPE,
            "connectors": {str(cid): {"id": cid,
                "status": c.status.value if hasattr(c.status, 'value') else c.status,
                "errorCode": c.error_code.value if hasattr(c.error_code, 'value') else c.error_code,
                "meterWh": round(c.meter_wh), "transactionId": c.transaction_id,
                "idTag": c.id_tag, "chargingPowerW": round(c.charging_power_w), "voltage": getattr(c, "_voltage", None), "currentA": round(getattr(c, "_current_a", 0), 1), "socPct": round(getattr(c, "_soc_pct", 0), 1), "temperatureC": round(getattr(c, "_temp_c", 0), 1),
                "powerLimitW": round(self._power_limit(cid)) if self._power_limit(cid) != float("inf") else None,
            } for cid, c in self.cp.connectors.items()},
            "transactions": {str(tid): {"id": tid, "connectorId": t.connector_id, "idTag": t.id_tag,
                "meterStart": round(t.meter_start), "active": t.is_active, "startTime": t.start_time.isoformat(),
            } for tid, t in self.transactions.items()}}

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


sim = StationSimulator()

async def handle_index(r): return web.FileResponse(Path(__file__).parent / "static" / "index.html")
async def handle_api_state(r): return web.json_response(sim._get_state())
async def handle_api_logs(r): return web.json_response(sim.log_entries[-100:])
async def handle_api_connect(r):
    if not sim.connected: asyncio.create_task(sim.connect_csms())
    return web.json_response({"ok": True})
async def handle_api_disconnect(r): asyncio.create_task(sim.disconnect_csms()); return web.json_response({"ok": True})
async def handle_api_start(r):
    d = await r.json(); asyncio.create_task(sim.start_transaction(d.get("connectorId", 1), d.get("idTag", "TAG001")))
    return web.json_response({"ok": True})
async def handle_api_stop(r):
    d = await r.json(); asyncio.create_task(sim.stop_transaction(d.get("connectorId", 1), d.get("reason", "Local")))
    return web.json_response({"ok": True})
async def handle_api_status(r):
    d = await r.json(); await sim.send_status(d.get("connectorId", 1), d.get("status", "Available"))
    return web.json_response({"ok": True})
async def handle_api_fault(r):
    d = await r.json(); await sim.inject_fault(d.get("fault", "clear"))
    return web.json_response({"ok": True})

async def ui_ws_handler(ws, path=None):
    sim.ui_clients.add(ws)
    try:
        await ws.send(json.dumps({"type": "state", "state": sim._get_state()}))
        async for raw in ws:
            d = json.loads(raw); cmd = d.get("cmd")
            if cmd == "connect": asyncio.create_task(sim.connect_csms())
            elif cmd == "disconnect": asyncio.create_task(sim.disconnect_csms())
            elif cmd == "start": asyncio.create_task(sim.start_transaction(d.get("connectorId", 1), d.get("idTag", "TAG001")))
            elif cmd == "stop": asyncio.create_task(sim.stop_transaction(d.get("connectorId", 1)))
            elif cmd == "fault": asyncio.create_task(sim.inject_fault(d.get("fault", "clear")))
            elif cmd == "getState": await ws.send(json.dumps({"type": "state", "state": sim._get_state()}))
    except websockets.ConnectionClosed: pass
    finally: sim.ui_clients.discard(ws)

async def handle_health(r):
    return web.json_response({"status": "ok", "service": "station-sim", "connected": sim.connected})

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
    app = web.Application(middlewares=[cors_middleware])
    for m, p, h in [
        ("GET", "/", handle_index), ("GET", "/api/state", handle_api_state), ("GET", "/api/logs", handle_api_logs),
        ("GET", "/health", handle_health),
        ("POST", "/api/connect", handle_api_connect), ("POST", "/api/disconnect", handle_api_disconnect),
        ("POST", "/api/start", handle_api_start), ("POST", "/api/stop", handle_api_stop),
        ("POST", "/api/status", handle_api_status), ("POST", "/api/fault", handle_api_fault),
    ]: getattr(app.router, f"add_{m.lower()}")(p, h)
    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", HTTP_PORT).start()
    log.info(f"🔌 Station Simulator v3.0: http://localhost:{HTTP_PORT}")
    ws_server = await websockets.serve(ui_ws_handler, "0.0.0.0", UI_WS_PORT)
    log.info(f"🔌 Station WS: ws://localhost:{UI_WS_PORT}")
    if sim._auto_connect: await asyncio.sleep(1); asyncio.create_task(sim.connect_csms())

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(_shutdown(runner, ws_server)))
        except NotImplementedError:
            pass
    await asyncio.Future()

async def _shutdown(runner, ws_server):
    log.info("Shutting down...")
    if sim.connected: await sim.disconnect()
    ws_server.close(); await ws_server.wait_closed()
    await runner.cleanup()
    asyncio.get_event_loop().stop()

if __name__ == "__main__": asyncio.run(main())
