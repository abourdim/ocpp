#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
pcap Writer — Generate Wireshark-readable capture files.
Supports standard pcap format (not pcapng) for maximum compatibility.
Link-layer type: LINKTYPE_ETHERNET (1)
"""

import struct
import time


# pcap Global Header (24 bytes)
PCAP_MAGIC = 0xA1B2C3D4  # standard byte order (little-endian)
PCAP_VERSION_MAJOR = 2
PCAP_VERSION_MINOR = 4
PCAP_SNAPLEN = 65535
LINKTYPE_ETHERNET = 1
LINKTYPE_RAW_IP = 101


class PcapWriter:
    """Writes frames to a pcap file."""

    def __init__(self, link_type: int = LINKTYPE_ETHERNET):
        self.link_type = link_type
        self.frames: list[tuple[float, bytes]] = []  # (timestamp, raw_bytes)

    def add_frame(self, data: bytes, timestamp: float = None):
        """Add a captured frame with optional timestamp."""
        ts = timestamp if timestamp is not None else time.time()
        self.frames.append((ts, data))

    def write(self, filepath: str):
        """Write all frames to a pcap file."""
        with open(filepath, "wb") as f:
            # Global header
            f.write(struct.pack("<IHHiIII",
                PCAP_MAGIC,
                PCAP_VERSION_MAJOR,
                PCAP_VERSION_MINOR,
                0,             # thiszone (UTC)
                0,             # sigfigs
                PCAP_SNAPLEN,
                self.link_type
            ))
            # Frame records
            for ts, data in self.frames:
                ts_sec = int(ts)
                ts_usec = int((ts - ts_sec) * 1_000_000)
                incl_len = len(data)
                orig_len = len(data)
                # Per-frame header (16 bytes)
                f.write(struct.pack("<IIII", ts_sec, ts_usec, incl_len, orig_len))
                f.write(data)

    def clear(self):
        self.frames.clear()

    def __len__(self):
        return len(self.frames)
