"""Send labelled enquiries through the running workflow and compare the intent it logged with the label.

python evals/run.py practice     (start the stack first, with LLM_BASE_URL and LLM_MODEL set to your model)
Saves every enquiry and answer to evals/results-<set>-<model>.json.
Clears the local stand-ins first. Stops if a real CRM is connected.
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import enquiries

services = os.environ.get("SERVICES_URL", "http://127.0.0.1:8900")
webhook = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:5678/webhook/lead")
key = os.environ.get("LEAD_KEY", "demo-key-change-me")
name = sys.argv[1] if len(sys.argv) > 1 else "practice"
model = os.environ.get("LLM_MODEL") or "keyword-rules"


def call(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", "X-Lead-Key": key})
    with urllib.request.urlopen(request, timeout=120) as reply:
        return json.load(reply)


call(f"{services}/_reset", {})
right = missed_buyers = by_rules = 0
rows = []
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
    rows.append({"message": message, "expected": expected, "got": got["intent"], "right": got["intent"] == expected})
    if got["intent"] != expected:
        print(f"  expected {expected}, got {got['intent']}: {message}")
print(f"{name}: {right}/{len(cases)} right, buyers missed: {missed_buyers}, answered by the fallback rules: {by_rules}")
out = Path(__file__).with_name(f"results-{name}-{re.sub(r'[^A-Za-z0-9.-]+', '-', model)}.json")
out.write_text(json.dumps({"model": model, "set": name, "date": time.strftime("%Y-%m-%d"), "enquiries": len(cases), "right": right,
                           "buyers_missed": missed_buyers, "answered_by_fallback_rules": by_rules, "rows": rows}, indent=2) + "\n")
