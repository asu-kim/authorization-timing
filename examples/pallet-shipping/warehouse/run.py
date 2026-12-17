#!/usr/bin/env python3
"""Build the LF programs and verify pallet shipping in logical time."""
import argparse
from contextlib import nullcontext
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "build" / "bin"
PROGRAMS = {
    "PalletPickupReExecution": Path("re-execution/PalletPickupReExecution.lf"),
    "PalletPickupTimer": Path("timer/PalletPickupTimer.lf"),
    "PalletPickupRevocation": Path("revocation/PalletPickupRevocation.lf"),
}
TERMINAL = {"write", "denied", "unavailable", "late", "stale", "wrong_pallet", "incomplete_load"}
NS = 1_000_000


@dataclass(frozen=True)
class Case:
    name: str
    program: str
    policy: str
    end: str
    at: int
    query: int = -1
    fault: int = 3
    rtt: int = 500
    lag: int = 0

    @property
    def deadline(self):
        return 7500


# at and query specify elapsed LF logical time in milliseconds for simulations only.
CASES = (
    Case("cached-last", "PalletPickupReExecution", "cached", "stale", 7100),
    Case("finish-last", "PalletPickupReExecution", "completion", "late", 7600, 7100),
    Case("report-last", "PalletPickupReExecution", "report", "write", 7100, 6600),
    Case("report-first", "PalletPickupReExecution", "report", "write", 7100, 5600, fault=1),
    Case("report-middle", "PalletPickupReExecution", "report", "write", 7100, 6100, fault=2),
    Case("finish-boundary", "PalletPickupReExecution", "completion", "write", 7500, 7100, rtt=400),
    Case("report-boundary", "PalletPickupReExecution", "report", "write", 7500, 6600, rtt=900),
    Case("timer-healthy", "PalletPickupTimer", "timer", "write", 6500, fault=0),
    Case("timer-boundary", "PalletPickupTimer", "timer", "write", 7500, 6500, rtt=1000),
    Case("timer-overrun", "PalletPickupTimer", "timer", "late", 7600, 6500, rtt=1100),
    Case("fixed-last", "PalletPickupTimer", "fixed", "write", 7100, 5000, rtt=1100),
    Case("fixed-boundary", "PalletPickupTimer", "fixed", "write", 7500, 5000, rtt=2500),
    Case("fixed-healthy", "PalletPickupTimer", "fixed", "write", 6500, 5000, fault=0, rtt=1100),
    Case("timer-delayed", "PalletPickupTimer", "timer", "write", 7000, 6500, fault=0, rtt=1000, lag=500),
    Case("revoked-cached", "PalletPickupRevocation", "cached", "write", 6500, fault=0),
    Case("revoked-recheck", "PalletPickupRevocation", "recheck", "denied", 7000, 6500, fault=0),
    Case("permitted-cached", "PalletPickupRevocation", "cached", "write", 6500, fault=0),
    Case("permitted-recheck", "PalletPickupRevocation", "recheck", "write", 7000, 6500, fault=0),
    Case("wrong-pallet", "PalletPickupRevocation", "cached", "wrong_pallet", 6500, fault=0),
    Case("missing-carton", "PalletPickupRevocation", "cached", "incomplete_load", 6500, fault=0),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def program_inputs():
    shared = ROOT / "lib"
    return sorted([*(ROOT / path for path in PROGRAMS.values()), *shared.glob("*.lf"), *shared.glob("*.h")])


def build():
    BIN.parent.mkdir(exist_ok=True)
    inputs = program_inputs()
    for app, entry in PROGRAMS.items():
        binary = BIN / app
        if binary.is_file() and binary.stat().st_mtime >= max(p.stat().st_mtime for p in inputs):
            continue
        compiler = shutil.which(os.environ.get("LFC", "lfc"))
        require(compiler is not None, "Set LFC to a native LF 0.13.0 lfc, or put lfc on PATH.")
        command = [compiler]
        if os.environ.get("CC"):
            command.append("--compiler=" + os.environ["CC"])
        print(f"Compiling {app} ...", flush=True)
        subprocess.run(command + ["-o", str(ROOT/"build"), str(ROOT/entry)], check=True, cwd=ROOT)
        require(binary.is_file(), f"lfc did not produce {binary}")


def rows_for(stdout):
    rows = []
    for line in stdout.splitlines():
        if line.startswith("SHIP\t"):
            _, t, actor, event, value = line.split("\t")
            rows.append(dict(time_ns=int(t), actor=actor, event=event, value=int(value)))
    return rows


def verify(case, rows, scale, live, audit, expected, calculated, emitted, deliveries):
    order, pallet, cartons, dock, correct_pallet, complete_load = expected
    def select(name):
        return [r for r in rows if r["event"] == name]
    def one(name):
        found = select(name)
        require(len(found) == 1, f"{case.name}: expected exactly one {name}")
        return found[0]
    terminal = [r for r in rows if r["event"] in TERMINAL]
    require(len(terminal) == 1, f"{case.name}: expected one output decision")
    outcome = terminal[0]
    require(outcome["actor"] == "AccessControl", "Unexpected writer of the pickup command")
    start = one("start")
    setup = one("setup_grant" if live else "initial_grant")
    command = one("command")
    ready = one("pallet_ready")
    require(start["time_ns"] == 0 and ready["actor"] == "PalletizingRobot" and ready["value"] == pallet,
            "Missing pallet identification from Company A")
    require(ready["time_ns"] <= command["time_ns"] <= outcome["time_ns"], "Incorrect event order")
    require(command["value"] == order and calculated == [expected], "Prepared command differs from shipping order checks")
    require([r["value"] for r in select("checkpoint")] == [1,2,3], "Incorrect checkpoint order")
    require([r["value"] for r in select("failure")] == ([case.fault] if case.fault else []),
            "Incorrect number or location of failures")
    written = outcome["event"] == "write"
    require(emitted == deliveries == ([expected] if written else []), "Pickup and delivery disagree with the decision")
    if written:
        require(correct_pallet and complete_load, "Forklift collected an incorrect load")
    previous = outcome
    for name, actor, value in [("pickup_started", "AutonomousForklift", pallet),
                                ("lift_complete", "AutonomousForklift", pallet),
                                ("arrived_at_dock", "AutonomousForklift", dock),
                                ("delivery_confirmed", "PalletizingRobot", order)]:
        found = select(name)
        require([(r["actor"], r["value"]) for r in found] == ([(actor, value)] if written else []),
                f"{case.name}: unexpected {name}")
        if written:
            require(rows.index(previous) < rows.index(found[0]) and previous["time_ns"] <= found[0]["time_ns"],
                    "Pickup, arrival or acknowledgement out of order")
            previous = found[0]
    scan = one("scan_complete")
    require(scan["value"] == pallet and scan["time_ns"] <= command["time_ns"], "Missing pallet scan")
    if not live:
        require(scan["time_ns"] == 5000*NS, "Incorrect collection interval")
        require(command["time_ns"] == (6500 + 600*bool(case.fault) + case.lag)*NS,
                "Incorrect command preparation interval")
        if written:
            lift = one("lift_complete")["time_ns"]
            require(lift - one("pickup_started")["time_ns"] == 30000*NS, "Incorrect lift time")
            require(one("arrived_at_dock")["time_ns"] - lift == 30000*NS, "Incorrect travel time")
    requests, replies = select("request"), select("reply")
    require(len(requests) == len(replies) <= 1, "Supplemental request/reply mismatch")
    if requests:
        require(requests[0]["time_ns"] <= replies[0]["time_ns"], "Reply preceded send")
    revoked = case.name.startswith("revoked-")
    if revoked:
        require(one("hold_requested")["time_ns"] <= one("revocation_ack")["time_ns"],
                "Hold acknowledged before request")
        if not live:
            require(one("revocation_ack")["time_ns"] == 5000 * NS, "Incorrect hold time")
        require(one("revocation_ack")["time_ns"] <= command["time_ns"], "Revocation must precede command availability in this example")
    else:
        require(not select("revocation_ack"), "Unexpected revocation")
    if outcome["event"] == "write":
        require(outcome["value"] == order and outcome["time_ns"] <= case.deadline * NS * scale,
                "Pickup command was late or carried the wrong order")
        age = one("age_ns")["value"]
        possible_bases = {-setup["value"]}
        if replies and replies[0]["value"] == 1 and replies[0]["time_ns"] <= outcome["time_ns"]:
            possible_bases.add(requests[0]["time_ns"])
        require(0 <= age <= 7000 * NS * scale and outcome["time_ns"] - age in possible_bases,
                "Missing a fresh positive decision at output")
    else:
        require(outcome["value"] == 0, "Incorrect suppression record")
    expected_verdict = int(not revoked)
    require(all(r["value"] == expected_verdict for r in replies), "Unexpected permission verdict")
    if live:
        expected = [(0, "CHECK", 1)]
        if revoked:
            expected.append((2, "REVOKE", 1))
        if requests:
            expected.append((1, "CHECK", expected_verdict))
        require(audit == expected, f"{case.name}: authority audit and LF trace disagree")
        if case.name in ("wrong-pallet", "missing-carton"):
            require(outcome["event"] == case.end, "Incorrect pallet or load was accepted")
        if case.policy == "recheck" and revoked:
            require(outcome["event"] == "denied", "Fresh check did not suppress the withdrawn permission")
    else:
        require((outcome["event"], outcome["time_ns"]) == (case.end, case.at*NS), f"{case.name}: unexpected outcome")
        require([r["time_ns"] for r in requests] == ([case.query*NS] if case.query >= 0 else []),
                f"{case.name}: incorrect query time/count")
        if requests:
            require(replies[0]["time_ns"] == (case.query+case.rtt)*NS, "Incorrect modeled exchange duration")
    return outcome, len(requests)


def save_csv(path, fields, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def next_output(directory, name):
    """Keep previous traces when the same case is repeated."""
    out = directory / name
    version = 1
    while out.exists():
        version += 1
        out = directory / f"{name}-{version}"
    return out


def run_suite(args, *, authority=None, metadata=None):
    """Run locally by default. A separate harness can supply a live authority."""
    selected = [c for c in CASES if not args.case or c.name in args.case]
    live = authority is not None
    scale = 1
    require(0 < args.order_id < 2**31, "Use a positive 32-bit work order ID.")
    require(all(0 < v < 2**31-1 for v in (args.pallet, args.cartons, args.dock)),
            "Use positive pallet, carton and dock numbers below 2147483647.")
    out = args.out
    stamp = datetime.now(timezone.utc)
    if out is None:
        name = args.case[0] if args.case and len(args.case) == 1 else "shipping-suite"
        out = next_output(ROOT / "runs", name)
    out = out.resolve()
    require(not out.exists(), f"Use a new output directory: {out}")
    build()
    summary = []
    out.mkdir(parents=True)
    fingerprint = {str(p.relative_to(ROOT)): sha(p) for p in program_inputs()}
    fingerprint["run.py"] = sha(ROOT / "run.py")
    manifest = dict(mode=args.mode, clock="monotonic since task start" if live else "LF logical",
                    time_scale=scale, fast=not live, deadline_ms=7500, fresh_ms=7000, scan_ms=5000,
                    step_ms=500, failed_attempt_ms=600, hold_request_ms=5000, lift_ms=30000,
                    distance_m=24, speed_m_s=0.8, travel_ms=30000,
                    order_id=args.order_id, expected_pallet=args.pallet, expected_cartons=args.cartons, shipping_dock=args.dock, os=platform.system(), machine=platform.machine(), python=platform.python_version(),
                    started_utc=stamp.isoformat(), source_sha256=fingerprint, complete=False,
                    cases=[c.name for c in selected])
    def manifest_write():
        (out/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    manifest_write()
    with (authority if live else nullcontext()) as fixture:
        if live:
            manifest.update(metadata or {})
            manifest.update(fixture.metadata())
            manifest_write()
        print("case                       outcome      time (ms)   extra checks")
        for job, case in enumerate(selected, start=1):
            revoked = case.name.startswith("revoked-")
            if live:
                fixture.begin(job, revoked)
            scanned = args.pallet + int(case.name == "wrong-pallet")
            loaded = args.cartons - int(case.name == "missing-carton")
            env = dict(os.environ, SHIP_ORDER=str(args.order_id), SHIP_PALLET=str(args.pallet), SHIP_DOCK=str(args.dock),
                       SHIP_SCANNED=str(scanned), SHIP_CARTONS=str(args.cartons), SHIP_LOADED=str(loaded),
                       SHIP_POLICY=case.policy, SHIP_FAULT=str(case.fault), SHIP_RTT=str(case.rtt),
                       SHIP_LAG=str(case.lag), SHIP_SCALE=str(scale), SHIP_JOB=str(job), SHIP_REVOKE=str(int(revoked)),
                       SHIP_PORT=str(fixture.port if live else 0))
            command = [str(BIN/case.program)]
            if not live:
                command.extend(["--fast", "true"])
            proc = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True,
                                  timeout=90 if live else 12)
            require(proc.returncode == 0, f"{case.name}: LF process failed: {proc.stderr.strip()[-350:]}")
            rows = rows_for(proc.stdout)
            save_csv(out/(case.name+".csv"), ["time_ns","actor","event","value"], rows)
            audit = [tuple(r[1:]) for r in fixture.requests if r[0] == job] if live else []
            require(not live or fixture.error is None, "Authority adapter reported an error")
            def records(label):
                return [tuple(int(x) for x in s.split("\t")[1:])
                        for s in proc.stdout.splitlines() if s.startswith(label+"\t")]
            expected = (args.order_id, scanned, loaded, args.dock, int(scanned == args.pallet), int(loaded == args.cartons))
            calculated = records("CALCULATED")
            emitted = records("PICKUP_COMMAND")
            deliveries = records("DOCK_DELIVERY")
            outcome, count = verify(case, rows, scale, live, audit, expected, calculated, emitted, deliveries)
            summary.append(dict(case=case.name, program=case.program, policy=case.policy, job=job, order_id=args.order_id,
                                expected_pallet=args.pallet, scanned_pallet=scanned, expected_cartons=args.cartons,
                                stacked_cartons=loaded, dock=args.dock, pickup_issued=int(bool(emitted)),
                                dock_delivery=int(bool(deliveries)), pickup_after_hold=int(revoked and bool(emitted)),
                                fault=case.fault, publication_lag_units=case.lag, revoked=int(revoked),
                                model_rtt_ms="" if live else case.rtt, outcome=outcome["event"],
                                terminal_ns=outcome["time_ns"], extra_requests=count))
            print(f"{case.name:<26} {outcome['event']:<10} {outcome['time_ns']/NS:9.3f} {count:8}")
        if live:
            fixture.save_audit(out)
    save_csv(out/"summary.csv", list(summary[0]), summary)
    manifest["complete"] = True
    manifest_write()
    print(f"Verified {len(selected)} jobs. Traces: {out}")


def add_job_arguments(p):
    p.add_argument("--case", choices=[c.name for c in CASES], action="append", help="repeat to select cases")
    p.add_argument("--out", type=Path, help="new output directory")
    p.add_argument("--order-id", type=int, default=17, help="work order carried by the robots")
    p.add_argument("--pallet", type=int, default=204, help="pallet number on the shipping order")
    p.add_argument("--cartons", type=int, default=12, help="number of cartons ordered")
    p.add_argument("--dock", type=int, default=3, help="destination loading dock")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("build", help="compile the three C-target LF programs")
    add_job_arguments(sub.add_parser("model", help="run and verify the LF simulations locally"))
    args = parser.parse_args()
    if args.mode == "build":
        build()
    else:
        run_suite(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
