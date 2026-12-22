from __future__ import annotations as _annotations

import json
import os
from typing import Annotated, Any

from chatkit.server import StreamingResult
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse

from server import SigneServer
from signe import config, services
from signe.agents import ALL_AGENTS, triage_agent
from signe.context import (
    SigneAgentChatContext,
    SigneAgentContext,
    create_initial_context,
    public_context,
)
from whatsapp_channel import router as whatsapp_router

app = FastAPI(title="Signe Support Agents")

# Disable tracing for zero data retention orgs
os.environ.setdefault("OPENAI_TRACING_DISABLED", "1")

# CORS configuration (adjust as needed for deployment)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

chat_server = SigneServer()
app.include_router(whatsapp_router)


def get_server() -> SigneServer:
    return chat_server


ServerDep = Annotated[SigneServer, Depends(get_server)]


@app.post("/chatkit")
async def chatkit_endpoint(request: Request, server: ServerDep) -> Response:
    payload = await request.body()
    result = await server.process(payload, {"request": request})
    if isinstance(result, StreamingResult):
        return StreamingResponse(result, media_type="text/event-stream")
    if hasattr(result, "json"):
        return Response(content=result.json, media_type="application/json")
    return Response(content=result)


@app.get("/chatkit/state")
async def chatkit_state(thread_id: str, server: ServerDep) -> dict[str, Any]:
    return await server.snapshot(thread_id, {"request": None})


@app.get("/chatkit/bootstrap")
async def chatkit_bootstrap(server: ServerDep) -> dict[str, Any]:
    return await server.snapshot(None, {"request": None})


@app.get("/chatkit/state/stream")
async def chatkit_state_stream(thread_id: str, server: ServerDep):
    thread = await server.ensure_thread(thread_id, {"request": None})
    queue = server.register_listener(thread.id)

    async def event_generator():
        try:
            initial = await server.snapshot(thread.id, {"request": None})
            yield f"data: {json.dumps(initial, default=str)}\n\n"
            while True:
                data = await queue.get()
                yield f"data: {data}\n\n"
        finally:
            server.unregister_listener(thread.id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}


def _check_admin(token: str | None) -> None:
    if not config.ADMIN_TOKEN or token != config.ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Set SIGNE_ADMIN_TOKEN and send X-Admin-Token")


@app.get("/admin/metrics")
async def admin_metrics(x_admin_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """Live numbers for the owner: auto-resolution rate, escalations, latency."""
    _check_admin(x_admin_token)
    return services.metrics_summary()


@app.get("/admin/tickets")
async def admin_tickets(
    status: str = "open", x_admin_token: Annotated[str | None, Header()] = None
) -> list[dict[str, Any]]:
    """Open human-handoff tickets, newest first."""
    _check_admin(x_admin_token)
    from signe import db

    with db.connection() as conn:
        return db.rows(
            conn, "SELECT * FROM tickets WHERE status=? ORDER BY created_at DESC", (status,)
        )


__all__ = [
    "ALL_AGENTS",
    "SigneAgentChatContext",
    "SigneAgentContext",
    "app",
    "chat_server",
    "create_initial_context",
    "public_context",
    "triage_agent",
]
