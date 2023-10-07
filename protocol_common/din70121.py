#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
DIN 70121 DC Charging Protocol Simulation.
Pre-ISO 15118 protocol used by most first-generation CCS DC chargers.
Generates V2GTP frames over TCP/IP for pcap capture.

Message flow:
  1. SessionSetup.Req/Res
  2. ServiceDiscovery.Req/Res
  3. ServicePaymentSelection.Req/Res
  4. ContractAuthentication.Req/Res (optional, skipped for EIM)
  5. ChargeParameterDiscovery.Req/Res
  6. CableCheck.Req/Res
  7. PreCharge.Req/Res
  8. PowerDelivery.Req/Res (START)
  9. CurrentDemand.Req/Res × N
  10. PowerDelivery.Req/Res (STOP)
  11. WeldingDetection.Req/Res
  12. SessionStop.Req/Res
"""

import struct, os, time, math
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

from .frames import (
    build_tcp_ip_ethernet, random_mac, mac_to_str,
    TCP_SYN, TCP_SYN_ACK, TCP_ACK, TCP_PSH_ACK, TCP_FIN_ACK,
    build_v2gtp_header, V2GTP_PAYLOAD_EXI,
)
from .pcap_writer import PcapWriter


# DIN 70121 Message IDs (in EXI body tag encoding)
DIN_SESSION_SETUP_REQ   = 0x01
DIN_SESSION_SETUP_RES   = 0x02
DIN_SERVICE_DISC_REQ    = 0x03
DIN_SERVICE_DISC_RES    = 0x04
DIN_SERVICE_PAY_SEL_REQ = 0x05
DIN_SERVICE_PAY_SEL_RES = 0x06
DIN_CHARGE_PARAM_REQ    = 0x07
DIN_CHARGE_PARAM_RES    = 0x08
DIN_CABLE_CHECK_REQ     = 0x09
DIN_CABLE_CHECK_RES     = 0x0A
DIN_PRE_CHARGE_REQ      = 0x0B
DIN_PRE_CHARGE_RES      = 0x0C
DIN_POWER_DELIVERY_REQ  = 0x0D
DIN_POWER_DELIVERY_RES  = 0x0E
DIN_CURRENT_DEMAND_REQ  = 0x0F
DIN_CURRENT_DEMAND_RES  = 0x10
DIN_WELDING_DETECT_REQ  = 0x11
DIN_WELDING_DETECT_RES  = 0x12
DIN_SESSION_STOP_REQ    = 0x13
DIN_SESSION_STOP_RES    = 0x14

# Response codes (DIN spec)
RC_OK = 0
RC_OK_NEW_SESSION = 1
RC_OK_OLD_SESSION = 2
RC_FAILED = 3
RC_FAILED_SEQUENCE = 4
RC_FAILED_SERVICE = 5

EVSEProcessing_FINISHED = 0
EVSEProcessing_ONGOING = 1
EVSEIsolationStatus_VALID = 0
EVSEStatusCode_READY = 1
DC_EVSEStatusCode_EVSE_Ready = 1


@dataclass
class DINEvent:
    timestamp: float
    direction: str      # "EV→EVSE" or "EVSE→EV"
    msg_id: int
    name: str
    frame: bytes
    description: str
    details: dict = field(default_factory=dict)


def _build_din_body(msg_id: int, fields: dict) -> bytes:
    """Build a DIN 70121 'EXI' body. Simplified but structurally correct:
    [sessionId(8)] [msgId(1)] [field_count(1)] [fields as TLV]."""
    body = fields.get("_session_id", os.urandom(8))
    body += struct.pack("B", msg_id)
    # Encode fields as simple TLV: tag(1) + len(1) + value
    for key, val in fields.items():
        if key.startswith("_"): continue
        if isinstance(val, int):
            encoded = struct.pack("!i", val)
        elif isinstance(val, float):
            encoded = struct.pack("!f", val)
        elif isinstance(val, str):
            encoded = val.encode("utf-8")
        elif isinstance(val, bytes):
            encoded = val
        else:
            encoded = str(val).encode("utf-8")
        tag = sum(ord(c) for c in key) & 0xFF
        body += struct.pack("BB", tag, len(encoded)) + encoded
    return body


class DIN70121Session:
    """Simulate a DIN 70121 DC charging session."""

    def __init__(self, ev_max_voltage=400, ev_max_current=125, ev_battery_kwh=64,
                 evse_max_voltage=500, evse_max_current=200, evse_max_power=100000,
                 initial_soc=20, target_soc=80, num_demand_loops=30):
        self.ev_mac = random_mac(b"\x02\xEE\x01")
        self.evse_mac = random_mac(b"\x02\xCC\x01")
        self.ev_ip = "192.168.10.50"
        self.evse_ip = "192.168.10.1"
        self.ev_port = 49200
        self.evse_port = 15118
        self.session_id = os.urandom(8)

        # EV parameters
        self.ev_max_v = ev_max_voltage
        self.ev_max_a = ev_max_current
        self.ev_battery_kwh = ev_battery_kwh
        self.soc = initial_soc
        self.target_soc = target_soc

        # EVSE parameters
        self.evse_max_v = evse_max_voltage
        self.evse_max_a = evse_max_current
        self.evse_max_w = evse_max_power

        self.num_demand_loops = num_demand_loops
        self.events: List[DINEvent] = []
        self._seq = 1000; self._ack = 2000; self._ip_id = 200

    def generate_session(self, base_time: float = None, error_at: str = None) -> List[DINEvent]:
        """Generate complete DIN 70121 DC session.
        error_at: None (happy path), 'cable_check', 'current_demand', 'session'"""
        t = base_time or time.time()
        self.events = []

        # TCP handshake
        t = self._tcp_handshake(t)

        # 1. SessionSetup
        t = self._exchange(t + 0.005, DIN_SESSION_SETUP_REQ, DIN_SESSION_SETUP_RES,
            "SessionSetup", {"EVCCID": self.ev_mac.hex()},
            {"ResponseCode": RC_OK_NEW_SESSION, "EVSEID": "FR*CHA*E12345"})

        # 2. ServiceDiscovery
        t = self._exchange(t + 0.010, DIN_SERVICE_DISC_REQ, DIN_SERVICE_DISC_RES,
            "ServiceDiscovery", {"ServiceScope": "DC_charging"},
            {"ResponseCode": RC_OK, "ServiceID": 1, "ServiceName": "DC_CCS"})

        # 3. PaymentSelection
        t = self._exchange(t + 0.010, DIN_SERVICE_PAY_SEL_REQ, DIN_SERVICE_PAY_SEL_RES,
            "ServicePaymentSelection", {"PaymentOption": "ExternalPayment"},
            {"ResponseCode": RC_OK})

        # 4. ChargeParameterDiscovery
        t = self._exchange(t + 0.010, DIN_CHARGE_PARAM_REQ, DIN_CHARGE_PARAM_RES,
            "ChargeParameterDiscovery",
            {"EVMaxVoltage": self.ev_max_v, "EVMaxCurrent": self.ev_max_a,
             "EVEnergyCapacity": self.ev_battery_kwh, "EVSOC": self.soc, "TargetSoC": self.target_soc},
            {"ResponseCode": RC_OK, "EVSEMaxVoltage": self.evse_max_v,
             "EVSEMaxCurrent": self.evse_max_a, "EVSEMaxPower": self.evse_max_w,
             "EVSEProcessing": EVSEProcessing_FINISHED})

        # 5. CableCheck
        if error_at == "cable_check":
            t = self._exchange(t + 0.050, DIN_CABLE_CHECK_REQ, DIN_CABLE_CHECK_RES,
                "CableCheck", {"EVStatus": "Ready"},
                {"ResponseCode": RC_FAILED, "EVSEProcessing": EVSEProcessing_FINISHED,
                 "EVSEIsolationStatus": 2, "EVSEStatusCode": 4})  # Isolation fault
            t = self._session_stop(t + 0.050, error=True)
            t = self._tcp_teardown(t + 0.010)
            return self.events

        for i in range(3):  # Cable check may take a few rounds
            t = self._exchange(t + 0.200, DIN_CABLE_CHECK_REQ, DIN_CABLE_CHECK_RES,
                "CableCheck", {"EVStatus": "Ready"},
                {"ResponseCode": RC_OK,
                 "EVSEProcessing": EVSEProcessing_ONGOING if i < 2 else EVSEProcessing_FINISHED,
                 "EVSEIsolationStatus": EVSEIsolationStatus_VALID})

        # 6. PreCharge (ramp up voltage)
        target_v = self.ev_max_v * 0.9  # Pre-charge to ~90% target
        for step in range(5):
            v = int(target_v * (step + 1) / 5)
            t = self._exchange(t + 0.200, DIN_PRE_CHARGE_REQ, DIN_PRE_CHARGE_RES,
                "PreCharge",
                {"EVTargetVoltage": v, "EVTargetCurrent": 2},
                {"ResponseCode": RC_OK, "EVSEPresentVoltage": int(v * 0.95),
                 "EVSEPresentCurrent": 1})

        # 7. PowerDelivery START
        t = self._exchange(t + 0.050, DIN_POWER_DELIVERY_REQ, DIN_POWER_DELIVERY_RES,
            "PowerDelivery", {"ChargeProgress": "Start", "ChargingComplete": False},
            {"ResponseCode": RC_OK, "EVSEProcessing": EVSEProcessing_FINISHED,
             "EVSEStatusCode": DC_EVSEStatusCode_EVSE_Ready})

        # 8. CurrentDemand loop
        soc = self.soc
        energy_kwh = 0
        for i in range(self.num_demand_loops):
            # DC taper curve
            if soc < 50: power_factor = 1.0
            elif soc < 80: power_factor = 1.0 - 0.5 * ((soc - 50) / 30)
            else: power_factor = 0.5 - 0.3 * ((soc - 80) / 20)
            power_factor = max(0.1, power_factor)

            req_current = int(self.ev_max_a * power_factor)
            req_voltage = int(360 + soc * 0.6)  # Voltage rises with SoC
            present_voltage = req_voltage + 2
            present_current = min(req_current, self.evse_max_a)
            power_kw = present_voltage * present_current / 1000
            energy_step = power_kw * (30 / 3600)  # ~30s per loop
            energy_kwh += energy_step
            soc = min(100, soc + (energy_step / self.ev_battery_kwh) * 100)
            charging_complete = soc >= self.target_soc

            if error_at == "current_demand" and i == self.num_demand_loops // 2:
                # EVSE emergency shutdown mid-charge
                t = self._exchange(t + 0.500, DIN_CURRENT_DEMAND_REQ, DIN_CURRENT_DEMAND_RES,
                    "CurrentDemand",
                    {"EVTargetVoltage": req_voltage, "EVTargetCurrent": req_current, "EVSOC": int(soc)},
                    {"ResponseCode": RC_FAILED, "EVSEPresentVoltage": present_voltage,
                     "EVSEPresentCurrent": 0, "EVSEStatusCode": 4})  # EVSE_Shutdown
                break

            t = self._exchange(t + 0.500, DIN_CURRENT_DEMAND_REQ, DIN_CURRENT_DEMAND_RES,
                "CurrentDemand",
                {"EVTargetVoltage": req_voltage, "EVTargetCurrent": req_current,
                 "EVSOC": int(soc), "ChargingComplete": charging_complete,
                 "BulkChargingComplete": soc >= 80},
                {"ResponseCode": RC_OK, "EVSEPresentVoltage": present_voltage,
                 "EVSEPresentCurrent": present_current,
                 "EVSEMaxVoltage": self.evse_max_v, "EVSEMaxCurrent": self.evse_max_a,
                 "EVSEStatusCode": DC_EVSEStatusCode_EVSE_Ready})

            if charging_complete:
                break

        # 9. PowerDelivery STOP
        t = self._exchange(t + 0.050, DIN_POWER_DELIVERY_REQ, DIN_POWER_DELIVERY_RES,
            "PowerDelivery", {"ChargeProgress": "Stop", "ChargingComplete": True},
            {"ResponseCode": RC_OK})

        # 10. WeldingDetection
        for i in range(3):
            t = self._exchange(t + 0.200, DIN_WELDING_DETECT_REQ, DIN_WELDING_DETECT_RES,
                "WeldingDetection", {},
                {"ResponseCode": RC_OK, "EVSEPresentVoltage": max(0, int(10 - i * 4)),
                 "EVSEProcessing": EVSEProcessing_ONGOING if i < 2 else EVSEProcessing_FINISHED})

        # 11. SessionStop
        t = self._session_stop(t + 0.050)
        t = self._tcp_teardown(t + 0.010)
        return self.events

    def _session_stop(self, t, error=False):
        return self._exchange(t, DIN_SESSION_STOP_REQ, DIN_SESSION_STOP_RES,
            "SessionStop", {"ChargingSession": "Terminate" if not error else "Pause"},
            {"ResponseCode": RC_OK})

    def _exchange(self, t, req_id, res_id, name, req_fields, res_fields):
        """Generate a request/response pair."""
        req_fields["_session_id"] = self.session_id
        res_fields["_session_id"] = self.session_id

        # Request (EV → EVSE)
        req_body = _build_din_body(req_id, req_fields)
        req_v2g = build_v2gtp_header(V2GTP_PAYLOAD_EXI, len(req_body)) + req_body
        req_frame = self._tcp_data(self.ev_mac, self.evse_mac, self.ev_ip, self.evse_ip,
                                    self.ev_port, self.evse_port, req_v2g)
        self.events.append(DINEvent(t, "EV→EVSE", req_id, f"{name}.Req", req_frame,
            f"DIN {name} request", {k: v for k, v in req_fields.items() if not k.startswith("_")}))

        # Response (EVSE → EV)
        t += 0.015
        res_body = _build_din_body(res_id, res_fields)
        res_v2g = build_v2gtp_header(V2GTP_PAYLOAD_EXI, len(res_body)) + res_body
        res_frame = self._tcp_data(self.evse_mac, self.ev_mac, self.evse_ip, self.ev_ip,
                                    self.evse_port, self.ev_port, res_v2g)
        self.events.append(DINEvent(t, "EVSE→EV", res_id, f"{name}.Res", res_frame,
            f"DIN {name} response", {k: v for k, v in res_fields.items() if not k.startswith("_")}))
        return t

    def _tcp_data(self, src_mac, dst_mac, src_ip, dst_ip, src_port, dst_port, payload):
        frame = build_tcp_ip_ethernet(src_mac, dst_mac, src_ip, dst_ip,
                                       src_port, dst_port, self._seq, self._ack,
                                       TCP_PSH_ACK, payload, self._ip_id)
        self._seq += len(payload); self._ip_id += 1
        return frame

    def _tcp_handshake(self, t):
        frames = [
            (t, self.ev_mac, self.evse_mac, self.ev_ip, self.evse_ip, self.ev_port, self.evse_port, TCP_SYN, b""),
            (t+0.002, self.evse_mac, self.ev_mac, self.evse_ip, self.ev_ip, self.evse_port, self.ev_port, TCP_SYN_ACK, b""),
            (t+0.003, self.ev_mac, self.evse_mac, self.ev_ip, self.evse_ip, self.ev_port, self.evse_port, TCP_ACK, b""),
        ]
        for ts, sm, dm, si, di, sp, dp, flags, p in frames:
            f = build_tcp_ip_ethernet(sm, dm, si, di, sp, dp, self._seq, self._ack, flags, p, self._ip_id)
            self.events.append(DINEvent(ts, "TCP", 0, "TCP Handshake", f, "TCP SYN/SYN-ACK/ACK", {}))
            self._ip_id += 1
        self._seq += 1; self._ack += 1
        return t + 0.003

    def _tcp_teardown(self, t):
        f = build_tcp_ip_ethernet(self.ev_mac, self.evse_mac, self.ev_ip, self.evse_ip,
                                   self.ev_port, self.evse_port, self._seq, self._ack, TCP_FIN_ACK, b"", self._ip_id)
        self.events.append(DINEvent(t, "TCP", 0, "TCP FIN", f, "Connection teardown", {}))
        return t


def generate_din_dc_pcap(filepath: str, base_time: float = None, num_loops: int = 30,
                          error_at: str = None) -> Tuple[str, List[DINEvent]]:
    """Generate a DIN 70121 DC session pcap."""
    session = DIN70121Session(num_demand_loops=num_loops)
    events = session.generate_session(base_time, error_at=error_at)
    pcap = PcapWriter()
    for evt in events:
        pcap.add_frame(evt.frame, evt.timestamp)
    pcap.write(filepath)
    return filepath, events
