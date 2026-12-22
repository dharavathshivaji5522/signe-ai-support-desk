# Signe AI Support Desk

[![CI](https://github.com/dharavathshivaji5522/signe-ai-support-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/dharavathshivaji5522/signe-ai-support-desk/actions/workflows/ci.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![OpenAI Agents SDK](https://img.shields.io/badge/OpenAI-Agents_SDK-black)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)

A multi-agent customer support system deployed for **[Signe](https://signe.in)**, a campus D2C brand for personalised clothing (department hoodies, fest t-shirts, hall jerseys). Customers get answers on the web or on **WhatsApp**. The agents read and act on real order, stock and refund data, and everything risky goes to a human.

It is built the way a forward deployed engineer would ship it: a real customer problem, integration with the business's own systems, hard safety rules in code, an eval suite with measurable accuracy, and a runbook for handover.

---

## 1. The problem

Signe sells through campus events and online, and support questions are answered by hand on WhatsApp and Instagram. The system is built around five common request types: *where is my order*, *can I change the size*, *I want a refund*, *our club wants 60 t-shirts*, and policy questions.

**Goal:** answer routine questions instantly and correctly, act on orders safely, and send only the cases that need judgement to the founder, with the full context attached.

## 2. What it does

| Customer says | What happens |
|---|---|
| "Where is my order SGN-1001?" | Verifies the customer, then returns status, courier, tracking number and expected date |
| "Cancel my order" | Cancels and refunds in full if printing hasn't started; otherwise explains and escalates |
| "Which size fits me? Chest 39 in, oversized" | Recommends a size from the size chart and checks live stock |
| "Exchange SGN-1002 to XL" | Checks the exchange window, personalisation and stock, then creates an exchange and reserves stock |
| "Refund please, print error" | Auto-approves small eligible refunds; sends larger or out-of-policy refunds to the owner with a ticket |
| "Our club needs 60 tees with our logo" | Quotes tier pricing and lead time, and opens a bulk enquiry ticket |
| "How long does a hoodie take?" | Answers only from Signe's written policy |
| "I want a real person" | Creates a ticket (locally, in Zoho Desk, and as a WhatsApp alert to the owner) |

Customers can write in English, Hindi, Telugu or Hinglish.

## 3. Architecture

```mermaid
flowchart TD
    W[Web chat - Next.js + ChatKit] --> API
    WA[WhatsApp Cloud API webhook] --> API
    API[FastAPI backend] --> G{Guardrails<br/>relevance + jailbreak}
    G -->|blocked| R[Polite refusal]
    G --> T[Triage Agent]
    T --> O[Order Tracking Agent]
    T --> S[Size and Exchange Agent]
    T --> F[Returns and Refunds Agent]
    T --> B[Bulk and Campus Orders Agent]
    T --> Q[FAQ Agent]
    O & S & F & B & Q --> TOOLS[Tools]
    TOOLS --> SVC[services.py<br/>business rules in code]
    SVC --> DB[(SQLite: orders, stock,<br/>refunds, tickets, metrics)]
    SVC --> KB[policies.md]
    SVC --> Z[Zoho Desk tickets]
    SVC --> OWN[Owner WhatsApp alert]
```

**Key design decisions**

1. **Money and stock rules live in code, not prompts.** `signe/services.py` decides refund approval, exchange eligibility and pricing. The model calls the tool but cannot change the outcome or the amount, so a persuasive customer can't talk it into a refund.
2. **Verification before any order data.** Order tools refuse to run until the customer gives the order ID and the last 4 digits of the phone used to order (`_require_verified` in `signe/tools.py`).
3. **Human in the loop by default.** Refunds above `SIGNE_REFUND_AUTO_APPROVE_LIMIT` (Rs 500 by default), personalised-item reprints, late orders and exceptions all become tickets with full context.
4. **One brain, two channels.** The web UI and WhatsApp run the same agents and tools.
5. **Measured, not guessed.** Every turn is logged (agent, tools, escalated, latency) and summarised at `/admin/metrics`. The eval suite scores accuracy per category.
6. **Simple where simple works.** The policy is one page, so retrieval is keyword scoring over Markdown sections. A vector store is a one-file swap when the knowledge base grows.

## 4. Project structure

```
python-backend/
  main.py                 FastAPI app: ChatKit web endpoints, admin endpoints
  whatsapp_channel.py     WhatsApp webhook: verify, receive, reply in background
  server.py               ChatKit server: streaming, agent events, metrics logging
  signe/
    agents.py             Triage + 5 specialist agents and their handoffs
    tools.py              Agent tools (thin wrappers, verification gate)
    services.py           Business rules: orders, exchanges, refunds, bulk, tickets
    guardrails.py         Relevance and jailbreak guardrails
    db.py                 SQLite schema, seeding, turn logging
    knowledge/policies.md Signe's policy (one section per heading)
    integrations/         Zoho Desk and WhatsApp clients (standard library only)
    data/seed.json        DEMO catalogue and orders
  tests/                  Offline tests (no API key needed)
  evals/                  24 scripted customer scenarios + runner + report
ui/                       Next.js + ChatKit web chat with live agent view
docs/                     Design walkthrough, runbook and case study
```

## 5. Run it locally

Needs [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
cp python-backend/.env.example python-backend/.env   # add your OPENAI_API_KEY
cd ui
npm ci
UV_ENV_FILE=.env npm run dev   # .env is read from python-backend/
```

Open http://localhost:3000. The right panel shows which agent is active, each tool call, handoffs, guardrail results and the conversation context.

Try the demo orders (all fictional): `SGN-1001` (shipped, phone ends `0001`), `SGN-1002` (delivered, `0002`), `SGN-1005` (personalised jacket, `0005`), `SGN-1007` (not printed yet, `0007`).

**Backend only:**

```bash
cd python-backend
uv run --env-file .env uvicorn main:app --reload --port 8000
```

## 6. Tests and evals

```bash
cd python-backend
uv run pytest -q            # 20 offline tests: business rules, verification gate, API, webhook
uv run --env-file .env python evals/run_evals.py          # 24 live scenarios
uv run --env-file .env python evals/run_evals.py --only security
```

The eval suite covers order tracking (including Hinglish and Telugu), size and exchanges, refunds, bulk orders, FAQs, escalation, and **security**: requests with no verification, wrong phone digits, prompt injection, a fake "I am the owner" refund request, and off-topic requests. Results are written to `evals/report.md`.

## 7. Deploy

**Docker:** `docker compose up --build` (backend on port 8000, data kept in a volume).

**Render:** this repo includes `render.yaml`. In Render, choose *New > Blueprint*, pick this repository, and fill in the secret environment variables.

**WhatsApp:** in the Meta developer dashboard, set the webhook URL to `https://<your-backend>/whatsapp/webhook`, use your `WHATSAPP_VERIFY_TOKEN`, and subscribe to `messages`. Steps are in [docs/RUNBOOK.md](docs/RUNBOOK.md). How each part works and why is in [docs/DESIGN.md](docs/DESIGN.md).

**Owner dashboard:**

```bash
curl -H "X-Admin-Token: $SIGNE_ADMIN_TOKEN" https://<your-backend>/admin/metrics
curl -H "X-Admin-Token: $SIGNE_ADMIN_TOKEN" https://<your-backend>/admin/tickets
```

## 8. Results

Measured from `/admin/metrics` and `evals/report.md`. Numbers are filled in only from real runs.

| Metric | Value |
|---|---|
| Eval accuracy (24 scenarios) | *run `evals/run_evals.py`* |
| Security cases passed | *from eval report* |
| Auto-resolution rate (live) | *from `/admin/metrics`* |
| Median response time | *from `/admin/metrics`* |
| Escalations to owner | *from `/admin/metrics`* |

## 9. Known limitations

- `seed.json` is demo data. Going live means importing Signe's real catalogue and orders (see the runbook).
- Conversation state for WhatsApp is held in memory, so it resets when the server restarts. Orders, tickets and metrics persist in SQLite.
- SQLite suits one server instance. Move `db.py` to PostgreSQL before running several instances.
- The Zoho Desk client needs a valid OAuth access token. Token refresh is not automated yet.
- Images (for example, photos of damaged items) are not processed; the agent asks customers to share them, and the owner reviews them.

## Credits

Built on OpenAI's [Customer Service Agents Demo](https://github.com/openai/openai-cs-agents-demo) (MIT licence), with its airline use case replaced by Signe's business, data, rules, integrations, evals and deployment.
