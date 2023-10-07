#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
V2GTP + ISO 15118-2 Session Simulation.
Generates real V2GTP framed messages with reference EXI payloads.

V2GTP (V2G Transfer Protocol): RFC-like framing over TCP
  - Version: 0x01, Inverse: 0xFE
  - Payload Type: 0x8001 (EXI-encoded V2G message)
  - Payload Length: 4 bytes

ISO 15118-2 Session: ~13 message pairs for DC charging
  - Each message has real EXI-like binary + XML equivalent for education
"""

import struct
import os
import time
import json
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

from .frames import (
    build_tcp_ip_ethernet, random_mac,
    TCP_SYN, TCP_SYN_ACK, TCP_ACK, TCP_PSH_ACK, TCP_FIN_ACK,
)
from .pcap_writer import PcapWriter


# ═══════════════════════════════════════
# V2GTP Constants
# ═══════════════════════════════════════

V2GTP_VERSION = 0x01
V2GTP_VERSION_INV = 0xFE
V2GTP_PAYLOAD_EXI = 0x8001       # EXI-encoded V2G message
V2GTP_PAYLOAD_SDP_REQ = 0x9000   # SDP request (Service Discovery Protocol)
V2GTP_PAYLOAD_SDP_RES = 0x9001   # SDP response

V2GTP_PORT = 15118               # Standard V2G TCP port


def build_v2gtp(payload_type: int, payload: bytes) -> bytes:
    """Build a V2GTP header + payload."""
    return struct.pack("!BBHI",
        V2GTP_VERSION,
        V2GTP_VERSION_INV,
        payload_type,
        len(payload)
    ) + payload


# ═══════════════════════════════════════
# Reference EXI Payloads
# ═══════════════════════════════════════
# These are realistic EXI-like binary blobs.
# Real EXI requires schema compilation; these are educational references
# with correct structure markers. Wireshark's V2G dissector may partially
# decode them depending on version.

def _exi_stub(msg_name: str, fields: dict) -> bytes:
    """Generate a recognizable EXI-like payload with embedded metadata."""
    # Start with a V2G namespace indicator
    header = b"\x80"  # EXI header: final=1, no options
    # Encode message name as length-prefixed for identification
    name_bytes = msg_name.encode("utf-8")
    body = struct.pack("!B", len(name_bytes)) + name_bytes
    # Encode key fields as simple TLV
    for key, val in fields.items():
        k = key.encode("utf-8")[:32]
        if isinstance(val, int):
            v = struct.pack("!I", val)
        elif isinstance(val, str):
            v = val.encode("utf-8")[:64]
        elif isinstance(val, bytes):
            v = val[:64]
        else:
            v = str(val).encode("utf-8")[:64]
        body += struct.pack("!BB", len(k), len(v)) + k + v
    return header + body


# ═══════════════════════════════════════
# ISO 15118-2 Message Definitions
# ═══════════════════════════════════════

@dataclass
class V2GMessage:
    """A single V2G message with both binary (EXI) and human-readable form."""
    name: str
    direction: str          # "EVCC→SECC" or "SECC→EVCC"
    exi_payload: bytes      # EXI-encoded (or reference stub)
    v2gtp_frame: bytes      # V2GTP-wrapped
    xml_equivalent: str     # Human-readable XML (educational)
    description: str
    fields: dict = field(default_factory=dict)


@dataclass
class V2GEvent:
    """Protocol event with full frame data."""
    timestamp: float
    direction: str
    msg_name: str
    description: str
    tcp_frame: bytes       # Full Ethernet/IP/TCP frame
    v2gtp_payload: bytes   # V2GTP data only
    xml_equivalent: str
    fields: dict = field(default_factory=dict)


class ISO15118Session:
    """Generate a complete ISO 15118-2 V2G session."""

    def __init__(self, ev_mac: bytes = None, evse_mac: bytes = None,
                 session_type: str = "DC", pnc: bool = False,
                 num_demand_loops: int = 3, error_at: str = None):
        self.ev_mac = ev_mac or random_mac(b"\x02\xEE\x01")
        self.evse_mac = evse_mac or random_mac(b"\x02\xBB\x01")
        self.ev_ip = "192.168.56.2"
        self.evse_ip = "192.168.56.1"
        self.ev_ipv6 = "fe80::2ee:1ff:fe00:1"
        self.evse_ipv6 = "fe80::2bb:1ff:fe00:1"
        self.session_type = session_type  # "AC" or "DC"
        self.pnc = pnc                   # Plug & Charge
        self.session_id = os.urandom(8).hex().upper()[:16]
        self.evse_id = "FR*A23*E45B*6"
        self.events: List[V2GEvent] = []
        self._seq_ev = 1000
        self._seq_evse = 2000
        self._ip_id = 100
        self.num_demand_loops = num_demand_loops  # [#9]
        self.error_at = error_at  # [#8] None, 'cable_check', 'current_demand', 'authorization'

    def generate_full_session(self, base_time: float = None) -> List[V2GEvent]:
        """Generate all messages for a complete V2G session."""
        t = base_time or time.time()
        self.events = []

        # [#5] SDP Discovery (UDP multicast)
        t = self._sdp_discovery(t)

        # [#7] TLS handshake for PnC
        if self.pnc:
            t = self._tls_handshake(t + 0.01)

        # TCP 3-way handshake
        t = self._tcp_handshake(t + 0.01 if not self.pnc else t + 0.05)

        # V2G Session Messages
        t = self._supported_app_protocol(t + 0.01)
        t = self._session_setup(t + 0.05)
        t = self._service_discovery(t + 0.05)
        t = self._payment_service_selection(t + 0.05)

        if self.pnc:
            t = self._payment_details(t + 0.1)

        # [#8] Authorization error
        if self.error_at == "authorization":
            t = self._authorization(t + 0.1, failed=True)
            t = self._session_stop(t + 0.1)
            t = self._tcp_teardown(t + 0.05)
            return self.events

        t = self._authorization(t + 0.1)
        t = self._charge_parameter_discovery(t + 0.1)

        if self.session_type == "DC":
            # [#8] Cable check error
            if self.error_at == "cable_check":
                t = self._cable_check(t + 0.2, failed=True)
                t = self._session_stop(t + 0.1)
                t = self._tcp_teardown(t + 0.05)
                return self.events
            t = self._cable_check(t + 0.2)
            t = self._pre_charge(t + 0.3)

        t = self._power_delivery_start(t + 0.1)

        # [#9] Extended charging loop
        if self.session_type == "DC":
            soc = 20
            for i in range(self.num_demand_loops):
                # DC taper curve
                if soc < 50: pf = 1.0
                elif soc < 80: pf = 1.0 - 0.5 * ((soc - 50) / 30)
                else: pf = max(0.1, 0.5 - 0.3 * ((soc - 80) / 20))
                soc = min(100, soc + (60 / self.num_demand_loops) * pf)
                # [#8] Mid-charge error
                if self.error_at == "current_demand" and i == self.num_demand_loops // 2:
                    t = self._current_demand(t + 0.25, soc=int(soc), evse_shutdown=True)
                    break
                t = self._current_demand(t + 0.25, soc=int(soc))
        else:
            for i in range(self.num_demand_loops):
                t = self._charging_status(t + 1.0, energy=i*2.5)

        t = self._power_delivery_stop(t + 0.1)

        if self.session_type == "DC":
            t = self._welding_detection(t + 0.2)

        t = self._session_stop(t + 0.1)

        # TCP teardown
        t = self._tcp_teardown(t + 0.05)

        return self.events

    # ── [#5] SDP Discovery ──

    def _sdp_discovery(self, t: float) -> float:
        """SECC Discovery Protocol — EV finds EVSE on network via UDP multicast."""
        from .frames import (build_udp_ipv6_ethernet, build_sdp_request, build_sdp_response,
                              SDP_PORT, ipv6_to_bytes)

        # SDP Request (EV → multicast)
        sdp_req = build_sdp_request(security=0x00 if not self.pnc else 0x10, transport=0x00)
        mcast_mac = b"\x33\x33\x00\x00\x00\x01"  # IPv6 multicast MAC
        frame_req = build_udp_ipv6_ethernet(
            self.ev_mac, mcast_mac,
            self.ev_ipv6, "ff02::1",
            49152, SDP_PORT, sdp_req)
        self.events.append(V2GEvent(t, "EVCC→*", "SDP Request",
            "EV broadcasts SECC Discovery on ff02::1:15118",
            frame_req, sdp_req, "",
            {"security": "TLS" if self.pnc else "None", "transport": "TCP"}))

        # SDP Response (EVSE → EV)
        t += 0.020
        sdp_res = build_sdp_response(self.evse_ipv6, SDP_PORT,
                                      security=0x00 if not self.pnc else 0x10)
        frame_res = build_udp_ipv6_ethernet(
            self.evse_mac, self.ev_mac,
            self.evse_ipv6, self.ev_ipv6,
            SDP_PORT, 49152, sdp_res)
        self.events.append(V2GEvent(t, "SECC→EVCC", "SDP Response",
            f"EVSE responds: connect to [{self.evse_ipv6}]:{SDP_PORT}",
            frame_res, sdp_res, "",
            {"seccAddr": self.evse_ipv6, "seccPort": SDP_PORT}))
        return t

    # ── [#7] TLS Handshake ──

    def _tls_handshake(self, t: float) -> float:
        """Simplified TLS 1.2 handshake for Plug & Charge."""
        from .frames import build_tls_client_hello, build_tls_server_hello

        # ClientHello
        ch = build_tls_client_hello()
        frame_ch = build_tcp_ip_ethernet(
            self.ev_mac, self.evse_mac, self.ev_ip, self.evse_ip,
            49152, V2GTP_PORT, self._seq_ev, self._seq_evse,
            TCP_PSH_ACK, ch, self._next_ip_id())
        self._seq_ev += len(ch)
        self.events.append(V2GEvent(t, "EVCC→SECC", "TLS ClientHello",
            "EV initiates TLS 1.2 with ECDHE-ECDSA-AES128-GCM-SHA256",
            frame_ch, ch, "", {"version": "TLS 1.2", "cipher": "ECDHE_ECDSA_AES_128_GCM_SHA256"}))

        # ServerHello
        t += 0.010
        sh = build_tls_server_hello()
        frame_sh = build_tcp_ip_ethernet(
            self.evse_mac, self.ev_mac, self.evse_ip, self.ev_ip,
            V2GTP_PORT, 49152, self._seq_evse, self._seq_ev,
            TCP_PSH_ACK, sh, self._next_ip_id())
        self._seq_evse += len(sh)
        self.events.append(V2GEvent(t, "SECC→EVCC", "TLS ServerHello",
            "EVSE responds with certificate chain — TLS tunnel established",
            frame_sh, sh, "", {"version": "TLS 1.2", "cipher": "ECDHE_ECDSA_AES_128_GCM_SHA256"}))
        return t

    # ── TCP Handshake ──

    def _tcp_handshake(self, t: float) -> float:
        """Standard TCP 3-way handshake."""
        # SYN
        frame = build_tcp_ip_ethernet(
            self.ev_mac, self.evse_mac,
            self.ev_ip, self.evse_ip,
            49152, V2GTP_PORT,
            self._seq_ev, 0, TCP_SYN,
            ip_id=self._next_ip_id()
        )
        self.events.append(V2GEvent(t, "EVCC→SECC", "TCP SYN",
            "TCP connection initiation to port 15118",
            frame, b"", "", {"srcPort": 49152, "dstPort": V2GTP_PORT}))

        # SYN-ACK
        t += 0.001
        frame = build_tcp_ip_ethernet(
            self.evse_mac, self.ev_mac,
            self.evse_ip, self.ev_ip,
            V2GTP_PORT, 49152,
            self._seq_evse, self._seq_ev + 1, TCP_SYN_ACK,
            ip_id=self._next_ip_id()
        )
        self.events.append(V2GEvent(t, "SECC→EVCC", "TCP SYN-ACK",
            "SECC accepts connection",
            frame, b"", "", {}))

        # ACK
        t += 0.001
        self._seq_ev += 1
        self._seq_evse += 1
        frame = build_tcp_ip_ethernet(
            self.ev_mac, self.evse_mac,
            self.ev_ip, self.evse_ip,
            49152, V2GTP_PORT,
            self._seq_ev, self._seq_evse, TCP_ACK,
            ip_id=self._next_ip_id()
        )
        self.events.append(V2GEvent(t, "EVCC→SECC", "TCP ACK",
            "Connection established — V2G session can begin",
            frame, b"", "", {}))

        return t

    # ── V2G Messages ──

    def _v2g_exchange(self, t: float, req_name: str, res_name: str,
                       req_fields: dict, res_fields: dict,
                       req_xml: str, res_xml: str,
                       req_desc: str, res_desc: str,
                       delay: float = 0.02) -> float:
        """Generate a V2G request-response pair with full TCP framing."""

        # Request: EVCC → SECC
        req_exi = _exi_stub(req_name, req_fields)
        req_v2gtp = build_v2gtp(V2GTP_PAYLOAD_EXI, req_exi)
        req_frame = build_tcp_ip_ethernet(
            self.ev_mac, self.evse_mac,
            self.ev_ip, self.evse_ip,
            49152, V2GTP_PORT,
            self._seq_ev, self._seq_evse, TCP_PSH_ACK,
            payload=req_v2gtp,
            ip_id=self._next_ip_id()
        )
        self._seq_ev += len(req_v2gtp)
        self.events.append(V2GEvent(
            t, "EVCC→SECC", req_name, req_desc,
            req_frame, req_v2gtp, req_xml, req_fields
        ))

        # Response: SECC → EVCC
        t += delay
        res_exi = _exi_stub(res_name, res_fields)
        res_v2gtp = build_v2gtp(V2GTP_PAYLOAD_EXI, res_exi)
        res_frame = build_tcp_ip_ethernet(
            self.evse_mac, self.ev_mac,
            self.evse_ip, self.ev_ip,
            V2GTP_PORT, 49152,
            self._seq_evse, self._seq_ev, TCP_PSH_ACK,
            payload=res_v2gtp,
            ip_id=self._next_ip_id()
        )
        self._seq_evse += len(res_v2gtp)
        self.events.append(V2GEvent(
            t, "SECC→EVCC", res_name, res_desc,
            res_frame, res_v2gtp, res_xml, res_fields
        ))
        return t

    def _supported_app_protocol(self, t: float) -> float:
        return self._v2g_exchange(t,
            "supportedAppProtocolReq", "supportedAppProtocolRes",
            {"ProtocolNamespace": "urn:iso:15118:2:2013:MsgDef",
             "VersionMajor": 2, "VersionMinor": 0, "SchemaID": 1, "Priority": 1},
            {"ResponseCode": "OK_SuccessfulNegotiation", "SchemaID": 1},
            '<supportedAppProtocolReq>\n'
            '  <AppProtocol>\n'
            '    <ProtocolNamespace>urn:iso:15118:2:2013:MsgDef</ProtocolNamespace>\n'
            '    <VersionNumberMajor>2</VersionNumberMajor>\n'
            '    <VersionNumberMinor>0</VersionNumberMinor>\n'
            '    <SchemaID>1</SchemaID>\n'
            '    <Priority>1</Priority>\n'
            '  </AppProtocol>\n'
            '</supportedAppProtocolReq>',
            '<supportedAppProtocolRes>\n'
            '  <ResponseCode>OK_SuccessfulNegotiation</ResponseCode>\n'
            '  <SchemaID>1</SchemaID>\n'
            '</supportedAppProtocolRes>',
            "EV proposes ISO 15118-2 protocol version",
            "EVSE accepts protocol version"
        )

    def _session_setup(self, t: float) -> float:
        return self._v2g_exchange(t,
            "SessionSetupReq", "SessionSetupRes",
            {"EVCCID": self.ev_mac.hex()},
            {"ResponseCode": "OK_NewSessionEstablished",
             "EVSEID": self.evse_id, "SessionID": self.session_id},
            f'<SessionSetupReq>\n  <EVCCID>{self.ev_mac.hex()}</EVCCID>\n</SessionSetupReq>',
            f'<SessionSetupRes>\n  <ResponseCode>OK_NewSessionEstablished</ResponseCode>\n'
            f'  <EVSEID>{self.evse_id}</EVSEID>\n'
            f'  <EVSETimeStamp>2026-02-22T17:30:00Z</EVSETimeStamp>\n'
            f'</SessionSetupRes>',
            "EV identifies itself, requests new session",
            f"EVSE assigns session ID, provides EVSE ID: {self.evse_id}"
        )

    def _service_discovery(self, t: float) -> float:
        svc = "DC_extended" if self.session_type == "DC" else "AC"
        return self._v2g_exchange(t,
            "ServiceDiscoveryReq", "ServiceDiscoveryRes",
            {"ServiceScope": "all"},
            {"ResponseCode": "OK",
             "ChargeService": svc,
             "ServiceID_Charge": 1,
             "ServiceID_Internet": 2 if self.pnc else 0,
             "PaymentOptionList": "Contract" if self.pnc else "ExternalPayment"},
            '<ServiceDiscoveryReq>\n  <ServiceScope>*</ServiceScope>\n</ServiceDiscoveryReq>',
            f'<ServiceDiscoveryRes>\n'
            f'  <ResponseCode>OK</ResponseCode>\n'
            f'  <PaymentOptionList>\n'
            f'    <PaymentOption>{"Contract" if self.pnc else "ExternalPayment"}</PaymentOption>\n'
            f'  </PaymentOptionList>\n'
            f'  <ChargeService>\n'
            f'    <ServiceID>1</ServiceID>\n'
            f'    <ServiceName>ChargeService</ServiceName>\n'
            f'    <ServiceCategory>EVCharging</ServiceCategory>\n'
            f'    <EnergyTransferMode>{svc}</EnergyTransferMode>\n'
            f'  </ChargeService>\n'
            f'</ServiceDiscoveryRes>',
            "EV asks: what services are available?",
            f"EVSE offers: {svc} charging" + (", Contract payment (PnC)" if self.pnc else ", External payment")
        )

    def _payment_service_selection(self, t: float) -> float:
        payment = "Contract" if self.pnc else "ExternalPayment"
        return self._v2g_exchange(t,
            "PaymentServiceSelectionReq", "PaymentServiceSelectionRes",
            {"SelectedPaymentOption": payment, "SelectedServiceID": 1},
            {"ResponseCode": "OK"},
            f'<PaymentServiceSelectionReq>\n'
            f'  <SelectedPaymentOption>{payment}</SelectedPaymentOption>\n'
            f'  <SelectedServiceList><SelectedService><ServiceID>1</ServiceID></SelectedService></SelectedServiceList>\n'
            f'</PaymentServiceSelectionReq>',
            f'<PaymentServiceSelectionRes>\n  <ResponseCode>OK</ResponseCode>\n</PaymentServiceSelectionRes>',
            f"EV selects: {payment} + charge service",
            "EVSE confirms selection"
        )

    def _payment_details(self, t: float) -> float:
        """Plug & Charge: EV sends certificate chain for contract authentication."""
        return self._v2g_exchange(t,
            "PaymentDetailsReq", "PaymentDetailsRes",
            {"eMAID": "FRAE12345678901", "ContractCertChain": "X509(3 certs)"},
            {"ResponseCode": "OK", "GenChallenge": os.urandom(16).hex()},
            '<PaymentDetailsReq>\n'
            '  <eMAID>FRAE12345678901</eMAID>\n'
            '  <ContractSignatureCertChain>\n'
            '    <Certificate>MIIBxz...leaf</Certificate>\n'
            '    <SubCertificates>\n'
            '      <Certificate>MIICyz...sub-CA1</Certificate>\n'
            '      <Certificate>MIIDzz...sub-CA2</Certificate>\n'
            '    </SubCertificates>\n'
            '  </ContractSignatureCertChain>\n'
            '</PaymentDetailsReq>',
            '<PaymentDetailsRes>\n'
            '  <ResponseCode>OK</ResponseCode>\n'
            '  <GenChallenge>A1B2C3D4...</GenChallenge>\n'
            '  <EVSETimeStamp>2026-02-22T17:30:00Z</EVSETimeStamp>\n'
            '</PaymentDetailsRes>',
            "EV sends contract certificate chain (Plug & Charge)",
            "EVSE validates chain, returns challenge for signature"
        )

    def _authorization(self, t: float, failed: bool = False) -> float:
        if self.pnc:
            req_fields = {"GenChallenge_Signed": "ECDSA_SHA256(...)", "eMAID": "FRAE12345678901"}
            desc_req = "EV signs challenge with contract private key (Plug & Charge)"
        else:
            req_fields = {"AuthorizationMode": "EIM"}
            desc_req = "EV requests authorization (RFID already presented at EVSE)"
        res_code = "FAILED" if failed else "OK"
        res_desc = "EVSE REJECTS authorization — invalid contract/RFID" if failed else "EVSE confirms: authorized ✓ → SECC sends OCPP Authorize.req to CSMS"
        return self._v2g_exchange(t,
            "AuthorizationReq", "AuthorizationRes",
            req_fields,
            {"ResponseCode": res_code, "EVSEProcessing": "Finished"},
            '<AuthorizationReq>'
            + ('\n  <GenChallenge>signed_blob</GenChallenge>' if self.pnc else '')
            + '\n</AuthorizationReq>',
            f'<AuthorizationRes>\n'
            f'  <ResponseCode>{res_code}</ResponseCode>\n'
            f'  <EVSEProcessing>Finished</EVSEProcessing>\n'
            f'</AuthorizationRes>',
            desc_req, res_desc
        )

    def _charge_parameter_discovery(self, t: float) -> float:
        if self.session_type == "DC":
            req_f = {"EVMaxVoltage": 400, "EVMaxCurrent": 300,
                     "EVEnergyCapacity": 75, "EVSOC": 20,
                     "DepartureTime": 3600, "EnergyAmount": 50}
            res_f = {"ResponseCode": "OK", "EVSEProcessing": "Finished",
                     "EVSEMaxVoltage": 500, "EVSEMaxCurrent": 500,
                     "EVSEMaxPower": 150000, "EVSEMinVoltage": 150,
                     "EVSEMinCurrent": 0, "EVSEPeakCurrentRipple": 2}
            req_xml = ('<ChargeParameterDiscoveryReq>\n'
                      '  <RequestedEnergyTransferMode>DC_extended</RequestedEnergyTransferMode>\n'
                      '  <DC_EVChargeParameter>\n'
                      '    <EVMaximumVoltageLimit>400V</EVMaximumVoltageLimit>\n'
                      '    <EVMaximumCurrentLimit>300A</EVMaximumCurrentLimit>\n'
                      '    <EVEnergyCapacity>75kWh</EVEnergyCapacity>\n'
                      '    <EVRESSSOC>20%</EVRESSSOC>\n'
                      '    <DepartureTime>3600s</DepartureTime>\n'
                      '  </DC_EVChargeParameter>\n'
                      '</ChargeParameterDiscoveryReq>')
            res_xml = ('<ChargeParameterDiscoveryRes>\n'
                      '  <ResponseCode>OK</ResponseCode>\n'
                      '  <EVSEProcessing>Finished</EVSEProcessing>\n'
                      '  <DC_EVSEChargeParameter>\n'
                      '    <EVSEMaximumVoltageLimit>500V</EVSEMaximumVoltageLimit>\n'
                      '    <EVSEMaximumCurrentLimit>500A</EVSEMaximumCurrentLimit>\n'
                      '    <EVSEMaximumPowerLimit>150kW</EVSEMaximumPowerLimit>\n'
                      '    <EVSEMinimumVoltageLimit>150V</EVSEMinimumVoltageLimit>\n'
                      '    <EVSEPeakCurrentRipple>2A</EVSEPeakCurrentRipple>\n'
                      '  </DC_EVSEChargeParameter>\n'
                      '  <SAScheduleList>...</SAScheduleList>\n'
                      '</ChargeParameterDiscoveryRes>')
        else:
            req_f = {"EnergyTransferMode": "AC_single_phase", "EAmount": 50,
                     "EVMaxVoltage": 230, "EVMaxCurrent": 32}
            res_f = {"ResponseCode": "OK", "EVSEProcessing": "Finished",
                     "EVSENominalVoltage": 230, "EVSEMaxCurrent": 32}
            req_xml = '<ChargeParameterDiscoveryReq>AC parameters</ChargeParameterDiscoveryReq>'
            res_xml = '<ChargeParameterDiscoveryRes>AC EVSE parameters</ChargeParameterDiscoveryRes>'

        return self._v2g_exchange(t,
            "ChargeParameterDiscoveryReq", "ChargeParameterDiscoveryRes",
            req_f, res_f, req_xml, res_xml,
            "EV sends: max V/I, battery capacity, SoC, departure time",
            "EVSE sends: max V/I/P limits, schedule → SECC sends OCPP StartTransaction"
        )

    def _cable_check(self, t: float, failed: bool = False) -> float:
        if failed:
            return self._v2g_exchange(t,
                "CableCheckReq", "CableCheckRes",
                {"EVReady": True},
                {"ResponseCode": "FAILED", "EVSEProcessing": "Finished",
                 "IsolationStatus": "Fault"},
                '<CableCheckReq>\n  <DC_EVStatus><EVReady>true</EVReady></DC_EVStatus>\n</CableCheckReq>',
                '<CableCheckRes>\n  <ResponseCode>FAILED</ResponseCode>\n'
                '  <EVSEProcessing>Finished</EVSEProcessing>\n'
                '  <DC_EVSEStatus><IsolationStatus>Fault</IsolationStatus></DC_EVSEStatus>\n'
                '</CableCheckRes>',
                "EV ready — EVSE performs DC cable isolation test",
                "ISOLATION FAULT — cable unsafe, session terminated ✗"
            )
        return self._v2g_exchange(t,
            "CableCheckReq", "CableCheckRes",
            {"EVReady": True},
            {"ResponseCode": "OK", "EVSEProcessing": "Finished",
             "IsolationStatus": "Valid"},
            '<CableCheckReq>\n  <DC_EVStatus><EVReady>true</EVReady></DC_EVStatus>\n</CableCheckReq>',
            '<CableCheckRes>\n  <ResponseCode>OK</ResponseCode>\n'
            '  <EVSEProcessing>Finished</EVSEProcessing>\n'
            '  <DC_EVSEStatus><IsolationStatus>Valid</IsolationStatus></DC_EVSEStatus>\n'
            '</CableCheckRes>',
            "EV ready — EVSE performs DC cable isolation test",
            "Isolation OK — cable safe, no ground fault"
        )

    def _pre_charge(self, t: float) -> float:
        return self._v2g_exchange(t,
            "PreChargeReq", "PreChargeRes",
            {"EVTargetVoltage": 360, "EVTargetCurrent": 2},
            {"ResponseCode": "OK", "EVSEPresentVoltage": 358,
             "EVSEPresentCurrent": 1},
            '<PreChargeReq>\n'
            '  <DC_EVStatus><EVReady>true</EVReady><EVRESSSOC>20</EVRESSSOC></DC_EVStatus>\n'
            '  <EVTargetVoltage>360V</EVTargetVoltage>\n'
            '  <EVTargetCurrent>2A</EVTargetCurrent>\n'
            '</PreChargeReq>',
            '<PreChargeRes>\n'
            '  <ResponseCode>OK</ResponseCode>\n'
            '  <EVSEPresentVoltage>358V</EVSEPresentVoltage>\n'
            '  <EVSEPresentCurrent>1A</EVSEPresentCurrent>\n'
            '</PreChargeRes>',
            "EV requests voltage ramp to 360V (match battery voltage before closing contactor)",
            "EVSE ramping: 358V present — within 20V of target ✓"
        )

    def _power_delivery_start(self, t: float) -> float:
        return self._v2g_exchange(t,
            "PowerDeliveryReq", "PowerDeliveryRes",
            {"ChargeProgress": "Start", "SAScheduleTupleID": 1},
            {"ResponseCode": "OK", "ContactorStatus": "Closed"},
            '<PowerDeliveryReq>\n'
            '  <ChargeProgress>Start</ChargeProgress>\n'
            '  <SAScheduleTupleID>1</SAScheduleTupleID>\n'
            '</PowerDeliveryReq>',
            '<PowerDeliveryRes>\n  <ResponseCode>OK</ResponseCode>\n'
            '  <DC_EVSEStatus><EVSEStatusCode>EVSE_Ready</EVSEStatusCode></DC_EVSEStatus>\n'
            '</PowerDeliveryRes>',
            "EV requests: START power delivery — close contactors",
            "EVSE contactors CLOSED — power is flowing ⚡"
        )

    def _current_demand(self, t: float, soc: int = 50, evse_shutdown: bool = False) -> float:
        # Power tapers with SoC
        if soc < 50:
            target_i, present_i = 300, 295
            power = 106
        elif soc < 80:
            target_i = max(50, 300 - (soc - 50) * 8)
            present_i = target_i - 3
            power = int(present_i * 0.36)
        else:
            target_i, present_i = 30, 28
            power = 10

        if evse_shutdown:
            return self._v2g_exchange(t,
                "CurrentDemandReq", "CurrentDemandRes",
                {"EVTargetVoltage": 360, "EVTargetCurrent": target_i, "EVSOC": soc},
                {"ResponseCode": "FAILED", "EVSEPresentVoltage": 358,
                 "EVSEPresentCurrent": 0, "EVSEStatusCode": "EVSE_Shutdown"},
                f'<CurrentDemandReq><EVTargetCurrent>{target_i}A</EVTargetCurrent><EVSOC>{soc}%</EVSOC></CurrentDemandReq>',
                f'<CurrentDemandRes>\n  <ResponseCode>FAILED</ResponseCode>\n'
                f'  <EVSEStatusCode>EVSE_Shutdown</EVSEStatusCode>\n'
                f'  <EVSEPresentCurrent>0A</EVSEPresentCurrent>\n'
                f'</CurrentDemandRes>',
                f"EV demands {target_i}A at SoC {soc}%",
                "⚠ EVSE EMERGENCY SHUTDOWN — current cut to 0A"
            )

        return self._v2g_exchange(t,
            "CurrentDemandReq", "CurrentDemandRes",
            {"EVTargetVoltage": 360, "EVTargetCurrent": target_i, "EVSOC": soc,
             "ChargingComplete": soc >= 95, "RemainingTimeFull": max(0, (95-soc)*60)},
            {"ResponseCode": "OK", "EVSEPresentVoltage": 358,
             "EVSEPresentCurrent": present_i, "EVSEMaxCurrent": 500,
             "EVSEPowerLimitReached": False, "MeterReading": soc * 750},
            f'<CurrentDemandReq>\n'
            f'  <EVTargetVoltage>360V</EVTargetVoltage>\n'
            f'  <EVTargetCurrent>{target_i}A</EVTargetCurrent>\n'
            f'  <EVRESSSOC>{soc}%</EVRESSSOC>\n'
            f'  <ChargingComplete>{"true" if soc >= 95 else "false"}</ChargingComplete>\n'
            f'</CurrentDemandReq>',
            f'<CurrentDemandRes>\n'
            f'  <ResponseCode>OK</ResponseCode>\n'
            f'  <EVSEPresentVoltage>358V</EVSEPresentVoltage>\n'
            f'  <EVSEPresentCurrent>{present_i}A</EVSEPresentCurrent>\n'
            f'  <EVSEMaximumCurrentLimit>500A</EVSEMaximumCurrentLimit>\n'
            f'  <MeterInfo><MeterReading>{soc*750}Wh</MeterReading></MeterInfo>\n'
            f'</CurrentDemandRes>',
            f"SoC={soc}% — EV requests {target_i}A @ 360V ({power}kW)",
            f"EVSE delivering {present_i}A @ 358V → SECC sends OCPP MeterValues"
        )

    def _charging_status(self, t: float, energy: float = 0) -> float:
        return self._v2g_exchange(t,
            "ChargingStatusReq", "ChargingStatusRes",
            {},
            {"ResponseCode": "OK", "EVSEID": self.evse_id,
             "MeterReading": int(energy * 1000), "ReceiptRequired": False},
            '<ChargingStatusReq/>',
            f'<ChargingStatusRes>\n'
            f'  <ResponseCode>OK</ResponseCode>\n'
            f'  <EVSEID>{self.evse_id}</EVSEID>\n'
            f'  <MeterInfo><MeterReading>{int(energy*1000)}Wh</MeterReading></MeterInfo>\n'
            f'</ChargingStatusRes>',
            "EV checks charging status (AC mode — periodic polling)",
            f"EVSE: charging OK, {energy:.1f} kWh delivered"
        )

    def _power_delivery_stop(self, t: float) -> float:
        return self._v2g_exchange(t,
            "PowerDeliveryReq", "PowerDeliveryRes",
            {"ChargeProgress": "Stop"},
            {"ResponseCode": "OK", "ContactorStatus": "Open"},
            '<PowerDeliveryReq>\n  <ChargeProgress>Stop</ChargeProgress>\n</PowerDeliveryReq>',
            '<PowerDeliveryRes>\n  <ResponseCode>OK</ResponseCode>\n'
            '  <DC_EVSEStatus><EVSEStatusCode>EVSE_Shutdown</EVSEStatusCode></DC_EVSEStatus>\n'
            '</PowerDeliveryRes>',
            "EV requests: STOP power delivery — open contactors",
            "EVSE contactors OPEN — power stopped → SECC sends OCPP StopTransaction"
        )

    def _welding_detection(self, t: float) -> float:
        return self._v2g_exchange(t,
            "WeldingDetectionReq", "WeldingDetectionRes",
            {"EVReady": True},
            {"ResponseCode": "OK", "EVSEPresentVoltage": 0},
            '<WeldingDetectionReq>\n  <DC_EVStatus><EVReady>true</EVReady></DC_EVStatus>\n</WeldingDetectionReq>',
            '<WeldingDetectionRes>\n'
            '  <ResponseCode>OK</ResponseCode>\n'
            '  <EVSEPresentVoltage>0V</EVSEPresentVoltage>\n'
            '</WeldingDetectionRes>',
            "EV checks: are contactors stuck (welded)?",
            "EVSE voltage = 0V — contactors confirmed OPEN ✓"
        )

    def _session_stop(self, t: float) -> float:
        return self._v2g_exchange(t,
            "SessionStopReq", "SessionStopRes",
            {"ChargingSession": "Terminate"},
            {"ResponseCode": "OK"},
            '<SessionStopReq>\n  <ChargingSession>Terminate</ChargingSession>\n</SessionStopReq>',
            '<SessionStopRes>\n  <ResponseCode>OK</ResponseCode>\n</SessionStopRes>',
            "EV requests session termination",
            "EVSE confirms — session ended cleanly"
        )

    def _tcp_teardown(self, t: float) -> float:
        """TCP FIN sequence."""
        frame = build_tcp_ip_ethernet(
            self.ev_mac, self.evse_mac,
            self.ev_ip, self.evse_ip,
            49152, V2GTP_PORT,
            self._seq_ev, self._seq_evse, TCP_FIN_ACK,
            ip_id=self._next_ip_id()
        )
        self.events.append(V2GEvent(t, "EVCC→SECC", "TCP FIN",
            "EV closes TCP connection", frame, b"", "", {}))

        t += 0.001
        frame = build_tcp_ip_ethernet(
            self.evse_mac, self.ev_mac,
            self.evse_ip, self.ev_ip,
            V2GTP_PORT, 49152,
            self._seq_evse, self._seq_ev + 1, TCP_FIN_ACK,
            ip_id=self._next_ip_id()
        )
        self.events.append(V2GEvent(t, "SECC→EVCC", "TCP FIN-ACK",
            "EVSE closes TCP connection — V2G session complete", frame, b"", "", {}))

        return t

    def _next_ip_id(self) -> int:
        self._ip_id += 1
        return self._ip_id


def generate_iso15118_pcap(filepath: str, session_type: str = "DC",
                            pnc: bool = False,
                            base_time: float = None,
                            num_demand_loops: int = 3,
                            error_at: str = None) -> Tuple[str, List[V2GEvent]]:
    """Generate an ISO 15118-2 session pcap file.
    error_at: None, 'authorization', 'cable_check', 'current_demand'"""
    session = ISO15118Session(session_type=session_type, pnc=pnc,
                               num_demand_loops=num_demand_loops, error_at=error_at)
    events = session.generate_full_session(base_time)

    pcap = PcapWriter()
    for evt in events:
        if evt.tcp_frame:
            pcap.add_frame(evt.tcp_frame, evt.timestamp)

    pcap.write(filepath)
    return filepath, events
