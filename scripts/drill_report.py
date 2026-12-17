"""Turns a failover drill's logs into RTO and RPO.
- Read RTO: from the kill to the last failed read through the global entry point.
- Write RTO: from the kill to the last failed write (the end of the write outage).
- RPO: acknowledged writes (HTTP 201 before the kill) missing from the promoted region B database.
Usage: python scripts/drill_report.py results/drill"""

import csv
import gzip
import json
import subprocess
import sys
from collections import Counter

d = sys.argv[1]
tl = dict(line.split() for line in open(f"{d}/timeline.txt"))
kill, rb_start, rb_done = float(tl["kill_region_a"]), float(tl["runbook_start"]), float(tl["runbook_done"])

reads_failed, reads_total, last_fail, fail_by_sec = 0, 0, None, Counter()
with gzip.open(f"{d}/reads.csv.gz", "rt") as f:
    for row in csv.DictReader(f):
        if row["metric_name"] != "http_req_failed":
            continue
        reads_total += 1
        t = int(row["timestamp"])
        if float(row["metric_value"]) == 1:
            reads_failed += 1
            fail_by_sec[t - int(kill)] += 1
            last_fail = max(last_fail or 0, t)

writes = list(csv.DictReader(open(f"{d}/writes.csv")))
acked_before = [w["title"] for w in writes if w["status"] == "201" and float(w["t"]) < kill]
after = [w for w in writes if float(w["t"]) >= kill]
last_fail_after = max((float(w["t"]) for w in after if w["status"] != "201"), default=None)
failed_writes = sum(1 for w in after if w["status"] != "201")

titles = subprocess.run(
    ["docker", "compose", "exec", "-T", "b-db", "sudo", "-u", "postgres", "psql", "-tAd", "miniflux", "-c",
     f"select title from categories where title like '{acked_before[0].rsplit('-', 1)[0]}-%'"],
    capture_output=True, text=True, check=True).stdout.split()
missing = sorted(set(acked_before) - set(titles))

report = {
    "reads": {"total": reads_total, "failed": reads_failed,
              "outage_s": round(last_fail - kill, 1) if last_fail else 0,
              "failed_by_second_after_kill": dict(sorted(fail_by_sec.items()))},
    "writes": {"acked_before_kill": len(acked_before), "failed_after_kill": failed_writes,
               "write_rto_s": round(last_fail_after - kill, 1) if last_fail_after else 0},
    "runbook_s": round(rb_done - rb_start, 1),
    "rpo": {"acked_writes_lost": len(missing), "examples": missing[:5]},
}
json.dump(report, open(f"{d}/report.json", "w"), indent=1)
print(json.dumps(report, indent=1))
