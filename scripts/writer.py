"""Writes through the global entry point at a fixed rate and logs every acknowledged write, so data loss
after a failover can be counted exactly. Usage: python scripts/writer.py <seconds> <rate> <out.csv>"""

import base64
import json
import sys
import threading
import time
import urllib.request

secs, rate, out = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
run = str(int(time.time()))
auth = "Basic " + base64.b64encode(b"admin:lab-only-admin").decode()
rows, lock = [], threading.Lock()


def write(i):
    t = time.time()
    req = urllib.request.Request("http://127.0.0.1:8088/v1/categories", data=json.dumps({"title": f"w-{run}-{i}"}).encode(),
                                 headers={"Authorization": auth, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception:
        code = 0
    with lock:
        rows.append((t, f"w-{run}-{i}", code))


start, i, threads = time.time(), 0, []
while time.time() - start < secs:
    th = threading.Thread(target=write, args=(i,))
    th.start()
    threads.append(th)
    i += 1
    time.sleep(max(0, start + i / rate - time.time()))
for th in threads:
    th.join()
with open(out, "w") as f:
    f.write("t,title,status\n")
    for t, title, code in sorted(rows):
        f.write(f"{t:.3f},{title},{code}\n")
print(f"{len(rows)} writes, {sum(1 for r in rows if r[2] == 201)} acknowledged, run={run}")
