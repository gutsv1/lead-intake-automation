"""Send every saved (dead-lettered) lead through the webhook again. Safe to run twice: known emails are updated."""
import json
import os
import urllib.request

services = os.environ.get("SERVICES_URL", "http://127.0.0.1:8900")
webhook = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:5678/webhook/lead")
key = os.environ.get("LEAD_KEY", "demo-key-change-me")

with urllib.request.urlopen(f"{services}/_state", timeout=10) as res:
    saved = json.load(res)["deadletter"]

for email, lead in {item["lead"]["email"]: item["lead"] for item in saved}.items():
    req = urllib.request.Request(webhook, data=json.dumps(lead).encode(),
                                 headers={"Content-Type": "application/json", "X-Lead-Key": key})
    with urllib.request.urlopen(req, timeout=60) as res:
        print(email, json.load(res)["status"])
