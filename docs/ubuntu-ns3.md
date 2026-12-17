# Ubuntu replay with live processes

Start from `iotauth_experiments` at `c54e0bd7b3c7a14e594f23f0f0dcc3d0b877d32d`. Use a disposable working copy on Ubuntu. The following describes the planned deployment.

| Input or entry point relative to that repository | Reuse |
|---|---|
| `network_sim/linux_containers/README.md`, `generateAll.sh`, `devList.txt` | Start with auth101 (wired 10.0.0.1, wireless 10.0.1.1) and net1.client (10.0.1.3). The baseline list also includes auth102 and two server/client pairs. |
| `network_sim/linux_containers/configScriptGenerator.js` | `generateAll.sh -d devList.txt` emits container configs, `host-port-assignments.txt` and `tapConfigs.txt`. The optional `-c` maps pairwise communication costs to Wi-Fi tap indices. Calibrate delay in time units in the ns-3 model. |
| `network_sim/linux_containers/templates/{lxc.conf,setup-virtual-network.sh,start-virtual-network.sh,stop-virtual-network.sh,teardown-virtual-network.sh,host-port-assignments.txt}.template` | Host-side veth/bridge/tap plumbing and host assignments. The template uses legacy LXC keys and host bind mounts. Adapt to a supported Ubuntu/LXC version in a dedicated VM. |
| `expConfigs/ns3Exp.input`, `expConfigs/expGraphGenerator.js`, `experiments/ccs2017/results_for_safe_things/2auth-no-migration/configs/{devList,commCosts}.txt` | Historical experiment input, address generation and an example cost matrix. |
| `network_sim/container_execution/{auth_execution,client_execution,server_execution}/` and `network_sim/linux_containers/templates/start-{auths,clients,servers}.sh.template` | Adapt generated launch scripts. `network_sim/container_execution/start-exp.sh` checks for `tap-mixed-sst`; its staged Auth kills and multi-minute waits implement a different workload. Use the single-job runner in this repository. |

## One link experiment

Start with pallet shipping order 17, pallet 204, 12 cartons and dock 3. Replay the same live schedules and permission controls, then cover failures at each checkpoint. Capture checkpoint, failure report, completion visibility, timer observation, request send, reply receipt, gate decision, simulated pickup and dock acknowledgement. The interval from computation finish to command visibility and the timer delivery lag both affect the available authorization budget. [Pallet shipping suite](../examples/pallet-shipping/README.md)

1. Rebuild the pinned LF programs for Linux. Run the contractor's LF controller, simulated robots and SST adapter in `net1.client`. Route the Node1 requests to the manufacturer's Auth101 at 10.0.1.1 in the isolated topology. Keep the LF-to-adapter path on loopback as in the Mac run. Use separate pre-job grants for each trial. Record Node0's in-job hold and its acknowledgement for the held cases, with the same unchanged-permission controls.
2. Attach the generated `tap-net1.client` and Auth Wi-Fi TAP (check the generated names in `tapConfigs.txt`) via TapBridge in the real-time ns-3 scenario. Locate/pin the compatible `tap-mixed-sst` driver first. This checkout contains configuration and launch scripts, but no matching C++ driver. Hold rates and topology fixed, sweep calibrated path latency then add queue occupancy or competing traffic at the modeled bottleneck. Record directional delay, rate, queue discipline/size, drops, load, seed and observed request/reply time. Disable the Mac service sleeps in network runs.
3. First establish a zero-added-delay control with the ten live cases. Pair subsequent runs by schedule and permission state. Use separate warm-ups and record the seed and replicate count. Add per-hop observations alongside the job-relative CSV fields, `source=ubuntu-live-sst`, host/kernel, scheduler, sync uncertainty, topology revision and real-time simulator lag. Sweep hold acknowledgement before a fresh check, while a reply is in flight and after a grant but before command issue. Record the denominator for each policy and permission state. Preserve the earlier `scenarios/one-task.json` and `scripts/measure.py` as calibration inputs.
4. An event-only ns-3 simulation can advance virtual time without waiting. Use its simulated events for model comparisons. TAP-connected LF and Java processes use real clocks and need ns-3 real-time scheduling. Tag all reported times by clock domain and record overruns of the real-time scheduler.

## Actuator board

Timestamp immediately at the board's output latch or driver commit and measure electrical onset separately with a logic analyzer or GPIO strobe. Prefer a request initiated and a response consumed at that gate, so elapsed age and RTT use one monotonic clock. For split clocks, calibrate offset and drift against a common reference (e.g. hardware PTP), bound pairwise error including timestamp placement and transport to the actuator, and add the uncertainty to the estimated age and release time before admitting an output. A common capture clock across release and actuation provides an independent deadline check.

## Earlier workload plan

The November plan considered instrumenting the pinned Playground's `examples/C/src/rosace/fault-tolerance/RosaceControllerWithReExecution.lf`. Its `VaControl50` instance produces an engine command from two segments under a 20 ms period and deadline. The proposed observation boundary was `VaControl50OutHandler.delta_thc` before the command enters the aircraft simulator. The checkpoint and visibility instrumentation remains applicable to future workloads. [November handoff snapshot](https://github.com/hokeun/podc-2027-experiments/blob/70e698c/docs/ubuntu-ns3.md)
