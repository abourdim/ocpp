#!/usr/bin/env python3
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
"""
Generate Protocol Capture Files v3.0.0
Produces pcap/csv files for SLAC, ISO 15118, IEC 61851, DIN 70121.
Includes error scenarios, extended DC, SDP, TLS, DIN 70121.
"""

import json, os, sys, time
from pathlib import Path

# Add parent for imports when run as script
sys.path.insert(0, str(Path(__file__).parent.parent))

from protocol_common.slac import generate_slac_pcap
from protocol_common.iso15118 import generate_iso15118_pcap
from protocol_common.iec61851 import simulate_ac_basic_session, simulate_dc_hlc_pilot
from protocol_common.din70121 import generate_din_dc_pcap
from protocol_common.pcap_writer import PcapWriter


def main():
    out = Path(__file__).parent.parent / "captures"
    out.mkdir(exist_ok=True)
    base = time.time()
    report = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"), "version": "3.0.0", "captures": []}

    print("🔬 Protocol Capture Generator v3.0.0")
    print("=" * 50)

    # 1. SLAC handshake (now with CM_SET_KEY)
    fp, events = generate_slac_pcap(str(out / "slac_handshake.pcap"), base)
    entry = {"file": "slac_handshake.pcap", "protocol": "SLAC (HomePlug GreenPHY)",
             "frames": len(events), "description": "Full SLAC handshake with CM_SET_KEY"}
    report["captures"].append(entry)
    print(f"  ✓ SLAC handshake: {len(events)} frames (with CM_SET_KEY)")

    # 2. ISO 15118 AC
    fp, events = generate_iso15118_pcap(str(out / "iso15118_ac_session.pcap"), "AC", base_time=base+2)
    entry = {"file": "iso15118_ac_session.pcap", "protocol": "ISO 15118-2 AC",
             "frames": len(events), "description": "AC session with SDP discovery"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 AC: {len(events)} frames")

    # 3. ISO 15118 DC (extended — 50 loops)
    fp, events = generate_iso15118_pcap(str(out / "iso15118_dc_session.pcap"), "DC",
                                         base_time=base+5, num_demand_loops=50)
    entry = {"file": "iso15118_dc_session.pcap", "protocol": "ISO 15118-2 DC",
             "frames": len(events), "description": "Extended DC session: 50 CurrentDemand with SoC taper"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 DC extended: {len(events)} frames (50 demand loops)")

    # 4. ISO 15118 PnC (with TLS + SDP)
    fp, events = generate_iso15118_pcap(str(out / "iso15118_pnc_session.pcap"), "DC",
                                         pnc=True, base_time=base+25)
    entry = {"file": "iso15118_pnc_session.pcap", "protocol": "ISO 15118-2 PnC",
             "frames": len(events), "description": "Plug & Charge with TLS 1.2 + SDP + contract auth"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 PnC: {len(events)} frames (TLS + SDP)")

    # 5. ISO 15118 DC error: cable check failure
    fp, events = generate_iso15118_pcap(str(out / "iso15118_error_cable.pcap"), "DC",
                                         base_time=base+30, error_at="cable_check")
    entry = {"file": "iso15118_error_cable.pcap", "protocol": "ISO 15118-2 DC (Error)",
             "frames": len(events), "description": "Cable check isolation fault → session abort"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 error (cable): {len(events)} frames")

    # 6. ISO 15118 DC error: EVSE shutdown mid-charge
    fp, events = generate_iso15118_pcap(str(out / "iso15118_error_shutdown.pcap"), "DC",
                                         base_time=base+33, num_demand_loops=20,
                                         error_at="current_demand")
    entry = {"file": "iso15118_error_shutdown.pcap", "protocol": "ISO 15118-2 DC (Error)",
             "frames": len(events), "description": "EVSE emergency shutdown during CurrentDemand"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 error (shutdown): {len(events)} frames")

    # 7. ISO 15118 auth failure
    fp, events = generate_iso15118_pcap(str(out / "iso15118_error_auth.pcap"), "DC",
                                         base_time=base+36, error_at="authorization")
    entry = {"file": "iso15118_error_auth.pcap", "protocol": "ISO 15118-2 DC (Error)",
             "frames": len(events), "description": "Authorization FAILED → session abort"}
    report["captures"].append(entry)
    print(f"  ✓ ISO 15118 error (auth): {len(events)} frames")

    # 8. DIN 70121 DC session (happy path)
    fp, events = generate_din_dc_pcap(str(out / "din70121_dc_session.pcap"),
                                       base_time=base+40, num_loops=30)
    entry = {"file": "din70121_dc_session.pcap", "protocol": "DIN 70121 DC",
             "frames": len(events), "description": "DIN 70121 DC session: 30 CurrentDemand loops"}
    report["captures"].append(entry)
    print(f"  ✓ DIN 70121 DC: {len(events)} frames")

    # 9. DIN 70121 cable check error
    fp, events = generate_din_dc_pcap(str(out / "din70121_error_cable.pcap"),
                                       base_time=base+55, error_at="cable_check")
    entry = {"file": "din70121_error_cable.pcap", "protocol": "DIN 70121 DC (Error)",
             "frames": len(events), "description": "DIN 70121 cable check isolation fault"}
    report["captures"].append(entry)
    print(f"  ✓ DIN 70121 error (cable): {len(events)} frames")

    # 10. Full DC session (SLAC + DIN 70121 combined)
    pcap = PcapWriter()
    _, slac_events = generate_slac_pcap("/dev/null", base+60)
    for evt in slac_events: pcap.add_frame(evt.frame, evt.timestamp)
    _, din_events = generate_din_dc_pcap("/dev/null", base+62, num_loops=20)
    for evt in din_events: pcap.add_frame(evt.frame, evt.timestamp)
    full_path = str(out / "full_dc_session.pcap")
    pcap.write(full_path)
    entry = {"file": "full_dc_session.pcap", "protocol": "SLAC + DIN 70121",
             "frames": len(slac_events) + len(din_events),
             "description": "Complete DC session: SLAC handshake → DIN 70121 charging"}
    report["captures"].append(entry)
    print(f"  ✓ Full DC (SLAC+DIN): {len(slac_events) + len(din_events)} frames")

    # 11. Full ISO session (SLAC + ISO 15118)
    pcap2 = PcapWriter()
    _, slac2 = generate_slac_pcap("/dev/null", base+80)
    for evt in slac2: pcap2.add_frame(evt.frame, evt.timestamp)
    _, iso_events = generate_iso15118_pcap("/dev/null", "DC", base_time=base+82, num_demand_loops=30)
    for evt in iso_events:
        if evt.tcp_frame: pcap2.add_frame(evt.tcp_frame, evt.timestamp)
    full2_path = str(out / "full_iso_dc_session.pcap")
    pcap2.write(full2_path)
    entry = {"file": "full_iso_dc_session.pcap", "protocol": "SLAC + ISO 15118-2",
             "frames": len(slac2) + len(iso_events),
             "description": "Complete ISO DC session: SLAC → SDP → ISO 15118-2"}
    report["captures"].append(entry)
    print(f"  ✓ Full ISO DC (SLAC+ISO): {len(slac2) + len(iso_events)} frames")

    # IEC 61851 CSV pilots
    ac_events = simulate_ac_basic_session()
    csv_path = str(out / "iec61851_ac_pilot.csv")
    with open(csv_path, "w") as f:
        f.write("time_s,state,pilot_v,duty_pct,current_limit_a,description\n")
        for e in ac_events:
            f.write(f"{e.timestamp:.3f},{e.state},{e.voltage:.1f},{e.duty_pct:.1f},"
                    f"{e.amps:.1f},{e.event}\n")
    report["captures"].append({"file": "iec61851_ac_pilot.csv", "protocol": "IEC 61851-1 AC",
        "frames": len(ac_events), "description": "AC L2 pilot signal waveform"})
    print(f"  ✓ IEC 61851 AC pilot: {len(ac_events)} events")

    dc_events = simulate_dc_hlc_pilot()
    csv_path = str(out / "iec61851_dc_hlc_pilot.csv")
    with open(csv_path, "w") as f:
        f.write("time_s,state,pilot_v,duty_pct,current_limit_a,description\n")
        for e in dc_events:
            f.write(f"{e.timestamp:.3f},{e.state},{e.voltage:.1f},{e.duty_pct:.1f},"
                    f"{e.amps:.1f},{e.event}\n")
    report["captures"].append({"file": "iec61851_dc_hlc_pilot.csv", "protocol": "IEC 61851-1 DC HLC",
        "frames": len(dc_events), "description": "DC CCS pilot signal with HLC transition"})
    print(f"  ✓ IEC 61851 DC pilot: {len(dc_events)} events")

    # Report
    report_path = str(out / "capture_report.json")
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    total_frames = sum(c["frames"] for c in report["captures"])
    print(f"\n{'='*50}")
    print(f"Generated {len(report['captures'])} captures ({total_frames} total frames)")
    print(f"Output: {out}")
    return report


if __name__ == "__main__":
    main()
