#!/usr/bin/env python3
"""Run the SST v2.1.0 controls or render figures from verified shipping traces."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parents[1]
PLAYGROUND = EXPERIMENTS / "third_party/playground-lingua-franca/examples/C/src/pallet-shipping"
# Choose the LF sources before importing the runner that defines the case names.
WAREHOUSE = "--warehouse" in sys.argv[1:]
if WAREHOUSE:
    PLAYGROUND = HERE / "warehouse"
sys.path.insert(0, str(PLAYGROUND))
from run import PROGRAMS, add_job_arguments, next_output, require, run_suite, save_csv, sha


def adapter_sources():
    return {name: sha(HERE / name) for name in ("experiment.py", "live_fixture.py")}


def run_delegation(args):
    """Exercise the same contractor and service on one fresh authority, outside LF jobs."""
    from live_fixture import open_fixture
    from time import monotonic_ns

    out = args.out.resolve()
    require(not out.exists(), f"Use a new output directory: {out}")
    out.mkdir(parents=True)
    audit = []
    manifest = dict(mode="delegation", clock="monotonic since first operation",
                    started_utc=datetime.now(timezone.utc).isoformat(), os=platform.system(),
                    machine=platform.machine(), python=platform.python_version(),
                    source_sha256=adapter_sources(),
                    owner="Node0", contractor="Node1", service="ResourceA", complete=False)
    with open_fixture(EXPERIMENTS) as fixture:
        manifest["sst_auth_jar_sha256"] = fixture.jar_sha256
        record = out/"manifest.json"
        record.write_text(json.dumps(manifest, indent=2)+"\n")
        origin = monotonic_ns()

        def observe(actor, operation, expected, call):
            start = monotonic_ns() - origin
            actual = call()
            end = monotonic_ns() - origin
            audit.append(dict(step=len(audit)+1, actor=actor, operation=operation,
                              result=actual, start_ns=start, end_ns=end))
            save_csv(out/"delegation.csv", list(audit[0]), audit)
            print(f"{actor} {operation}: {actual}")
            require(actual == expected, f"{operation}: expected {expected}, received {actual}")

        def request():
            return "grant" if fixture.check() else "deny"

        # begin() would install a grant before the negative control.
        observe("Node1", "request", "deny", request)
        observe("Node0", "delegate", "DelegationGrant", lambda: fixture.change(True))
        observe("Node1", "request", "grant", request)
        observe("Node0", "revoke", "DelegationRevoke", lambda: fixture.change(False))
        observe("Node1", "request", "deny", request)
        observe("Node0", "delegate", "DelegationGrant", lambda: fixture.change(True))
        observe("Node1", "request", "grant", request)
        manifest["complete"] = True
        record.write_text(json.dumps(manifest, indent=2)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", action="store_true",
                        help="use the warehouse schedule and separate lift and travel intervals")
    sub = parser.add_subparsers(dest="mode", required=True)
    add_job_arguments(sub.add_parser("model", help="run all LF simulations or select individual cases"))
    live = sub.add_parser("live", help="run shipping jobs against the private Auth101 fixture")
    add_job_arguments(live)
    if not WAREHOUSE:
        live.add_argument("--scale", type=int, default=5, help="milliseconds per scenario unit")
    delegation = sub.add_parser("delegation", help="check access before and after policy changes")
    delegation.add_argument("--out", required=True, type=Path, help="new audit directory")
    figures = sub.add_parser("figures", help="render native LF diagrams and trace sequences")
    figures.add_argument("--traces", required=True, type=Path, help="directory of traces from a complete LF simulation run")
    figures.add_argument("--live-traces", type=Path, help="optional live shipping run")
    figures.add_argument("--out", required=True, type=Path, help="figure directory")
    args = parser.parse_args()
    if args.mode == "model":
        run_suite(args)
    elif args.mode == "live":
        from live_fixture import open_fixture
        if args.out is None:
            args.out = next_output(HERE / "runs", "live-shipping")
        run_suite(args, authority=open_fixture(EXPERIMENTS),
                  metadata={"adapter_sha256": adapter_sources()})
    elif args.mode == "delegation":
        run_delegation(args)
    else:
        from render_figures import make_figures
        make_figures(PLAYGROUND, PROGRAMS, args.traces.resolve(), args.out.resolve(),
                     args.live_traces.resolve() if args.live_traces else None)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
