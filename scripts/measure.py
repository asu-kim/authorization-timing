"""Run one LF process per job. Keep logical schedules and physical samples separate."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
import csv
from datetime import datetime
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys

from run_paths import output_dir

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "scenarios/one-task.json").read_text())
RAW = ROOT / "raw"
RESULTS = ROOT / "results"
POLICIES = ("cached", "completion", "report", "timer", "fixed", "compute-only")
SEED = 20261126
ALLOWANCE_MS = 4
FIXED_MS = 6
NS_PER_MS = 1000000


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0])
        writer.writeheader()
        writer.writerows(rows)


@contextmanager
def service(*args):
    with subprocess.Popen([sys.executable, str(ROOT / "src/service.py"), *map(str, args)],
                          stdout=subprocess.PIPE, text=True) as p:
        try:
            port = p.stdout.readline().strip()
            if not port:
                raise RuntimeError("adapter failed before binding its loopback socket")
            yield int(port)
        finally:
            p.terminate()


def expected(config, fault):
    count, success = config["segments"], config["success_ms"]
    assert 0 <= fault <= count
    cost = config["failure_ms"] if fault else 0
    return (count * success + cost, (fault - 1) * success + cost if fault else None)


def trial(source, port, job, repeat, policy, fault, delay, grant="persistent",
          *, initial=False, config=CONFIG, timer_ms=None):
    model = source == "lf-model"
    sst = source == "real-sst"
    if timer_ms is None:
        timer_ms = FIXED_MS if policy == "fixed" else expected(config, 0)[0]
        if policy == "timer-allowance":
            timer_ms += ALLOWANCE_MS
    trigger = "timer" if policy == "timer-allowance" else policy
    settings = dict(JOB=job, POLICY=POLICIES.index(trigger), FAULT=fault, PORT=port,
                    DELAY_MS=delay, SEND_BOUND=int(sst), MODEL_RUN=int(model),
                    TIMER_MS=timer_ms, SST_INITIAL=int(initial),
                    **{k.upper(): config[k] for k in ("segments", "success_ms", "failure_ms",
                                                       "fresh_ms", "deadline_ms")})
    args = [str(ROOT / "build/bin/Recovery")]
    if model:
        args.extend(["--fast", "true"])
    proc = subprocess.run(args, env=dict(os.environ, **{k:str(v) for k,v in settings.items()}),
                          capture_output=True, text=True, timeout=5, check=True)
    line, = [s for s in proc.stdout.splitlines() if s.startswith("TRACE ")]
    row = json.loads(line.removeprefix("TRACE "))
    for key in row:
        if key.endswith("_ns") and row[key] == -1:
            # Charged setup precedes job time zero and can have negative offsets.
            if initial and key in ("initial_send_ns", "initial_receive_ns") and row["initial_verdict"] >= 0:
                continue
            row[key] = None
    row.update(source=source, job=job, repeat=repeat, policy=policy, fault=fault,
               injected_ms=delay, grant_state=grant, age_basis="send" if sst else "evaluation",
               rtt_ns=None, deadline_miss=0, stale_release=0)
    if row["receive_ns"] is not None:
        row["rtt_ns"] = row["receive_ns"] - row["send_ns"]
        if not sst and row["reply_verdict"] >= 0:
            assert row["send_ns"] <= row["evaluation_ns"] <= row["receive_ns"]
        assert row["receive_ns"] <= row["handler_ns"]
    if row["dispatch_ns"] is not None:
        row["stale_release"] = int(row["age_ns"] > NS_PER_MS * config["fresh_ms"])
        assert row["dispatch_ns"] <= NS_PER_MS * config["deadline_ms"] and not row["stale_release"]
        assert row["dispatch_ns"] == row["gate_ns"] >= row["compute_ns"]
    if not model and row["ready_ns"] is not None:
        row["deadline_miss"] = int(row["gate_ns"] > config["deadline_ms"] * NS_PER_MS)
    finish, report = expected(config, fault)
    assert row["value"] == sum(range(1, config["segments"] + 1))
    assert row["compute_tag_ns"] == finish * NS_PER_MS
    assert row["report_tag_ns"] == (None if report is None else report * NS_PER_MS)
    return row


def summarize(rows):
    keys = ("source", "policy", "fault", "injected_ms", "grant_state")
    cells = defaultdict(list)
    for sample in rows:
        cells[tuple(sample[k] for k in keys)].append(sample)
    out = []
    for cell, samples in sorted(cells.items()):
        row = dict(zip(keys, cell), n=len(samples))
        for reason in ("dispatch", "denied", "stale", "deadline", "error", "computed"):
            row[reason] = sum(r["reason"] == reason for r in samples)
        for k in ("requests", "initial_requests", "deadline_miss", "stale_release"):
            row[k] = sum(r[k] for r in samples)
        row["compute_past_deadline"] = sum(r["compute_ns"] > CONFIG["deadline_ms"] * NS_PER_MS
                                           for r in samples)
        for field in ("rtt", "ready", "dispatch", "compute", "age", "timer", "trigger", "send",
                      "evaluation", "receive", "handler", "gate"):
            values = sorted(r[field+"_ns"] / NS_PER_MS for r in samples if r[field+"_ns"] is not None)
            row[field + "_n"] = len(values)
            for name, fn in (("p50", statistics.median),
                             ("p95", lambda v: v[math.ceil(.95 * len(v)) - 1]), ("max", max)):
                row[f"{field}_{name}_ms"] = round(fn(values), 6) if values else None
        out.append(row)
    return out


def replay_gate(out, config=CONFIG):
    # Historical regression values supplement the general scenario-derived checks in trial().
    canonical = dict(segments=3, success_ms=10, failure_ms=11)
    assert [expected(canonical, f) for f in range(4)] == [(30, None), (41, 11), (41, 21), (41, 31)]
    rows = [trial("lf-model", 0, i+1, 0, "timer", i, 0, config=config)
            for i in range(config["segments"] + 1)]
    for row in rows:
        assert row["timer_tag_ns"] == expected(config, 0)[0] * NS_PER_MS
        assert row["requests"] == int(row["fault"] != 0)
    write_csv(out / "lf-model.csv", rows)
    print(f"LF logical timer replay passed {len(rows)} schedules in {out}")


def snapshot(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def physical(out):
    if any((out / name).exists() for name in ("trials.csv", "warmups.csv", "summary.csv",
                                               "checks.csv", "scenario.json", "manifest.json")):
        raise FileExistsError(f"choose a new physical run directory, {out} already has results")
    out.mkdir(parents=True, exist_ok=True)
    scenario = dict(CONFIG, comparison_delays_ms=[11, 13], seed=SEED,
                    fixed_ms=FIXED_MS, timer_allowance_ms=ALLOWANCE_MS, warmups_per_cell=1)
    paths = ("src/gate.h", "src/Recovery.lf", "src/OneTaskReplay.lf", "src/service.py",
             "scripts/measure.py", "scripts/replay.py", "build/bin/Recovery", "build/bin/OneTaskReplay")
    fingerprint = {p: snapshot(ROOT / p) for p in paths}
    rng = random.Random(SEED)
    rows, warmups = [], []
    groups = [(fault, delay, ("timer", "timer-allowance", "fixed"))
              for fault, delay in itertools.product((0, 1, 3), scenario["comparison_delays_ms"])]
    groups.extend((f, 0, ("compute-only",)) for f in (0, 1, 3))
    job = 0
    with service() as port:
        checks = [trial("localhost-check", port, 9001, 0, "report", 1, 4,
                        config=dict(CONFIG, fresh_ms=15)),
                  trial("localhost-check", port, 9002, 0, "timer", 2, 11),
                  trial("localhost-check", port, 9003, 0, "fixed", 0, 35)]
        stale_case = checks[0]
        assert stale_case["reply_verdict"] == 1
        join = max(stale_case["compute_ns"], stale_case["receive_ns"])
        expected_ready = join if join - stale_case["evaluation_ns"] <= 15 * NS_PER_MS else None
        assert stale_case["ready_ns"] == expected_ready
        if expected_ready is None:
            assert stale_case["reason"] == "stale" and stale_case["dispatch_ns"] is None
        # The long-delay healthy job exercises the pending-worker lifecycle.
        if checks[2]["dispatch_ns"] is not None and checks[2]["dispatch_ns"] < checks[2]["receive_ns"]:
            assert checks[2]["selected"] == "initial"
        assert checks[2]["handler_ns"] >= checks[2]["receive_ns"]
        write_csv(out / "checks.csv", checks)
        for repeat in range(-1, scenario["repetitions"]):
            schedule = groups.copy()
            rng.shuffle(schedule)
            for fault, delay, policies in schedule:
                policies = list(policies)
                rng.shuffle(policies)
                for policy in policies:
                    job += 1
                    row = trial("localhost-test", port, job, repeat, policy, fault, delay)
                    (warmups if repeat < 0 else rows).append(row)
    write_csv(out / "warmups.csv", warmups)
    write_csv(out / "trials.csv", rows)
    write_csv(out / "summary.csv", summarize(rows))
    (out / "scenario.json").write_text(json.dumps(scenario, indent=2) + "\n")
    manifest = dict(
        date_local=datetime.now().astimezone().isoformat(), platform=platform.platform(),
        python=sys.version, python_executable=sys.executable, measured_trials=len(rows),
        warmups=len(warmups), base_revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        submodules=subprocess.check_output(["git", "submodule", "status"], cwd=ROOT, text=True).splitlines(),
        sha256_at_start=fingerprint, output_sha256={p.name: snapshot(p) for p in sorted(out.iterdir())
                                                     if p.is_file()},
        command="python3 scripts/measure.py mac --out <new-dir>",
        build="make build/bin/Recovery build/bin/OneTaskReplay",
        pairing="One seed (20261126). Each repetition shuffles condition groups; within each, shuffles policies.",
        boundary="CLOCK_MONOTONIC sampled immediately before local mailbox write; one LF process per job.",
        timer="A separate timer pthread sleeps to job start + offset, then tests published completion under a mutex. LF completion obtains the same mutex. Equal-clock physical observations serialize by mutex acquisition. The logical replay prioritizes completion at a simultaneous LF tag.",
        availability="ready_ns is the earliest fresh positive at max(compute, worker receipt), independent of deadline. handler_ns is LF callback entry. A terminal release can precede the callback of an optional request; shutdown drains that worker.",
        service="Loopback test service supplies midpoint evaluation on CLOCK_MONOTONIC. Injected delay is the sum of two requested sleeps. RTT includes socket setup, service, scheduling and reply receipt.",
        controls="compute-only records completion with no decision worker, no timer and no mailbox output.",
        stale_queried_response_observed=(checks[0]["reason"] == "stale"),
        pending_initial_release_observed=(checks[2]["selected"] == "initial" and
                                          checks[2]["dispatch_ns"] < checks[2]["receive_ns"]),
        checks=["first failure, report, W=15, 4 ms delay: stale positive", "middle failure, nominal timer, 11 ms delay",
                "healthy, fixed at 6 ms, 35 ms delay: initial release before worker receipt/handler"])
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{len(rows)} measured jobs, {len(warmups)} warm-ups in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("lf", "mac"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--scenario", type=Path, help="scalar-cost scenario for a logical Recovery replay")
    args = parser.parse_args()
    if args.out is None:
        name = args.scenario.stem if args.scenario else ("lf-replay" if args.mode == "lf" else "mac-timers")
        args.out = output_dir(name)
    if args.mode == "lf":
        replay_gate(args.out, json.loads(args.scenario.read_text()) if args.scenario else CONFIG)
    else:
        if args.scenario:
            parser.error("--scenario selects a logical replay; mac uses the declared physical design")
        physical(args.out)
