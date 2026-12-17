"""Check the warehouse schedule against the independent finite-history verifier."""
import argparse
import csv
import json
from pathlib import Path

from check_bound import Leaf, synthesize, works

RUN = Path(__file__).resolve().parents[1] / "examples/pallet-shipping/runs/warehouse-dispatch/lf-logical"
TICK_NS = 100_000_000  # All modeled boundaries are multiples of 0.1 s.


def ticks(ns):
    n, remainder = divmod(int(ns), TICK_NS)
    if remainder:
        raise ValueError(f"Time {ns} ns is off the 0.1 s grid")
    return n


def check(run):
    manifest = json.loads((run / "manifest.json").read_text())
    if not manifest["complete"] or manifest["mode"] != "model":
        raise ValueError("Expected completed LF simulations")
    deadline, fresh = (ticks(manifest[key]*1_000_000) for key in ("deadline_ms", "fresh_ms"))

    def read(case):
        with (run / (case + ".csv")).open() as stream:
            return [(ticks(r["time_ns"]), r["event"]) for r in csv.DictReader(stream)]

    leaves = []
    for case in ("timer-healthy", "report-first", "report-middle", "report-last"):
        observations = tuple((t, k) for t, k in read(case) if k in {"failure", "command"})
        completion, = (t for t, k in observations if k == "command")
        leaves.append(Leaf(case == "timer-healthy", completion, observations))

    # Check each policy's limiting trace and the first longer response.
    for policy, limit in (("finish", 4), ("report", 9), ("timer", 10), ("fixed", 25)):
        events = {k: t for t, k in read(policy + "-boundary")}
        q, b = events["request"], events["command"]
        if not (events["write"] == events["reply"] == deadline and
                works(q, b, fresh, deadline, limit) and
                not works(q, b, fresh, deadline, limit + 1)):
            raise ValueError(f"Unexpected {policy} boundary")
        print(f"{policy} check, maximum response time {limit / 10:g} s")

    for delay, expected in ((10, 0), (11, 1)):
        count = synthesize(leaves, fresh, deadline, delay)
        if count != expected:
            raise ValueError(f"Unexpected request count {count} at L={delay / 10:g} s")
        print(f"L={delay / 10:g} s, minimum extra requests without a failure {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=RUN)
    check(parser.parse_args().traces)
