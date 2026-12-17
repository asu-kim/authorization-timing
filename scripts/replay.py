"""Replay the published three-segment playground fixture in logical time."""
import argparse
import os
from pathlib import Path
import subprocess
from run_paths import output_dir
from measure import NS_PER_MS, ROOT, expected, write_csv

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, default=output_dir("lf-three-segments"))
args = parser.parse_args()
# These parameters are literal reactor arguments in src/OneTaskReplay.lf.
# Recovery accepts alternate scalar-cost scenarios independently.
fixture = dict(segments=3, success_ms=10, failure_ms=11)
rows = []
for fault in range(fixture["segments"] + 1):
    proc = subprocess.run([ROOT / "build/bin/OneTaskReplay"], env=dict(os.environ, FAULT=str(fault)),
                          capture_output=True, text=True, check=True, timeout=5)
    events = [tuple(map(int, s.split()[1:])) for s in proc.stdout.splitlines() if s.startswith("REPLAY ")]
    finish, report = expected(fixture, fault)
    reference = [(fault, report * NS_PER_MS)] if fault else []
    assert events == reference + [(0, finish * NS_PER_MS)]
    rows.extend(dict(source="lf-model", entry="OneTaskReplay", fault=fault, failed_segment=i,
                     logical_tag_ns=t) for i,t in events)
write_csv(args.out / "playground-replay.csv", rows)
print("Pinned playground Coordinator replay passed all four schedules")
