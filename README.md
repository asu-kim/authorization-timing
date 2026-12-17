# Using Task Progress to Schedule Authorization Checks in Real-Time Industrial Control

When can an industrial controller skip a remote authorization check and still issue a command on time with a sufficiently recent grant? Re-execution after a failure can make the initial grant too old. Waiting for the failure report can leave too little time to obtain a new grant.

Let **D** be the command deadline and **L** the maximum authorization response time. At **D − L**, the controller checks what it has observed about task progress. It can omit the request if the initial grant will satisfy the freshness requirement in every execution consistent with those observations. This assumes that permission stays in effect and the command becomes available by the deadline.

In the [warehouse example](examples/pallet-shipping/runs/warehouse-dispatch/README.md), the controller normally prepares a command in 6.5 s. One failed attempt delays it to 7.1 s. With a 7.5 s deadline and a 1 s response bound, it can wait until 6.5 s and omit the request if the command is ready. With a 1.1 s bound it must decide at 6.4 s, before it can distinguish success from a last-segment failure.

## Reproduce the Results

Run these commands from the repository root with Python 3.12. They use only the standard library and the files in this repository.

~~~sh
python3 -B scripts/check_bound.py
python3 -B scripts/check_warehouse.py
python3 -B scripts/model.py
python3 -B scripts/summarize_timing.py
~~~

- The [verifier](scripts/check_bound.py) compares sending a request with waiting one step for each observation history. It checks all allowed integer evaluation and reply times. Of [8,640 cases](results/runs/authorization-policy-sweep/checks.json), 2,542 were feasible. The analysis and verifier agreed on feasibility and on the minimum number of extra requests in fault-free executions.
- The [simulations](scripts/model.py) compare five policies under persistent permission. The [task configurations](scenarios/task-observations.json) vary segment durations, failure reports and completion times. The [archived results](results/runs/authorization-policy-sweep/) contain 1,650 traces and 22 separate controls. Each run writes to a new directory under `results/runs/`.
- The [timing summary](scripts/summarize_timing.py) reads the archived CSVs. It reports why commands were withheld and compares cached decisions with fresh checks during shipment holds. No live services are required.

## Pallet Shipping

A beverage manufacturer's palletizing robot reports a finished pallet. A logistics contractor prepares the pickup command for a simulated autonomous forklift. The manufacturer can put the shipment on hold before the controller issues the command.

The [timing sources](examples/pallet-shipping/LITERATURE.md#timing-of-a-pickup-and-delivery) explain the 5 s identifier collection interval, three 0.5 s updates and 60 s of simulated lifting and travel. The 7.5 s deadline and 7 s freshness requirement apply only when the controller issues the command. All three programs use these settings.

| Lingua Franca (LF) program | Authorization decision |
| --- | --- |
| [PalletPickupReExecution](examples/pallet-shipping/warehouse/re-execution) | Compare a request on a failure report with waiting until re-execution finishes. |
| [PalletPickupTimer](examples/pallet-shipping/warehouse/timer) | Compare a check at a fixed time with a check that depends on whether the command is available. |
| [PalletPickupRevocation](examples/pallet-shipping/warehouse/revocation) | Compare reuse of a cached grant with a required fresh check after a shipment hold. |

The [warehouse programs](examples/pallet-shipping/warehouse/) need LF 0.13.0, a C compiler, CMake and Python. From the repository root, use a new output directory for each repetition.

~~~sh
python3 -B examples/pallet-shipping/experiment.py --warehouse model --out build/shipping-model
python3 -B scripts/check_warehouse.py --traces build/shipping-model
~~~

Compare the CSV files with the [20 recorded simulations](examples/pallet-shipping/runs/warehouse-dispatch/lf-logical/). LF logical time specifies when an event is intended to occur. The [ten SST tests](examples/pallet-shipping/runs/warehouse-dispatch/live-mac/) use elapsed physical time from the Mac's monotonic clock. The [instructions](examples/pallet-shipping/runs/warehouse-dispatch/README.md) include the alternate order, delegation, revocation and figure generation.

## Timing Measurements

The separate 42 ms controller benchmark uses a 35 ms freshness requirement. The controller samples the clock immediately before writing the command to a local mailbox. Each trial starts one LF process. Warm-ups are recorded separately.

| Experiment | Recorded trials |
| --- | --- |
| [Computation and loopback](results/runs/lf-timer-baseline/manifest.json) | 630 trials including computation alone and programmed delays of 11 and 13 ms. |
| [Shorter loopback delay](results/runs/lf-timer-6ms/manifest.json) | 180 trials with a programmed delay of 6 ms and four separate protocol checks. |
| [Live Secure Swarm Toolkit (SST) v2.1.0](results/runs/sst-permission-batches/manifest.json) | 90 trials with persistent permission and 90 after revocation. |

In `trials.csv`, `compute_ns` records command availability, `receive_ns` records socket receipt and `handler_ns` records when the LF reaction begins. All three are relative to task start. The summary counts a late reply only if the command was available by the deadline. The request count excludes the initial check. For the policy that requests on a failure report, the controller starts without a grant.

SST supplies no evaluation timestamp. The interval from the initial request to the output check, `gate_ns - initial_send_ns`, bounds the time since evaluation. A negative `initial_send_ns` means the request preceded task start. If the interval exceeds 35 ms, the controller cannot certify that the initial grant is fresh enough.

Earlier shipping runs used deadlines of 210 ms for re-execution and timer checks and 160 ms for the shipment hold, with a 175 ms freshness requirement. Use `python3 -B scripts/summarize_timing.py --baseline` for those measurements. The [Mac baseline](examples/pallet-shipping/runs/mac-shipping-baseline/live-mac-retry/), [Linux reference](examples/pallet-shipping/reference/live/) and [additional Mac trials](examples/pallet-shipping/runs/standalone-runner-check/) are recorded separately. Command issue, simulated pickup and arrival at the dock are distinct events. A command issued after an acknowledged hold violates the policy even if it meets both timing requirements.

## Repeat the Measurements

The original calibration used macOS, Apple Clang, CMake and LF 0.13.0. In a fresh clone, initialize the pinned dependencies before compiling.

~~~sh
git submodule update --init
git -C third_party/lingua-franca submodule update --init core/src/main/resources/lib/c/reactor-c
git -C third_party/iotauth submodule update --init entity/c
make mac
python3 -B scripts/lf_followup.py
~~~

`make lf` runs just the two LF simulations included in `make mac`. For an [additional four-segment task](results/runs/lf-four-segments/manifest.json), run `python3 -B scripts/measure.py lf --scenario scenarios/lf-four-segments.json`. Repetitions use numbered directories. Set `MODEL_RUN`, `LF_RUN` or `SST_RUN` to choose a new destination for the corresponding Make target.

The live trials require [SST v2.1.0](https://github.com/iotauth/iotauth/tree/v2.1.0), OpenSSL 3, Java 17, Maven, Node.js with npm and a Python environment with `cryptography`. With that environment active, run the following once to prepare the deployment and then start the measurements.

~~~sh
make sst-prepare
make sst SST_PYTHON="$(command -v python3)"
~~~

The [preparation script](scripts/prepare-sst.sh) builds a local copy of Auth that listens on loopback. The runner starts Auth101 and Node0 with a fresh database, uses ports 21900–21903 and stops the processes on exit. Generated credentials and service logs stay under the ignored `build/` directory.

The [original baseline](results/manifest.json) and historical run manifests retain their input hashes, timestamps and original command paths. See the [deployment plan](docs/ubuntu-ns3.md) for experiments with separate hosts.

## License

This project is licensed under the [BSD 2-Clause License](LICENSE) (`BSD-2-Clause`).

The [warehouse example](examples/pallet-shipping/warehouse/) and [OneTaskReplay.lf](src/OneTaskReplay.lf) use code from the Lingua Franca Playground. The [Playground copyright notice and license](examples/pallet-shipping/warehouse/LICENSE) apply to that code. The [submodules](.gitmodules) under `third_party/` retain their own licenses.
