"""Everything around the workflow, so it runs with no accounts. Standard library only.

Port 8900 (keep it private): stand-ins for the CRM (same addresses and JSON as HubSpot), the model, chat and the
nurture list, plus the log and the dead-letter store. /_state shows what arrived, /_fail makes a service fail.
Port 8901: the lead form. It holds the webhook key, so the browser never sees it.
"""
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

DATA_FILE = Path(os.environ["DATA_DIR"]) / "state.json" if os.environ.get("DATA_DIR") else None
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:5678/webhook/lead")
LEAD_KEY = os.environ.get("LEAD_KEY", "demo-key-change-me")
SHOW_ACTIVITY = os.environ.get("SHOW_ACTIVITY", "yes") == "yes"
FORM = Path(__file__).with_name("form.html")
CONTACTS = "/crm/objects/2026-03/contacts"
BUILT_IN = {"email", "firstname", "lastname", "company", "message"}
CUSTOM = {"lead_score", "lead_tier", "lead_intent", "lead_source", "lead_employees"}
STATE, FAILS, LOCK = {}, {}, threading.RLock()


def reset(properties=CUSTOM):
    STATE.clear()
    STATE.update(contacts={}, chat=[], nurture=[], log=[], deadletter=[], calls={}, llm_reply=None, hide_from_search=False,
                 properties=sorted(BUILT_IN | set(properties)))
    FAILS.clear()


def save():
    if DATA_FILE:
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        part = DATA_FILE.with_suffix(".part")
        part.write_text(json.dumps(STATE), encoding="utf-8")
        part.replace(DATA_FILE)


def fake_llm(message):
    """Keyword stand-in for a model. It is not a language model."""
    if re.search(r"\b(price|pricing|quote|demo|buy|trial)\b", message, re.I):
        intent = "buy"
    else:
        intent = "question" if "?" in message else "other"
    return json.dumps({"intent": intent})


class Base(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        pass

    def send(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        length = min(int(self.headers.get("Content-Length") or 0), 65_536)
        return json.loads(self.rfile.read(length) or b"{}")


class Services(Base):
    def failing(self, service):
        STATE["calls"][service] = STATE["calls"].get(service, 0) + 1
        if FAILS.get(service, 0) > 0:
            FAILS[service] -= 1
            self.send(503, {"error": f"{service} unavailable"})
            return True
        return False

    def handle_with(self, work):
        body = self.body() if self.command != "GET" else {}
        with LOCK:
            work(urlparse(self.path).path, body)
            save()

    def do_GET(self):
        self.handle_with(lambda path, _: self.send(200, STATE["deadletter"] if path == "/deadletter" else STATE)
                         if path in ("/_state", "/deadletter") else self.send(404, {"error": "not found"}))

    def do_DELETE(self):
        def work(path, _):
            key = path.removeprefix("/deadletter/")
            STATE["deadletter"] = [d for d in STATE["deadletter"] if d["id"] != key]
            self.send(200, {})
        self.handle_with(work)

    def crm_refuses(self, properties):
        """HubSpot answers 401 without a token and 400 for a field that was never set up."""
        if not self.headers.get("Authorization", "").startswith("Bearer "):
            self.send(401, {"status": "error", "category": "INVALID_AUTHENTICATION"})
            return True
        unknown = sorted(set(properties) - set(STATE["properties"]))
        if unknown:
            self.send(400, {"status": "error", "category": "VALIDATION_ERROR", "message": f"Property values were not valid: {unknown}"})
        return bool(unknown)

    def do_PATCH(self):
        def work(path, body):
            email = unquote(path.removeprefix(CONTACTS + "/")).lower()
            if self.failing("crm_write") or self.crm_refuses(body["properties"]):
                return
            if email not in STATE["contacts"]:
                return self.send(404, {"status": "error", "category": "OBJECT_NOT_FOUND"})
            STATE["contacts"][email]["properties"].update({k: str(v) for k, v in body["properties"].items()})
            self.send(200, STATE["contacts"][email])
        self.handle_with(work)

    def do_POST(self):
        self.handle_with(self.post)

    def post(self, path, body):
        if path == "/_reset":
            reset(body.get("properties", CUSTOM))
            return self.send(200, {})
        if path == "/_fail":
            FAILS.update(body.get("fail", {}))
            STATE["llm_reply"] = body.get("llm_reply")
            STATE["hide_from_search"] = body.get("hide_from_search", False)
            return self.send(200, {})
        if path == "/v1/chat/completions":
            if self.failing("llm"):
                return
            content = STATE["llm_reply"] or fake_llm(body["messages"][-1]["content"])
            return self.send(200, {"choices": [{"message": {"content": content}}]})
        if path == CONTACTS + "/search":
            if self.failing("crm") or self.crm_refuses([]):
                return
            contact = STATE["contacts"].get(body["filterGroups"][0]["filters"][0]["value"])
            # HubSpot's search can take a few moments to show a new contact.
            found = [contact] if contact and not STATE["hide_from_search"] else []
            return self.send(200, {"total": len(found), "results": found})
        if path == CONTACTS:
            if self.failing("crm_write") or self.crm_refuses(body["properties"]):
                return
            email = body["properties"]["email"]
            if email in STATE["contacts"]:
                return self.send(409, {"status": "error", "category": "CONFLICT", "message": "Contact already exists."})
            STATE["contacts"][email] = {"id": str(1000 + len(STATE["contacts"])),
                                        "properties": {k: str(v) for k, v in body["properties"].items()}}
            return self.send(201, STATE["contacts"][email])
        if path == "/crm/properties/2026-03/contacts":
            if body["name"] in STATE["properties"]:
                return self.send(409, {"status": "error", "category": "CONFLICT"})
            STATE["properties"].append(body["name"])
            return self.send(201, body)
        name = path.strip("/")
        if name in ("chat", "nurture", "log", "deadletter"):
            if self.failing(name):
                return
            STATE[name].append({**body, "id": uuid.uuid4().hex} if name == "deadletter" else body)
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


class Form(Base):
    """The only part that is safe to put in front of visitors."""

    def do_GET(self):
        if self.path == "/":
            page = FORM.read_text(encoding="utf-8").replace("{{activity}}", "yes" if SHOW_ACTIVITY else "no")
            return self.send(200, page.encode(), "text/html; charset=utf-8")
        if self.path == "/activity" and SHOW_ACTIVITY:
            with LOCK:
                seen = {k: STATE[k][-1:] for k in ("chat", "nurture", "log")}
                seen["contact"] = STATE["contacts"].get((seen["log"] or [{}])[0].get("email"), {}).get("properties")
            return self.send(200, seen)
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/enquiry":
            return self.send(404, {"error": "not found"})
        try:
            lead = self.body()
            assert isinstance(lead, dict)
        except (ValueError, AssertionError):
            return self.send(400, {"status": "rejected", "errors": ["form"]})
        if lead.pop("website", ""):   # a box people can't see; only bots fill it in
            return self.send(200, {"status": "created"})
        request = urllib.request.Request(WEBHOOK_URL, json.dumps({**lead, "source": "website form"}).encode(),
                                         {"Content-Type": "application/json", "X-Lead-Key": LEAD_KEY})
        try:
            with urllib.request.urlopen(request, timeout=90) as reply:
                return self.send(reply.status, json.load(reply))
        except urllib.error.HTTPError as err:
            body = json.loads(err.read() or b"{}") if err.code == 400 else {"status": "error"}
            return self.send(400 if err.code == 400 else 502, body)
        except (OSError, ValueError):
            return self.send(502, {"status": "error"})


reset()
if DATA_FILE and DATA_FILE.exists():
    STATE.update(json.loads(DATA_FILE.read_text(encoding="utf-8")))

if __name__ == "__main__":
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    threading.Thread(target=ThreadingHTTPServer((host, 8901), Form).serve_forever, daemon=True).start()
    ThreadingHTTPServer((host, 8900), Services).serve_forever()
