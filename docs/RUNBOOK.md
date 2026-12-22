# Signe Support Agents: Runbook

For whoever operates the system day to day.

## Daily checks (2 minutes)

1. **Open tickets:** `GET /admin/tickets` with header `X-Admin-Token`. Reply to `high` and `urgent` first. Refund approvals are category `refund_approval`.
2. **Health of the bot:** `GET /admin/metrics`. Watch:
   - `auto_resolution_rate` falling: the agents are escalating more than usual. Read recent tickets to see why.
   - `blocked_by_guardrails` rising: either abuse, or the relevance guardrail is too strict.
   - `median_latency_ms` above about 8000: check model choice and OpenAI status.

## Going live with real data

1. Export Signe's catalogue and current orders into `python-backend/signe/data/seed.json` (same shape as the demo file). Keep this file private; do not commit real customer data to a public repository. Mount it and set `SIGNE_SEED_PATH` instead.
2. Delete the old database (`SIGNE_DB_PATH`) so it reseeds, or import directly into SQLite.
3. Edit `signe/knowledge/policies.md` so every section matches the real policy.
4. Set `SIGNE_REFUND_AUTO_APPROVE_LIMIT`, `SIGNE_RETURN_WINDOW_DAYS` and `SIGNE_BULK_MIN_QTY`.
5. Run `uv run pytest -q`, then `python evals/run_evals.py`, and fix any failures before switching on WhatsApp.

## Connecting WhatsApp

1. In [Meta for Developers](https://developers.facebook.com/), create an app with the WhatsApp product.
2. Copy the phone number ID and an access token into `WHATSAPP_PHONE_NUMBER_ID` and `WHATSAPP_TOKEN`.
3. Choose any secret string for `WHATSAPP_VERIFY_TOKEN`.
4. Set the webhook URL to `https://<backend>/whatsapp/webhook` with the same verify token, and subscribe to the `messages` field.
5. Send a test message. The reply should arrive within a few seconds, and `/admin/metrics` should show a `whatsapp` turn.

## Connecting Zoho Desk (optional)

Set `ZOHO_DESK_ORG_ID`, `ZOHO_DESK_DEPARTMENT_ID` and `ZOHO_DESK_OAUTH_TOKEN` (and `ZOHO_DESK_BASE_URL` for non-India data centres). Tickets are always saved locally first, so a Zoho outage never loses a handoff; failures are logged as warnings.

## Common problems

| Symptom | Likely cause | Fix |
|---|---|---|
| Bot says "Not verified" repeatedly | Customer gives a different phone than the order's | Ask for the order ID and the phone used at checkout; otherwise escalate |
| Every message refused | Relevance guardrail too strict, or wrong model name | Check `SIGNE_GUARDRAIL_MODEL`; read the guardrail reasoning in the web UI |
| WhatsApp webhook verification fails | Verify token mismatch | Make `WHATSAPP_VERIFY_TOKEN` match the Meta dashboard exactly |
| No WhatsApp replies | Expired access token | Generate a permanent system-user token in Meta Business settings |
| Stock looks wrong | Seed data out of date | Re-import stock; exchanges reserve one unit of the new size |

## Changing behaviour safely

1. Change prompts in `signe/agents.py` or rules in `signe/services.py`.
2. Add or update a case in `evals/cases.jsonl` that captures the new behaviour.
3. Run tests and evals. Ship only if accuracy didn't drop.
