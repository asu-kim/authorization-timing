# Moving a finished pallet to the shipping dock

## Evidence for the physical task

At Coca-Cola HBC Hungary, three industrial robot arms prepare pallets of beverages for customer orders. Automated guided vehicles move the completed pallets to the shipping area. This is a named deployment of both stages of the proposed example. MESH Automation describes another installation in which two Yaskawa arms stack cases from a packaging line and a vehicle carries full pallets to a stretch wrapper. DHL Supply Chain reports its own deployment of autonomous forklifts for handling pallets in contract logistics. Together these reports motivate a packaging line served by a logistics contractor. The assignment of the two robots to separate companies and the pickup permission described below are research assumptions. [Coca-Cola HBC Hungary case](https://discover.systemlogistics.com/wp-content/uploads/2023/03/Coca-Cola_Hungary_EN.pdf) · [MESH case](https://meshautomationinc.com/case_studies/open-top-case-palletizing/) · [DHL deployment](https://www.dhl.com/us-en/home/press/press-archive/2021/dhl-supply-chain-deploys-its-first-autonomous-forklifts-in-north-america.html)

| Research | What it establishes | How to use it in the paper |
| --- | --- | --- |
| Azadeh, de Koster, and Roy, Transportation Science (2019) | Reviews warehouse robotics, operations planning and coordination of subsystems. | Motivate coordination across warehouse operations. [Paper](https://doi.org/10.1287/trsc.2018.0873) |
| Zhu, Fu, and Zhou, European Journal of Operational Research (2024) | Studies how a robot arm stacks incoming cartons, including online packing decisions and executable arm movements. | Ground the first robot's task. Model its observable output as a completed pallet with an identifier and a carton count. [Paper](https://doi.org/10.1016/j.ejor.2024.02.007) |
| Walter, Karaman, Frazzoli, and Teller, IEEE/RSJ IROS (2010) | Validates a robotic forklift in pallet and truck interactions. | Ground the second robot's task. The LF experiment starts from a known pickup location. [Paper](https://doi.org/10.1109/IROS.2010.5652377) |
| Baglivo et al., Measurement Science and Technology (2011) | Studies autonomous pallet localization and pickup for industrial forklifts. | Cite for the terms *industrial forklift* and *pallet pickup*. [Paper](https://doi.org/10.1088/0957-0233/22/8/085502) |
| GS1 Logistic Label Guideline (2019) | Defines how to identify logistics units, including pallets, with a Serial Shipping Container Code. | Explain why a pickup request identifies a particular pallet. A short integer is sufficient in the example. [Guideline](https://www.gs1.org/docs/tl/GS1_Logistic_Label_Guideline.pdf) |

## What remains a research question

Remote authorization can add latency. Kini and Beznosov used request histories to obtain authorization decisions in advance. RFC 7662 explicitly discusses the risk that a cached decision can be used after revocation. Park and Sandhu formalized ongoing authorization in usage control. These works make an unqualified claim to have discovered a security–latency tradeoff untenable. [Kini and Beznosov](https://doi.org/10.1109/TPDS.2012.172) · [RFC 7662, Section 4](https://www.rfc-editor.org/rfc/rfc7662.html#section-4) · [Park and Sandhu](https://doi.org/10.1145/984334.984339)

Kim and Kim's TCRS 2025 presentation and corresponding IEEE Embedded Systems Letters article supply a model of real-time software that can recover from a detected fault by re-executing computation. SST supplies an authorization service that can be contacted from the example. The question linking the two is when an observation available to the controller, such as a reported failure or the absence of expected completion, gives it enough time to request a new decision before the pickup deadline. This is a candidate technical contribution with explicit assumptions about clock, observations and delay. [TCRS presentation](https://hokeun.github.io/slides/TCRS_2025_Slides_Kim.pdf) · [IEEE paper](https://doi.org/10.1109/LES.2025.3595517) · [SST paper](https://doi.org/10.1145/3054977.3054980)

## One example for all three experiments

A beverage manufacturer operates a palletizing robot. A logistics contractor operates an autonomous forklift. Their shared job is to deliver pallet 204, containing 12 cartons, to loading dock 3 for shipping order 17. The manufacturer can place the shipment on hold, for example after discovering a labeling error. Its authorization service then denies a new request for pickup permission. A robot that already obtained permission may still consider its previous decision recent enough. The difference becomes visible at one precise event, issuance of the forklift pickup command.

1. **Re-execution.** A detected computation fault interrupts preparation of the command. Compare checking permission on the failure report with checking at completion or relying on the initial decision.
2. **Timer.** Withhold a new request on ordinary jobs if the command is ready by the expected completion time. Compare with an early check on every job when authorization replies take longer.
3. **Shipment on hold.** Place the shipment on hold during computation. Compare a cached decision with a required new decision before pickup. Include matching cases in which the shipment remains approved.

A wrong pallet or carton count should suppress the pickup even with a grant. Report deadline misses, supplemental requests per job, and pickups issued after an acknowledged hold separately. A synthetic millisecond deadline applies to issuing the software command. Travel to the loading dock is a separate event. These settings imply no measured warehouse response time or safety guarantee. In particular, revocation can still occur between a successful authority check and the actual pickup.

## Bibliography and terminology

The companion BibTeX file includes the technical literature, the industry cases, and the TCRS talk, with separate citation keys. The terms *palletizing robot*, *autonomous forklift*, *shipping area* and *re-execution* occur directly in the cited works or the author's presentation. Reviews, an integrator's report and a logistics operator's report support different claims. This is a focused review for choosing a running example, with no estimate of installation prevalence or claim of exhaustive research coverage.
