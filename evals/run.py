"""Send labelled enquiries through the running workflow and compare the intent it logged with the label.

python evals/run.py practice     (start the stack first, with LLM_BASE_URL set to your model)
Clears the local stand-ins first. Stops if a real CRM is connected.
"""
import json
import os
import sys
import urllib.request

import enquiries

services = os.environ.get("SERVICES_URL", "http://127.0.0.1:8900")
webhook = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:5678/webhook/lead")
key = os.environ.get("LEAD_KEY", "demo-key-change-me")
name = sys.argv[1] if len(sys.argv) > 1 else "practice"


def call(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", "X-Lead-Key": key})
    with urllib.request.urlopen(request, timeout=120) as reply:
        return json.load(reply)


call(f"{services}/_reset", {})
right = missed_buyers = by_rules = 0
cases = getattr(enquiries, name.upper())
for n, (message, expected) in enumerate(cases):
    call(webhook, {"email": f"{name}{n}@eval.example", "name": "Eval", "message": message})
    state = call(f"{services}/_state")
    if n == 0 and not state["contacts"]:
        sys.exit("The contact did not reach the stand-in CRM. Unset CRM_URL so that a real one is not filled with test leads.")
    got = state["log"][-1]
    right += got["intent"] == expected
    missed_buyers += expected == "buy" and got["intent"] != "buy"
    by_rules += got["classifiedBy"] == "rules"
    if got["intent"] != expected:
        print(f"  expected {expected}, got {got['intent']}: {message}")
print(f"{name}: {right}/{len(cases)} right, buyers missed: {missed_buyers}, answered by the fallback rules: {by_rules}")
