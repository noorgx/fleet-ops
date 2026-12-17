"""Sends a signed deploy webhook to fleetd, the way a Git host would after a push.
Usage: python scripts/deploy.py <version> [--env KEY=VALUE ...] [--replay]"""

import argparse
import hashlib
import hmac
import json
import os
import urllib.request
import uuid

p = argparse.ArgumentParser()
p.add_argument("version")
p.add_argument("--env", action="append", default=[], help="extra environment for this release (KEY=VALUE)")
p.add_argument("--replay", action="store_true", help="send the same delivery twice (dedupe test)")
p.add_argument("--url", default="http://127.0.0.1:9900/webhook")
a = p.parse_args()

body = json.dumps({"release": {"version": a.version, "extra_env": dict(e.split("=", 1) for e in a.env)}}).encode()
secret = os.environ.get("FLEETD_WEBHOOK_SECRET", "lab-only-webhook").encode()
sig = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
delivery = str(uuid.uuid4())
for _ in range(2 if a.replay else 1):
    req = urllib.request.Request(a.url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig, "X-GitHub-Delivery": delivery})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            print(r.status, r.read().decode())
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode())
