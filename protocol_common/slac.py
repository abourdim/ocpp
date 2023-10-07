#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
SLAC (Signal Level Attenuation Characterization) Simulation.
Generates real HomePlug AV MME frames for Wireshark capture.

Protocol flow (ISO 15118-3 / HomePlug GreenPHY):
  1. CM_SLAC_PARM.REQ/CNF — Parameter exchange
  2. CM_START_ATTEN_CHAR.IND — EVSE tells EV to start sounding
  3. CM_MNBC_SOUND.IND × N — EV sends N sound pulses
  4. CM_ATTEN_CHAR.IND — EVSE reports attenuation
  5. CM_ATTEN_CHAR.RSP — EV acknowledges
  6. CM_SLAC_MATCH.REQ/CNF — Link establishment (NMK/NID exchange)
"""

import struct
import os
import time
from dataclasses import dataclass, field
from typing import List, Tuple

from .frames import (
    build_homeplug_frame, random_mac, mac_to_str,
    BROADCAST_MAC, HOMEPLUG_MULTICAST,
    MME_CM_SLAC_PARM_REQ, MME_CM_SLAC_PARM_CNF,
    MME_CM_START_ATTEN_CHAR, MME_CM_ATTEN_CHAR_IND,
    MME_CM_MNBC_SOUND_IND, MME_CM_ATTEN_CHAR_RSP,
    MME_CM_SLAC_MATCH_REQ, MME_CM_SLAC_MATCH_CNF,
    MME_CM_SET_KEY_REQ, MME_CM_SET_KEY_CNF,
)
from .pcap_writer import PcapWriter


# ═══════════════════════════════════════
# SLAC Constants
# ═══════════════════════════════════════

APPLICATION_TYPE_EV = 0x00        # EV ↔ EVSE matching
SECURITY_TYPE_NONE = 0x00         # No security
NUM_SOUNDS = 10                    # Standard: 10 sounding pulses
TIMEOUT_SLAC_S = 0.6              # TT_EV_atten_results
RESP_TYPE_OTHER_GP = 0x01         # GreenPHY response
NUM_GROUPS = 58                   # Attenuation groups (HomePlug carrier groups)


@dataclass
class SLACEvent:
    """A recorded SLAC protocol event."""
    timestamp: float
    direction: str      # "EV→EVSE", "EVSE→EV", "EV→*" (broadcast)
    mme_type: int
    mme_name: str
    frame: bytes        # raw Ethernet frame
    description: str
    detail: dict = field(default_factory=dict)


class SLACSession:
    """Generate a complete SLAC handshake with real frames."""

    def __init__(self, ev_mac: bytes = None, evse_mac: bytes = None):
        self.ev_mac = ev_mac or random_mac(b"\x02\xEE\x01")
        self.evse_mac = evse_mac or random_mac(b"\x02\xBB\x01")
        self.run_id = os.urandom(8)
        self.nmk = os.urandom(16)      # Network Membership Key
        self.nid = os.urandom(7)        # Network Identifier (54 bits → 7 bytes)
        self.events: List[SLACEvent] = []
        self.sound_atten: List[List[int]] = []  # per-sound attenuation

    def generate_full_handshake(self, base_time: float = None) -> List[SLACEvent]:
        """Generate all SLAC frames for a complete handshake."""
        t = base_time or time.time()
        self.events = []

        # Phase 1: Parameter Exchange
        t = self._slac_parm_req(t)
        t = self._slac_parm_cnf(t + 0.005)

        # Phase 2: Sounding
        t = self._start_atten_char(t + 0.010)

        for i in range(NUM_SOUNDS):
            t = self._mnbc_sound(t + 0.050, sound_idx=i)

        # Phase 3: Attenuation Report
        t = self._atten_char_ind(t + 0.100)
        t = self._atten_char_rsp(t + 0.005)

        # Phase 4: Link Match
        t = self._slac_match_req(t + 0.010)
        t = self._slac_match_cnf(t + 0.005)

        # Phase 5: [#10] Key Setup — both sides configure NMK
        t = self._set_key_req(t + 0.020, "EV")
        t = self._set_key_cnf(t + 0.005, "EV")
        t = self._set_key_req(t + 0.010, "EVSE")
        t = self._set_key_cnf(t + 0.005, "EVSE")

        return self.events

    # ── Phase 1: Parameter Exchange ──

    def _slac_parm_req(self, t: float) -> float:
        """CM_SLAC_PARM.REQ — EV broadcasts: 'I want to charge, here's my RunID'"""
        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += self.run_id                    # 8 bytes RunID
        payload += b"\x00" * 17                   # cipher field (unused)

        frame = build_homeplug_frame(
            BROADCAST_MAC, self.ev_mac,
            MME_CM_SLAC_PARM_REQ, payload
        )
        self.events.append(SLACEvent(
            t, "EV→*", MME_CM_SLAC_PARM_REQ, "CM_SLAC_PARM.REQ", frame,
            "EV broadcasts: requesting SLAC parameters",
            {"runId": self.run_id.hex(), "appType": "EV_EVSE_matching"}
        ))
        return t

    def _slac_parm_cnf(self, t: float) -> float:
        """CM_SLAC_PARM.CNF — EVSE responds with matching parameters."""
        payload = b"\x00" * 6                     # M-SOUND_TARGET (broadcast)
        payload += struct.pack("B", NUM_SOUNDS)    # NUM_SOUNDS
        payload += struct.pack("B", 6)             # TIME_OUT (in 100ms units)
        payload += struct.pack("B", RESP_TYPE_OTHER_GP)
        payload += self.ev_mac                     # FORWARDING_STA
        payload += struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += self.run_id

        frame = build_homeplug_frame(
            self.ev_mac, self.evse_mac,
            MME_CM_SLAC_PARM_CNF, payload
        )
        self.events.append(SLACEvent(
            t, "EVSE→EV", MME_CM_SLAC_PARM_CNF, "CM_SLAC_PARM.CNF", frame,
            f"EVSE responds: {NUM_SOUNDS} sounds requested, 600ms timeout",
            {"numSounds": NUM_SOUNDS, "timeoutMs": 600}
        ))
        return t

    # ── Phase 2: Sounding ──

    def _start_atten_char(self, t: float) -> float:
        """CM_START_ATTEN_CHAR.IND — EVSE tells EV to begin sounding."""
        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += struct.pack("B", NUM_SOUNDS)
        payload += struct.pack("B", 6)             # TIME_OUT
        payload += struct.pack("B", RESP_TYPE_OTHER_GP)
        payload += self.ev_mac                     # FORWARDING_STA
        payload += self.run_id

        frame = build_homeplug_frame(
            self.ev_mac, self.evse_mac,
            MME_CM_START_ATTEN_CHAR, payload
        )
        self.events.append(SLACEvent(
            t, "EVSE→EV", MME_CM_START_ATTEN_CHAR, "CM_START_ATTEN_CHAR.IND", frame,
            "EVSE signals: begin sending MNBC sounds",
            {}
        ))
        return t

    def _mnbc_sound(self, t: float, sound_idx: int) -> float:
        """CM_MNBC_SOUND.IND — EV sends one sounding pulse."""
        # Generate realistic attenuation values (lower = closer/better match)
        atten = [max(0, min(63, int(15 + (i % 7) * 2 + (sound_idx * 0.3))))
                 for i in range(NUM_GROUPS)]
        self.sound_atten.append(atten)

        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += self.ev_mac                     # sender ID
        payload += struct.pack("B", sound_idx)     # cnt (remaining)
        payload += self.run_id
        payload += b"\x00" * 8                     # rsvd
        payload += os.urandom(16)                  # random filler (sound payload)

        frame = build_homeplug_frame(
            BROADCAST_MAC, self.ev_mac,
            MME_CM_MNBC_SOUND_IND, payload
        )
        self.events.append(SLACEvent(
            t, "EV→*", MME_CM_MNBC_SOUND_IND, "CM_MNBC_SOUND.IND", frame,
            f"Sound pulse {sound_idx+1}/{NUM_SOUNDS} — EVSE measures attenuation",
            {"soundIndex": sound_idx, "avgAtten": sum(atten) // len(atten)}
        ))
        return t

    # ── Phase 3: Attenuation Report ──

    def _atten_char_ind(self, t: float) -> float:
        """CM_ATTEN_CHAR.IND — EVSE reports averaged attenuation to EV."""
        # Average attenuation across all sounds
        if self.sound_atten:
            avg = [sum(s[i] for s in self.sound_atten) // len(self.sound_atten)
                   for i in range(NUM_GROUPS)]
        else:
            avg = [20] * NUM_GROUPS

        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += self.ev_mac                     # SOURCE_ADDRESS
        payload += self.run_id
        payload += self.evse_mac                   # SOURCE_ID
        payload += self.ev_mac                     # RESP_ID
        payload += struct.pack("B", len(self.sound_atten))  # NUM_SOUNDS
        payload += struct.pack("B", NUM_GROUPS)
        payload += bytes(avg)                      # attenuation profile

        frame = build_homeplug_frame(
            self.ev_mac, self.evse_mac,
            MME_CM_ATTEN_CHAR_IND, payload
        )
        overall_avg = sum(avg) // len(avg)
        self.events.append(SLACEvent(
            t, "EVSE→EV", MME_CM_ATTEN_CHAR_IND, "CM_ATTEN_CHAR.IND", frame,
            f"EVSE reports attenuation: avg={overall_avg} across {NUM_GROUPS} groups",
            {"avgAttenuation": overall_avg, "groups": NUM_GROUPS,
             "sounds": len(self.sound_atten)}
        ))
        return t

    def _atten_char_rsp(self, t: float) -> float:
        """CM_ATTEN_CHAR.RSP — EV acknowledges the attenuation report."""
        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += self.ev_mac
        payload += self.run_id
        payload += b"\x00"                         # result: success

        frame = build_homeplug_frame(
            self.evse_mac, self.ev_mac,
            MME_CM_ATTEN_CHAR_RSP, payload
        )
        self.events.append(SLACEvent(
            t, "EV→EVSE", MME_CM_ATTEN_CHAR_RSP, "CM_ATTEN_CHAR.RSP", frame,
            "EV acknowledges attenuation — match confirmed",
            {}
        ))
        return t

    # ── Phase 4: Link Match ──

    def _slac_match_req(self, t: float) -> float:
        """CM_SLAC_MATCH.REQ — EV requests to join EVSE's logical network."""
        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += struct.pack("H", 0)             # MVFLength
        payload += self.ev_mac                     # EV ID
        payload += self.ev_mac                     # EV MAC
        payload += self.evse_mac                   # EVSE ID
        payload += self.evse_mac                   # EVSE MAC
        payload += self.run_id
        payload += b"\x00" * 8                     # rsvd

        frame = build_homeplug_frame(
            self.evse_mac, self.ev_mac,
            MME_CM_SLAC_MATCH_REQ, payload
        )
        self.events.append(SLACEvent(
            t, "EV→EVSE", MME_CM_SLAC_MATCH_REQ, "CM_SLAC_MATCH.REQ", frame,
            "EV requests logical network join",
            {"evMac": mac_to_str(self.ev_mac), "evseMac": mac_to_str(self.evse_mac)}
        ))
        return t

    def _slac_match_cnf(self, t: float) -> float:
        """CM_SLAC_MATCH.CNF — EVSE grants network access with NMK + NID."""
        payload = struct.pack("BB", APPLICATION_TYPE_EV, SECURITY_TYPE_NONE)
        payload += struct.pack("H", 0)             # MVFLength
        payload += self.ev_mac                     # EV ID
        payload += self.ev_mac                     # EV MAC
        payload += self.evse_mac                   # EVSE ID
        payload += self.evse_mac                   # EVSE MAC
        payload += self.run_id
        payload += self.nid                        # 7-byte NID
        payload += b"\x00"                         # rsvd
        payload += self.nmk                        # 16-byte NMK

        frame = build_homeplug_frame(
            self.ev_mac, self.evse_mac,
            MME_CM_SLAC_MATCH_CNF, payload
        )
        self.events.append(SLACEvent(
            t, "EVSE→EV", MME_CM_SLAC_MATCH_CNF, "CM_SLAC_MATCH.CNF", frame,
            "EVSE grants NMK + NID — PLC link ESTABLISHED",
            {"nmk": self.nmk.hex(), "nid": self.nid.hex(),
             "status": "LINK_UP"}
        ))
        return t

    # ── Phase 5: [#10] Network Key Setup ──

    def _set_key_req(self, t: float, side: str) -> float:
        """CM_SET_KEY.REQ — Configure NMK on local PLC modem."""
        src = self.ev_mac if side == "EV" else self.evse_mac
        dst = src  # SET_KEY is sent to own local modem
        # Payload: KeyType(1)=NMK, MyNonce(4), YourNonce(4), PID(1), PRN(2), PMN(1), CCo(1), NID(7), NewEKS(1), NMK(16)
        payload = struct.pack("B", 0x01)  # KeyType = NMK
        payload += os.urandom(4)           # MyNonce
        payload += b"\x00" * 4             # YourNonce
        payload += struct.pack("B", 0x04)  # PID = HLE
        payload += struct.pack("!H", 0x01) # PRN
        payload += struct.pack("B", 0x00)  # PMN
        payload += struct.pack("B", 0x00)  # CCo capability
        payload += self.nid                 # 7-byte NID
        payload += struct.pack("B", 0x01)  # NewEKS = NMK
        payload += self.nmk                 # 16-byte NMK

        frame = build_homeplug_frame(dst, src, MME_CM_SET_KEY_REQ, payload)
        self.events.append(SLACEvent(
            t, f"{side}→modem", MME_CM_SET_KEY_REQ, "CM_SET_KEY.REQ", frame,
            f"{side} configures NMK on local PLC modem",
            {"side": side, "nmk": self.nmk.hex()[:16] + "..."}
        ))
        return t

    def _set_key_cnf(self, t: float, side: str) -> float:
        """CM_SET_KEY.CNF — Modem acknowledges NMK configuration."""
        src = self.ev_mac if side == "EV" else self.evse_mac
        # Payload: Result(1)=Success, MyNonce(4), YourNonce(4), PID(1), PRN(2), PMN(1), CCo(1)
        payload = struct.pack("B", 0x00)  # Result = Success
        payload += os.urandom(4)
        payload += os.urandom(4)
        payload += struct.pack("BHBB", 0x04, 0x01, 0x00, 0x00)

        frame = build_homeplug_frame(src, src, MME_CM_SET_KEY_CNF, payload)
        self.events.append(SLACEvent(
            t, f"modem→{side}", MME_CM_SET_KEY_CNF, "CM_SET_KEY.CNF", frame,
            f"{side} modem confirms NMK set — network key active",
            {"side": side, "result": "Success"}
        ))
        return t


def generate_slac_pcap(filepath: str, base_time: float = None) -> Tuple[str, List[SLACEvent]]:
    """Generate a SLAC pcap file with complete handshake."""
    session = SLACSession()
    events = session.generate_full_handshake(base_time)

    pcap = PcapWriter()
    for evt in events:
        pcap.add_frame(evt.frame, evt.timestamp)

    pcap.write(filepath)
    return filepath, events
