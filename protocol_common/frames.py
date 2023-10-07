#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
Frame Builder — Construct real Ethernet and IP/TCP frames.
Used by SLAC (HomePlug Ethernet) and ISO 15118 (TCP/IP).
"""

import struct
import os
from typing import Optional


# ═══════════════════════════════════════
# MAC Addresses
# ═══════════════════════════════════════

# HomePlug broadcast/multicast
BROADCAST_MAC = b"\xFF\xFF\xFF\xFF\xFF\xFF"
HOMEPLUG_MULTICAST = b"\x00\xB0\x52\x00\x00\x01"  # HomePlug AV standard

def random_mac(oui: bytes = b"\x02\x00\x00") -> bytes:
    """Generate a random locally-administered MAC with given OUI prefix."""
    return oui + os.urandom(3)

def mac_to_str(mac: bytes) -> str:
    return ":".join(f"{b:02X}" for b in mac)

def str_to_mac(s: str) -> bytes:
    return bytes(int(x, 16) for x in s.split(":"))


# ═══════════════════════════════════════
# EtherTypes
# ═══════════════════════════════════════

ETHERTYPE_HOMEPLUG_AV = 0x88E1
ETHERTYPE_IPV4 = 0x0800
ETHERTYPE_IPV6 = 0x86DD


# ═══════════════════════════════════════
# Ethernet Frame
# ═══════════════════════════════════════

def build_ethernet(dst: bytes, src: bytes, ethertype: int, payload: bytes) -> bytes:
    """Build a raw Ethernet II frame (no FCS — pcap doesn't include it)."""
    return dst + src + struct.pack("!H", ethertype) + payload


# ═══════════════════════════════════════
# HomePlug AV MME (Management Message Entry)
# ═══════════════════════════════════════

# MME Types (from HomePlug AV spec + Green PHY SLAC)
MME_CM_SLAC_PARM_REQ     = 0x6064
MME_CM_SLAC_PARM_CNF     = 0x6065
MME_CM_START_ATTEN_CHAR   = 0x6068
MME_CM_ATTEN_CHAR_IND     = 0x6069
MME_CM_MNBC_SOUND_IND     = 0x6076
MME_CM_ATTEN_CHAR_RSP     = 0x606E
MME_CM_VALIDATE_REQ       = 0x6078
MME_CM_VALIDATE_CNF       = 0x6079
MME_CM_SLAC_MATCH_REQ     = 0x607C
MME_CM_SLAC_MATCH_CNF     = 0x607D
MME_CM_SET_KEY_REQ        = 0x6008
MME_CM_SET_KEY_CNF        = 0x6009
MME_CM_AMP_MAP_REQ        = 0x601C
MME_CM_AMP_MAP_CNF        = 0x601D

# MME Version
MME_VERSION = 0x01

def build_mme_header(mme_type: int, fmi: int = 0x00) -> bytes:
    """
    HomePlug AV MME header:
      - Version (1 byte): 0x01
      - MMTYPE (2 bytes, LE): message type
      - FMI (2 bytes): Fragment Management Info (0 for unfragmented)
    """
    return struct.pack("<BHH", MME_VERSION, mme_type, fmi)

def build_homeplug_frame(dst: bytes, src: bytes, mme_type: int,
                          payload: bytes, fmi: int = 0) -> bytes:
    """Build a complete HomePlug AV Ethernet frame with MME."""
    mme = build_mme_header(mme_type, fmi) + payload
    return build_ethernet(dst, src, ETHERTYPE_HOMEPLUG_AV, mme)


# ═══════════════════════════════════════
# IP + TCP (for V2GTP over TCP)
# ═══════════════════════════════════════

def build_ipv4(src_ip: str, dst_ip: str, protocol: int, payload: bytes,
               identification: int = 0, ttl: int = 64) -> bytes:
    """Build an IPv4 header + payload (no options)."""
    src = bytes(int(x) for x in src_ip.split("."))
    dst = bytes(int(x) for x in dst_ip.split("."))
    total_len = 20 + len(payload)
    # Header without checksum
    hdr = struct.pack("!BBHHHBBH4s4s",
        0x45,              # version=4, IHL=5 (20 bytes)
        0x00,              # DSCP/ECN
        total_len,
        identification,
        0x4000,            # Don't Fragment
        ttl,
        protocol,
        0,                 # checksum placeholder
        src, dst
    )
    # Calculate checksum
    chksum = _ip_checksum(hdr)
    hdr = hdr[:10] + struct.pack("!H", chksum) + hdr[12:]
    return hdr + payload

def build_tcp(src_port: int, dst_port: int, seq: int, ack: int,
              flags: int, payload: bytes, window: int = 65535) -> bytes:
    """Build a TCP header + payload (no options for simplicity)."""
    data_offset = 5  # 20 bytes, no options
    offset_flags = (data_offset << 12) | flags
    hdr = struct.pack("!HHIIHHH",
        src_port, dst_port,
        seq, ack,
        offset_flags,
        window,
        0   # checksum placeholder (would need pseudo-header for real calc)
    )
    # Urgent pointer
    hdr += struct.pack("!H", 0)
    return hdr + payload

# TCP flags
TCP_SYN = 0x002
TCP_ACK = 0x010
TCP_PSH = 0x008
TCP_FIN = 0x001
TCP_SYN_ACK = TCP_SYN | TCP_ACK
TCP_PSH_ACK = TCP_PSH | TCP_ACK
TCP_FIN_ACK = TCP_FIN | TCP_ACK

def build_tcp_ip_ethernet(src_mac: bytes, dst_mac: bytes,
                          src_ip: str, dst_ip: str,
                          src_port: int, dst_port: int,
                          seq: int, ack: int, flags: int,
                          payload: bytes = b"",
                          ip_id: int = 0) -> bytes:
    """Build a complete Ethernet/IPv4/TCP frame."""
    tcp = build_tcp(src_port, dst_port, seq, ack, flags, payload)
    ip = build_ipv4(src_ip, dst_ip, 6, tcp, identification=ip_id)  # 6 = TCP
    return build_ethernet(dst_mac, src_mac, ETHERTYPE_IPV4, ip)


def _ip_checksum(header: bytes) -> int:
    """Calculate IP header checksum."""
    if len(header) % 2:
        header += b"\x00"
    total = 0
    for i in range(0, len(header), 2):
        total += (header[i] << 8) + header[i+1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


# ═══════════════════════════════════════
# IPv6 + UDP (for SDP multicast)
# ═══════════════════════════════════════

SDP_MULTICAST_ADDR = "ff02::1"      # V2G SDP multicast (simplified)
SDP_PORT = 15118                     # V2G SECC Discovery port
V2G_TP_PORT = 15118                  # V2GTP default port

def ipv6_to_bytes(addr: str) -> bytes:
    """Convert IPv6 string to 16 bytes."""
    import socket
    return socket.inet_pton(socket.AF_INET6, addr)

def build_ipv6(src_ip: str, dst_ip: str, next_header: int, payload: bytes,
               hop_limit: int = 64, flow_label: int = 0, traffic_class: int = 0) -> bytes:
    """Build an IPv6 header (40 bytes) + payload."""
    ver_tc_fl = (6 << 28) | (traffic_class << 20) | flow_label
    src = ipv6_to_bytes(src_ip)
    dst = ipv6_to_bytes(dst_ip)
    return struct.pack("!IHBB16s16s", ver_tc_fl, len(payload), next_header, hop_limit, src, dst) + payload

def build_udp(src_port: int, dst_port: int, payload: bytes) -> bytes:
    """Build a UDP header + payload."""
    length = 8 + len(payload)
    return struct.pack("!HHHH", src_port, dst_port, length, 0) + payload  # checksum=0 for simplicity

def build_udp_ipv6_ethernet(src_mac: bytes, dst_mac: bytes,
                             src_ip: str, dst_ip: str,
                             src_port: int, dst_port: int,
                             payload: bytes) -> bytes:
    """Build Ethernet/IPv6/UDP frame (for SDP)."""
    udp = build_udp(src_port, dst_port, payload)
    ipv6 = build_ipv6(src_ip, dst_ip, 17, udp)  # 17 = UDP
    return build_ethernet(dst_mac, src_mac, ETHERTYPE_IPV6, ipv6)

def build_tcp_ipv6_ethernet(src_mac: bytes, dst_mac: bytes,
                             src_ip: str, dst_ip: str,
                             src_port: int, dst_port: int,
                             seq: int, ack: int, flags: int,
                             payload: bytes = b"") -> bytes:
    """Build Ethernet/IPv6/TCP frame (for V2GTP over IPv6)."""
    tcp = build_tcp(src_port, dst_port, seq, ack, flags, payload)
    ipv6 = build_ipv6(src_ip, dst_ip, 6, tcp)  # 6 = TCP
    return build_ethernet(dst_mac, src_mac, ETHERTYPE_IPV6, ipv6)


# ═══════════════════════════════════════
# [#5] SDP (SECC Discovery Protocol)
# ═══════════════════════════════════════

# V2GTP Header
V2GTP_VERSION = 0x01
V2GTP_VERSION_INV = 0xFE
V2GTP_PAYLOAD_SDP_REQ  = 0x9000
V2GTP_PAYLOAD_SDP_RES  = 0x9001
V2GTP_PAYLOAD_EXI      = 0x8001

def build_v2gtp_header(payload_type: int, payload_len: int) -> bytes:
    """V2GTP header: version(1) + inverse(1) + payloadType(2) + payloadLen(4)."""
    return struct.pack("!BBHI", V2GTP_VERSION, V2GTP_VERSION_INV, payload_type, payload_len)

def build_sdp_request(security: int = 0x10, transport: int = 0x00) -> bytes:
    """SDP request: security(1) + transport(1). 0x10=TLS/No-TLS, 0x00=TCP."""
    body = struct.pack("BB", security, transport)
    return build_v2gtp_header(V2GTP_PAYLOAD_SDP_REQ, len(body)) + body

def build_sdp_response(secc_ip: str, secc_port: int, security: int = 0x10,
                        transport: int = 0x00) -> bytes:
    """SDP response: seccAddr(16) + seccPort(2) + security(1) + transport(1)."""
    addr = ipv6_to_bytes(secc_ip)
    body = addr + struct.pack("!HBB", secc_port, security, transport)
    return build_v2gtp_header(V2GTP_PAYLOAD_SDP_RES, len(body)) + body


# ═══════════════════════════════════════
# [#7] TLS Frames (simplified)
# ═══════════════════════════════════════

TLS_HANDSHAKE = 0x16
TLS_VERSION_12 = 0x0303  # TLS 1.2

def build_tls_client_hello(random_bytes: bytes = None) -> bytes:
    """Build a simplified TLS ClientHello record."""
    if not random_bytes: random_bytes = os.urandom(32)
    # Handshake: ClientHello (type=1)
    # cipher suites: TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256
    cipher_suites = struct.pack("!HH", 2, 0xC02B)
    compression = struct.pack("BB", 1, 0)  # null compression
    session_id = struct.pack("B", 0)  # no session
    hello = struct.pack("!HH", TLS_VERSION_12 >> 8 | (TLS_VERSION_12 & 0xFF), TLS_VERSION_12)
    hello = struct.pack("!H", TLS_VERSION_12) + random_bytes + session_id + cipher_suites + compression
    # Handshake header: type(1) + length(3)
    hs = struct.pack("B", 1) + struct.pack("!I", len(hello))[1:] + hello
    # TLS record: type(1) + version(2) + length(2)
    return struct.pack("!BHH", TLS_HANDSHAKE, TLS_VERSION_12, len(hs)) + hs

def build_tls_server_hello(random_bytes: bytes = None) -> bytes:
    """Build a simplified TLS ServerHello record."""
    if not random_bytes: random_bytes = os.urandom(32)
    cipher = struct.pack("!H", 0xC02B)
    compression = struct.pack("B", 0)
    session_id = struct.pack("B", 32) + os.urandom(32)
    hello = struct.pack("!H", TLS_VERSION_12) + random_bytes + session_id + cipher + compression
    hs = struct.pack("B", 2) + struct.pack("!I", len(hello))[1:] + hello
    return struct.pack("!BHH", TLS_HANDSHAKE, TLS_VERSION_12, len(hs)) + hs
