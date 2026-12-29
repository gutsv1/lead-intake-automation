# Lead intake automation (n8n)

A website form posts an enquiry. The workflow checks it, looks for the contact in the CRM, asks a
model what the person wants, scores the lead, and routes it: sales alert, nurture list, or just a
record. It replaces doing those steps by hand for each form email.

This is a demo project. The CRM, chat, nurture list and model are **stand-ins** that run locally
(`mock/services.py`), and every name in it is made up.

![The workflow in n8n](docs/workflow.png)

## What happens when things go wrong

Every row is an end-to-end test that runs real n8n against the stand-ins.

| Problem | What the workflow does |
|---|---|
| Missing or bad fields | Replies 400, logs it, never calls the CRM |
| Caller without the key | Replies 403, nothing runs |
| Same person submits twice | Updates the contact, no second record or alert |
| CRM fails for a moment | Tries up to 3 times |
| CRM stays down | Saves the lead to a dead-letter store, alerts the team, replies 202. `scripts/replay.py` sends it again later |
| Model is down, or replies with something unusable | Falls back to keyword rules and logs which one was used |
| Message tries to instruct the model | The model can only pick one of three intents. The score is plain arithmetic |
| Chat is down | The lead is still saved and the log marks the follow-up as failed |
| Something nothing else catches | The caller gets a 500 and a second workflow raises an alert |

## Run it

```bash
docker compose up
```

Then send a lead:

```bash
curl -X POST http://127.0.0.1:5678/webhook/lead \
  -H 'X-Lead-Key: demo-key-change-me' -H 'Content-Type: application/json' \
  -d '{"email":"sam@northwind.example","name":"Sam","company":"Northwind","employees":80,"message":"Can we get a demo and pricing?"}'
```

`http://127.0.0.1:8900/_state` shows what reached each service.

## Test it

Needs n8n 2.50.21 (Node 24) and pytest, with ports 8900 and 5699 free:

```bash
N8N_BIN=/path/to/n8n python -m pytest -q
```

## Scoring

| Signal | Points |
|---|---|
| Intent: buy / question / other | 50 / 25 / 0 |
| Company email address (not a free mail service) | 20 |
| 50+ employees / 10 to 49 | 30 / 15 |

80 or more is hot, 40 or more is warm, the rest is cold.

## Using a real model or real services

`LLM_URL`, `LLM_MODEL` and `LLM_API_KEY` point the classify step at any OpenAI-compatible chat API.
**That path has not been run against a live model yet.** For a real CRM or chat tool, the matching
HTTP nodes need that service's address, fields and credentials.

## Known limits

- Two identical submissions arriving at the same instant could both create a contact. So could a retry after the CRM saved a record but its reply was lost. A unique key on email in the CRM is the fix.
- The dead-letter store is one of the stand-ins and keeps data in memory.
- One shared header key protects the webhook. No OAuth is used here.
- `demo-credentials.json` holds a placeholder key on purpose. Change it before exposing anything.
- n8n is allowed to read environment variables in expressions (`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`). On a shared instance, use n8n variables or credentials instead.
