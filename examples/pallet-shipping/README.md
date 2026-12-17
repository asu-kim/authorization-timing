# Pallet Shipping Experiments

## Research Question

When can a contractor's controller wait for a failure report or a timer before contacting the manufacturer's authorization service and still meet the deadline for a pallet pickup command? The traces distinguish command issue, pickup and delivery. The correct pallet must be delivered to the assigned dock. Issuing a pickup command after an acknowledged hold violates the policy. A missing or late authorization check can cause a missed pickup even when the shipment remains approved.

## Warehouse Timing

The [warehouse schedule](warehouse/) uses a 5 s collection interval and three 0.5 s updates. The controller can issue the pickup command at 6.5 s without a failure or at 7.1 s after one failed attempt. The command must be issued by 7.5 s and within 7 s of policy evaluation. Lifting and travel each take another 30 s in the simulation. The [literature review](LITERATURE.md#timing-of-a-pickup-and-delivery) explains the evidence and assumptions.

See the [run record](runs/warehouse-dispatch/README.md) for the 20 simulations, ten Mac tests using SST v2.1.0, alternate orders and separate delegation test. The [vector figures](runs/warehouse-dispatch/figures/) use these trace files. Run the following from the repository root.

~~~sh
python3 -B examples/pallet-shipping/experiment.py --warehouse model --out build/warehouse-model
python3 -B scripts/check_warehouse.py --traces build/warehouse-model
python3 -B scripts/summarize_timing.py
~~~

## Earlier Runs and References

| Record | Contents |
| --- | --- |
| [LF simulations](reference/model/summary.csv) | 20 verified LF simulations, one row per execution in `summary.csv`. |
| [Linux reference](reference/live/summary.csv) | 10 verified executions on Linux x86-64 with SST Auth101. Each scenario unit represents 5 ms in the earlier run. The [SST audit](reference/live/sst-audit.csv) records the requests and replies. |
| [Mac shipping baseline](runs/mac-shipping-baseline/README.md) | 20 LF simulations, ten live cases, two alternate-order runs and three timing diagnostics. Manifests and event CSVs retain their clock domains. |
| [Direct delivery and SST delegation](runs/direct-delivery-sst-delegation/README.md) | Direct LF delivery feedback and a separate live SST control before delegation, after delegation, after revocation and after renewed delegation. All 20 LF simulations, ten Mac cases and alternate orders repeated. |
| [Standalone runner check](runs/standalone-runner-check/README.md) | Isolated Playground test, live verification and a four-trial check of command visibility near the deadline. |
| [figures](figures/) | The [motivating diagram](figures/shipping-motivation.pdf), three native LF SVG/PDF pairs, the corresponding execution sequences, the cross-company sequence and a three-panel comparison. The supplied live PDF uses Linux traces. The live PDF with the `-mac` suffix uses Mac traces. |
| LITERATURE.md and examples-references.bib | Prior work by subject, deployment reports, bibliography keys and claim boundaries. |

`PalletizingRobot` reports a completed pallet. `PickupController` prepares the command in three checkpointed segments. The `AccessControl` reactor checks the load, permission, freshness and deadline before issuing a command. `AutonomousForklift` accepts at most one pickup command per order, models transport, then confirms arrival to the manufacturer. `ResourceOwner` can revoke permission before the command is ready. LF 0.13.0 runs all reactors in one process. The authority, management client and adapter use [SST v2.1.0](https://github.com/iotauth/iotauth/tree/v2.1.0) at IoTAuth revision `9831f2c044f5b63a93c20fab59f1e7fa4ed48c13`. The Mac and Linux Auth101 builds have separate JAR hashes in their manifests. Node0 stands for the manufacturer's resource owner, Node1 for the contractor, and ResourceA for the pickup service. The application ties the service verdict to the one active order. No cryptographic material is in the traces.

Compare `terminal_ns`, `extra_requests`, `pickup_issued`, `pickup_after_hold` and `dock_delivery` with the trace for each execution. The `extra_requests` count excludes the initial grant. A denial on a held shipment is correct. The [time definitions](TERMINOLOGY.md) distinguish the intended time of an event from the time the host processes it. The simulations record LF logical time relative to task start. In these runs `Auth` evaluates each request when it is sent. The live SST runs use elapsed physical time from the host's monotonic clock (`CLOCK_MONOTONIC`). SST supplies no evaluation timestamp. The trace field `age_ns` measures the interval from request to command issue, which is an upper bound on the time since evaluation. A grant cannot exclude a later revocation. The time to move a physical pallet is outside the software comparison.

The [42 ms timing trials](../../README.md#timing-measurements) use a separate set of measurements. The shipping runs retain their original command paths and manifest timestamps.

## Reproducing the Earlier Playground Runs

The [standalone Playground example](../../third_party/playground-lingua-franca/examples/C/src/pallet-shipping) contains the LF programs, a standard-library Python runner and the diagrams. It needs no checkout outside that folder. The optional [experiment runner](experiment.py) here handles the live SST service, delegation audit and figure generation. It locates the Playground checkout in this repository's `third_party` directory.

Run the following commands from the repository root. Use a new output directory for each repetition. The live and delegation commands require the [SST v2.1.0 deployment](../../README.md#repeat-the-measurements).

~~~sh
demo=third_party/playground-lingua-franca/examples/C/src/pallet-shipping
tool=examples/pallet-shipping/experiment.py
python3 -B "$demo/run.py" model --out build/shipping-model
python3 -B "$tool" live --scale 5 --out build/shipping-live \
    --case finish-last --case report-last --case timer-healthy --case fixed-healthy \
    --case revoked-cached --case revoked-recheck --case permitted-cached --case permitted-recheck \
    --case wrong-pallet --case missing-carton
python3 -B "$tool" delegation --out build/delegation-check
python3 -B "$tool" figures --traces build/shipping-model --out build/shipping-figures
~~~

Figure regeneration uses lfd, Inkscape, Matplotlib and pypdf. Run names describe the workload. Manifest timestamps and original command logs preserve provenance.

## Next Experiment

On Ubuntu, reuse the topology and queue configuration in `iotauth_experiments` to place the controller and authority in separate containers. Vary the hold time relative to checking permission and issuing the command, and measure delay before treating it as a bound. The embedded experiment would timestamp command issue, receipt, driver commitment and actuator onset. [Deployment handoff](../../docs/ubuntu-ns3.md)
