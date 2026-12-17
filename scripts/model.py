"""Run the portable experiment without modifying the archived model tables."""
import argparse
import csv
from fractions import Fraction
import hashlib
from itertools import groupby, product
import json
from pathlib import Path
import platform
import sys

from check_bound import check_synthesis
from run_paths import RUNS, output_dir

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from model import Controller, Decision, POLICIES, SCENARIO, gate, simulate

PLACEMENTS = ("send", "midpoint", "receipt")


def csv_value(value):
    if isinstance(value, Fraction):
        return int(value) if value.denominator == 1 else float(value)
    return value


def write_csv(path, rows):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: csv_value(v) for k, v in row.items()})


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def instances():
    designs = json.loads((ROOT / "scenarios/task-observations.json").read_text())
    original = dict(SCENARIO, **designs["reference"])
    original["latencies_ms"] = SCENARIO["latencies_ms"] + original["extra_latencies_ms"]
    yield "reference", "constant", original
    yield "delayed-healthy", "constant", {**SCENARIO, **designs["delayed-healthy"]}
    variable = designs["uncertain-duration"]
    for i, costs in enumerate(variable["healthy_cost_vectors_ms"], start=1):
        yield "uncertain-duration", f"costs-{i}", dict(variable, success_ms=costs)


def reference_oracle(row):
    """An independent direct calculation for the original four traces."""
    fault, delay, policy, placement = (row[k] for k in ("fault", "latency", "policy", "placement"))
    b = 41 if fault else 30
    r = (None, 11, 21, 31)[fault]
    q = {"cached": None, "completion": b if fault else None, "report": r,
         "nominal": 30 if fault else None, "fixed": 6}[policy]
    assert row["compute"] == b and row["report"] == r and row["send"] == q
    candidates = [b] if b <= 35 else []
    if q is not None:
        e = q + {"send": 0, "midpoint": Fraction(delay, 2), "receipt": delay}[placement]
        join = max(b, q + delay)
        if join - e <= 35:
            candidates.append(join)
    earliest = min(candidates, default=None)
    assert row["ready"] == earliest
    assert row["dispatch"] == (earliest if earliest is not None and earliest <= 42 else None)


def persistent_sweep():
    rows = []
    for name, variant, config in instances():
        for latency, placement, fault, policy in product(config["latencies_ms"], PLACEMENTS,
                                                         range(config["segments"] + 1), POLICIES):
            row = simulate(policy, fault, latency, config=config, placement=placement)
            if name == "reference":
                reference_oracle(row)
            assert row["stale_release"] == 0 and row["release_count"] <= 1
            rows.append(dict(scenario=name, variant=variant, **row))
    return rows


def summarize(rows):
    def key(row):
        return tuple(row[k] for k in ("scenario", "policy", "latency"))
    cells = []
    for (scenario, policy, delay), group in groupby(sorted(rows, key=key), key):
        cell = list(group)
        healthy = [r for r in cell if r["fault"] == 0]
        cells.append(dict(scenario=scenario, policy=policy, receipt_delay_ms=delay, jobs=len(cell),
                          timely=sum(r["release_count"] for r in cell),
                          age_violations=sum(r["stale_release"] for r in cell),
                          stale_suppressions=sum(r["reason"] == "stale" for r in cell),
                          fault_free_jobs=len(healthy), fault_free_requests=sum(r["requests"] for r in healthy),
                          all_job_requests=sum(r["requests"] for r in cell)))
    return cells


def controls():
    rows = []

    def run(label, policy, fault, latency, case="persistent", config=SCENARIO, placement="midpoint"):
        row = simulate(policy, fault, latency, case, config, placement)
        assert row["stale_release"] == 0 and row["release_count"] <= 1
        rows.append(dict(control=label, **row))
        return row

    for case, reason in (("deny", "denied"), ("known-revoke", "denied"), ("timeout", "timeout"),
                         ("wrong-job-only", "timeout"), ("wrong-scope-only", "timeout"),
                         ("older-job", "denied"), ("older-epoch", "denied"), ("unseen-revoke", "dispatch")):
        row = run(case, "report", 1, 4, case)
        assert row["reason"] == reason
        if case.startswith(("older", "wrong-")):
            assert row["ignored_replies"] == 1
        if case == "unseen-revoke":
            assert row["remote_at_gate"] == 0 and row["dispatch"] == 41
    row = run("simultaneous-revocation-and-reply", "report", 3, 10, "known-revoke")
    assert row["receive"] == 41 and row["dispatch"] is None
    row = run("optional-pending", "fixed", 0, 35, placement="send")
    assert row["dispatch"] == 30 and row["receive"] == 41 and row["release_evaluation"] == 0
    row = run("late-denial-after-release", "fixed", 0, 35, "deny")
    assert row["dispatch"] == 30 and row["receive"] == 41
    row = run("same-time-denial-before-release", "fixed", 0, 24, "deny")
    assert row["dispatch"] is None and row["receive"] == 30 and row["reason"] == "denied"
    row = run("stale-queried-response", "report", 1, 4, config=dict(SCENARIO, fresh_ms=15))
    assert row["ready"] is None and row["dispatch"] is None and row["reason"] == "stale"
    for placement, permitted in (("send", True), ("midpoint", False), ("receipt", False)):
        row = run("remote-withdrawal-in-flight", "fixed", 1, 35, "withdraw-in-flight", placement=placement)
        assert (row["dispatch"] == 41) == permitted and row["remote_at_gate"] == 0
    for fault in range(4):
        row = run("fixed-at-10", "fixed", fault, 16, config=dict(SCENARIO, fixed_ms=10), placement="send")
        assert row["dispatch"] == (41 if fault else 30)
    for name, variant, config in instances():
        if name != "uncertain-duration":
            continue
        mean = dict(config, nominal_ms=config["average_ms"])
        row = run(f"average-timer-{variant}", "nominal", 0, 7, config=mean)
        assert row["requests"] == int(variant == "costs-2")
    decision = Decision(1, 0, 0, True)
    assert [gate(t, decision, False, SCENARIO) for t in (34, 35, 36)] == ["dispatch", "dispatch", "stale"]
    # A denial for another job or an obsolete policy version cannot invalidate
    # this job's evidence. A denial for the same scope/version wins either order.
    for verdicts in ((False, True), (True, False)):
        controller = Controller("cached", 42, 35)
        controller.observe_decision(Decision(1, 2, 4, True))
        controller.observe_decision(Decision(9, 3, 5, False))
        controller.observe_decision(Decision(1, 1, 5, False))
        controller.revoke(1)
        assert not controller.known_negative and controller.ignored == 2
        for positive in verdicts:
            controller.observe_decision(Decision(1, 2, 6, positive))
        controller.act(6, {"complete"})
        assert controller.reason == "denied" and controller.release is None
    return rows


def new_run(out):
    if out is None:
        out = output_dir("authorization-policy-sweep")
    out = out.resolve()
    if out in (ROOT / "results", RUNS) or out.exists():
        raise FileExistsError(f"choose a new model run directory; refusing to replace {out}")
    out.mkdir(parents=True, exist_ok=False)
    return out


def main(out):
    out = new_run(out)
    rows = persistent_sweep()
    cells = summarize(rows)
    control_rows = controls()
    for policy, bound in (("completion", 1), ("report", 11), ("nominal", 12), ("fixed", 35)):
        for delay in (bound - 1, bound, bound + 1):
            cell, = [c for c in cells if (c["scenario"], c["policy"], c["receipt_delay_ms"]) ==
                                         ("reference", policy, delay)]
            assert (cell["timely"] == cell["jobs"]) == (delay <= bound)
    for delay in (10, 11, 12):
        cell, = [c for c in cells if (c["scenario"], c["policy"], c["receipt_delay_ms"]) ==
                                     ("delayed-healthy", "nominal", delay)]
        assert (cell["timely"] == cell["jobs"]) == (delay <= 10)
    checks = check_synthesis()
    write_csv(out / "traces.csv", rows)
    write_csv(out / "summary.csv", cells)
    write_csv(out / "controls.csv", control_rows)
    write_json(out / "checks.json", checks)
    inputs = ["scripts/model.py", "scripts/check_bound.py", "src/model.py",
              "scenarios/one-task.json", "scenarios/task-observations.json"]
    try:
        location = str(out.relative_to(ROOT))
    except ValueError:
        location = str(out)
    write_json(out / "manifest.json", dict(command_argv=[sys.executable, *sys.argv], output_directory=location,
        rerun="python3 scripts/model.py", python=platform.python_version(),
        base_revision="46b8bf7", evidence="deterministic model, milliseconds", conditions={
            "receipt_delay": "each row realizes the indicated delay exactly",
            "evaluation": "q, exact midpoint of q and a, or a; inclusive comparisons",
            "traffic": "additional requests after one supplied eligible positive decision per job",
            "readiness": "first local join of visible completion and usable positive evidence, even if past D",
            "output": "at most one release; a late reply is delivered and cannot cause another release"},
        persistent_rows=len(rows), control_rows=len(control_rows),
        input_sha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in inputs},
        output_sha256={p: hashlib.sha256((out / p).read_bytes()).hexdigest()
                       for p in ("traces.csv", "summary.csv", "controls.csv", "checks.json")}))
    print(f"{len(rows)} persistent traces, {len(control_rows)} controls, {checks['tree_games']} synthesis games passed in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new directory; defaults to a unique results/runs directory")
    main(parser.parse_args().out)
