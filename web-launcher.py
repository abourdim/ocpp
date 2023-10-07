#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
OCPP Ecosystem — Web Launcher Server v3.0
WebSocket live status, log streaming, install button, optional auth, process detection.
"""

import asyncio, json, logging, os, platform, shutil, signal, socket, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web
import websockets

BASE = Path(__file__).parent.resolve()
LOG_DIR = BASE / ".logs"; LOG_DIR.mkdir(exist_ok=True)
log = logging.getLogger("launcher")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

LAUNCHER_PORT = int(os.environ.get("LAUNCHER_PORT", "7000"))
WS_PORT = int(os.environ.get("LAUNCHER_WS_PORT", "7001"))
AUTH_TOKEN = os.environ.get("LAUNCHER_AUTH_TOKEN", "")  # Empty = no auth
VERSION = (BASE / "VERSION").read_text().strip() if (BASE / "VERSION").exists() else "3.0.0"


class ProcessManager:
    SIMS = {
        "csms": {"name": "CSMS Simulator", "dir": "csms-sim", "script": "app.py",
            "ports": [9000, 9001, 9002], "ui_port": 9001, "icon": "🏢",
            "description": "OCPP 1.6J server — 10-tab dashboard, billing/tariffs, OCPP message viewer, CDR export"},
        "station": {"name": "Station Simulator", "dir": "station-sim", "script": "app.py",
            "ports": [8080, 8083], "ui_port": 8080, "icon": "🔌",
            "description": "OCPP 1.6J client — multi-measurand, auto-reconnect, reservations, offline queue, faults"},
        "ev": {"name": "EV Simulator", "dir": "ev-sim", "script": "app.py",
            "ports": [8081, 8084], "ui_port": 8081, "icon": "🚗",
            "description": "Battery physics — 7+ presets, live charge curve, DC taper, thermal model, speed control"},
    }
    START_ORDER = ["csms", "station", "ev"]

    def __init__(self):
        self.processes = {}; self._log_buffers = {k: [] for k in self.SIMS}

    def is_running(self, sid):
        proc = self.processes.get(sid)
        if proc and proc.poll() is None: return True
        # [#28] Port scan for externally-started processes
        cfg = self.SIMS.get(sid)
        if cfg and self._port_open(cfg["ui_port"]):
            return True
        return False

    def start(self, sid, env_extra=None):
        if sid not in self.SIMS: return {"ok": False, "error": f"Unknown: {sid}"}
        if self.is_running(sid): return {"ok": True, "message": "Already running"}
        cfg = self.SIMS[sid]; wd = BASE / cfg["dir"]; lf = LOG_DIR / f"{sid}.log"
        try:
            f = open(lf, "w")
            env = os.environ.copy()
            if env_extra:
                for k, v in env_extra.items():
                    if k and v: env[k] = str(v)
            proc = subprocess.Popen([sys.executable, cfg["script"]], cwd=str(wd),
                stdout=f, stderr=subprocess.STDOUT, env=env,
                preexec_fn=os.setsid if os.name != "nt" else None)
            self.processes[sid] = proc; self._log_buffers[sid] = []
            for _ in range(20):
                if self._port_open(cfg["ui_port"]): return {"ok": True, "pid": proc.pid, "port": cfg["ui_port"]}
                time.sleep(0.5)
            return {"ok": True, "pid": proc.pid, "warning": "Port not open yet"}
        except Exception as e: return {"ok": False, "error": str(e)}

    def stop(self, sid):
        proc = self.processes.get(sid)
        if not proc or proc.poll() is not None:
            self.processes.pop(sid, None)
            return {"ok": True, "message": "Not running"}
        try:
            if os.name != "nt": os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            else: proc.terminate()
            proc.wait(timeout=5)
        except: proc.kill()
        self.processes.pop(sid, None)
        return {"ok": True}

    def start_all(self, env_extra=None):
        results = {}
        for sid in self.START_ORDER:
            results[sid] = self.start(sid, env_extra)
            if results[sid].get("ok"): time.sleep(1)
        return results

    def stop_all(self):
        for sid in reversed(self.START_ORDER): self.stop(sid)

    def status(self):
        return {sid: {"running": self.is_running(sid), "name": cfg["name"],
            "icon": cfg["icon"], "uiPort": cfg["ui_port"], "description": cfg["description"],
            "pid": self.processes[sid].pid if sid in self.processes and self.processes[sid].poll() is None else None,
            "ports_status": {p: self._port_open(p) for p in cfg["ports"]},
        } for sid, cfg in self.SIMS.items()}

    def get_logs(self, sid, lines=100):
        lf = LOG_DIR / f"{sid}.log"
        if not lf.exists(): return []
        try:
            with open(lf) as f: return f.readlines()[-lines:]
        except: return []

    def _port_open(self, port):
        try:
            s = socket.socket(); s.settimeout(0.3); s.connect(("127.0.0.1", port)); s.close(); return True
        except: return False


class CaptureGenerator:
    @staticmethod
    def generate():
        try:
            sys.path.insert(0, str(BASE))
            from protocol_common.generate_captures import main
            report = main()
            return {"ok": True, "captures": report.get("captures", []), "count": len(report.get("captures", []))}
        except Exception as e:
            return {"ok": False, "error": str(e)}


pm = ProcessManager()
ws_clients = set()


# ── [#27] Auth Middleware ──
@web.middleware
async def auth_middleware(request, handler):
    if AUTH_TOKEN and request.path.startswith("/api/"):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if token != AUTH_TOKEN:
            return web.json_response({"error": "Unauthorized"}, status=401)
    return await handler(request)


# ── HTTP Routes ──
async def h_index(r): return web.FileResponse(BASE / "launcher.html")
async def h_status(r): return web.json_response({"version": VERSION, "platform": platform.system(), "sims": pm.status()})
async def h_version(r): return web.json_response({"version": VERSION})

async def h_check(r):
    return web.json_response({
        "python": sys.version, "platform": platform.system(),
        "deps": {
            "aiohttp": _check_import("aiohttp"), "websockets": _check_import("websockets"),
        },
        "ports": {str(p): pm._port_open(p) for p in [7000, 9000, 9001, 8080, 8081]},
    })

def _check_import(name):
    try: __import__(name); return True
    except: return False

async def h_start(r):
    d = await r.json(); sid = d.get("sim"); env_extra = d.get("env", {})
    if sid == "all": return web.json_response(pm.start_all(env_extra))
    result = pm.start(sid, env_extra)
    asyncio.create_task(_notify_ws())
    return web.json_response(result)

async def h_stop(r):
    d = await r.json(); sid = d.get("sim")
    if sid == "all": pm.stop_all(); asyncio.create_task(_notify_ws()); return web.json_response({"ok": True})
    result = pm.stop(sid)
    asyncio.create_task(_notify_ws())
    return web.json_response(result)

async def h_logs(r):
    sid = r.match_info.get("sim", "")
    lines = int(r.query.get("lines", "100"))
    return web.json_response(pm.get_logs(sid, lines))

async def h_captures(r): return web.json_response(CaptureGenerator.generate())

# [#3] Install endpoint
async def h_install(r):
    try:
        proc = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(BASE / "requirements.txt"),
            "--break-system-packages"], capture_output=True, text=True, timeout=120)
        return web.json_response({"ok": proc.returncode == 0, "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]})
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)})

async def h_smoke(r):
    import urllib.request
    results = []
    def step(name, fn):
        try: results.append({"step": name, "ok": True, "detail": fn()})
        except Exception as e: results.append({"step": name, "ok": False, "detail": str(e)})
    def post(url, data=None):
        body = json.dumps(data or {}).encode()
        return json.loads(urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}, method="POST"), timeout=5).read())
    def get(url):
        return json.loads(urllib.request.urlopen(url, timeout=5).read())

    if not pm.is_running("csms"): pm.start("csms"); await asyncio.sleep(2)
    if not pm.is_running("station"): pm.start("station"); await asyncio.sleep(2)
    step("Connect", lambda: post("http://localhost:8080/api/connect"))
    await asyncio.sleep(2)
    step("CSMS state", lambda: get("http://localhost:9001/api/state"))
    step("Station state", lambda: get("http://localhost:8080/api/state"))
    step("StartTx", lambda: post("http://localhost:8080/api/start", {"connectorId": 1, "idTag": "TAG001"}))
    await asyncio.sleep(2)
    step("Verify", lambda: get("http://localhost:8080/api/state"))
    step("StopTx", lambda: post("http://localhost:8080/api/stop", {"connectorId": 1}))
    await asyncio.sleep(1)
    step("Final", lambda: get("http://localhost:8080/api/state"))
    return web.json_response({"results": results})


# ── [#25] WebSocket Live Status ──
async def _notify_ws():
    if not ws_clients: return
    data = json.dumps({"type": "status", "sims": pm.status()})
    dead = set()
    for ws in ws_clients:
        try: await ws.send(data)
        except: dead.add(ws)
    ws_clients -= dead

async def _status_broadcast():
    """Push status every 2s."""
    while True:
        await asyncio.sleep(2)
        await _notify_ws()

async def _log_streamer():
    """Tail log files and push new lines over WS."""
    positions = {}
    while True:
        await asyncio.sleep(0.5)
        if not ws_clients:
            continue
        for sid in pm.SIMS:
            lf = LOG_DIR / f"{sid}.log"
            if not lf.exists():
                continue
            try:
                size = lf.stat().st_size
                prev = positions.get(sid, 0)
                if size <= prev:
                    if size < prev:
                        positions[sid] = 0  # file was truncated
                    continue
                with open(lf) as f:
                    f.seek(prev)
                    new_lines = f.readlines()
                    positions[sid] = f.tell()
                if new_lines:
                    msg = json.dumps({"type": "log", "sim": sid, "lines": [l.rstrip() for l in new_lines[-20:]]})
                    dead = set()
                    for ws in ws_clients:
                        try:
                            await ws.send(msg)
                        except:
                            dead.add(ws)
                    ws_clients -= dead
            except:
                pass

async def ws_handler(ws, path=None):
    ws_clients.add(ws)
    try:
        await ws.send(json.dumps({"type": "status", **pm.status()}))
        async for raw in ws:
            d = json.loads(raw); cmd = d.get("cmd")
            if cmd == "getStatus":
                await ws.send(json.dumps({"type": "status", **pm.status()}))
            elif cmd == "getLogs":
                sid = d.get("sim", "csms"); lines = pm.get_logs(sid, 50)
                await ws.send(json.dumps({"type": "logs", "sim": sid, "lines": lines}))
            elif cmd == "start":
                result = pm.start(d.get("sim", ""))
                await _notify_ws()
            elif cmd == "stop":
                result = pm.stop(d.get("sim", ""))
                await _notify_ws()
    except websockets.ConnectionClosed: pass
    finally: ws_clients.discard(ws)


async def main():
    app = web.Application(middlewares=[auth_middleware] if AUTH_TOKEN else [])
    routes = [
        ("GET", "/", h_index), ("GET", "/api/status", h_status), ("GET", "/api/version", h_version),
        ("GET", "/api/check", h_check), ("POST", "/api/start", h_start), ("POST", "/api/stop", h_stop),
        ("GET", "/api/logs/{sim}", h_logs), ("POST", "/api/captures", h_captures),
        ("POST", "/api/install", h_install), ("POST", "/api/smoke-test", h_smoke),
    ]
    for m, p, h in routes: getattr(app.router, f"add_{m.lower()}")(p, h)

    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", LAUNCHER_PORT).start()

    ws_server = await websockets.serve(ws_handler, "0.0.0.0", WS_PORT)
    asyncio.create_task(_status_broadcast())
    asyncio.create_task(_log_streamer())

    auth_note = f" (auth: token required)" if AUTH_TOKEN else ""
    print(f"""
  ╔════════════════════════════════════════════════╗
  ║     ⚡ OCPP Ecosystem Web Launcher v{VERSION:<12}║
  ║                                                ║
  ║     HTTP:  http://localhost:{LAUNCHER_PORT:<5}              ║
  ║     WS:    ws://localhost:{WS_PORT:<5}{auth_note:>15}║
  ╚════════════════════════════════════════════════╝
""")

    try: await asyncio.Future()
    except (KeyboardInterrupt, asyncio.CancelledError): pm.stop_all()


if __name__ == "__main__":
    try: asyncio.run(main())
    except KeyboardInterrupt: pm.stop_all()
