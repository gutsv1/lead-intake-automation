"""Send every saved (dead-lettered) lead through the webhook again. Safe to run twice: each one is removed once it is accepted."""
import json
import os
import sys
import urllib.error
import urllib.request

services = os.environ.get("SERVICES_URL", "http://127.0.0.1:8900")
webhook = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:5678/webhook/lead")
key = os.environ.get("LEAD_KEY", "demo-key-change-me")
problems = 0

with urllib.request.urlopen(f"{services}/deadletter", timeout=10) as res:
    saved = json.load(res)

for item in saved:
    req = urllib.request.Request(webhook, data=json.dumps(item["lead"]).encode(),
                                 headers={"Content-Type": "application/json", "X-Lead-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=90) as res:
            status = json.load(res)["status"]
    except urllib.error.HTTPError as err:      # not accepted, so it stays saved
        status, problems = f"failed with {err.code}, still saved", problems + 1
    else:
        # "queued" means the CRM is still down and the workflow has just saved a new copy.
        urllib.request.urlopen(urllib.request.Request(f"{services}/deadletter/{item['id']}", method="DELETE"), timeout=10).close()
    print(item["lead"]["email"], status)

sys.exit(1 if problems else 0)
