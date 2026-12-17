"""Export the paper's vector figure and tables from the selected calibration runs."""
import csv
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RUNS = Path(__file__).resolve().parents[1] / "results/runs"
POLICIES = {"cached": "Initial only", "completion": "At completion", "report": "On failure report",
            "nominal": "Timer at 30 ms", "fixed": "Fixed at 6 ms"}


def summary(experiment):
    with (RUNS / experiment / "summary.csv").open() as stream:
        return list(csv.DictReader(stream))


def table(path, layout, headers, rows):
    lines = [r"\begin{tabular}{" + layout + "}", r"\toprule", *headers, r"\midrule"]
    for row in rows:
        lines.append(" & ".join(map(str, row)) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    path.write_text("\n".join(lines) + "\n")


def model_assets(paper):
    cells = {(r["policy"], int(r["receipt_delay_ms"])): r for r in summary("authorization-policy-sweep")
             if r["scenario"] == "reference"}
    delays = (1, 11, 12, 13, 35, 36)
    rows = []
    for policy, label in POLICIES.items():
        sample = [cells[policy, delay] for delay in delays]
        assert all(r["jobs"] == "12" and r["fault_free_jobs"] == "3" for r in sample)
        requests = {r["fault_free_requests"] for r in sample}
        assert len(requests) == 1
        rows.append([label, *(r["timely"] for r in sample), f"{requests.pop()}/3",
                     sum(int(r["age_violations"]) for r in sample)])
    table(paper / "tables/model-sweep.tex", "lrrrrrrrc", [
        r" & \multicolumn{6}{c}{Timely releases out of 12} & Healthy & Age \\",
        r"\cmidrule(lr){2-7}",
        r"Policy & 1 & 11 & 12 & 13 & 35 & 36 & requests & violations \\"], rows)

    fig, ax = plt.subplots(figsize=(6.1, 2.45), layout="constrained")
    for y, policy in enumerate(("fixed", "nominal", "report", "completion")):
        delays_ok = [d for (p, d), r in cells.items() if p == policy and r["timely"] == r["jobs"]]
        endpoint = max(delays_ok)
        assert cells[policy, endpoint + 1]["timely"] != cells[policy, endpoint + 1]["jobs"]
        r = cells[policy, endpoint]
        count = int(r["fault_free_requests"]) // int(r["fault_free_jobs"])
        color = "#a85224" if count else "#17647a"
        ax.hlines(y, 0, endpoint, lw=3.2, color=color)
        ax.plot(endpoint, y, "o", color=color, markersize=5)
        ax.text(endpoint + .85, y, f"{endpoint} ms  ·  {count} " +
                ("request" if count else "requests"), va="center", fontsize=9)
    ax.set(yticks=range(4), yticklabels=[POLICIES[p] for p in ("fixed", "nominal", "report", "completion")],
           xticks=range(0, 41, 5), xlim=(0, 45), ylim=(-.55, 3.55),
           xlabel="Worst-case request/response delay (ms)")
    ax.tick_params(axis="y", length=0, pad=8)
    ax.spines[["left", "right", "top"]].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#dfdfdf", linewidth=.7)
    fig.savefig(paper / "figures/request-bounds.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def physical_assets(paper):
    cells = {(r["policy"], int(r["fault"]), int(r["injected_ms"])): r for r in summary("lf-timer-baseline")}
    labels = {"timer": "Timer at 30 ms", "timer-allowance": "Timer at 34 ms", "fixed": "Fixed at 6 ms"}
    rows = []
    for delay in (11, 13):
        for policy, label in labels.items():
            healthy, first, last = (cells[policy, fault, delay] for fault in (0, 1, 3))
            assert all(r["n"] == "30" for r in (healthy, first, last))
            rows.append([delay, label, healthy["requests"], healthy["dispatch"], first["dispatch"],
                         last["dispatch"], f'{float(last["rtt_p50_ms"]):.2f}',
                         f'{float(last["rtt_p95_ms"]):.2f}'])
    table(paper / "tables/physical-timers.tex", "rlrrrrrr", [
        r" & & Healthy & \multicolumn{3}{c}{Timely out of 30} & \multicolumn{2}{c}{Last-failure RTT}\\",
        r"\cmidrule(lr){4-6}\cmidrule(lr){7-8}",
        r"Delay & Policy & requests & Healthy & First & Last & Median & p95 \\"], rows)

    rows = []
    for r in summary("sst-permission-batches"):
        state = "Permitted" if r["state"] == "persistent" else "Revoked"
        trigger = "Report" if r["policy"] == "report" else "Timer"
        fault = {"0": "None", "1": "First", "3": "Last"}[r["fault"]]
        rows.append([state, trigger, fault, r["initial_requests"], r["supplemental_requests"],
                     f'{r["dispatch"]}/{r["n"]}', r["denied"], r["stale"], r["deadline"]])
    table(paper / "tables/live-auth.tex", "lllrrrrrr", [
        r" & & & \multicolumn{2}{c}{Requests} & Timely & \multicolumn{3}{c}{Suppressed} \\",
        r"\cmidrule(lr){4-5}\cmidrule(lr){7-9}",
        r"State & Policy & Failure & Setup & Extra & releases & Denied & Stale & Late \\"], rows)


if __name__ == "__main__":
    paper = Path(sys.argv[1]).resolve()
    (paper / "figures").mkdir(parents=True, exist_ok=True)
    (paper / "tables").mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "pdf.fonttype": 42})
    model_assets(paper)
    physical_assets(paper)
