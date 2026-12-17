# Standalone Playground and live runner verification

The [Playground runner](../../../../third_party/playground-lingua-franca/examples/C/src/pallet-shipping/run.py) handles the self-contained LF programs. The [experiment runner](../../experiment.py) supplies optional SST v2.1.0 checks and figure regeneration. The three LF entry points, shared LF library and C headers match the [direct delivery and delegation run](../direct-delivery-sst-delegation/README.md). The adapter and CLI paths changed. The manifests identify the sources actually used.

## Logical runs

A clean copy of the example outside either repository compiled with LF 0.13.0 and ran twice with Python 3.12.0 in isolated mode without site packages. Extracting the local `build/pallet-shipping-standalone.zip` into another empty directory reproduced the same 20 cases and alternate order. All 20 case CSVs and the summary matched the [baseline](../mac-shipping-baseline/model/) byte for byte. The [workspace suite](model/summary.csv) and [alternate order](alternate-model/permitted-recheck.csv) also passed. The clock is LF logical time.

## Live Mac results

The MacBook Pro Mac17,8 used an Apple M5 Pro, arm64 macOS 26.5.2 (25F84), Apple Clang 21.0.0, CMake 4.3.4 and one LF C worker. The prepared Auth101 fixture used the pinned SST v2.1.0 revision `9831f2c044f5b63a93c20fab59f1e7fa4ed48c13` with the same loopback-only server and JAR digest as the baseline. Clients and server used Python 3.12.0 with cryptography 49.0.0, Node.js 26.0.0 and OpenJDK 17.0.19. Figures used LF 0.13.0, Inkscape 1.4.4, Matplotlib 3.11.1 and pypdf 6.16.2.

The [ten live cases](live-mac/summary.csv) used a monotonic clock, five physical milliseconds per unit and no artificial network delay. All ten terminal outcomes agreed with the [Linux reference](../../reference/live/summary.csv). The [authority audit](live-mac/sst-audit.csv) matched the Mac baseline. One terminal outcome differed from that baseline. The report-triggered check allowed issue before the 210 ms deadline on this attempt. Three repeats used the same case and scale.

| Last-segment failure | Grant visible (ms) | Command visible (ms) | Gate action (ms) |
| --- | ---: | ---: | --- |
| [Suite](live-mac/report-last.csv) | 165.275 | 206.638 | Issued at 206.645 |
| [Repeat 1](report-last-repeat-1/report-last.csv) | 166.045 | 210.034 | Withheld at 210.039 |
| [Repeat 2](report-last-repeat-2/report-last.csv) | 167.786 | 210.037 | Withheld at 210.041 |
| [Repeat 3](report-last-repeat-3/report-last.csv) | 167.204 | 206.425 | Issued at 206.432 |

All four grants were timely. Issue depended on when the completed command became visible. The paper reports these four trials separately. The [original Mac measurements](../mac-shipping-baseline/README.md) and their three repeats remain unchanged. This comparison establishes no timing bound.

The [cached job](live-mac/revoked-cached.csv) violated the hold policy. Acknowledgement at 59.771 ms preceded issue at 124.772 ms and pickup at 124.776 ms. Dock arrival and acknowledgement followed at 622.242 and 622.259 ms. The [required check](live-mac/revoked-recheck.csv) denied the held shipment at 125.325 ms. With [permission unchanged](live-mac/permitted-recheck.csv) the fresh check allowed delivery. The incorrect pallet and incomplete load produced no pickup or delivery. The [alternate order](alternate-live-mac/permitted-recheck.csv) delivered pallet 517 with 18 cartons to dock 7. The [separate delegation test](delegation-mac/delegation.csv) recorded denial, grant, denial and grant for the same subject and resource.

## Reproduction

Run from the workspace root with the prepared deployment in the experiments checkout. The first run used `build/standalone-shipping-verification`. Repeats append a number to protect the recorded traces. The figure command verifies the input hashes before rendering.

~~~sh
set -e
exp=indin-2027-experiments
demo="$exp/third_party/playground-lingua-franca/examples/C/src/pallet-shipping"
runner="$exp/examples/pallet-shipping/experiment.py"
base="$exp/build/standalone-shipping-verification"
out="$base"
trial=1
while [ -e "$out" ]; do
  trial=$((trial + 1))
  out="$base-$trial"
done
python_bin=/Users/hokeun/.pyenv/versions/3.12.0/bin/python3
export CC=/usr/bin/clang
(cd "$demo" && lff *)
"$python_bin" -I -S -B "$demo/run.py" model --out "$out/model"
"$python_bin" -I -S -B "$demo/run.py" model --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7 --out "$out/alternate-model"
"$python_bin" -B "$runner" live --scale 5 --out "$out/live-mac" \
    --case finish-last --case report-last --case timer-healthy --case fixed-healthy \
    --case revoked-cached --case revoked-recheck --case permitted-cached --case permitted-recheck \
    --case wrong-pallet --case missing-carton
"$python_bin" -B "$runner" live --scale 5 --out "$out/alternate-live-mac" \
    --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7
"$python_bin" -B "$runner" delegation --out "$out/delegation-mac"
MPLCONFIGDIR="$out/mpl" "$python_bin" -B "$runner" figures \
    --traces "$out/model" --live-traces "$out/live-mac" --out "$out/figures"
for trial in 1 2 3; do
  "$python_bin" -B "$runner" live --scale 5 --case report-last --out "$out/report-last-repeat-$trial"
done
~~~

For an independent copy with no access to Python site packages, run the following from the workspace root. The commands require the LF CLI, CMake, a C compiler and Python 3.10 or newer. The model runner explicitly disables the optional adapter, even if the calling shell sets its port.

~~~sh
demo=indin-2027-experiments/third_party/playground-lingua-franca/examples/C/src/pallet-shipping
copy=$(mktemp -d)
mkdir "$copy/pallet-shipping"
(cd "$demo" && tar -cf - README.md run.py lib re-execution timer revocation) | (cd "$copy/pallet-shipping" && tar -xf -)
cd "$copy/pallet-shipping"
export CC=/usr/bin/clang SHIP_PORT=1
python3 -I -S -B run.py model
python3 -I -S -B run.py model
python3 -I -S -B run.py model --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7 --out runs/alternate-order
~~~
