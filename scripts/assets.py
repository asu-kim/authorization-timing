"""Recreate the first draft's two archived assets in a specified paper directory."""
import csv
from pathlib import Path
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from measure import CONFIG, RESULTS


def read(name):
    with (RESULTS / name).open() as src:
        return list(csv.DictReader(src))


def main(paper):
    curves = {}
    for row in read("model.csv"):
        if row["case"] == "persistent" and row["fault"] != "0" and row["policy"] != "cached":
            key = int(row["latency"]), row["policy"]
            curves[key] = max(curves.get(key, 0), int(row["ready"]))
    inputs = [dict(rtt_ms=x, completion_ms=curves[x,"completion"], report_ms=curves[x,"report"])
              for x in sorted({k[0] for k in curves})]
    figures, tables = paper / "figures", paper / "tables"
    figures.mkdir(exist_ok=True, parents=True)
    tables.mkdir(exist_ok=True, parents=True)
    plt.rcParams.update({"pdf.fonttype":42,"font.size":9,"axes.spines.top":False,"axes.spines.right":False})
    fig, ax = plt.subplots(figsize=(5.9,2.6), layout="constrained")
    x = [v["rtt_ms"] for v in inputs]
    deadline = CONFIG["deadline_ms"]
    ax.axhline(deadline, color="#59646b", lw=1, ls="--")
    ax.text(15.8, deadline+.6, "Deadline", ha="right", color="#46525a")
    for key, label, color in (("completion_ms","At completion","#a63d22"),
                              ("report_ms","On failure report","#005c78")):
        y = [row[key] for row in inputs]
        ax.plot(x, y, color=color, lw=2.1, label=label)
        last = max(i for i,t in enumerate(y) if t <= deadline)
        ax.plot(x[last],y[last],"o",ms=5,color=color)
    ax.set(xlim=(0,16),ylim=(39,59),xticks=[0,1,4,8,11,16],yticks=[40,42,46,50,54,58],
           xlabel="Decision round trip (ms)",ylabel="Worst-case readiness (ms)")
    ax.legend(loc="upper left",frameon=False)
    fig.savefig(figures / "readiness.pdf", metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)

    rows = {(int(r["injected_ms"]),r["policy"]):r for r in read("localhost-summary.csv") if r["fault"] == "3"}
    lines = [r"\begin{tabular}{r rr rr}",r"\toprule",
             r" & \multicolumn{2}{c}{At completion} & \multicolumn{2}{c}{On failure report}\\",
             r"\cmidrule(lr){2-3}\cmidrule(lr){4-5}",
             r"Delay (ms) & RTT (ms) & Dispatched & RTT (ms) & Dispatched\\",r"\midrule"]
    for delay in sorted({k[0] for k in rows}):
        fields = [str(delay)]
        for policy in ("completion","report"):
            row = rows[delay,policy]
            fields += [f"{float(row['rtt_p50_ms']):.2f}", f"{row['dispatch']}/{row['n']}"]
        lines.append(" & ".join(fields) + r" \\")
    lines += [r"\bottomrule",r"\end{tabular}"]
    (tables / "loopback.tex").write_text("\n".join(lines)+"\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
