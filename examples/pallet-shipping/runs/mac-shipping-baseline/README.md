# Mac shipping baseline

This run used a MacBook Pro `Mac17,8`, Apple M5 Pro, 18 cores and 24 GB RAM, on arm64 macOS 26.5.2 build 25F84. The LF programs used `lfc` and `lfd` 0.13.0, CMake 4.1.3, Apple Clang 21.0.0 at `/usr/bin/clang` and one LF worker. Python 3.12.0 drove the cases. Live SST used OpenJDK 17.0.19, Node.js 26.0.0 and Python cryptography 49.0.0. Figures used Inkscape 1.4.4, Matplotlib 3.11.1 and pypdf 6.16.2. The PDFs were compiled with TeX Live 2026, latexmk 4.88 and BibTeX.

The bundle archive SHA-256 was `981013cd933d6b809397888c80c8ff4b6282a608ace6445850a76e8df4a36d49`. The runs record the LF entry points, C headers and runner hashes. Pinned LF was `29e0a7efc191070de369601ffe3b7068295e713c`, including reactor-c `b6fd23cd5f1681f654a42d7de5c68f0e4be19f8e`. IoTAuth was `9831f2c044f5b63a93c20fab59f1e7fa4ed48c13`, with the prepared loopback Auth101 JAR SHA-256 `d91887b468eca7c9a676c2287ac5d71c061471ec97320ad595537f8a1718332e`. The supplied Linux JAR has its own hash in its manifest.

## Settings and results

Order 17 used pallet 204, 12 cartons and dock 3. The logical programs used a 35 ms freshness requirement, a 42 ms command deadline for re-execution and the timer, a 32 ms deadline for the hold program and 100 ms of simulated travel. In the live cases `--scale 5` sets the corresponding durations to 175, 210, 160 and 500 ms, respectively. The actual SST exchanges were measured on the host monotonic clock. The adapter counted one pre-job Auth check for each case, independently of supplemental requests and management operations. The experiment allowed one active order and mapped a grant for the service group `ResourceA` to that order locally.

| Evidence | Outcome |
| --- | --- |
| [20 logical cases](model/summary.csv) | The Mac summary matches the bundled logical summary byte for byte. In [the last-failure report trace](model/report-last.csv), the grant arrives at 35 ms, the command is issued once and simulated pickup begins at 41 ms. The forklift arrives at dock 3 and the manufacturer acknowledges order 17 at 141 ms. |
| [10 Mac live cases](live-mac-retry/summary.csv) and [SST audit](live-mac-retry/sst-audit.csv) | The runner verified all ten jobs and the full audit. Five simulated deliveries were observed. Both invalid loads produced zero pickups and zero deliveries. The Linux reference records six simulated deliveries. Nine case outcomes match. |
| [Held, cached](live-mac-retry/revoked-cached.csv) | Auth acknowledged the hold at 61.113 ms. The gate issued at 125.020 ms, before the 160 ms deadline and 132.269 ms after the request, within the required 175 ms. Pickup started at 125.023 ms, arrived at dock 3 at 624.052 ms, and was acknowledged at 624.078 ms. Command issue after the hold violated the pickup policy. |
| [Held, fresh check](live-mac-retry/revoked-recheck.csv) | Auth acknowledged the hold at 50.474 ms. Ordinal 1 received an explicit denial and the gate recorded denial at 129.733 ms. Pickup and delivery did not occur. |
| [Permission unchanged, fresh check](live-mac-retry/permitted-recheck.csv) | The grant permitted issue at 130.679 ms, simulated pickup at 130.684 ms, dock arrival at 634.586 ms and acknowledgement at 634.606 ms. The cached control delivered as well. |
| [Alternate logical](alternate-model/summary.csv) and [alternate Mac live](alternate-live-mac/summary.csv) | Order 29, pallet 517, 18 cartons, dock 7. The fresh check allowed issue at 28 ms logical and 130.260 ms physical. The Mac recorded pickup at 130.262 ms, dock 7 arrival at 633.720 ms and acknowledgement of order 29 at 633.739 ms. |

The [Mac last-failure report trace](live-mac-retry/report-last.csv) exposes the timing difference. The report was observed at 155.409 ms, the Auth reply arrived at the adapter client at 159.755 ms, and the reply was visible in LF at 159.777 ms. The final checkpoint was visible at 210.027 ms, the command at 210.037 ms and the gate recorded `late` at 210.040 ms. The Linux run issued at 205.134 ms. The three Mac same-setting repeats recorded `late` at 210.020, 210.031 and 210.051 ms with the grant visible at least 42 ms earlier. The command was already late when it became available. The Linux and LF logical expectations were retained. These are individual observations of the timed LF reactions and supply no worst-case Mac scheduling bound. [Linux reference trace](../../reference/live/report-last.csv) · [Repeat 1](report-last-diagnostic-1/report-last.csv) · [Repeat 2](report-last-diagnostic-2/report-last.csv) · [Repeat 3](report-last-diagnostic-3/report-last.csv)

## Original commands

These commands document the baseline checkout and its original CLI. For the current standalone model, SST and figure commands, see [runner verification](../standalone-runner-check/README.md#reproduction).

From the workspace root, inspect the installed checkouts and unpack the bundle. The default dry run planned 85 file changes. The files-only dry run planned 82 and was applied. This allowed selective edits to the catalog and manuscript and a DOI/title bibliography merge. The nested checkouts and Auth101 deployment already existed.

~~~sh
workspace=$(pwd -P)
exp="$workspace/podc-2027-experiments"
play="$exp/third_party/playground-lingua-franca"
demo="$play/examples/C/src/pallet-shipping"
record="$exp/examples/pallet-shipping"
git -C "$exp" submodule status
git -C "$play" branch --show-current
unpack=$(mktemp -d /tmp/podc-shipping.XXXXXX)
unzip -q "$workspace/LF_SST_Examples.zip" -d "$unpack"
bundle="$unpack/lf-sst-examples"
python3 "$bundle/setup.py" --workspace "$workspace" --check
python3 "$bundle/setup.py" --workspace "$workspace" --files-only --check
python3 "$bundle/setup.py" --workspace "$workspace" --files-only
~~~

Use an unused destination for a repeat run. The baseline is archived here as `mac-shipping-baseline`. The default environment denied even an ephemeral loopback bind with errno 1. Its first live attempt with `--out "$run/live-mac"` stopped before starting Auth. The commands below ran with loopback socket access and reused the prepared fixture on ports 21900–21903. The runner tears down the disposable processes on exit. [Initial bind attempt](live-mac-command.log)

~~~sh
run="$record/runs/mac-shipping-baseline-repeat"
mkdir -p "$run"
export CC=/usr/bin/clang
python3 "$demo/run.py" model --out "$run/model"
python3 "$demo/run.py" model --out "$run/alternate-model" \
  --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7

python3 "$demo/run.py" live --experiments "$exp" --scale 5 --out "$run/live-mac-retry" \
  --case finish-last --case report-last --case timer-healthy --case fixed-healthy \
  --case revoked-cached --case revoked-recheck --case permitted-cached --case permitted-recheck \
  --case wrong-pallet --case missing-carton
python3 "$demo/run.py" live --experiments "$exp" --scale 5 --out "$run/alternate-live-mac" \
  --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7
for trial in 1 2 3; do
  python3 "$demo/run.py" live --experiments "$exp" --scale 5 \
    --out "$run/report-last-diagnostic-$trial" --case report-last
done

MPLCONFIGDIR="$unpack/matplotlib" python3 "$demo/run.py" figures \
  --traces "$run/model" --live-traces "$run/live-mac-retry" --out "$run/figures"

paper_figures="$workspace/podc-2027-paper/examples/pallet-shipping/figures"
for name in re-execution timer revocation; do
  cp "$run/figures/shipping-$name-lf.svg" "$demo/$name/program.svg"
  cp "$run/figures/shipping-$name-sequence.pdf" "$demo/$name/execution.pdf"
  cp "$run/figures/shipping-$name-lf.pdf" "$run/figures/shipping-$name.pdf" "$paper_figures/"
done
cp "$run/figures/shipping-companies.pdf" "$run/figures/shipping-policy-comparison.pdf" \
  "$run/figures/shipping-revocation-live.pdf" "$paper_figures/"
make -C "$workspace/podc-2027-paper" paper indin
~~~

The figure runner uses `lfd` on the same `.lf` sources that `lfc` compiled, Inkscape to export the native diagrams as PDFs, and the CSVs to render the sequences. The native Inkscape CLI aborted inside the sandbox and exported successfully with local execution approval. The [vector artifact directory](../../figures/) holds the standalone diagrams and sequences. The [bundled Linux traces](../../reference/live/) and [bundled logical traces](../../reference/model/) retain their original manifests.
