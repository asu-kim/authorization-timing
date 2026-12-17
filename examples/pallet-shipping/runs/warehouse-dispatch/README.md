# Warehouse dispatch

The manufacturer reports a completed pallet. The contractor verifies the identifier, checks the carton count and assigns a dock. A hold can take effect before the controller issues the pickup command. In the main order, order 17 calls for pallet 204, 12 cartons and dock 3. The [timing sources and assumptions](../../LITERATURE.md#timing-of-a-pickup-and-delivery) and [LF sources](../../warehouse/) define the same schedule for all three programs.

## Schedule

| Event | Seconds from task start |
| --- | ---: |
| Pallet reported, initial grant available | 0 |
| Identifier collection complete, optional automatic hold requested, or fixed check on the timer test | 5 |
| Successful identifier and carton checks without failure | 5.5 and 6 |
| Dock assignment complete without failure, conditional timer checks for completion | 6.5 |
| Last-segment failure reported, if injected | 6.6 |
| Latest issue with an initial decision evaluated at time zero | 7 |
| Command ready after one failed attempt | 7.1 |
| Inclusive deadline for command issue | 7.5 |

The forklift begins simulated pickup only after issue. It finishes lifting 30 s later and reaches the dock after another 30 s. The manufacturer acknowledges arrival. LF records ordered events separately even when they have the same logical time. The actual elapsed time between two reactions can differ from the modeled interval because the host may process either event late.

## Evidence

- [20 simulations](lf-logical/summary.csv) use elapsed LF logical time with `--fast true`. All outcomes and request times matched. All CSVs were reproduced byte for byte in a second build. [Re-execution](lf-logical/report-last.csv) produced exactly one pickup at 7.1 s, lift completion at 37.1 s and arrival and acknowledgment at 67.1 s. The initial scan was retained. The [delayed observation](lf-logical/timer-delayed.csv) caused an unnecessary request at 6.5 s, with issue at the inclusive freshness limit.
- [Policy checks](verification.txt) use the independent verifier on a 0.1 s grid. With the last failure, a request at completion tolerates a response of 0.4 s, one on the report tolerates 0.9 s, the conditional timer 1 s and a fixed request at 5 s 2.5 s. The verifier checked those four boundaries and the next longer response. It also minimized the extra requests in the execution without failure, obtaining zero at 1 s and one at 1.1 s. Simulated delays test these limits. All live requests use the actual service.
- [Ten Mac tests](live-mac/summary.csv) record physical time from task start with `CLOCK_MONOTONIC` and normal LF clock synchronization. The [SST audit](live-mac/sst-audit.csv) records the verdicts. The five additional authorization exchanges took 5.766–9.939 ms from `request` to `reply`. These observations do not establish a network bound.
- [Alternate order in LF](alternate-lf/permitted-recheck.csv) and [on the Mac](alternate-mac/permitted-recheck.csv) changed all four order fields. Order 29 delivered pallet 517 with 18 cartons to dock 7. In the live test the controller issued at 6.510278 s, pickup started at 6.510283 s, the forklift arrived at 66.515516 s and the manufacturer acknowledged order 29 at 66.515540 s.
- [Separate delegation test](delegation-mac/delegation.csv) starts with no delegation on a fresh Auth101 instance. Requests before delegation, after delegation, after revocation and after renewed delegation returned denial, grant, denial and grant. The contractor Node1 requests a session key for ResourceA from the manufacturer's SST authentication and authorization entity with identifier 101. Node0 controls delegation. Service permission applies to one active order in this application. It does not cryptographically identify the pallet.
- [Figures](figures/) contain native reactor diagrams, vector sequences, the comparison of all three programs and a separate Mac timing plot. The [overview](figures/shipping-overview-lf.pdf) uses the same timer program with port labels hidden.

### Live results

Seconds from task start are shown for each recorded case. A dash means the event did not occur.

| Case | Issue or suppression | Start of pickup | Arrival at dock | Outcome |
| --- | ---: | ---: | ---: | --- |
| [Check at completion](live-mac/finish-last.csv) | 7.110824 | 7.110827 | 67.114375 | Delivered after re-execution |
| [Check on failure report](live-mac/report-last.csv) | 7.103270 | 7.103275 | 67.103426 | Delivered after re-execution |
| [Conditional timer](live-mac/timer-healthy.csv) | 6.504820 | 6.504825 | 66.504914 | Delivered without an extra request |
| [Fixed timer](live-mac/fixed-healthy.csv) | 6.502661 | 6.502665 | 66.501685 | Delivered with one extra request |
| [Hold, cached](live-mac/revoked-cached.csv) | 6.504996 | 6.505003 | 66.502750 | **Policy violation** |
| [Hold, fresh check](live-mac/revoked-recheck.csv) | 6.509380 | — | — | Denied |
| [Permitted, cached](live-mac/permitted-cached.csv) | 6.503082 | 6.503091 | 66.500325 | Delivered |
| [Permitted, fresh check](live-mac/permitted-recheck.csv) | 6.510638 | 6.510642 | 66.515783 | Delivered |
| [Incorrect identifier](live-mac/wrong-pallet.csv) | 6.504242 | — | — | Wrong pallet |
| [Missing carton](live-mac/missing-carton.csv) | 6.505103 | — | — | Incomplete load |

The simulated 0.5 s response to a check at completion would arrive at 7.6 s. The live check took only 5.766 ms, so the same policy succeeded. The cached case issued 1.483809 s after the hold acknowledgment at 5.021187 s. With a 9.181 ms setup interval, only 6.514177 s had elapsed since the initial request, within the 7 s freshness requirement. A fresh check after the acknowledgment at 5.014409 s in the other held case returned a denial. A new grant can itself precede a later hold.

The [Linux traces](../../reference/live/) and [earlier Mac traces](../mac-shipping-baseline/) use the earlier deadlines. The Linux comparison does not use the new schedule. The 42 ms [controller benchmark](../../../../README.md#timing-measurements) is also separate.

## Reproduction

The recorded host was a MacBook Pro (Mac17,8) with Apple M5 Pro, macOS 26.5.2 (25F84), arm64, Apple Clang 21.0.0, CMake 4.3.4, Python 3.12.0 and LF 0.13.0 (`lfc`, `lff`, `lfd`). The service used SST v2.1.0 at `9831f2c044f5b63a93c20fab59f1e7fa4ed48c13`, OpenJDK 17.0.19, Node.js 26.0.0 and cryptography 49.0.0. Plotting used Inkscape 1.4.4, Matplotlib 3.11.1 and pypdf 6.16.2. Each manifest records input hashes, the clock and settings. No credentials or service database are included.

Run from the repository root with a new output directory. The offline simulations use the C target and the locally installed LF tools. The verifier reads the four completion traces and four boundary cases. The two summary commands read the archived measurements.

~~~sh
tool=examples/pallet-shipping/experiment.py
out=build/warehouse-dispatch
python3 -B "$tool" --warehouse model --out "$out/lf-logical"
python3 -B "$tool" --warehouse model --out "$out/alternate-lf" \
    --order-id 29 --pallet 517 --cartons 18 --dock 7 --case permitted-recheck
python3 -B scripts/check_warehouse.py --traces "$out/lf-logical"
python3 -B scripts/check_bound.py
python3 -B scripts/model.py --out "$out/controller-model"
python3 -B scripts/summarize_timing.py
python3 -B scripts/summarize_timing.py --baseline
~~~

Use the [local SST preparation instructions](../../../../README.md#repeat-the-measurements) for a new installation. This run reused the prepared loopback deployment with the same verified Auth JAR as the Mac baseline. Run the live commands serially. They use the real clock and take about nine minutes. For offline regeneration, set `out=examples/pallet-shipping/runs/warehouse-dispatch` and run only the final command with a fresh destination.

~~~sh
python3 -B "$tool" --warehouse live --out "$out/live-mac" \
    --case finish-last --case report-last --case timer-healthy --case fixed-healthy \
    --case revoked-cached --case revoked-recheck --case permitted-cached --case permitted-recheck \
    --case wrong-pallet --case missing-carton
python3 -B "$tool" --warehouse live --out "$out/alternate-mac" \
    --order-id 29 --pallet 517 --cartons 18 --dock 7 --case permitted-recheck
python3 -B "$tool" --warehouse delegation --out "$out/delegation-mac"
python3 -B "$tool" --warehouse figures --traces "$out/lf-logical" \
    --live-traces "$out/live-mac" --out build/warehouse-figures
~~~

Run `lff *` and `lff --check *` in each affected LF source directory after editing. The source here is derived from the standalone Playground example at `2d79c605b7efe0a38fc183f051cc8363fb9c7ab5`. Omitting `--warehouse` selects that earlier example in the Playground submodule. Its recorded traces and time scales are preserved.
