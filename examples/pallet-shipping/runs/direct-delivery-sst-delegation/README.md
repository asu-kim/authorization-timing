# Delegation, revocation and LF delivery feedback

MacBook Pro Mac17,8 · Apple M5 Pro · arm64 · macOS 26.5.2 (25F84)

The three shipping programs now deliver directly to two receivers. The manufacturer's robot acknowledges the delivery and a separate reaction in AccessControl completes the job. Only the earlier decision reaction can emit a pickup command. The delivery reaction has no output, so the return connection adds no microstep. The modeled travel interval and the timer's equal-time completion rule are unchanged.

## Live authorization control

On a fresh copy of Auth101, the same Node1 client requested one new session key for ResourceA four times. Node0 issued each policy change and waited for Auth101 to acknowledge it. The adapter checked the grantee and service on delegation and matched the revocation to the delegated policy identifier. [Ordered operations and replies](delegation-mac/delegation.csv) · [Manifest](delegation-mac/manifest.json)

| State when Node1 requested a key | Result |
| --- | --- |
| Before delegation | Denied |
| After delegation | Granted |
| After revocation | Denied |
| After renewed delegation | Granted |

The first request ran before any job setup could install a grant. Only an explicit refusal from the pinned service counts as denial. Timeout, configuration and protocol failures fail the run. The timestamps use a monotonic clock relative to the start of the test. This separate control has no LF job, pickup or command deadline. It measures permission to obtain a new key for a service. The adapter maps this permission to one active order during the shipping tests. It provides no cryptographic binding to a pallet.

## Shipping checks

- All 20 [logical cases](model/summary.csv) and their event CSVs matched the [Mac shipping baseline](../mac-shipping-baseline/model/) byte for byte. In [report-last](model/report-last.csv) the controller reported failure at 31 ms and received the grant at 35 ms. It issued one command at 41 ms. Exactly one simulated pickup began at 41 ms. Arrival at dock 3 and acknowledgement for order 17 followed at 141 ms.
- All ten [live Mac outcomes](live-mac/summary.csv) and the [SST audit](live-mac/sst-audit.csv) reproduced the baseline Mac outcomes and audit. Nine outcomes agreed with the [recorded Linux run](../../reference/live/summary.csv). The [Mac report case](live-mac/report-last.csv) had a grant available at 165.160 ms, a visible command at 210.027 ms and a late decision at 210.031 ms against a 210 ms deadline. The Linux run issued at 205.134 ms. No new Linux measurements were made.
- For [cached access](live-mac/revoked-cached.csv), the hold acknowledgement at 52.172 ms preceded issue at 123.817 ms with 128.449 ms elapsed since the request. The on-time issue violated the hold. Simulated pickup began at 123.820 ms. Dock arrival and acknowledgement occurred at 624.649 and 624.667 ms. The [required check](live-mac/revoked-recheck.csv) denied the held shipment at 129.026 ms. With [permission unchanged](live-mac/permitted-recheck.csv), issue at 133.772 ms led to acknowledgement at 638.396 ms. Neither [wrong pallet](live-mac/wrong-pallet.csv) nor [missing carton](live-mac/missing-carton.csv) caused pickup or delivery.
- Order 29 used pallet 517, 18 cartons and dock 7 in [logical](alternate-model/permitted-recheck.csv) and [live](alternate-live-mac/permitted-recheck.csv) runs. The Mac trace shows issue at 127.545 ms, simulated pickup at 127.549 ms, dock arrival at 631.184 ms and acknowledgement at 631.196 ms.

The paper retains the original physical shipping timings. The new delegation test is separate from the ten jobs. The main LF example uses logical milliseconds. Live shipping traces use job-relative monotonic time, with 5 ms per scenario unit, deadlines of 210 or 160 ms, a 175 ms freshness requirement and 500 ms of modeled travel. No network delay was added.

## Environment and commands

The experiments checkout was `0b5ecb0`. The Playground working tree was based on `c0f77288fcc1cefd8c517fa5359c55fd8e4e7c96` on `auth`. The manifests hash the actual runner and program sources. The [SST v2.1.0](https://github.com/iotauth/iotauth/tree/v2.1.0) checkout and gitlink both selected `9831f2c044f5b63a93c20fab59f1e7fa4ed48c13`. The prepared fixture uses loopback ports 21900–21903 and a temporary database copy. Of 147 checked Java and client source files, only the server listener bindings differed from the tagged tree. The JAR SHA-256 was `d91887b468eca7c9a676c2287ac5d71c061471ec97320ad595537f8a1718332e`.

LF 0.13.0 (C target, one worker), Apple Clang 21.0.0, CMake 4.3.4, Python 3.12.0, cryptography 49.0.0, Node.js 26.0.0, OpenJDK 17.0.19, Matplotlib 3.11.1, pypdf 6.16.2 and Inkscape 1.4.4. The manuscript used TeX Live 2026, pdfTeX 1.40.29, BibTeX 0.99e and latexmk 4.88.

Run from the workspace root with the prepared directory selected in `indin-2027-experiments/build/sst-deployment`. The commands below use a new destination on each repeat. The five recorded trace folders are preserved here. The commands use the current split runner. The archived manifests retain the hashes of the earlier combined runner. The figure command reads those same logical and Mac CSVs and validates their LF source hashes.

~~~sh
set -e
exp=indin-2027-experiments
demo="$exp/third_party/playground-lingua-franca/examples/C/src/pallet-shipping"
runner="$exp/examples/pallet-shipping/experiment.py"
out=$(mktemp -d "$exp/build/direct-delivery-sst-delegation.XXXXXX")
python_bin=/Users/hokeun/.pyenv/versions/3.12.0/bin/python3
git -C "$exp/third_party/iotauth" describe --tags --exact-match
git -C "$exp/third_party/iotauth" rev-parse 'v2.1.0^{commit}'
(cd "$demo" && lff *)
export CC=/usr/bin/clang
"$python_bin" -B "$demo/run.py" model --out "$out/model"
"$python_bin" -B "$runner" live --scale 5 --out "$out/live-mac" \
    --case finish-last --case report-last --case timer-healthy --case fixed-healthy \
    --case revoked-cached --case revoked-recheck --case permitted-cached --case permitted-recheck \
    --case wrong-pallet --case missing-carton
"$python_bin" -B "$runner" live --scale 5 --out "$out/alternate-live-mac" \
    --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7
"$python_bin" -B "$demo/run.py" model --out "$out/alternate-model" \
    --case permitted-recheck --order-id 29 --pallet 517 --cartons 18 --dock 7
"$python_bin" -B "$runner" delegation --out "$out/delegation-mac"
MPLCONFIGDIR="$out/mpl" "$python_bin" -B "$runner" figures \
    --traces "$out/model" --live-traces "$out/live-mac" --out "$out/figures"
make -C indin-2027-paper all expanded
~~~
