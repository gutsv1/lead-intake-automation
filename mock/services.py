"""Stand-ins for the CRM, chat, nurture list, log store and LLM, so the workflow runs with no accounts.

Standard library only. /_state shows what arrived, /_fail makes a service fail, /_reset clears it.
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATE, FAILS = {}, {}


def reset():
    STATE.clear()
    STATE.update(contacts={}, chat=[], nurture=[], log=[], deadletter=[], calls={}, llm_reply=None)
    FAILS.clear()


def fake_llm(message):
    """Keyword stand-in for a model. It is not a language model."""
    if re.search(r"\b(price|pricing|quote|demo|buy|trial)\b", message, re.I):
        intent = "buy"
    else:
        intent = "question" if "?" in message else "other"
    return json.dumps({"intent": intent})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"{}")

    def failing(self, service):
        STATE["calls"][service] = STATE["calls"].get(service, 0) + 1
        if FAILS.get(service, 0) > 0:
            FAILS[service] -= 1
            self.send(503, {"error": f"{service} unavailable"})
            return True
        return False

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/_state":
            return self.send(200, STATE)
        if url.path == "/crm/contacts":
            if self.failing("crm"):
                return
            email = parse_qs(url.query).get("email", [""])[0]
            found = email in STATE["contacts"]
            return self.send(200, {"found": found, "id": email if found else None})
        self.send(404, {"error": "not found"})

    def do_PATCH(self):
        body = self.body()
        if self.failing("crm"):
            return
        key = self.path.rsplit("/", 1)[-1].replace("%40", "@")
        STATE["contacts"].setdefault(key, {}).update(body)
        self.send(200, {"id": key})

    def do_POST(self):
        body = self.body()
        if self.path == "/_reset":
            reset()
            return self.send(200, {})
        if self.path == "/_fail":
            FAILS.update(body.get("fail", {}))
            STATE["llm_reply"] = body.get("llm_reply")
            return self.send(200, {})
        if self.path == "/v1/chat/completions":
            if self.failing("llm"):
                return
            content = STATE["llm_reply"] or fake_llm(body["messages"][-1]["content"])
            return self.send(200, {"choices": [{"message": {"content": content}}]})
        if self.path == "/crm/contacts":
            if self.failing("crm_write"):
                return
            STATE["contacts"][body["email"]] = body
            return self.send(201, {"id": body["email"]})
        name = self.path.strip("/")
        if name in ("chat", "nurture", "log", "deadletter"):
            if self.failing(name):
                return
            STATE[name].append(body)
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


reset()
if __name__ == "__main__":
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    ThreadingHTTPServer((host, 8900), Handler).serve_forever()
