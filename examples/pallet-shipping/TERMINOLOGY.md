# Terms used in the robot examples

| Term | Meaning here | Evidence |
| --- | --- | --- |
| Palletizing robot | The manufacturer's robot arm that stacks the cartons on a pallet. | [MESH installation](https://meshautomationinc.com/case_studies/open-top-case-palletizing/) and [Zhu et al., 2024](https://doi.org/10.1016/j.ejor.2024.02.007). |
| Autonomous forklift | The logistics contractor's vehicle that picks up the full pallet and transports it to shipping. | [DHL deployment](https://www.dhl.com/us-en/home/press/press-archive/2021/dhl-supply-chain-deploys-its-first-autonomous-forklifts-in-north-america.html) and [Walter et al., 2010](https://doi.org/10.1109/IROS.2010.5652377). |
| Pallet number | The identifier the controller matches against the shipping order. | The industry identifier for a logistics unit is an SSCC. The example uses a short integer. [GS1 guideline](https://www.gs1.org/docs/tl/GS1_Logistic_Label_Guideline.pdf). |
| Shipping dock | Where the contractor delivers the shipment. | [Coca-Cola HBC case, shipping area](https://discover.systemlogistics.com/wp-content/uploads/2023/03/Coca-Cola_Hungary_EN.pdf). |
| Re-execution | Running the failed part of the pickup computation again, starting from its saved state. | [Kim and Kim, TCRS 2025](https://hokeun.github.io/slides/TCRS_2025_Slides_Kim.pdf). |
| Revocation | Withdrawal of an authorization by the resource owner. | [SST documentation](https://iotauth.github.io/docs/intro) and [RFC 7662](https://www.rfc-editor.org/rfc/rfc7662.html#section-4). |
| Logical time | When an event is intended to occur. A reaction executes at a fixed logical time. | [LF time and timers](https://www.lf-lang.org/docs/writing-reactors/time-and-timers/) |
| Physical time | Time measured by the system clock. The live SST runs record elapsed physical time from job start with the host’s monotonic clock. | [LF time and timers](https://www.lf-lang.org/docs/writing-reactors/time-and-timers/) and [clock selection in the implementation](../../third_party/playground-lingua-franca/examples/C/src/pallet-shipping/lib/timing.h) |

By default, LF waits until physical time reaches the event’s logical time and processes it as soon as possible thereafter. Processing can start late. Physical time advances during a reaction even though its logical time stays fixed.

`PalletizingRobot`, `PickupController`, `AccessControl` and `AutonomousForklift` are names of LF reactors. `PickupController` prepares the command and `AccessControl` decides whether to issue it. A pickup command is the software output that lets the simulated forklift begin its work. The two-company agreement and the example shipment are defined in this study. Bibliographic sources and a fuller discussion are in LITERATURE.md.
