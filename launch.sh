#!/bin/bash
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
# ═══════════════════════════════════════════════════════════
#  OCPP Ecosystem Launcher v3.0.0
#  OS-agnostic: Linux · macOS · MSYS2/UCRT64 · Git Bash · WSL
# ═══════════════════════════════════════════════════════════

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

# [#37] Version system
VERSION_FILE="$DIR/VERSION"
VERSION=$(cat "$VERSION_FILE" 2>/dev/null || echo "3.0.0")

if [ "$1" = "--version" ] || [ "$1" = "-v" ]; then
    echo "OCPP Ecosystem v$VERSION"
    exit 0
fi

# ═══════════════════════════════════════
# PLATFORM DETECTION
# ═══════════════════════════════════════
OS="unknown"
case "$(uname -s)" in
    Linux*)
        if grep -qi microsoft /proc/version 2>/dev/null; then
            OS="wsl"
        else
            OS="linux"
        fi ;;
    Darwin*)  OS="macos" ;;
    MINGW*|MSYS*|CYGWIN*)  OS="windows_bash" ;;  # Git Bash / MSYS2
esac

# Python command: Windows often has "python" not "python3"
PY=""
if command -v python3 &>/dev/null; then
    PY="python3"
elif command -v python &>/dev/null; then
    # Verify it's Python 3
    if python --version 2>&1 | grep -q "Python 3"; then
        PY="python"
    fi
fi

# pip install flags
PIP_FLAGS=""
if [ "$OS" = "linux" ] || [ "$OS" = "wsl" ]; then
    # Some Linux distros need --break-system-packages
    $PY -m pip install --help 2>&1 | grep -q "break-system-packages" && PIP_FLAGS="--break-system-packages"
fi

# Colors (disable on dumb terminals)
if [ -t 1 ] && [ "${TERM:-dumb}" != "dumb" ]; then
    R='\033[0;31m' G='\033[0;32m' Y='\033[0;33m' B='\033[0;34m'
    C='\033[0;36m' W='\033[1;37m' D='\033[0;90m' N='\033[0m' BG='\033[44m'
else
    R='' G='' Y='' B='' C='' W='' D='' N='' BG=''
fi

# PIDs
PID_CSMS="" PID_STATION="" PID_EV="" WEB_PID=""
LOGS="$DIR/.logs"
mkdir -p "$LOGS"

# ═══════════════════════════════════════
# OS-SPECIFIC FUNCTIONS
# ═══════════════════════════════════════

# Open URL/file in browser
open_browser() {
    local target="$1"
    case "$OS" in
        linux)
            xdg-open "$target" 2>/dev/null || sensible-browser "$target" 2>/dev/null || \
            firefox "$target" 2>/dev/null || google-chrome "$target" 2>/dev/null || \
            { echo -e "    Open manually: ${W}$target${N}"; return; } ;;
        macos)
            open "$target" 2>/dev/null ;;
        wsl)
            # WSL: convert path for Windows browser
            if [ -f "$target" ]; then
                local winpath=$(wslpath -w "$target" 2>/dev/null || echo "$target")
                cmd.exe /c start "" "$winpath" 2>/dev/null
            else
                cmd.exe /c start "" "$target" 2>/dev/null
            fi ;;
        windows_bash)
            # Git Bash / MSYS2: use start command
            if [ -f "$target" ]; then
                local winpath=$(cygpath -w "$target" 2>/dev/null || echo "$target")
                start "" "$winpath" 2>/dev/null || cmd //c start "" "$winpath" 2>/dev/null
            else
                start "" "$target" 2>/dev/null || cmd //c start "" "$target" 2>/dev/null
            fi ;;
        *)
            echo -e "    Open manually: ${W}$target${N}"; return ;;
    esac
    ok "Opened $target"
}

# Check if port is in use
port_in_use() {
    local port=$1
    case "$OS" in
        windows_bash)
            # MSYS2 / Git Bash: use netstat
            netstat -an 2>/dev/null | grep -qE "[:.]$port\s.*LISTEN" && return 0
            return 1 ;;
        *)
            # Linux / macOS / WSL
            if command -v lsof &>/dev/null; then
                lsof -i :"$port" -sTCP:LISTEN &>/dev/null && return 0
            elif command -v ss &>/dev/null; then
                ss -tlnp 2>/dev/null | grep -q ":$port " && return 0
            elif command -v netstat &>/dev/null; then
                netstat -tlnp 2>/dev/null | grep -q ":$port " && return 0
            fi
            return 1 ;;
    esac
}

# Wait for port to become available
wait_port() {
    local port=$1 max=$2 i=0
    while [ $i -lt $max ]; do
        port_in_use "$port" && return 0
        sleep 0.5 2>/dev/null || sleep 1  # some shells don't support 0.5
        i=$((i+1))
    done
    return 1
}

# Kill process
kill_proc() {
    local pid=$1
    case "$OS" in
        windows_bash)
            # MSYS2: kill may not work on Windows PIDs, try both
            kill "$pid" 2>/dev/null || taskkill //PID "$pid" //F 2>/dev/null ;;
        *)
            kill "$pid" 2>/dev/null ;;
    esac
}

# Kill by name pattern
kill_pattern() {
    local pattern="$1"
    case "$OS" in
        windows_bash)
            # Find and kill python processes with pattern
            local pids=$(ps -W 2>/dev/null | grep "$pattern" | awk '{print $1}')
            [ -z "$pids" ] && pids=$(ps | grep "$pattern" | grep -v grep | awk '{print $1}')
            for p in $pids; do
                kill "$p" 2>/dev/null || taskkill //PID "$p" //F 2>/dev/null
            done ;;
        *)
            pkill -f "$pattern" 2>/dev/null ;;
    esac
}

# pip install
pip_install() {
    local pkgs="$@"
    $PY -m pip install $pkgs $PIP_FLAGS 2>/dev/null || \
    $PY -m pip install $pkgs --user 2>/dev/null || \
    pip3 install $pkgs 2>/dev/null || \
    pip install $pkgs 2>/dev/null
}

# ═══════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════
ok()   { echo -e "  ${G}✓${N} $1"; }
fail() { echo -e "  ${R}✗${N} $1"; }
warn() { echo -e "  ${Y}!${N} $1"; }
info() { echo -e "  ${D}–${N} $1"; }
is_running() { [ -n "$1" ] && kill -0 $1 2>/dev/null; }
dot_g() { echo -ne "${G}●${N}"; }
dot_o() { echo -ne "${D}○${N}"; }

cleanup() {
    [ -n "$PID_CSMS" ] && kill_proc $PID_CSMS
    [ -n "$PID_STATION" ] && kill_proc $PID_STATION
    [ -n "$PID_EV" ] && kill_proc $PID_EV
    [ -n "$WEB_PID" ] && kill_proc $WEB_PID
    PID_CSMS="" PID_STATION="" PID_EV="" WEB_PID=""
}
trap cleanup EXIT

do_stop_web() {
    [ -n "$WEB_PID" ] && kill -0 $WEB_PID 2>/dev/null && {
        kill_proc $WEB_PID; WEB_PID=""
    }
}

banner() {
    clear
    echo -e "${C}"
    echo "  ╔═══════════════════════════════════════════════════════╗"
    echo "  ║             ⚡ OCPP Ecosystem Launcher v3.0           ║"
    echo "  ╠═══════════════════════════════════════════════════════╣"
    echo -e "  ║  ${W}9 apps${C} · ${W}3 simulators${C} · ${W}1661 lines protocol stack${C}      ║"
    echo -e "  ║  ${W}5059 lines Charge Lab${C} · ${W}7 Wireshark captures${C}          ║"
    echo "  ╚═══════════════════════════════════════════════════════╝"
    echo -e "${N}"

    # Platform + status
    local platname=""
    case "$OS" in
        linux) platname="Linux" ;;
        macos) platname="macOS" ;;
        wsl)   platname="WSL" ;;
        windows_bash) platname="Windows ($(uname -o 2>/dev/null || echo 'Bash'))" ;;
        *) platname="Unknown" ;;
    esac
    local pyver=""
    [ -n "$PY" ] && pyver="$($PY --version 2>&1)" || pyver="not found"

    local cs="" ss="" es="" ws=""
    is_running $PID_CSMS && cs="$(dot_g) CSMS(:9001)" || cs="$(dot_o) CSMS"
    is_running $PID_STATION && ss="$(dot_g) Station(:8080)" || ss="$(dot_o) Station"
    is_running $PID_EV && es="$(dot_g) EV(:8081)" || es="$(dot_o) EV"
    [ -n "$WEB_PID" ] && kill -0 $WEB_PID 2>/dev/null && ws="$(dot_g) Web(:7000)" || ws="$(dot_o) Web"
    echo -e "  ${D}Platform: ${platname} · ${pyver}${N}"
    echo -e "  Status:  $cs  $ss  $es  $ws"
    echo ""
}

# ═══════════════════════════════════════
# 1. SYSTEM CHECK
# ═══════════════════════════════════════
do_check() {
    echo -e "${W}── System Check ──${N}"
    echo ""

    # Platform
    echo -e "  ${C}Platform:${N}"
    case "$OS" in
        linux) ok "Linux ($(uname -r 2>/dev/null | cut -d- -f1))" ;;
        macos) ok "macOS ($(sw_vers -productVersion 2>/dev/null || echo '?'))" ;;
        wsl)   ok "WSL ($(uname -r 2>/dev/null | cut -d- -f1))" ;;
        windows_bash)
            local shell_env=$(uname -o 2>/dev/null || echo "Bash")
            ok "Windows — $shell_env"
            if uname -s | grep -q MINGW; then
                info "Shell: MSYS2 / MINGW"
            elif uname -s | grep -q MSYS; then
                info "Shell: MSYS2"
            else
                info "Shell: Git Bash / Cygwin"
            fi ;;
        *) fail "Unknown platform: $(uname -s)" ;;
    esac
    echo ""

    # Python
    echo -e "  ${C}Runtime:${N}"
    if [ -n "$PY" ]; then
        ok "$($PY --version 2>&1) ($PY)"
        ok "Location: $(command -v $PY)"
    else
        fail "Python 3 not found"
        case "$OS" in
            windows_bash)
                echo -e "    Install: ${W}https://python.org/downloads${N}"
                echo -e "    ${D}Or: pacman -S mingw-w64-ucrt-x86_64-python (MSYS2 UCRT64)${N}" ;;
            macos)
                echo -e "    Install: ${W}brew install python3${N}" ;;
            linux|wsl)
                echo -e "    Install: ${W}sudo apt install python3 python3-pip${N}" ;;
        esac
    fi

    if command -v docker &>/dev/null; then
        ok "Docker $(docker --version 2>&1 | grep -oP '\d+\.\d+' | head -1)"
    else
        info "Docker not installed (optional)"
    fi
    echo ""

    # Python packages
    echo -e "  ${C}Python Packages:${N}"
    if [ -n "$PY" ]; then
        $PY -c "import aiohttp" 2>/dev/null && ok "aiohttp" || fail "aiohttp missing"
        $PY -c "import websockets" 2>/dev/null && ok "websockets" || fail "websockets missing"
        $PY -c "import ocpp_common" 2>/dev/null && ok "ocpp-common" || fail "ocpp-common not installed"
    else
        fail "Cannot check — Python not found"
    fi
    echo ""

    # Apps
    echo -e "  ${C}Apps:${N}"
    [ -f "$DIR/csms-sim/app.py" ] && ok "CSMS Simulator ($(wc -l < csms-sim/app.py) lines)" || fail "csms-sim/app.py missing"
    [ -f "$DIR/station-sim/app.py" ] && ok "Station Simulator ($(wc -l < station-sim/app.py) lines)" || fail "station-sim/app.py missing"
    [ -f "$DIR/ev-sim/app.py" ] && ok "EV Simulator ($(wc -l < ev-sim/app.py) lines)" || fail "ev-sim/app.py missing"
    [ -f "$DIR/protocol_common/slac.py" ] && ok "Protocol Stack — SLAC" || fail "slac.py missing"
    [ -f "$DIR/protocol_common/iso15118.py" ] && ok "Protocol Stack — ISO 15118" || fail "iso15118.py missing"
    [ -f "$DIR/protocol_common/iec61851.py" ] && ok "Protocol Stack — IEC 61851" || fail "iec61851.py missing"
    [ -f "$DIR/ocpp-charge-lab/index.html" ] && ok "Charge Lab v8 ($(wc -l < ocpp-charge-lab/index.html) lines)" || fail "Charge Lab missing"
    echo ""

    # Captures
    echo -e "  ${C}Captures:${N}"
    local pcap_count=$(ls captures/*.pcap 2>/dev/null | wc -l)
    local csv_count=$(ls captures/*.csv 2>/dev/null | wc -l)
    [ "$pcap_count" -gt 0 ] && ok "$pcap_count pcap files" || warn "No pcap files (run option 13)"
    [ "$csv_count" -gt 0 ] && ok "$csv_count CSV traces" || warn "No CSV traces (run option 13)"
    echo ""

    # Ports
    echo -e "  ${C}Ports:${N}"
    for pair in "9000:CSMS OCPP" "9001:CSMS Web UI" "9002:CSMS UI WS" "8080:Station Web UI" "8083:Station UI WS" "8081:EV Web UI" "8084:EV UI WS"; do
        local port="${pair%%:*}" name="${pair#*:}"
        port_in_use "$port" && fail "Port $port in use ($name)" || ok "Port $port free ($name)"
    done
    echo ""
}

# ═══════════════════════════════════════
# 2. INSTALL DEPENDENCIES
# ═══════════════════════════════════════
do_install() {
    echo -e "${W}── Install Dependencies ──${N}"
    echo ""
    if [ -z "$PY" ]; then
        fail "Python 3 required"
        case "$OS" in
            windows_bash)
                echo -e "  ${W}Option A:${N} Download from https://python.org/downloads"
                echo -e "  ${W}Option B (MSYS2):${N} pacman -S mingw-w64-ucrt-x86_64-python"
                echo -e "  ${W}Option C (MSYS2):${N} pacman -S python"
                echo -e ""
                echo -e "  ${D}After install, restart this terminal and re-run.${N}" ;;
            macos)
                echo -e "  ${W}brew install python3${N}" ;;
            linux|wsl)
                echo -e "  ${W}sudo apt install python3 python3-pip${N}" ;;
        esac
        return 1
    fi

    echo -e "  ${C}[1/2] pip packages (aiohttp, websockets)...${N}"
    pip_install aiohttp websockets
    echo ""

    echo -e "  ${C}[2/2] ocpp-common library...${N}"
    cd "$DIR/ocpp-common"
    pip_install -e .
    cd "$DIR"
    echo ""
    ok "All dependencies installed!"
    echo ""
}

# ═══════════════════════════════════════
# START / STOP
# ═══════════════════════════════════════
start_csms() {
    is_running $PID_CSMS && { warn "CSMS already running (PID $PID_CSMS)"; return 0; }
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    echo -e "  ${B}Starting CSMS Simulator...${N}"
    cd "$DIR/csms-sim" && $PY app.py > "$LOGS/csms.log" 2>&1 &
    PID_CSMS=$!; cd "$DIR"
    if wait_port 9001 10; then
        ok "CSMS running (PID $PID_CSMS)"
        echo -e "    OCPP:   ${W}ws://localhost:9000/ocpp/{cpId}${N}"
        echo -e "    Web UI: ${W}http://localhost:9001${N}"
    else
        fail "CSMS failed — see $LOGS/csms.log"
        [ -f "$LOGS/csms.log" ] && tail -3 "$LOGS/csms.log" | sed 's/^/    /'
        PID_CSMS=""; return 1
    fi
}

start_station() {
    is_running $PID_STATION && { warn "Station already running (PID $PID_STATION)"; return 0; }
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    echo -e "  ${B}Starting Station Simulator...${N}"
    cd "$DIR/station-sim" && $PY app.py > "$LOGS/station.log" 2>&1 &
    PID_STATION=$!; cd "$DIR"
    if wait_port 8080 10; then
        ok "Station running (PID $PID_STATION)"
        echo -e "    Web UI: ${W}http://localhost:8080${N}"
    else
        fail "Station failed — see $LOGS/station.log"
        [ -f "$LOGS/station.log" ] && tail -3 "$LOGS/station.log" | sed 's/^/    /'
        PID_STATION=""; return 1
    fi
}

start_ev() {
    is_running $PID_EV && { warn "EV already running (PID $PID_EV)"; return 0; }
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    echo -e "  ${B}Starting EV Simulator...${N}"
    cd "$DIR/ev-sim" && $PY app.py > "$LOGS/ev.log" 2>&1 &
    PID_EV=$!; cd "$DIR"
    if wait_port 8081 10; then
        ok "EV running (PID $PID_EV)"
        echo -e "    Web UI: ${W}http://localhost:8081${N}"
    else
        fail "EV failed — see $LOGS/ev.log"
        [ -f "$LOGS/ev.log" ] && tail -3 "$LOGS/ev.log" | sed 's/^/    /'
        PID_EV=""; return 1
    fi
}

do_start_all() {
    echo -e "${W}── Start Full Ecosystem ──${N}"
    echo ""
    start_csms || return 1
    echo -e "  ${D}Waiting for CSMS...${N}"; sleep 1; echo ""
    start_station || return 1; echo ""
    start_ev || return 1
    echo ""
    echo -e "${G}  ═════════════════════════════════════════${N}"
    echo -e "${G}   All 3 simulators running!${N}"
    echo -e "${G}  ═════════════════════════════════════════${N}"
    echo ""
    echo -e "  CSMS:       ${W}http://localhost:9001${N}"
    echo -e "  Station:    ${W}http://localhost:8080${N}"
    echo -e "  EV:         ${W}http://localhost:8081${N}"
    echo -e "  Charge Lab: ${W}option 8 → l${N}"
    echo ""
}

do_docker() {
    echo -e "${W}── Docker Compose ──${N}"
    echo ""
    local dc=""
    command -v docker-compose &>/dev/null && dc="docker-compose"
    [ -z "$dc" ] && docker compose version &>/dev/null 2>&1 && dc="docker compose"
    [ -z "$dc" ] && { fail "Docker Compose not found"; return 1; }
    $dc up -d
    echo ""
    ok "Containers started!"
    echo -e "  CSMS:       ${W}http://localhost:9001${N}"
    echo -e "  Station:    ${W}http://localhost:8080${N}"
    echo -e "  EV:         ${W}http://localhost:8081${N}"
    echo -e "  Charge Lab: ${W}http://localhost:8090${N}"
    echo ""
}

do_stop() {
    echo -e "${W}── Stop All ──${N}"
    echo ""
    is_running $PID_EV && { kill_proc $PID_EV; ok "EV stopped"; PID_EV=""; } || info "EV not running"
    is_running $PID_STATION && { kill_proc $PID_STATION; ok "Station stopped"; PID_STATION=""; } || info "Station not running"
    is_running $PID_CSMS && { kill_proc $PID_CSMS; ok "CSMS stopped"; PID_CSMS=""; } || info "CSMS not running"
    [ -n "$WEB_PID" ] && kill -0 $WEB_PID 2>/dev/null && { kill_proc $WEB_PID; ok "Web Launcher stopped"; WEB_PID=""; } || info "Web Launcher not running"
    kill_pattern "csms-sim/app.py"
    kill_pattern "station-sim/app.py"
    kill_pattern "ev-sim/app.py"
    kill_pattern "web-launcher.py"
    local dc=""
    command -v docker-compose &>/dev/null && dc="docker-compose"
    [ -z "$dc" ] && docker compose version &>/dev/null 2>&1 && dc="docker compose"
    [ -n "$dc" ] && $dc down 2>/dev/null
    echo ""
}

# ═══════════════════════════════════════
# 8. OPEN WEB UIs
# ═══════════════════════════════════════
do_open_uis() {
    echo -e "${W}── Open Web UIs ──${N}"
    echo ""
    echo -e "  ${W}a)${N} All UIs + Charge Lab"
    echo -e "  ${W}c)${N} CSMS              (http://localhost:9001)"
    echo -e "  ${W}s)${N} Station            (http://localhost:8080)"
    echo -e "  ${W}e)${N} EV                 (http://localhost:8081)"
    echo -e "  ${W}l)${N} Charge Lab         (local file)"
    echo -e "  ${W}q)${N} Back"
    echo ""
    read -rp "  Choose: " ui; echo ""
    case "$ui" in
        a) open_browser "http://localhost:9001"
           open_browser "http://localhost:8080"
           open_browser "http://localhost:8081"
           open_browser "$DIR/ocpp-charge-lab/index.html" ;;
        c) open_browser "http://localhost:9001" ;;
        s) open_browser "http://localhost:8080" ;;
        e) open_browser "http://localhost:8081" ;;
        l) open_browser "$DIR/ocpp-charge-lab/index.html" ;;
        *) return ;;
    esac
    echo ""
}

# ═══════════════════════════════════════
# 9. VIEW LOGS
# ═══════════════════════════════════════
do_logs() {
    echo -e "${W}── View Logs ──${N}"
    echo ""
    echo -e "  ${W}a)${N} All (combined)     ${W}c)${N} CSMS"
    echo -e "  ${W}s)${N} Station            ${W}e)${N} EV"
    echo -e "  ${W}q)${N} Back"
    echo ""
    read -rp "  Choose: " lc
    echo -e "  ${D}(Ctrl+C to stop)${N}"
    case "$lc" in
        a) tail -f "$LOGS/csms.log" "$LOGS/station.log" "$LOGS/ev.log" 2>/dev/null ;;
        c) tail -f "$LOGS/csms.log" 2>/dev/null ;;
        s) tail -f "$LOGS/station.log" 2>/dev/null ;;
        e) tail -f "$LOGS/ev.log" 2>/dev/null ;;
        *) return ;;
    esac
}

# ═══════════════════════════════════════
# 11. SMOKE TEST
# ═══════════════════════════════════════
do_test() {
    echo -e "${W}── Smoke Test ──${N}"
    echo ""
    [ -z "$PY" ] && { fail "Python not found"; return 1; }

    is_running $PID_CSMS || { start_csms || return 1; sleep 2; }
    is_running $PID_STATION || { start_station || return 1; sleep 2; }

    echo ""
    $PY -c "
import urllib.request, json, time
def post(url, data={}):
    req = urllib.request.Request(url, json.dumps(data).encode(), {'Content-Type':'application/json'}, method='POST')
    return json.loads(urllib.request.urlopen(req, timeout=5).read())
def get(url):
    return json.loads(urllib.request.urlopen(url, timeout=5).read())

try: post('http://localhost:8080/api/connect')
except: pass
time.sleep(2)

try:
    d = get('http://localhost:9001/api/state')
    cps = d.get('chargePoints', {})
    if cps:
        for cpid in cps: print(f'PASS|CSMS sees CP: {cpid}')
    else: print('FAIL|CSMS: no CPs connected')
except Exception as e: print(f'FAIL|CSMS API: {e}')

try:
    d = get('http://localhost:8080/api/state')
    if d.get('connected'): print(f'PASS|Station connected as {d.get(\"cpId\")}')
    else: print('FAIL|Station not connected')
except Exception as e: print(f'FAIL|Station API: {e}')

try:
    post('http://localhost:8080/api/start', {'connectorId': 1, 'idTag': 'TAG001'})
    time.sleep(2)
    d = get('http://localhost:8080/api/state')
    c1 = d.get('connectors', {}).get('1', {})
    if c1.get('status') == 'Charging': print(f'PASS|Transaction: tx={c1.get(\"transactionId\")} Charging')
    else: print(f'FAIL|Expected Charging, got {c1.get(\"status\")}')
except Exception as e: print(f'FAIL|Transaction: {e}')

try:
    post('http://localhost:8080/api/stop', {'connectorId': 1})
    time.sleep(1)
    d = get('http://localhost:8080/api/state')
    c1 = d.get('connectors', {}).get('1', {})
    print(f'PASS|Stopped: status={c1.get(\"status\")}')
except Exception as e: print(f'WARN|Stop: {e}')
" 2>&1 | while IFS='|' read status msg; do
        case "$status" in
            PASS) ok "$msg" ;; FAIL) fail "$msg" ;; WARN) warn "$msg" ;; *) echo "  $status$msg" ;;
        esac
    done
    echo ""
}

# ═══════════════════════════════════════
# 12. ARCHITECTURE
# ═══════════════════════════════════════
do_arch() {
    echo -e "${W}── Ecosystem Architecture ──${N}"
    echo ""
    echo -e "  ${C}┌─────────────────────────────────────────────────────────┐${N}"
    echo -e "  ${C}│${N}                  OCPP Ecosystem v3.0                    ${C}│${N}"
    echo -e "  ${C}├─────────────────────────────────────────────────────────┤${N}"
    echo -e "  ${C}│${N}                                                         ${C}│${N}"
    echo -e "  ${C}│${N}  ${G}EV Simulator${N}          ${B}Station Sim${N}         ${Y}CSMS Sim${N}       ${C}│${N}"
    echo -e "  ${C}│${N}  ┌──────────────┐    ┌──────────────┐   ┌───────────┐  ${C}│${N}"
    echo -e "  ${C}│${N}  │ Battery/BMS  │    │ Power Module │   │ Auth DB   │  ${C}│${N}"
    echo -e "  ${C}│${N}  │ EVCC         │◄──►│ SECC         │   │ Tx Mgmt   │  ${C}│${N}"
    echo -e "  ${C}│${N}  │  └ ISO 15118 │ V2G│  └ ISO 15118 │   │ Billing   │  ${C}│${N}"
    echo -e "  ${C}│${N}  │  └ SLAC      │◄──►│  └ SLAC      │   │ Profiles  │  ${C}│${N}"
    echo -e "  ${C}│${N}  │  └ IEC 61851 │◄──►│  └ IEC 61851 │   │           │  ${C}│${N}"
    echo -e "  ${C}│${N}  └──────────────┘    └──────┬───────┘   └─────┬─────┘  ${C}│${N}"
    echo -e "  ${C}│${N}    Port ${W}8081${N}                 │  OCPP 1.6J  │          ${C}│${N}"
    echo -e "  ${C}│${N}                              └────────────┘          ${C}│${N}"
    echo -e "  ${C}│${N}                        Port ${W}8080${N}      Port ${W}9001${N}       ${C}│${N}"
    echo -e "  ${C}│${N}                                                         ${C}│${N}"
    echo -e "  ${C}│${N}  ${D}Protocol Stack${N}          ${D}Captures${N}                       ${C}│${N}"
    echo -e "  ${C}│${N}  ├ IEC 61851 (pilot)   ├ slac_handshake.pcap          ${C}│${N}"
    echo -e "  ${C}│${N}  ├ SLAC (HomePlug)     ├ iso15118_dc_session.pcap     ${C}│${N}"
    echo -e "  ${C}│${N}  ├ ISO 15118-2 (V2G)   ├ iso15118_ac/pnc.pcap        ${C}│${N}"
    echo -e "  ${C}│${N}  ├ V2GTP framing       ├ full_dc_session.pcap         ${C}│${N}"
    echo -e "  ${C}│${N}  └ pcap writer         └ iec61851_*.csv               ${C}│${N}"
    echo -e "  ${C}│${N}                                                         ${C}│${N}"
    echo -e "  ${C}│${N}  ${D}Charge Lab v8.0.0${N} — 417KB standalone HTML            ${C}│${N}"
    echo -e "  ${C}│${N}  58 demos · 240 FAQ · 294 quiz · 3 langs · 9 themes     ${C}│${N}"
    echo -e "  ${C}└─────────────────────────────────────────────────────────┘${N}"
    echo ""
}

# ═══════════════════════════════════════
# 13. GENERATE CAPTURES
# ═══════════════════════════════════════
do_captures() {
    echo -e "${W}── Generate Protocol Captures ──${N}"
    echo ""
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    cd "$DIR"
    $PY -m protocol_common.generate_captures captures
    echo ""
}

# ═══════════════════════════════════════
# 14. VIEW CAPTURES
# ═══════════════════════════════════════
do_open_captures() {
    echo -e "${W}── Capture Files ──${N}"
    echo ""
    if [ ! -d "$DIR/captures" ] || [ -z "$(ls -A $DIR/captures/*.pcap 2>/dev/null)" ]; then
        warn "No captures — run option 13 first"; return
    fi
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    echo -e "  ${C}pcap files (open in Wireshark):${N}"
    for f in captures/*.pcap; do
        local frames=$($PY -c "
import struct
with open('$f','rb') as fp:
    fp.read(24);c=0
    while True:
        h=fp.read(16)
        if len(h)<16:break
        _,_,n,_=struct.unpack('<IIII',h);fp.read(n);c+=1
    print(c)" 2>/dev/null)
        echo -e "    ${W}$(basename $f)${N} — $frames frames"
    done
    echo ""
    echo -e "  ${C}CSV traces:${N}"
    for f in captures/*.csv; do
        local lines=$(($(wc -l < "$f") - 1))
        echo -e "    ${W}$(basename $f)${N} — $lines events"
    done
    echo ""
    echo -e "  ${D}Folder: $DIR/captures/${N}"
    echo ""
}

# ═══════════════════════════════════════
# 15. APP INVENTORY
# ═══════════════════════════════════════
do_inventory() {
    echo -e "${W}── Full App Inventory ──${N}"
    echo ""
    echo -e "  ${BG}${W} # ${N}  ${W}App                  Lines   Port    Description${N}"
    echo -e "  ───  ────────────────────  ─────   ─────   ────────────────────────"
    echo -e "  ${G} 1${N}  CSMS Simulator        $(printf '%4d' $(wc -l < csms-sim/app.py))   :9001   OCPP server, auth, tx mgmt"
    echo -e "  ${G} 2${N}  Station Simulator      $(printf '%4d' $(wc -l < station-sim/app.py))   :8080   OCPP client, states, meter"
    echo -e "  ${G} 3${N}  EV Simulator            $(printf '%4d' $(wc -l < ev-sim/app.py))   :8081   Battery, 7 presets, SoC"
    echo -e "  ${G} 4${N}  Charge Lab             $(printf '%4d' $(wc -l < ocpp-charge-lab/index.html))   file    Educational web app"
    echo -e "  ${G} 5${N}  IEC 61851 Engine        $(printf '%4d' $(wc -l < protocol_common/iec61851.py))   lib     Pilot A-F, PWM, both sides"
    echo -e "  ${G} 6${N}  SLAC Engine             $(printf '%4d' $(wc -l < protocol_common/slac.py))   lib     HomePlug AV MME frames"
    echo -e "  ${G} 7${N}  ISO 15118 Engine        $(printf '%4d' $(wc -l < protocol_common/iso15118.py))   lib     V2GTP + 13 message pairs"
    echo -e "  ${G} 8${N}  Frame Builder           $(printf '%4d' $(wc -l < protocol_common/frames.py))   lib     Ethernet, IP, TCP, MME"
    echo -e "  ${G} 9${N}  pcap Writer              $(printf '%4d' $(wc -l < protocol_common/pcap_writer.py))   lib     Wireshark pcap format"
    echo ""
    local total=0
    for f in csms-sim/app.py station-sim/app.py ev-sim/app.py ocpp-charge-lab/index.html \
             protocol_common/iec61851.py protocol_common/slac.py protocol_common/iso15118.py \
             protocol_common/frames.py protocol_common/pcap_writer.py; do
        total=$((total + $(wc -l < "$f")))
    done
    echo -e "       ${W}TOTAL                $total lines${N}"
    echo ""
}

# ═══════════════════════════════════════
# 16. OPEN DOCS
# ═══════════════════════════════════════
do_docs() {
    echo -e "${W}── Documentation ──${N}"
    echo ""
    echo -e "  ${W}1)${N} README          ${W}2)${N} User Guide      ${W}3)${N} How-To"
    echo -e "  ${W}4)${N} Install Guide   ${W}5)${N} Ecosystem       ${W}6)${N} Changelog"
    echo -e "  ${W}a)${N} All docs        ${W}r)${N} Ecosystem Resume"
    echo -e "  ${W}q)${N} Back"
    echo ""
    read -rp "  Choose: " dc
    local base="$DIR/ocpp-charge-lab"
    case "$dc" in
        1) open_browser "$base/README.html" ;;
        2) open_browser "$base/USER-GUIDE.html" ;;
        3) open_browser "$base/HOW-TO.html" ;;
        4) open_browser "$base/INSTALL.html" ;;
        5) open_browser "$base/ECOSYSTEM.html" ;;
        6) open_browser "$base/CHANGES.html" ;;
        a) for f in README USER-GUIDE HOW-TO INSTALL ECOSYSTEM CHANGES; do
               open_browser "$base/$f.html"; done ;;
        r) [ -f "$DIR/README.html" ] && open_browser "$DIR/README.html" || open_browser "$DIR/README.md" ;;
        *) return ;;
    esac
    echo ""
}

# ═══════════════════════════════════════
# 17. WEB LAUNCHER
# ═══════════════════════════════════════
WEB_PID=""
do_web() {
    echo -e "${W}── Web Launcher ──${N}"
    echo ""
    [ -z "$PY" ] && { fail "Python not found"; return 1; }
    [ ! -f "$DIR/web-launcher.py" ] && { fail "web-launcher.py not found"; return 1; }
    [ ! -f "$DIR/launcher.html" ] && { fail "launcher.html not found"; return 1; }

    # Check if already running
    if [ -n "$WEB_PID" ] && kill -0 $WEB_PID 2>/dev/null; then
        warn "Web Launcher already running (PID $WEB_PID)"
        echo ""
        echo -e "  ${W}o)${N} Open in browser"
        echo -e "  ${W}s)${N} Stop web launcher"
        echo -e "  ${W}r)${N} Restart"
        echo -e "  ${W}q)${N} Back"
        echo ""
        read -rp "  Choose: " wc
        case "$wc" in
            o) open_browser "http://localhost:7000" ;;
            s) kill_proc $WEB_PID; WEB_PID=""
               ok "Web Launcher stopped" ;;
            r) kill_proc $WEB_PID; WEB_PID=""; sleep 1
               _start_web ;;
            *) return ;;
        esac
    else
        _start_web
    fi
    echo ""
}

_start_web() {
    local port=${LAUNCHER_PORT:-7000}

    # Check port
    if port_in_use "$port"; then
        fail "Port $port already in use"
        echo -e "  ${D}Set LAUNCHER_PORT=XXXX to use a different port${N}"
        return 1
    fi

    echo -e "  ${B}Starting Web Launcher on port $port...${N}"
    cd "$DIR" && LAUNCHER_PORT=$port $PY web-launcher.py > "$LOGS/web-launcher.log" 2>&1 &
    WEB_PID=$!

    if wait_port "$port" 10; then
        ok "Web Launcher running (PID $WEB_PID)"
        echo ""
        echo -e "  ┌─────────────────────────────────────────┐"
        echo -e "  │  ${W}http://localhost:$port${N}                   │"
        echo -e "  └─────────────────────────────────────────┘"
        echo ""
        echo -e "  ${D}Dashboard manages all simulators from browser.${N}"
        echo -e "  ${D}CLI launcher keeps working in parallel.${N}"
        echo ""
        open_browser "http://localhost:$port"
    else
        fail "Web Launcher failed — see $LOGS/web-launcher.log"
        [ -f "$LOGS/web-launcher.log" ] && tail -5 "$LOGS/web-launcher.log" | sed 's/^/    /'
        WEB_PID=""
        return 1
    fi
}

# ═══════════════════════════════════════
# MAIN MENU
# ═══════════════════════════════════════
while true; do
    banner
    echo -e "  ${W}── Simulators ──${N}"
    echo -e "   ${W} 1)${N} System Check          ${D}— Python, deps, apps, ports${N}"
    echo -e "   ${W} 2)${N} Install Dependencies  ${D}— pip + ocpp-common${N}"
    echo -e "   ${W} 3)${N} Start All (Python)    ${D}— CSMS → Station → EV${N}"
    echo -e "   ${W} 4)${N} Start All (Docker)    ${D}— docker-compose up${N}"
    echo -e "   ${W} 5)${N} Start CSMS only"
    echo -e "   ${W} 6)${N} Start Station only"
    echo -e "   ${W} 7)${N} Start EV only"
    echo ""
    echo -e "  ${W}── Tools ──${N}"
    echo -e "   ${W} 8)${N} Open Web UIs          ${D}— CSMS, Station, EV, Lab${N}"
    echo -e "   ${W} 9)${N} View Logs             ${D}— tail live log files${N}"
    echo -e "   ${W}10)${N} Stop All              ${D}— kill sims + docker down${N}"
    echo -e "   ${W}11)${N} Smoke Test            ${D}— Boot → Auth → Charge → Stop${N}"
    echo ""
    echo -e "  ${W}── Protocol Stack ──${N}"
    echo -e "   ${W}12)${N} Architecture Diagram  ${D}— full ecosystem map${N}"
    echo -e "   ${W}13)${N} Generate Captures     ${D}— SLAC + ISO 15118 pcaps${N}"
    echo -e "   ${W}14)${N} View Captures         ${D}— list pcap + CSV files${N}"
    echo ""
    echo -e "  ${W}── Info ──${N}"
    echo -e "   ${W}15)${N} App Inventory         ${D}— all 9 apps, line counts${N}"
    echo -e "   ${W}16)${N} Open Docs             ${D}— README, User Guide, How-To...${N}"
    echo -e "   ${W}17)${N} Web Launcher          ${D}— browser dashboard on :7000${N}"
    echo -e "   ${W} 0)${N} Exit"
    echo ""
    read -rp "  Choose [0-17]: " choice
    echo ""

    case "$choice" in
        1)  do_check ;;
        2)  do_install ;;
        3)  do_start_all ;;
        4)  do_docker ;;
        5)  start_csms; echo "" ;;
        6)  start_station; echo "" ;;
        7)  start_ev; echo "" ;;
        8)  do_open_uis ;;
        9)  do_logs ;;
        10) do_stop ;;
        11) do_test ;;
        12) do_arch ;;
        13) do_captures ;;
        14) do_open_captures ;;
        15) do_inventory ;;
        16) do_docs ;;
        17) do_web ;;
        0)  do_stop_web; echo -e "${G}بِسْمِ ٱللَّٰهِ${N}"; exit 0 ;;
        *)  warn "Invalid choice" ;;
    esac

    echo -e "${D}Press Enter to continue...${N}"
    read -r
done
