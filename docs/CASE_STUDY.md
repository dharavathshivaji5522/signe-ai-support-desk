# Case study: deploying AI support for Signe

## Client

Signe, a campus-focused D2C brand for personalised clothing, selling through campus events and online.

## Discovery

The system is scoped to five request types: order status, size changes, refunds, bulk club orders and policy questions. Before launch, tag a sample of past messages to confirm this split and add any missing type. Two constraints shaped the design:

- **Personalised items can't simply be swapped.** A hoodie with a name printed on it needs a reprint, so the agent must never promise a free exchange for it.
- **The founder must stay in control of money.** Refunds are approved automatically only when they are small and clearly within policy.

## Solution

Six agents (triage plus five specialists) built on the OpenAI Agents SDK, connected to Signe's orders, stock, refunds and tickets. Business rules run in code (`services.py`), so outcomes are predictable and testable. The same agents serve the web chat and WhatsApp, and every handoff creates a ticket with context.

## How success is measured

| Measure | Source |
|---|---|
| Accuracy on 24 scripted scenarios, per category | `evals/report.md` |
| Share of conversations resolved without a human | `/admin/metrics` -> `auto_resolution_rate` |
| Median response time | `/admin/metrics` -> `median_latency_ms` |
| Escalations by type | `/admin/metrics` -> `tickets_by_category` |

## Results

*Fill in after a live pilot, from the sources above. Do not estimate.*

- Eval accuracy:
- Pilot length and number of conversations:
- Auto-resolution rate:
- Median response time (before vs after):
- Owner hours saved per week:

## What I would do next

1. Move conversation state and data to PostgreSQL for multi-instance hosting.
2. Accept photos of damaged items and attach them to the ticket.
3. Automate Zoho OAuth token refresh.
4. Add a weekly report to the owner on WhatsApp with the metrics above.
