"""Adds the five lead fields to a HubSpot account. Run once. Fields that exist already are left alone.

CRM_TOKEN=... python scripts/setup_hubspot.py
"""
import json
import os
import sys
import urllib.error
import urllib.request

base = os.environ.get("CRM_URL", "https://api.hubapi.com").rstrip("/")
token = os.environ.get("CRM_TOKEN") or sys.exit("Set CRM_TOKEN first")

for name, label, kind in [("lead_score", "Lead score", "number"), ("lead_tier", "Lead tier", "string"),
                          ("lead_intent", "Lead intent", "string"), ("lead_source", "Lead source", "string"),
                          ("lead_employees", "Lead employees", "number")]:
    body = {"groupName": "contactinformation", "name": name, "label": label, "type": kind,
            "fieldType": "number" if kind == "number" else "text"}
    request = urllib.request.Request(f"{base}/crm/properties/2026-03/contacts", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        urllib.request.urlopen(request, timeout=30).close()
        print(name, "added")
    except urllib.error.HTTPError as err:
        if err.code != 409:
            sys.exit(f"{name}: HubSpot said {err.code} {err.read().decode()[:300]}")
        print(name, "is already there")
