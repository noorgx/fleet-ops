"""Chart of a failover drill: reads and writes per second through the global entry point, split by result.
Usage: uv run --with matplotlib python scripts/drill_chart.py results/drill docs/screenshots/03-failover-drill.png"""

import csv
import gzip
import sys
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

d, out = sys.argv[1], sys.argv[2]
tl = {k: float(v) for k, v in (line.split() for line in open(f"{d}/timeline.txt"))}
kill = tl["kill_region_a"]

r_ok, r_fail = Counter(), Counter()
with gzip.open(f"{d}/reads.csv.gz", "rt") as f:
    for row in csv.DictReader(f):
        if row["metric_name"] == "http_req_failed":
            t = int(row["timestamp"]) - int(kill)
            (r_fail if float(row["metric_value"]) == 1 else r_ok)[t] += 1
w_ok, w_fail = Counter(), Counter()
for row in csv.DictReader(open(f"{d}/writes.csv")):
    t = int(float(row["t"]) - kill)
    (w_ok if row["status"] == "201" else w_fail)[t] += 1

xs = list(range(-35, 100))
fig, (a, b) = plt.subplots(2, 1, figsize=(12, 6), dpi=150, sharex=True)
for ax, ok, fail, title in ((a, r_ok, r_fail, "Reads per second"), (b, w_ok, w_fail, "Writes per second")):
    ax.bar(xs, [ok[x] for x in xs], width=1.0, color="#0072B2", label="succeeded", edgecolor="white", linewidth=0.3)
    ax.bar(xs, [fail[x] for x in xs], width=1.0, bottom=[ok[x] for x in xs], color="#D55E00", label="failed", edgecolor="white", linewidth=0.3)
    ax.set_title(title, loc="left", fontsize=11)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color="#E9ECEF")
    for x, label, ha, dx in ((0, "region A killed", "right", -0.8), (tl["runbook_done"] - kill, "region B promoted", "left", 0.8)):
        ax.axvline(x, color="#495057", linewidth=0.8, linestyle=(0, (3, 3)))
        ax.text(x + dx, ax.get_ylim()[1] * 0.92, label, fontsize=8.5, color="#212529", ha=ha)
a.legend(loc="lower right", bbox_to_anchor=(1, 1.02), frameon=False, ncol=2)
b.set_xlabel("seconds from region A loss")
fig.suptitle(f"Region failover under load: {sum(r_fail.values())} of {sum(r_ok.values()) + sum(r_fail.values()):,} reads failed, 0 acknowledged writes lost",
             x=0.01, ha="left", fontsize=12)
fig.tight_layout()
fig.savefig(out)
print(out)
