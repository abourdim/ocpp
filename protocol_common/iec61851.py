#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
IEC 61851 Control Pilot Simulation — EV and EVSE sides.
Simulates the analog PWM signaling between EV and charging station.

Real hardware: ±12V square wave on a single wire.
- EVSE generates the PWM signal (sets duty cycle = max current offer)
- EV reads the signal and pulls voltage down to indicate state
"""

from enum import Enum
from dataclasses import dataclass, field
from typing import Optional, List, Callable
import time


class PilotState(str, Enum):
    """IEC 61851-1 Control Pilot states (voltage levels)."""
    A = "A"   # +12V steady — no vehicle connected
    B = "B"   # +9V  — vehicle connected, not ready to charge
    C = "C"   # +6V  — vehicle ready, charging allowed
    D = "D"   # +3V  — vehicle ready, ventilation required
    E = "E"   # 0V   — no power / shut off (EVSE fault)
    F = "F"   # -12V — EVSE error / not available


class ProximityState(str, Enum):
    """IEC 61851-1 Proximity Pilot (PP) — cable detection."""
    DISCONNECTED = "disconnected"     # No cable
    CABLE_13A = "cable_13A"           # 1.5 kΩ → 13A cable
    CABLE_20A = "cable_20A"           # 680 Ω → 20A cable
    CABLE_32A = "cable_32A"           # 220 Ω → 32A cable
    CABLE_63A = "cable_63A"           # 100 Ω → 63A cable
    BUTTON_PRESSED = "button_pressed" # Button on plug pressed


# PWM duty cycle ↔ current mapping (IEC 61851-1 Table A.1)
def duty_to_amps(duty_pct: float) -> float:
    """Convert PWM duty cycle to maximum allowed current (amps)."""
    if duty_pct < 8:
        return 0       # digital communication (ISO 15118)
    elif duty_pct <= 10:
        return 6        # 6A (minimum)
    elif duty_pct <= 85:
        return duty_pct * 0.6   # 6A—51A linear range
    elif duty_pct <= 96:
        return (duty_pct - 64) * 2.5  # 51A—80A range
    elif duty_pct <= 97:
        return 80
    else:
        return 0        # error / no charging

def amps_to_duty(amps: float) -> float:
    """Convert current (amps) to PWM duty cycle."""
    if amps <= 0:
        return 100      # no charging signal
    elif amps < 6:
        return 5        # digital comm mode (< 8%)
    elif amps <= 51:
        return amps / 0.6
    elif amps <= 80:
        return amps / 2.5 + 64
    else:
        return 96


@dataclass
class PilotEvent:
    """A recorded event in the Control Pilot timeline."""
    timestamp: float
    side: str           # "EVSE" or "EV"
    event: str          # description
    state: PilotState
    voltage: float      # voltage level
    duty_pct: float     # PWM duty cycle
    amps: float         # current limit
    detail: str = ""    # extra info


class EVSEPilot:
    """EVSE side of IEC 61851 Control Pilot."""

    def __init__(self, max_amps: float = 32):
        self.max_amps = max_amps
        self.duty_pct = 100.0       # 100% = no PWM = standby
        self.state = PilotState.A
        self.voltage_pos = 12.0
        self.voltage_neg = -12.0
        self.frequency = 1000       # 1 kHz PWM
        self.contactor_closed = False
        self.cable_locked = False
        self.events: List[PilotEvent] = []

    def start_pwm(self, amps: float = None) -> PilotEvent:
        """Start PWM oscillation — offer current to EV."""
        if amps is None:
            amps = self.max_amps
        self.duty_pct = amps_to_duty(amps)
        evt = self._event("PWM started", PilotState.B,
                          f"{self.duty_pct:.1f}% duty → {amps:.0f}A offer")
        return evt

    def start_digital_mode(self) -> PilotEvent:
        """Set 5% duty cycle for ISO 15118 / HLC mode."""
        self.duty_pct = 5.0
        return self._event("Digital comm mode (5%)", PilotState.B,
                           "Switching to ISO 15118 High-Level Communication")

    def read_ev_state(self, ev_state: PilotState) -> PilotEvent:
        """Read the voltage pulled down by EV."""
        old = self.state
        self.state = ev_state
        voltages = {
            PilotState.A: 12.0, PilotState.B: 9.0, PilotState.C: 6.0,
            PilotState.D: 3.0, PilotState.E: 0.0, PilotState.F: -12.0
        }
        self.voltage_pos = voltages.get(ev_state, 0)
        return self._event(f"State {old.value}→{ev_state.value}",
                           ev_state, f"Voltage: +{self.voltage_pos}V")

    def close_contactor(self) -> PilotEvent:
        """Close power contactor — energy flows."""
        self.contactor_closed = True
        return self._event("Contactor CLOSED", self.state, "Power flowing to EV")

    def open_contactor(self) -> PilotEvent:
        """Open power contactor — stop energy."""
        self.contactor_closed = False
        return self._event("Contactor OPENED", self.state, "Power cut off")

    def lock_cable(self) -> PilotEvent:
        """Lock the charging cable (Type 2 / CCS)."""
        self.cable_locked = True
        return self._event("Cable LOCKED", self.state, "Mechanical lock engaged")

    def unlock_cable(self) -> PilotEvent:
        """Unlock cable."""
        self.cable_locked = False
        return self._event("Cable UNLOCKED", self.state, "Plug can be removed")

    def stop_pwm(self) -> PilotEvent:
        """Stop PWM — return to +12V steady."""
        self.duty_pct = 100.0
        self.state = PilotState.A
        return self._event("PWM stopped", PilotState.A, "Standby (+12V DC)")

    def error(self) -> PilotEvent:
        """Enter error state."""
        self.state = PilotState.F
        self.duty_pct = 0
        return self._event("ERROR state", PilotState.F, "-12V constant")

    def _event(self, desc: str, state: PilotState, detail: str = "") -> PilotEvent:
        evt = PilotEvent(
            timestamp=time.time(), side="EVSE", event=desc,
            state=state, voltage=self.voltage_pos,
            duty_pct=self.duty_pct, amps=duty_to_amps(self.duty_pct),
            detail=detail
        )
        self.events.append(evt)
        return evt


class EVPilot:
    """EV side of IEC 61851 Control Pilot."""

    def __init__(self):
        self.state = PilotState.A
        self.detected_duty = 0.0
        self.max_current_offer = 0.0
        self.ready_to_charge = False
        self.ventilation_required = False
        self.events: List[PilotEvent] = []

    def detect_pwm(self, duty_pct: float) -> PilotEvent:
        """Detect PWM from EVSE and decode current offer."""
        self.detected_duty = duty_pct
        self.max_current_offer = duty_to_amps(duty_pct)
        if duty_pct < 8:
            detail = f"Digital mode detected → ISO 15118 HLC"
        else:
            detail = f"{duty_pct:.1f}% → {self.max_current_offer:.0f}A max"
        return self._event(f"PWM detected", self.state, detail)

    def connect(self) -> PilotEvent:
        """Cable connected — pull to state B (+9V)."""
        self.state = PilotState.B
        return self._event("Connected (pull to +9V)", PilotState.B,
                           "EV detected on pilot line, not yet ready")

    def ready(self) -> PilotEvent:
        """EV ready to charge — pull to state C (+6V)."""
        self.state = PilotState.C
        self.ready_to_charge = True
        return self._event("Ready (pull to +6V)", PilotState.C,
                           "EV requests power, contactor may close")

    def ready_ventilation(self) -> PilotEvent:
        """EV ready, ventilation required — pull to state D (+3V)."""
        self.state = PilotState.D
        self.ready_to_charge = True
        self.ventilation_required = True
        return self._event("Ready+Ventilation (pull to +3V)", PilotState.D,
                           "Lead-acid or enclosed space")

    def disconnect(self) -> PilotEvent:
        """Cable removed — return to state A (+12V)."""
        self.state = PilotState.A
        self.ready_to_charge = False
        self.detected_duty = 0
        self.max_current_offer = 0
        return self._event("Disconnected", PilotState.A, "Cable removed")

    def _event(self, desc: str, state: PilotState, detail: str = "") -> PilotEvent:
        evt = PilotEvent(
            timestamp=time.time(), side="EV", event=desc,
            state=state, voltage={
                PilotState.A: 12, PilotState.B: 9, PilotState.C: 6,
                PilotState.D: 3, PilotState.E: 0, PilotState.F: -12
            }.get(state, 0),
            duty_pct=self.detected_duty, amps=self.max_current_offer,
            detail=detail
        )
        self.events.append(evt)
        return evt

    @property
    def state_dict(self) -> dict:
        return {
            "state": self.state.value,
            "detectedDuty": self.detected_duty,
            "maxCurrentOffer": self.max_current_offer,
            "readyToCharge": self.ready_to_charge,
        }


def simulate_ac_basic_session(max_amps: float = 32) -> List[PilotEvent]:
    """Simulate a complete IEC 61851 Mode 3 AC session (basic, no HLC)."""
    evse = EVSEPilot(max_amps=max_amps)
    ev = EVPilot()
    events = []

    def step(delay: float = 0.1):
        """Advance simulated time."""
        time.sleep(0)  # zero for simulation; real delays for animation

    # 1. Initial state — no vehicle
    events.append(PilotEvent(time.time(), "EVSE", "Standby", PilotState.A, 12, 100, 0, "Waiting for EV"))

    # 2. EV plugs in → State B
    events.append(ev.connect())
    events.append(evse.read_ev_state(PilotState.B))

    # 3. EVSE starts PWM → current offer
    events.append(evse.start_pwm(max_amps))
    events.append(ev.detect_pwm(evse.duty_pct))

    # 4. EVSE locks cable
    events.append(evse.lock_cable())

    # 5. EV goes ready → State C
    events.append(ev.ready())
    events.append(evse.read_ev_state(PilotState.C))

    # 6. EVSE closes contactor → power flows
    events.append(evse.close_contactor())

    # 7. Charging... (duration depends on energy)
    events.append(PilotEvent(time.time(), "BOTH", "Charging in progress",
                             PilotState.C, 6, evse.duty_pct, max_amps,
                             f"Power flowing at up to {max_amps:.0f}A"))

    # 8. EV finishes → back to State B
    events.append(ev.connect())  # B = connected but not drawing
    events.append(evse.read_ev_state(PilotState.B))

    # 9. EVSE opens contactor
    events.append(evse.open_contactor())

    # 10. EVSE stops PWM
    events.append(evse.stop_pwm())
    events.append(evse.unlock_cable())

    # 11. EV unplugs → State A
    events.append(ev.disconnect())
    events.append(evse.read_ev_state(PilotState.A))

    return events


def simulate_dc_hlc_pilot() -> List[PilotEvent]:
    """Simulate IEC 61851 pilot for DC HLC (ISO 15118) session.
    Key difference: 5% duty cycle signals digital communication mode."""
    evse = EVSEPilot(max_amps=0)
    ev = EVPilot()
    events = []

    # 1. Standby
    events.append(PilotEvent(time.time(), "EVSE", "Standby", PilotState.A, 12, 100, 0, "DC charger waiting"))

    # 2. EV plugs in → B
    events.append(ev.connect())
    events.append(evse.read_ev_state(PilotState.B))

    # 3. EVSE sets 5% duty → digital communication mode
    events.append(evse.start_digital_mode())
    events.append(ev.detect_pwm(5.0))

    # 4. Lock cable
    events.append(evse.lock_cable())

    # 5. SLAC + ISO 15118 happen here (separate modules)
    events.append(PilotEvent(time.time(), "BOTH", "→ SLAC handshake begins",
                             PilotState.B, 9, 5.0, 0,
                             "HomePlug GreenPHY PLC link establishment"))

    events.append(PilotEvent(time.time(), "BOTH", "→ ISO 15118-2 session begins",
                             PilotState.B, 9, 5.0, 0,
                             "V2G communication over PLC"))

    # 6. After ISO 15118 PowerDelivery(START) → EV goes to C
    events.append(ev.ready())
    events.append(evse.read_ev_state(PilotState.C))

    # 7. DC contactors close (controlled by ISO 15118, not pilot)
    events.append(evse.close_contactor())

    # 8. DC charging via CurrentDemand loop
    events.append(PilotEvent(time.time(), "BOTH", "DC Charging (CurrentDemand loop)",
                             PilotState.C, 6, 5.0, 0,
                             "ISO 15118 controls current, not pilot PWM"))

    # 9. ISO 15118 PowerDelivery(STOP) → EV back to B
    events.append(PilotEvent(time.time(), "BOTH", "→ ISO 15118 PowerDelivery(STOP)",
                             PilotState.C, 6, 5.0, 0, ""))
    events.append(evse.open_contactor())
    events.append(ev.connect())
    events.append(evse.read_ev_state(PilotState.B))

    # 10. Welding detection complete → stop PWM
    events.append(evse.stop_pwm())
    events.append(evse.unlock_cable())
    events.append(ev.disconnect())

    return events
