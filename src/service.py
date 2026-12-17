"""One request per connection. Only job correlation and a verdict leave the adapter."""
import argparse
import csv
from pathlib import Path
import os
import socketserver
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sst", type=Path, help="disposable SST deployment directory")
    parser.add_argument("--audit", type=Path, help="record request ordinals and verdicts for this SST run")
    args = parser.parse_args()
    if args.audit and not args.sst:
        parser.error("--audit requires --sst")
    if args.audit:
        args.audit = args.audit.resolve()
    if args.sst:
        sys.path.insert(0, str(args.sst / "entity/python"))
        from iotauth import IoTAuthContext
        from iotauth.exceptions import AuthProtocolError
        os.chdir(args.sst / "entity/node/example_entities")
        ctx = IoTAuthContext.from_config("configs/net1/node1.config")

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            # The ordinal binds each local verdict to the setup (0) or the
            # supplemental (1) request. The recorded 2026 baseline used two fields.
            fields = list(map(int, self.rfile.readline(100).split()))
            if len(fields) not in (2, 3):
                raise ValueError("expected job, delay and optional request ordinal")
            job, delay = fields[:2]
            evaluation = 0  # Auth does not attest an evaluation timestamp.
            if args.sst:
                if delay:
                    raise ValueError("SST trials use native RTT")
                try:
                    keys = ctx.request_session_keys(purpose={"group": "ResourceA"}, count=1, timeout=0.5)
                    if len(keys) != 1:
                        raise ValueError("incomplete key response")
                    grant = 1
                except AuthProtocolError as exc:
                    if str(exc) != "Auth returned alert 1: invalid session key request":
                        raise
                    grant = 0
            else:
                # Equal requested delays on either side of the service's policy read.
                if delay:
                    time.sleep(delay / 2000)
                evaluation = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                grant = int(self.server.permitted)
                if delay:
                    time.sleep(delay / 2000)
            ordinal = f" {fields[2]}" if len(fields) == 3 else ""
            self.wfile.write(f"{job} {grant} {evaluation}{ordinal}\n".encode())
            if args.audit:
                # Write after sending; keep keys, credentials and nonces private.
                with args.audit.open("a", newline="") as stream:
                    csv.writer(stream).writerow([job, fields[2] if ordinal else 1, grant])

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        server.permitted = True
        print(server.server_address[1], flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
