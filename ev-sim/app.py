#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
EV Simulator v3.0.0
Battery model, Station bridge, error scenarios, custom presets.
Plug-in auto-triggers Station StartTransaction; unplug auto-triggers StopTransaction.
"""

import asyncio, json, logging, math, os, signal, sys, random
from datetime import datetime, timezone
from pathlib import Path

import websockets
from aiohttp import web

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ev-sim")

HTTP_PORT = int(os.environ.get("HTTP_PORT", "8081"))
UI_WS_PORT = int(os.environ.get("UI_WS_PORT", "8084"))
STATION_URL = os.environ.get("STATION_URL", "http://localhost:8080")

EV_PRESETS = {
    "tesla_model3_lr": {"name": "Tesla Model 3 LR", "battery_kwh": 75, "max_ac_kw": 11, "max_dc_kw": 250, "efficiency_wh_km": 150, "connector": "CCS2/NACS"},
    "nissan_leaf_40": {"name": "Nissan Leaf 40", "battery_kwh": 40, "max_ac_kw": 6.6, "max_dc_kw": 50, "efficiency_wh_km": 170, "connector": "CHAdeMO/Type1"},
    "bmw_ix3": {"name": "BMW iX3", "battery_kwh": 74, "max_ac_kw": 11, "max_dc_kw": 150, "efficiency_wh_km": 180, "connector": "CCS2/Type2"},
    "vw_id4": {"name": "VW ID.4", "battery_kwh": 77, "max_ac_kw": 11, "max_dc_kw": 135, "efficiency_wh_km": 175, "connector": "CCS2/Type2"},
    "renault_zoe": {"name": "Renault Zoe", "battery_kwh": 52, "max_ac_kw": 22, "max_dc_kw": 50, "efficiency_wh_km": 160, "connector": "CCS2/Type2"},
    "hyundai_ioniq5": {"name": "Hyundai Ioniq 5", "battery_kwh": 77.4, "max_ac_kw": 11, "max_dc_kw": 220, "efficiency_wh_km": 170, "connector": "CCS2/Type2"},
    "byd_atto3": {"name": "BYD Atto 3", "battery_kwh": 60.5, "max_ac_kw": 7, "max_dc_kw": 88, "efficiency_wh_km": 165, "connector": "CCS2/Type2"},
}


class BatteryModel:
    """Realistic EV battery with DC taper curve and thermal model."""

    def __init__(self, capacity_kwh=75, soc_pct=20, max_ac_kw=11, max_dc_kw=150):
        self.capacity_kwh = capacity_kwh; self.soc_pct = soc_pct
        self.max_ac_kw = max_ac_kw; self.max_dc_kw = max_dc_kw
        self.temperature_c = 25.0; self.health_pct = 100.0
        self.charging = False; self.charging_kw = 0.0; self.charging_type = "AC"
        self.voltage = 400.0; self.current_a = 0.0
        self.fault = None  # None | cable_fault | over_temp | comm_loss | bms_error

    @property
    def energy_kwh(self): return self.capacity_kwh * (self.soc_pct / 100)
    @property
    def remaining_kwh(self): return self.capacity_kwh - self.energy_kwh

    def max_accept_kw(self):
        if self.fault: return 0
        base = self.max_dc_kw if self.charging_type == "DC" else self.max_ac_kw
        if self.charging_type == "DC":
            if self.soc_pct < 10: factor = 0.7
            elif self.soc_pct < 50: factor = 1.0
            elif self.soc_pct < 80: factor = 1.0 - 0.5 * ((self.soc_pct - 50) / 30)
            elif self.soc_pct < 95: factor = 0.5 - 0.35 * ((self.soc_pct - 80) / 15)
            else: factor = 0.05
        else:
            factor = 1.0 if self.soc_pct < 95 else 0.3
        if self.temperature_c < 0: factor *= 0.3
        elif self.temperature_c < 5: factor *= 0.5
        elif self.temperature_c < 15: factor *= 0.8
        elif self.temperature_c > 50: factor *= 0.4
        elif self.temperature_c > 45: factor *= 0.7
        # Battery health degradation
        factor *= (self.health_pct / 100)
        return max(0, base * factor)

    def charge_step(self, seconds):
        if not self.charging or self.soc_pct >= 100 or self.fault:
            self.charging_kw = 0; self.current_a = 0; return 0
        max_kw = self.max_accept_kw()
        self.charging_kw = min(max_kw, self.max_dc_kw if self.charging_type == "DC" else self.max_ac_kw)
        energy = self.charging_kw * (seconds / 3600)
        self.soc_pct = min(100, self.soc_pct + (energy / self.capacity_kwh) * 100)
        # Voltage rises with SoC (360V empty → 420V full for 400V pack)
        self.voltage = 360 + (self.soc_pct / 100) * 60
        self.current_a = (self.charging_kw * 1000) / self.voltage if self.voltage > 0 else 0
        # Thermal: DC heats fast, AC slow
        heat_rate = 0.02 if self.charging_type == "DC" else 0.005
        self.temperature_c += heat_rate * self.charging_kw * (seconds / 60)
        self.temperature_c = min(60, self.temperature_c)
        # Passive cooling
        ambient = 25
        self.temperature_c -= 0.01 * (self.temperature_c - ambient) * (seconds / 60)
        return energy

    def state(self):
        return {"capacityKwh": self.capacity_kwh, "socPct": round(self.soc_pct, 1),
            "energyKwh": round(self.energy_kwh, 2), "remainingKwh": round(self.remaining_kwh, 2),
            "maxAcKw": self.max_ac_kw, "maxDcKw": self.max_dc_kw,
            "chargingKw": round(self.charging_kw, 1), "chargingType": self.charging_type,
            "charging": self.charging, "temperatureC": round(self.temperature_c, 1),
            "healthPct": self.health_pct, "maxAcceptKw": round(self.max_accept_kw(), 1),
            "voltage": round(self.voltage, 1), "currentA": round(self.current_a, 1),
            "fault": self.fault}


class EVSimulator:
    def __init__(self):
        self.preset_key = "tesla_model3_lr"
        p = EV_PRESETS[self.preset_key]
        self.ev_name = p["name"]; self.connector_type = p["connector"]
        self.efficiency = p["efficiency_wh_km"]
        self.battery = BatteryModel(p["battery_kwh"], 20, p["max_ac_kw"], p["max_dc_kw"])
        self.id_tag = "TAG001"; self.plugged_in = False
        self.session_energy_kwh = 0; self.session_start = None; self.target_soc = 80
        self.speed_factor = int(os.environ.get("SPEED_FACTOR", "5"))  # 1s real = Ns sim
        self.ui_clients = set(); self.sim_task = None; self.log_entries = []
        self.sessions = []  # Session history for UI
        # [#18] Custom presets
        self.custom_presets = {}
        # [#1] Station bridge
        self.bridge_enabled = True
        self.bridge_connector_id = 1

    def set_preset(self, key):
        p = EV_PRESETS.get(key) or self.custom_presets.get(key)
        if not p: return False
        self.preset_key = key; self.ev_name = p["name"]
        self.connector_type = p.get("connector", "CCS2"); self.efficiency = p.get("efficiency_wh_km", 170)
        soc = self.battery.soc_pct
        self.battery = BatteryModel(p["battery_kwh"], soc, p["max_ac_kw"], p["max_dc_kw"])
        return True

    def add_custom_preset(self, key, spec):
        self.custom_presets[key] = spec
        self._log("INFO", f"Custom preset added: {key} ({spec.get('name', key)})")

    async def plug_in(self, charging_type="AC"):
        if self.plugged_in: return
        self.plugged_in = True; self.battery.charging_type = charging_type
        self.battery.charging = True; self.battery.fault = None
        self.session_energy_kwh = 0; self.session_start = datetime.now(timezone.utc)
        self._log("INFO", f"Plugged in ({charging_type}). SoC: {self.battery.soc_pct:.1f}%, Target: {self.target_soc}%")
        # [#1] Bridge → Station
        if self.bridge_enabled:
            asyncio.create_task(self._bridge_start())
        self.sim_task = asyncio.create_task(self._charge_loop())
        await self._notify_ui()

    async def unplug(self):
        if not self.plugged_in: return
        self.plugged_in = False; self.battery.charging = False; self.battery.charging_kw = 0
        if self.sim_task: self.sim_task.cancel()
        dur = (datetime.now(timezone.utc) - self.session_start).total_seconds() if self.session_start else 0
        range_km = (self.session_energy_kwh * 1000) / self.efficiency if self.efficiency else 0
        self._log("INFO", f"Unplugged. {self.session_energy_kwh:.2f} kWh ({range_km:.0f} km) in {dur/60:.0f}m. SoC: {self.battery.soc_pct:.1f}%")
        self.sessions.append({
            "type": self.battery.charging_type or "?", "energyKwh": round(self.session_energy_kwh, 3),
            "startSoc": round(self.battery.soc_pct - (self.session_energy_kwh / self.battery.capacity_kwh * 100), 1) if self.battery.capacity_kwh else 0,
            "endSoc": round(self.battery.soc_pct, 1),
            "startTime": self.session_start.isoformat() if self.session_start else None,
            "durationMin": round(dur / 60, 1),
        })
        if len(self.sessions) > 50: self.sessions = self.sessions[-50:]
        if self.bridge_enabled:
            asyncio.create_task(self._bridge_stop())
        await self._notify_ui()

    # [#17] Fault injection
    async def inject_fault(self, fault):
        if fault == "clear":
            self.battery.fault = None
            self._log("INFO", "Fault cleared")
            if self.plugged_in and self.battery.soc_pct < self.target_soc:
                self.battery.charging = True
                self.sim_task = asyncio.create_task(self._charge_loop())
        else:
            self.battery.fault = fault
            self.battery.charging = False; self.battery.charging_kw = 0
            self._log("ERROR", f"Fault: {fault}")
            if self.sim_task: self.sim_task.cancel()
            if self.bridge_enabled and self.plugged_in:
                asyncio.create_task(self._bridge_stop())
        await self._notify_ui()

    # [#1] Station Bridge
    async def _bridge_call(self, endpoint, data):
        try:
            import urllib.request
            body = json.dumps(data).encode()
            req = urllib.request.Request(f"{STATION_URL}/api/{endpoint}", data=body,
                headers={"Content-Type": "application/json"}, method="POST")
            resp = urllib.request.urlopen(req, timeout=3)
            self._log("INFO", f"→ Station /{endpoint}: {json.loads(resp.read())}")
        except Exception as e:
            self._log("WARN", f"Station bridge /{endpoint} failed: {e}")

    async def _bridge_start(self):
        await self._bridge_call("start", {"connectorId": self.bridge_connector_id, "idTag": self.id_tag})

    async def _bridge_stop(self):
        await self._bridge_call("stop", {"connectorId": self.bridge_connector_id, "reason": "EVDisconnected"})

    async def _charge_loop(self):
        try:
            while self.plugged_in and self.battery.soc_pct < self.target_soc and not self.battery.fault:
                energy = self.battery.charge_step(self.speed_factor)
                self.session_energy_kwh += energy
                await self._notify_ui()
                await asyncio.sleep(1)  # 1s real = speed_factor seconds sim
            if self.battery.soc_pct >= self.target_soc and not self.battery.fault:
                self.battery.charging = False; self.battery.charging_kw = 0
                self._log("INFO", f"Target {self.target_soc}% reached! Session: {self.session_energy_kwh:.2f} kWh")
                if self.bridge_enabled:
                    asyncio.create_task(self._bridge_stop())
                await self._notify_ui()
        except asyncio.CancelledError: pass

    def _get_state(self):
        all_presets = {**{k: v["name"] for k, v in EV_PRESETS.items()},
                       **{k: v["name"] for k, v in self.custom_presets.items()}}
        return {"evName": self.ev_name, "presetKey": self.preset_key,
            "connectorType": self.connector_type, "idTag": self.id_tag,
            "pluggedIn": self.plugged_in, "targetSoc": self.target_soc,
            "sessionEnergyKwh": round(self.session_energy_kwh, 3),
            "sessionStart": self.session_start.isoformat() if self.session_start else None,
            "bridgeEnabled": self.bridge_enabled, "bridgeConnectorId": self.bridge_connector_id,
            "efficiency": self.efficiency,
            "battery": self.battery.state(), "presets": all_presets,
            "sessions": self.sessions[-10:], "speedFactor": self.speed_factor}

    def _log(self, level, msg):
        entry = {"time": datetime.now(timezone.utc).isoformat(), "level": level, "msg": msg}
        self.log_entries.append(entry)
        if len(self.log_entries) > 300: self.log_entries = self.log_entries[-300:]
        log.info(f"[{level}] {msg}")

    async def _notify_ui(self):
        if not self.ui_clients: return
        data = json.dumps({"type": "state", "state": self._get_state()}); dead = set()
        for ws in self.ui_clients:
            try: await ws.send(data)
            except: dead.add(ws)
        self.ui_clients -= dead


ev = EVSimulator()

# ── HTTP API ──
async def h_index(r): return web.FileResponse(Path(__file__).parent / "static" / "index.html")
async def h_state(r): return web.json_response(ev._get_state())
async def h_logs(r): return web.json_response(ev.log_entries[-100:])
async def h_plug_in(r):
    d = await r.json(); await ev.plug_in(d.get("type", "AC")); return web.json_response({"ok": True})
async def h_unplug(r): await ev.unplug(); return web.json_response({"ok": True})
async def h_preset(r):
    d = await r.json(); ok = ev.set_preset(d.get("preset", "")); return web.json_response({"ok": ok})
async def h_soc(r):
    d = await r.json(); ev.battery.soc_pct = max(0, min(100, d.get("soc", 20))); return web.json_response({"ok": True})
async def h_target(r):
    d = await r.json(); ev.target_soc = max(10, min(100, d.get("target", 80))); return web.json_response({"ok": True})
async def h_fault(r):
    d = await r.json(); await ev.inject_fault(d.get("fault", "clear")); return web.json_response({"ok": True})
async def h_add_preset(r):
    d = await r.json(); ev.add_custom_preset(d["key"], {
        "name": d["name"], "battery_kwh": d["battery_kwh"], "max_ac_kw": d["max_ac_kw"],
        "max_dc_kw": d["max_dc_kw"], "efficiency_wh_km": d.get("efficiency", 170),
        "connector": d.get("connector", "CCS2")})
    return web.json_response({"ok": True})
async def h_bridge(r):
    d = await r.json()
    if "enabled" in d: ev.bridge_enabled = d["enabled"]
    if "connectorId" in d: ev.bridge_connector_id = d["connectorId"]
    if "idTag" in d: ev.id_tag = d["idTag"]
    if "stationUrl" in d:
        global STATION_URL; STATION_URL = d["stationUrl"]
    return web.json_response({"ok": True, "bridgeEnabled": ev.bridge_enabled})

async def ui_ws_handler(ws, path=None):
    ev.ui_clients.add(ws)
    try:
        await ws.send(json.dumps({"type": "state", "state": ev._get_state()}))
        async for raw in ws:
            d = json.loads(raw); cmd = d.get("cmd")
            if cmd == "plug_in": await ev.plug_in(d.get("type", "AC"))
            elif cmd == "unplug": await ev.unplug()
            elif cmd == "setPreset": ev.set_preset(d.get("preset", "")); await ev._notify_ui()
            elif cmd == "setSoc": ev.battery.soc_pct = max(0, min(100, d.get("soc", 20))); await ev._notify_ui()
            elif cmd == "setTarget": ev.target_soc = max(10, min(100, d.get("target", 80))); await ev._notify_ui()
            elif cmd == "fault": await ev.inject_fault(d.get("fault", "clear"))
            elif cmd == "getState": await ws.send(json.dumps({"type": "state", "state": ev._get_state()}))
    except websockets.ConnectionClosed: pass
    finally: ev.ui_clients.discard(ws)

async def h_speed(r):
    d = await r.json(); f = max(1, min(50, int(d.get("speed", 5))))
    ev.speed_factor = f; return web.json_response({"ok": True, "speedFactor": f})

async def h_health(r):
    return web.json_response({"status": "ok", "service": "ev-sim"})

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
        ("GET", "/", h_index), ("GET", "/api/state", h_state), ("GET", "/api/logs", h_logs),
        ("GET", "/health", h_health),
        ("POST", "/api/plug-in", h_plug_in), ("POST", "/api/unplug", h_unplug),
        ("POST", "/api/set-preset", h_preset), ("POST", "/api/set-soc", h_soc),
        ("POST", "/api/set-target", h_target), ("POST", "/api/fault", h_fault),
        ("POST", "/api/add-preset", h_add_preset), ("POST", "/api/add-custom-preset", h_add_preset),
        ("POST", "/api/bridge", h_bridge), ("POST", "/api/set-speed", h_speed),
    ]: getattr(app.router, f"add_{m.lower()}")(p, h)
    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", HTTP_PORT).start()
    log.info(f"🚗 EV Simulator v3.0: http://localhost:{HTTP_PORT}")
    ws_srv = await websockets.serve(ui_ws_handler, "0.0.0.0", UI_WS_PORT)
    log.info(f"🚗 EV WS: ws://localhost:{UI_WS_PORT}")
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(_shutdown(runner, ws_srv)))
        except NotImplementedError:
            pass
    await asyncio.Future()

async def _shutdown(runner, ws_srv):
    log.info("Shutting down...")
    if ev.plugged_in: await ev.unplug()
    ws_srv.close(); await ws_srv.wait_closed()
    await runner.cleanup()
    asyncio.get_event_loop().stop()

if __name__ == "__main__": asyncio.run(main())
