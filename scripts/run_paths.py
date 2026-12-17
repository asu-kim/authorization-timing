"""Name each result for its workload and preserve existing runs on repeats."""
from pathlib import Path
import sys

RUNS = Path(__file__).resolve().parents[1] / "results/runs"


def output_dir(name):
    out = RUNS / name
    version = 1
    while out.exists():
        version += 1
        out = RUNS / f"{name}-{version}"
    return out


if __name__ == "__main__":
    print(output_dir(sys.argv[1]).relative_to(RUNS.parents[1]))
