"""Six paired Mac cells at 6 ms programmed delay, plus distinct gate controls."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import platform
import random
import socketserver
import subprocess
import sys
from threading import Thread
import time
from run_paths import output_dir
from measure import CONFIG, ROOT, service, snapshot, summarize, trial, write_csv

SEED = 20261127


def protocol_checks():
    # Each fixture has one TCP connection. These responses come only from this
    # test adapter, which does not use SST or model any live policy change.
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            job, delay, ordinal = map(int, self.rfile.readline(120).split())
            mode = self.server.mode
            evaluated = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
            if mode == "late-denial":
                time.sleep(.100)
            id_out = job - 1 if mode == "wrong-job" else job
            ordinal_out = ordinal - 1 if mode == "old-request" else ordinal
            positive = int(mode in ("wrong-job", "old-request"))
            self.wfile.write(f"{id_out} {positive} {evaluated} {ordinal_out}\n".encode())

    rows = []
    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for index, mode in enumerate(("denial-before-completion", "late-denial", "wrong-job", "old-request")):
                server.mode = mode
                config = dict(CONFIG, fresh_ms=15 if mode in ("wrong-job", "old-request") else 500,
                              deadline_ms=500)
                row = trial("localhost-protocol-control", server.server_address[1], 1001+index,
                            0, "fixed", 0, 0, mode, config=config, timer_ms=1)
                if mode == "late-denial":
                    assert row["selected"] == "initial" and row["dispatch_ns"] < row["receive_ns"]
                    assert row["reply_verdict"] == 0 and row["handler_ns"] >= row["receive_ns"]
                elif mode == "denial-before-completion":
                    assert row["reply_verdict"] == 0 and row["receive_ns"] <= row["compute_ns"]
                    assert row["reason"] == "denied" and row["dispatch_ns"] is None
                else:
                    assert row["reply_verdict"] < 0 and row["reason"] == "stale"
                    assert row["dispatch_ns"] is None and row["ready_ns"] is None
                row.update(fresh_ms=config["fresh_ms"], deadline_ms=config["deadline_ms"])
                rows.append(row)
        finally:
            server.shutdown()
            thread.join()
    return rows


def verify_clock(row):
    """Check event order and reconstruct the decision used at the mailbox."""
    assert row["compute_ns"] <= row["gate_ns"]
    assert row["timer_due_ns"] <= row["timer_ns"]
    if row["requests"]:
        assert row["timer_ns"] <= row["trigger_ns"] <= row["send_ns"]
        assert row["send_ns"] <= row["evaluation_ns"] <= row["receive_ns"] <= row["handler_ns"]
    if row["policy"] == "timer":
        if row["requests"]:
            assert row["timer_ns"] <= row["compute_ns"]
        else:
            assert row["compute_ns"] <= row["timer_ns"]
    if row["dispatch_ns"] is not None:
        evidence = 0 if row["selected"] == "initial" else row["evaluation_ns"]
        assert row["dispatch_ns"] - evidence == row["age_ns"] <= CONFIG["fresh_ms"] * 1000000
        assert row["dispatch_ns"] == row["gate_ns"] <= CONFIG["deadline_ms"] * 1000000


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    plan = dict(segments=CONFIG["segments"], success_ms=CONFIG["success_ms"],
                failure_ms=CONFIG["failure_ms"], deadline_ms=CONFIG["deadline_ms"],
                fresh_ms=CONFIG["fresh_ms"], nominal_ms=30, fixed_ms=6,
                injected_ms=6, faults=[0, 1, 3], policies=["timer", "fixed"],
                repetitions=CONFIG["repetitions"], warmups_per_cell=1, seed=SEED)
    (out / "scenario.json").write_text(json.dumps(plan, indent=2) + "\n")
    paths = ("src/gate.h", "src/Recovery.lf", "src/service.py", "scripts/measure.py",
             "scripts/lf_followup.py", "build/bin/Recovery")
    fingerprint = {p: snapshot(ROOT / p) for p in paths}
    rows, warmups = [], []
    rng = random.Random(SEED)
    job = 0
    with service() as port:
        for repeat in range(-1, plan["repetitions"]):
            schedule = plan["faults"].copy()
            rng.shuffle(schedule)
            for fault in schedule:
                policies = plan["policies"].copy()
                rng.shuffle(policies)
                for policy in policies:
                    job += 1
                    row = trial("localhost-followup", port, job, repeat, policy, fault, plan["injected_ms"])
                    verify_clock(row)
                    (warmups if repeat < 0 else rows).append(row)
    write_csv(out / "warmups.csv", warmups)
    write_csv(out / "trials.csv", rows)
    write_csv(out / "summary.csv", summarize(rows))
    write_csv(out / "protocol-checks.csv", protocol_checks())
    manifest = dict(
        date_local=datetime.now().astimezone().isoformat(), platform=platform.platform(),
        python=sys.executable, python_version=sys.version, seed=SEED, warmups=len(warmups),
        measured_trials=len(rows), counts="All measured trials retained. Protocol controls and warm-ups separate.",
        base_revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        rationale="All 425 measured requests at 11 and 13 ms injected delay exceeded 12 ms RTT. This separate comparison selected 6 ms injected before observing any follow-up data.",
        pairing="Within each repetition, shuffle the three fault schedules, then randomly order the two policies within each schedule.",
        protocol_controls="Loopback fixture only. Before completion a received denial suppresses release despite a fresh initial positive. A denial arriving after a committed output is drained. A response with a different job or an older request ordinal cannot replace a stale initial decision. No independent policy epoch is exposed by the adapter.",
        command="python3 scripts/lf_followup.py --out <new-dir>",
        build="make build/bin/Recovery", sha256_at_start=fingerprint,
        clock="Controller and service use CLOCK_MONOTONIC. Due times are programmed offsets. All physical timestamps use the job start as origin.",
        output_sha256={p.name: snapshot(p) for p in sorted(out.iterdir()) if p.is_file()})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{len(rows)} measured, {len(warmups)} warm-ups and four gate controls in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=output_dir("lf-timer-6ms"))
    main(parser.parse_args().out)
