"""
Live Audit Log Stream Monitor for MandateMCP Demo.
Polls MongoDB every 2 seconds and displays new immutable audit entries in real time.
"""

import sys
import time
from mandatemcp.server.tools import get_audit_log


def main():
    print("=" * 70)
    print(" [MANDATEMCP LIVE AUDIT TRAIL STREAM]")
    print(" Monitoring MongoDB for new immutable audit log events...")
    print("=" * 70)

    seen_ids = set()

    # Pre-populate with existing logs if any
    try:
        initial_logs = get_audit_log(limit=20)
        for entry in reversed(initial_logs):
            seen_ids.add(entry["entry_id"])
            amt_str = f" | Rs {entry['amount']:,.2f}" if entry.get("amount") else ""
            ts = entry["timestamp"][11:19] if len(entry.get("timestamp", "")) >= 19 else entry.get("timestamp", "")
            print(f"[{ts}] [{entry['action'].upper()}]{amt_str} -> {entry['reason']}")
    except Exception as e:
        print(f"Initial log query notice: {e}")

    while True:
        try:
            logs = get_audit_log(limit=10)
            for entry in reversed(logs):
                eid = entry["entry_id"]
                if eid not in seen_ids:
                    seen_ids.add(eid)
                    amt_str = f" | Rs {entry['amount']:,.2f}" if entry.get("amount") else ""
                    ts = entry["timestamp"][11:19] if len(entry.get("timestamp", "")) >= 19 else entry.get("timestamp", "")
                    print(f"[{ts}] [{entry['action'].upper()}]{amt_str} -> {entry['reason']}")
        except Exception as e:
            # Silent retry on transient connection blips
            pass
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAudit stream monitor stopped.")
        sys.exit(0)
