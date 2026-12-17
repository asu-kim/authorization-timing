"""Exercise the Node0 delegation fixture, a Python SST entity, and the compiled LF gate."""
import argparse
from contextlib import ExitStack
import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
from queue import Queue, Empty
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
from threading import Thread
import time

from run_paths import output_dir
from measure import CONFIG, ROOT, service, trial, write_csv


def start(stack, args, cwd, output):
    proc = subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=output,
                            stderr=subprocess.STDOUT, text=True)
    def stop():
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    stack.callback(stop)
    return proc


def wait_auth(process, log, marker):
    until = time.monotonic() + 20
    while time.monotonic() < until:
        if marker in log.read_text(errors="replace"):
            return
        if process.poll() is not None:
            break
        time.sleep(.05)
    raise RuntimeError(f"Auth did not report {marker!r}; inspect private log {log}")


def wait_event(events, marker):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        try:
            line = events.get(timeout=max(.01, until - time.monotonic()))
        except Empty:
            break
        if line.startswith(marker):
            return line[len(marker):].strip()
        if line.startswith("IOTAUTH_ERROR"):
            raise RuntimeError("Node0 received an Auth error")
    raise RuntimeError(f"Node0 did not emit {marker}")


def change(manager, events, command, action):
    manager.stdin.write(command + "\n")
    manager.stdin.flush()
    event = json.loads(wait_event(events, "IOTAUTH_PRIVILEGE "))
    assert event["communicationPolicy"]["action"] == action


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summaries(rows):
    cells = sorted({(r["grant_state"], r["policy"], r["fault"]) for r in rows})
    summary = []
    for state, policy, fault in cells:
        cell = [r for r in rows if (r["grant_state"], r["policy"], r["fault"]) == (state, policy, fault)]
        item = dict(state=state, policy=policy, fault=fault, n=len(cell))
        for reason in ("dispatch", "denied", "stale", "deadline", "error"):
            item[reason] = sum(r["reason"] == reason for r in cell)
        item["initial_requests"] = sum(r["initial_requests"] for r in cell)
        item["supplemental_requests"] = sum(r["supplemental_requests"] for r in cell)
        item["supplemental_grants"] = sum(r["supplemental_verdict"] == 1 for r in cell)
        item["supplemental_denials"] = sum(r["supplemental_verdict"] == 0 for r in cell)
        for field in ("initial_rtt_ns", "rtt_ns", "compute_ns", "dispatch_ns", "age_ns"):
            values = sorted(r[field] / 1e6 for r in cell if r[field] is not None)
            name = field.removesuffix("_ns")
            item[f"{name}_n"] = len(values)
            item[f"{name}_p50_ms"] = statistics.median(values) if values else None
            item[f"{name}_p95_ms"] = values[(95 * len(values) + 99) // 100 - 1] if values else None
            item[f"{name}_max_ms"] = values[-1] if values else None
        summary.append(item)
    return summary


def verify_requests(rows, audit):
    with audit.open() as stream:
        records = [tuple(map(int, line)) for line in csv.reader(stream)]
    verdicts = {(job, ordinal): verdict for job, ordinal, verdict in records}
    assert len(records) == len(verdicts)
    for row in rows:
        job = row["job"]
        initial = row["policy"] == "timer"
        expected = int(row["grant_state"] == "persistent")
        assert row["initial_requests"] == int(initial)
        if initial:
            assert verdicts.pop((job, 0)) == expected == row["initial_verdict"]
            assert row["initial_send_ns"] <= row["initial_receive_ns"] <= 0
            row["initial_rtt_ns"] = row["initial_receive_ns"] - row["initial_send_ns"]
        else:
            row["initial_rtt_ns"] = None
        supplemental = verdicts.pop((job, 1), None)
        row["supplemental_verdict"] = supplemental
        row["supplemental_requests"] = int(supplemental is not None)
        assert row["requests"] == row["supplemental_requests"]
        assert (row["receive_ns"] is not None) == bool(row["supplemental_requests"])
        if row["policy"] == "report":
            assert supplemental == expected
        if supplemental is not None:
            assert supplemental == expected
        if expected:
            assert row["reason"] in ("dispatch", "deadline", "stale")
        else:
            assert row["reason"] == "denied" and row["dispatch_ns"] is None
        # Only a freshly acquired positive from this job can authorize a write.
        if row["dispatch_ns"] is not None:
            sends = [row["initial_send_ns"]] if initial else []
            if supplemental == 1 and row["receive_ns"] <= row["dispatch_ns"]:
                sends.append(row["send_ns"])
            assert row["dispatch_ns"] - row["age_ns"] in sends
            assert 0 <= row["age_ns"] <= CONFIG["fresh_ms"] * 1_000_000
    assert not verdicts
    return sum(verdict == 0 for _, _, verdict in records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="new directory for this sample")
    parser.add_argument("--repetitions", type=int, default=CONFIG["repetitions"])
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261126)
    args = parser.parse_args()
    if args.repetitions < 1 or args.warmups < 0:
        parser.error("repetitions must be positive and warmups nonnegative")
    stamp = datetime.now().astimezone()
    output = args.output or output_dir("sst-permission-batches")
    if output.exists():
        parser.error(f"sample directory exists: {output}")
    os.umask(0o077)
    stage = Path((ROOT / "build/sst-deployment").read_text().strip())
    # Keep the generated database pristine for subsequent runs.
    run = Path(tempfile.mkdtemp(prefix="sst-run.", dir=ROOT / "build"))
    shutil.copytree(stage / "auth", run / "auth")
    sources = ["scripts/sst.py", "scripts/measure.py", "src/service.py", "src/gate.h",
               "src/Recovery.lf", "scripts/prepare-sst.sh", "build/bin/Recovery"]
    fingerprint = {name: sha(ROOT / name) for name in sources}
    rows = []
    audit = run / "requests.csv"
    rng = random.Random(args.seed)
    with ExitStack() as stack:
        log = run / "auth.log"
        out = stack.enter_context(log.open("w"))
        auth = start(stack, ["java", "-Djava.net.preferIPv4Stack=true", "-jar",
                             "target/auth-server-jar-with-dependencies.jar", "-p",
                             "../properties/exampleAuth101.properties", "-s", (stage/"password").read_text().strip()],
                     run / "auth/auth-server", out)
        wait_auth(auth, log, "Enter command")
        manager = start(stack, ["node", "user.js", "configs/net1/node0.config", "--privilege-json"],
                        stage / "entity/node/example_entities", subprocess.PIPE)
        events = Queue()
        def drain():
            for line in manager.stdout:
                if line.startswith("IOTAUTH_"):
                    events.put(line.strip())
        Thread(target=drain, daemon=True).start()
        wait_event(events, "IOTAUTH_READY")
        change(manager, events, "delegateAuthority Node1 ResourceA 1*hour 10*min 1*min", "DelegationGrant")
        port = stack.enter_context(service("--sst", stage, "--audit", audit))
        for state in ("persistent", "revoked"):
            if state == "revoked":
                change(manager, events, "revoke Node1 ResourceA", "DelegationRevoke")
            for repeat in range(-args.warmups, args.repetitions):
                # Report/no-initial reproduces the archived comparison. Each timer
                # job obtains a new setup decision before job start from the same Auth.
                cells = [("report", 1), ("timer", 0), ("timer", 3)]
                rng.shuffle(cells)
                for policy, fault in cells:
                    rows.append(trial("real-sst", port, len(rows) + 1, repeat, policy,
                                      fault, 0, state, initial=(policy == "timer")))
        denial_count = verify_requests(rows, audit)
        rejected = [s for s in log.read_text().splitlines() if "Unrecognized Purpose" in s]
        assert len(rejected) == denial_count
        assert all("ResourceA" in s for s in rejected)
    output.mkdir(parents=True)
    measured = [r for r in rows if r["repeat"] >= 0]
    warmups = [r for r in rows if r["repeat"] < 0]
    write_csv(output / "trials.csv", measured)
    if warmups:
        write_csv(output / "warmups.csv", warmups)
    summary = summaries(measured)
    write_csv(output / "summary.csv", summary)
    shutil.copyfile(ROOT / "scenarios/one-task.json", output / "scenario.json")
    manifest = dict(
        started=stamp.isoformat(), source="live Java Auth101 on Mac loopback",
        rerun=f"{sys.executable} scripts/sst.py --seed {args.seed} --repetitions {args.repetitions} "
              f"--warmups {args.warmups}",
        executable_platform=platform.platform(), python=sys.version, seed=args.seed,
        experiments_base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        source_sha256=fingerprint,
        auth_revision=subprocess.check_output(["git", "rev-parse", "HEAD"],
            cwd=ROOT / "third_party/iotauth", text=True).strip(),
        auth_jar_sha256=sha(stage / "auth/auth-server/target/auth-server-jar-with-dependencies.jar"),
        fixture="privilege.graph, Node0 delegates Node1 -> ResourceA; acknowledged withdrawal before second batch",
        eligibility="One fresh group-key request per adapter query, verified nonce on a positive response. "
                    "The controller maps this permission to its local mailbox and binds the verdict to job "
                    "and request ordinal on a loopback connection. Auth checks group-key permission.",
        clock="Gate CLOCK_MONOTONIC. Elapsed time since evaluation is at most d-q. Setup q0/a0 are signed relative to job start. "
              "Timer initial decision obtained synchronously immediately before job start.",
        accounting="Initial requests are separate from additional job requests. Management grant/revoke "
                   "are two setup operations for the entire experiment.",
        warmups_per_cell=args.warmups, measurements_per_cell=args.repetitions,
        programmed_delay_ms=0, order="grant batch then acknowledged-revocation batch, cell order shuffled per repeat",
        physical_output="local mailbox write sampled immediately beforehand",
        auth_lookup_rejections_including_warmups=denial_count,
        private_diagnostics=str(run.relative_to(ROOT)),
        file_sha256={f.name: sha(f) for f in output.iterdir()},
    )
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for s in summary:
        print(s["state"], s["policy"], s["fault"], f'{s["dispatch"]}/{s["n"]} outputs,',
              s["initial_requests"], "initial,", s["supplemental_requests"], "additional requests")
    print("SST sample:", output)


if __name__ == "__main__":
    main()
