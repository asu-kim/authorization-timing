"""Summarize the archived Mac timing and shipment-hold trials. No live services are required."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "results/runs"
SHIPPING = ROOT / "examples/pallet-shipping/runs"
MS = 1_000_000
DEADLINE = 42 * MS


def read_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def classify(row):
    # Count each trial once. Earlier authorization cannot make a late command timely.
    if int(row["compute_ns"]) > DEADLINE:
        if row["dispatch_ns"]:
            raise ValueError("Late command issued")
        return "late command"
    if row["policy"] == "compute-only":
        return "computed"
    if row["dispatch_ns"] and int(row["dispatch_ns"]) <= DEADLINE:
        return "issued"
    if row["reason"] == "deadline" and int(row["receive_ns"]) > DEADLINE:
        return "late reply"
    if row["reason"] == "stale":
        return "freshness"
    raise ValueError(f"Unexpected outcome in {row['source']} trial {row['job']}")


def timing_table(writer):
    groups = defaultdict(list)
    for name in ("lf-timer-baseline", "lf-timer-6ms", "sst-permission-batches"):
        for row in read_rows(RUNS / name / "trials.csv"):
            if row["grant_state"] == "revoked":
                continue
            if row["grant_state"] != "persistent":
                raise ValueError(row["grant_state"])
            policy = row["policy"]
            if policy == "compute-only":
                setting = "Computation only"
            elif name == "sst-permission-batches":
                setting = "SST"
            elif row["injected_ms"] in ("11", "13"):
                setting = "Loopback 11 and 13 ms"
            elif row["injected_ms"] == "6":
                setting = "Loopback 6 ms"
            else:
                raise ValueError(row["injected_ms"])
            groups[setting, policy, row["fault"]].append(row)

    print("Mac trials with persistent permission and a 42 ms deadline")
    writer.writerow(["Setting", "Check", "Failure", "Runs", "Sent", "Issued",
                     "Late command", "Late reply", "Freshness"])
    checks = [("Computation only", "compute-only", "None"),
              ("Loopback 6 ms", "fixed", "Fixed 6 ms"),
              ("Loopback 6 ms", "timer", "30 ms"),
              ("Loopback 11 and 13 ms", "fixed", "Fixed 6 ms"),
              ("Loopback 11 and 13 ms", "timer", "30 ms"),
              ("Loopback 11 and 13 ms", "timer-allowance", "34 ms"),
              ("SST", "report", "On report"),
              ("SST", "timer", "30 ms")]
    if len(groups) != 21:
        raise ValueError("Expected 21 combinations of setting, check and failure location")
    for setting, policy, check in checks:
        for fault, failure in (("0", "None"), ("1", "First"), ("3", "Last")):
            trials = groups.get((setting, policy, fault))
            if setting == "SST" and (policy == "report") != (fault == "1"):
                continue
            if not trials or len(trials) != (60 if setting == "Loopback 11 and 13 ms" else 30):
                raise ValueError(f"Missing or duplicate trials for {setting}, {policy}, {failure}")
            counts = Counter(map(classify, trials))
            if policy == "compute-only":
                values = ["--", "--", counts["late command"], "--", "--"]
            else:
                sent = sum(int(row["requests"]) for row in trials)
                values = [sent, counts["issued"], counts["late command"],
                          counts["late reply"], counts["freshness"]]
            writer.writerow([setting, check, failure, len(trials), *values])

    fault_free = groups["SST", "timer", "0"]
    offsets = [-int(r["initial_send_ns"]) / MS for r in fault_free]
    skipped = [r for r in fault_free if r["requests"] == "0"]
    withheld = [r for r in fault_free if classify(r) == "freshness"]
    misses = [r for (setting, _, _), trials in groups.items() if setting == "SST"
              for r in trials if r["reason"] == "deadline"]
    print("\nFault-free SST trials without an extra request:", len(skipped),
          "of", len(fault_free), "with timely issue in", sum(bool(r["dispatch_ns"]) for r in skipped))
    print("Initial request to task start in ms (min, median, max):",
          min(offsets), median(offsets), max(offsets))
    print("Time since request when freshness could not be certified, ms:",
          sorted((int(r["gate_ns"]) - int(r["initial_send_ns"])) / MS for r in withheld))
    print("Of these, initial request less than 5 ms before start and command after 30 ms:",
          sum(-int(r["initial_send_ns"]) < 5 * MS and int(r["compute_ns"]) > 30 * MS
              for r in withheld))
    print("SST deadline misses:", len(misses), "with on-time receipt:",
          sum(int(r["receive_ns"]) <= DEADLINE for r in misses), "with late LF handling:",
          sum(int(r["handler_ns"]) > DEADLINE for r in misses))


def shipping_table(writer, baseline=False):
    directory = SHIPPING / ("mac-shipping-baseline/live-mac-retry" if baseline else "warehouse-dispatch/live-mac")
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["mode"] != "live" or not manifest["complete"]:
        raise ValueError("Expected completed live SST traces")
    if baseline:
        unit, divisor, digits, deadline = "ms", MS, 3, 160
    else:
        unit, divisor, digits, deadline = "s", 1000 * MS, 6, manifest["deadline_ms"] / 1000
    print(f"\nMac shipping trials with a {deadline:g} {unit} deadline ({unit} from task start)")
    writer.writerow(["Case", "Hold acknowledged", "Issued or withheld", "Outcome"])
    for case in ("revoked-cached", "revoked-recheck", "permitted-cached", "permitted-recheck"):
        rows = read_rows(directory / f"{case}.csv")
        events = {r["event"]: int(r["time_ns"]) / divisor for r in rows}
        held = "revocation_ack" in events
        ack = f"{events['revocation_ack']:.{digits}f}" if held else "--"
        if "denied" in events and "write" not in events:
            time, outcome = events["denied"], "Denied"
        elif "write" in events and "arrived_at_dock" in events:
            time = events["write"]
            if time > deadline:
                raise ValueError(f"{case}: issue after deadline")
            if held and time <= events["revocation_ack"]:
                raise ValueError(f"{case}: command preceded the hold")
            outcome = "Issued after hold" if held else "Delivered"
        else:
            raise ValueError(f"Unexpected outcome for {case}")
        writer.writerow([case, ack, f"{time:.{digits}f}", outcome])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="show the earlier 160 ms shipping trials")
    args = parser.parse_args()
    output = csv.writer(sys.stdout, lineterminator="\n")
    timing_table(output)
    shipping_table(output, args.baseline)
