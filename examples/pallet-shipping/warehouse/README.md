# Pallet pickup and delivery

Run `python3 -B run.py model` here with LF 0.13.0, CMake, a C compiler and Python 3.12. This builds all three C-target LF programs, checks the 20 simulations and creates a new directory in `runs/`. The simulations require no SST service or other checkout.

| Program | Comparison |
| --- | --- |
| [PalletPickupReExecution](re-execution/PalletPickupReExecution.lf) | Check on the failure report, check at completion or reuse the initial grant. |
| [PalletPickupTimer](timer/PalletPickupTimer.lf) | Check at 5 s on every task or at 6.5 s only if the command is unavailable. |
| [PalletPickupRevocation](revocation/PalletPickupRevocation.lf) | Reuse a cached grant or require a fresh check with and without a shipment hold. |

The [timing sources](../LITERATURE.md#timing-of-a-pickup-and-delivery) explain the 5 s collection interval, three 0.5 s controller updates and separate lift and travel times. The [experiment record](../runs/warehouse-dispatch/README.md) gives the verified results, optional live SST commands and figure generation instructions. The runner reports milliseconds, the CSV timestamps use nanoseconds and the paper plots seconds. `Overview.java` is needed only for the compact LF diagram.

These programs adapt the [standalone Playground example](../../../third_party/playground-lingua-franca/examples/C/src/pallet-shipping/) at revision `2d79c605b7efe0a38fc183f051cc8363fb9c7ab5`. Its [license](LICENSE) is included.
