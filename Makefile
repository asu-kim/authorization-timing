PYTHON ?= $(shell if command -v pyenv >/dev/null; then pyenv which python3; else command -v python3; fi)
LFC ?= lfc
PAPER_DIR ?= ../indin-2027-paper
# Freeze the LF output once, so both logical replays and the Mac trial share a run.
MODEL_RUN ?= $(shell $(PYTHON) scripts/run_paths.py authorization-policy-sweep)
LF_RUN ?= $(shell $(PYTHON) scripts/run_paths.py lf-timer-baseline)
LF_RUN := $(LF_RUN)
SST_RUN ?= $(shell $(PYTHON) scripts/run_paths.py sst-permission-batches)
RUNTIME = third_party/lingua-franca/core/src/main/resources/lib/c/reactor-c
.PHONY: model lf mac sst sst-prepare paper-assets
model:
	$(PYTHON) scripts/model.py --out "$(MODEL_RUN)"
build/bin/Recovery: src/Recovery.lf src/gate.h
	mkdir -p build
	$(LFC) --external-runtime-path="$(abspath $(RUNTIME))" --compiler=/usr/bin/clang -o build src/Recovery.lf
build/bin/OneTaskReplay: src/OneTaskReplay.lf
	mkdir -p build
	$(LFC) --external-runtime-path="$(abspath $(RUNTIME))" --compiler=/usr/bin/clang -o build $<
lf: build/bin/Recovery build/bin/OneTaskReplay
	$(PYTHON) scripts/replay.py --out "$(LF_RUN)"
	$(PYTHON) scripts/measure.py lf --out "$(LF_RUN)"
mac: lf
	$(PYTHON) scripts/measure.py mac --out "$(LF_RUN)"
sst-prepare:
	bash scripts/prepare-sst.sh
SST_PYTHON ?= $(PYTHON)
sst: build/bin/Recovery
	$(SST_PYTHON) scripts/sst.py --output "$(SST_RUN)"
paper-assets:
	MPLCONFIGDIR="$(abspath build/mpl)" $(PYTHON) scripts/paper_assets.py "$(PAPER_DIR)"
