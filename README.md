# Lead intake automation (n8n)

A website form posts an enquiry. The workflow checks it, looks for the contact in the CRM, asks a
model what the person wants, scores the lead, saves it, and then alerts sales, adds the person to the
nurture list, or just keeps the record. It replaces doing those steps by hand for each form email.

![The workflow in n8n](docs/workflow.png)

This is a demo project and every name in it is made up. It starts with **local stand-ins** for the CRM,
chat, nurture list and model, so it runs with no accounts.

## Try it

```bash
docker compose up
```

Open http://localhost:8901, send the form, and see what the workflow did with it:

![The lead form and what the workflow did](docs/form.png)

This picture was made with a real model connected. The workflow itself is at http://localhost:5678 (n8n
asks you to create a local login first). http://localhost:8900/_state shows everything that arrived at each service.

Your own form or tool can post straight to the workflow:

```bash
curl -X POST http://localhost:5678/webhook/lead \
  -H 'X-Lead-Key: demo-key-change-me' -H 'Content-Type: application/json' \
  -d '{"email":"sam@northwind.example","name":"Sam","company":"Northwind","employees":80,"message":"Can we get a demo and pricing?","consent":true}'
```

## Connect your own tools

Copy `.env.example` to `.env`, fill in what you use, and run `docker compose up` again. Anything left empty stays a stand-in.

| Tool | Settings |
|---|---|
| Model | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Any OpenAI-style API, including a local model in Ollama. `WE_SELL` tells it what you sell |
| HubSpot | `CRM_URL=https://api.hubapi.com` and `CRM_TOKEN`, a private app token that can read and write contacts and their properties. Then run `CRM_TOKEN=... python scripts/setup_hubspot.py` once to add the five lead fields |
| Slack | `CHAT_URL`, an incoming webhook address |
| Nurture list | `NURTURE_URL`, `NURTURE_TOKEN`, `NURTURE_EVENT`. Any address that takes JSON |
| Scoring | `HOT_AT`, `WARM_AT`, `BIG_COMPANY`, `MID_COMPANY` |

**What has been run for real:** n8n, a language model (below), and the nurture step into a running lifecycle email app.
**What has not:** a live HubSpot or Slack account. The CRM stand-in uses the addresses and JSON from HubSpot's
API docs (version 2026-03), and refuses a missing token, an unknown field or a second contact with the same email.

## How well does it sort enquiries?

`evals/` has 61 labelled enquiries, sent through the whole workflow to a small open model (Qwen3 4B) on a CPU.
41 are practice: the instructions to the model were changed after looking at them. The other 20 were written before the last two changes to
those instructions. They were first run after the last change, and nothing was changed because of them.

| 20 enquiries it was not tuned on | Right | Buyers missed (of 7) |
|---|---|---|
| Keyword rules | 8 | 7 |
| Model | 17 | 2 |

The two missed buyers were "What's the damage for a studio with 6 instructors?" and "Do you give a discount if we pay for
the year?". Both were filed as questions. It also took one sales pitch for a buyer. Every enquiry and
answer is saved in [`evals/`](evals), from a second run that gave the same 17. Try your own model with `LLM_MODEL=... python evals/run.py test`.

## What happens when things go wrong

Every row is covered by an end-to-end test that runs real n8n against the stand-ins.

| Problem | What the workflow does |
|---|---|
| Missing or bad fields | Replies 400, logs it, never calls the CRM |
| Caller without the key | Replies 403, nothing runs |
| Same enquiry sent twice | Does nothing the second time |
| Known contact, new enquiry | Updates the contact, scores it again and routes it. An empty box never wipes the company name |
| CRM search does not show a new contact yet | The CRM refuses the second contact, and the workflow updates the first one |
| CRM fails for a moment | Tries up to 3 times |
| CRM stays down | Saves the lead to a dead-letter store on disk, alerts the team, replies 202. `scripts/replay.py` sends it again later and removes it once accepted |
| Model is down, or replies with something unusable | Falls back to keyword rules and logs which one was used |
| Message tries to instruct the model | The model can only pick one of three intents and write a one-line summary. The score is plain arithmetic |
| Message or name tries to ping a Slack channel or hide a link | It is shown as plain text. A summary with a link in it is dropped |
| Person did not ask for emails | Never added to the nurture list |
| Chat or nurture list is down | The lead is still saved and the log marks the follow-up as failed |
| Something nothing else catches | The caller gets a 500 and a second workflow raises an alert |

## Scoring

| Signal | Points |
|---|---|
| Intent: buy / question / other | 50 / 25 / 0 |
| Company email address (not a free mail service) | 20 |
| 50+ employees / 10 to 49 | 30 / 15 |

80 or more is hot and goes to sales. 40 or more is warm and goes to the nurture list, with consent. The rest is only recorded.

## Test it

Needs n8n 2.50.21 (Node 24) and pytest, with ports 8900, 8901 and 5699 free:

```bash
N8N_BIN=/path/to/n8n python -m pytest -q
```

## Known limits

- Two identical enquiries arriving at the same instant make one contact, but sales can be alerted twice.
- The lead fields describe the latest enquiry, so a hot lead who later asks a support question gets a lower score.
- The outcome log and dead letters go to one JSON file in a Docker volume. That suits a demo or a small site. Use a database for more.
- One shared header key protects the webhook. Set your own `LEAD_KEY` in `.env`. The form keeps it on the server.
- Before real visitors use the form, set `SHOW_ACTIVITY=no` and put HTTPS and a rate limit in front of port 8901. Keep port 8900 private, because it has no login.
- n8n is allowed to read environment variables in expressions (`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`). On a shared instance, use n8n variables or credentials instead.
