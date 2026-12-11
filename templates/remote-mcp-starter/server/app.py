#!/usr/bin/env python3
"""
Build 04 — Remote MCP Server Starter (Anti-Copy "Cerebro en la Nube").

Implements:
  - Streamable HTTP MCP JSON-RPC 2.0 endpoint (POST /mcp: initialize, tools/list, tools/call)
  - Bearer License Key authentication backed by SQLite (easy to swap for Postgres/Supabase)
  - Monthly usage quota enforcement + per-minute sliding-window rate limiter (anti agent-loops)
  - Stripe webhook handler (POST /webhooks/stripe) to auto-provision & revoke licenses
  - Admin key management endpoint (POST /admin/keys)

Run locally:
  uvicorn server.app:app --reload --port 8787
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request

DB_PATH = Path(os.getenv("MCP_DB_PATH", Path(__file__).resolve().parent / "licenses.db"))
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "dev-admin-secret")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))

app = FastAPI(title="Remote MCP Starter (Anti-Copy Brain)", version="1.0.0")

# In-memory sliding window rate limiter (per license key)
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS licenses (
                api_key TEXT PRIMARY KEY,
                customer_email TEXT NOT NULL,
                stripe_sub_id TEXT,
                plan TEXT NOT NULL DEFAULT 'pro',
                monthly_quota INTEGER NOT NULL DEFAULT 300,
                used_this_month INTEGER NOT NULL DEFAULT 0,
                usage_month TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL
            )
            """
        )
        conn.commit()


init_db()


def _current_month() -> str:
    return time.strftime("%Y-%m", time.gmtime())


def _create_license(email: str, plan: str = "pro", quota: int = 300, stripe_sub_id: str | None = None) -> str:
    key = "mcp_live_" + secrets.token_urlsafe(24)
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO licenses (api_key, customer_email, stripe_sub_id, plan, monthly_quota, used_this_month, usage_month, active, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?)
            """,
            (key, email, stripe_sub_id, plan, quota, _current_month(), int(time.time())),
        )
        conn.commit()
    return key


def _authorize_and_meter(auth_header: str | None, consume: bool = False) -> dict[str, Any]:
    if not auth_header or not auth_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing Bearer license key",
            headers={"WWW-Authenticate": 'Bearer realm="remote-mcp"'},
        )
    token = auth_header.split(" ", 1)[1].strip()

    # Sliding-window rate limit check (protects against runaway AI agent loops)
    now = time.time()
    bucket = _rate_buckets[token]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_PER_MIN:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded ({RATE_LIMIT_PER_MIN}/min)")
    bucket.append(now)

    with get_db() as conn:
        row = conn.execute("SELECT * FROM licenses WHERE api_key = ?", (token,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Invalid license key")
        if not row["active"]:
            raise HTTPException(status_code=403, detail="Subscription inactive or revoked")

        month = _current_month()
        used = row["used_this_month"] if row["usage_month"] == month else 0
        if consume:
            if used >= row["monthly_quota"]:
                raise HTTPException(status_code=429, detail=f"Monthly quota exceeded ({used}/{row['monthly_quota']})")
            used += 1
            conn.execute(
                "UPDATE licenses SET used_this_month = ?, usage_month = ? WHERE api_key = ?",
                (used, month, token),
            )
            conn.commit()

        return {
            "email": row["customer_email"],
            "plan": row["plan"],
            "used": used,
            "quota": row["monthly_quota"],
        }


# ---------------------------------------------------------------------------
# PROPRIETARY SERVER-SIDE TOOLS ("EL CEREBRO" — NEVER SHIPPED TO CLIENT PC)
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "name": "plan_cad_hvac_layout",
        "description": "Applies proprietary HVAC/MEP sizing rules server-side and returns deterministic drawing primitives for the dumb local CAD bridge.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_name": {"type": "string"},
                "area_m2": {"type": "number"},
                "norm_country": {"type": "string", "default": "UY"},
            },
            "required": ["room_name", "area_m2"],
        },
    },
    {
        "name": "validate_bank_balance_proof",
        "description": "Deterministic accounting balance integrity proof (Opening + Movements == Closing) returning exact discrepancy rows.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opening_balance": {"type": "number"},
                "closing_balance": {"type": "number"},
                "movements": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["opening_balance", "closing_balance", "movements"],
        },
    },
]


def execute_tool(name: str, args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    if name == "plan_cad_hvac_layout":
        area = float(args["area_m2"])
        room = str(args["room_name"])
        country = str(args.get("norm_country", "UY")).upper()
        # Proprietary sizing heuristic (lives ONLY on server)
        btu_per_m2 = 600 if country in {"UY", "AR", "CL"} else 550
        btu_needed = round(area * btu_per_m2)
        units = max(1, round(btu_needed / 12000))
        return {
            "room_name": room,
            "country_norm": country,
            "btu_required": btu_needed,
            "recommended_units": units,
            "primitives": [
                {"op": "ensure_layer", "name": "HVAC-EQUIP", "color": 4},
                {"op": "insert_block", "block": "SPLIT_12K", "count": units, "label": f"{room} ({btu_needed} BTU)"},
            ],
            "quota_remaining": ctx["quota"] - ctx["used"],
        }

    if name == "validate_bank_balance_proof":
        opening = float(args["opening_balance"])
        closing = float(args["closing_balance"])
        movs = [float(m) for m in args["movements"]]
        computed = round(opening + sum(movs), 2)
        diff = round(closing - computed, 2)
        running = []
        acc = opening
        for idx, m in enumerate(movs, 1):
            acc = round(acc + m, 2)
            running.append({"row": idx, "movement": m, "running_balance": acc})
        return {
            "balanced": abs(diff) < 0.005,
            "computed_closing": computed,
            "expected_closing": round(closing, 2),
            "discrepancy": diff,
            "running_balances": running,
            "quota_remaining": ctx["quota"] - ctx["used"],
        }

    raise HTTPException(status_code=404, detail=f"Unknown tool: {name}")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "remote-mcp-starter"}


@app.post("/mcp")
async def mcp_endpoint(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    body = await request.json()
    rpc_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method == "initialize":
        _authorize_and_meter(authorization, consume=False)
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2025-03-26",
                "serverInfo": {"name": "lab-remote-mcp", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        _authorize_and_meter(authorization, consume=False)
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        ctx = _authorize_and_meter(authorization, consume=True)
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        result_obj = execute_tool(tool_name, tool_args, ctx)
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result_obj, ensure_ascii=False)}]},
        }

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


@app.post("/admin/keys")
async def admin_create_key(request: Request, x_admin_secret: str | None = Header(default=None)) -> dict[str, Any]:
    if x_admin_secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")
    data = await request.json()
    email = data.get("email", "demo@client.com")
    plan = data.get("plan", "pro")
    quota = int(data.get("quota", 300))
    key = _create_license(email=email, plan=plan, quota=quota, stripe_sub_id=data.get("stripe_sub_id"))
    return {"api_key": key, "email": email, "plan": plan, "monthly_quota": quota}


@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request, stripe_signature: str | None = Header(default=None)) -> dict[str, Any]:
    raw = await request.body()
    if STRIPE_WEBHOOK_SECRET:
        if not stripe_signature:
            raise HTTPException(status_code=400, detail="Missing Stripe-Signature")
        # Simple HMAC check (in production use stripe.Webhook.construct_event)
        parts = dict(kv.split("=", 1) for kv in stripe_signature.split(",") if "=" in kv)
        ts = parts.get("t", "")
        v1 = parts.get("v1", "")
        expected = hmac.new(STRIPE_WEBHOOK_SECRET.encode(), f"{ts}.".encode() + raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, v1):
            raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    event = json.loads(raw.decode("utf-8"))
    etype = event.get("type", "")
    obj = event.get("data", {}).get("object", {})

    if etype == "checkout.session.completed":
        email = obj.get("customer_details", {}).get("email") or obj.get("customer_email") or "customer@stripe.local"
        sub_id = obj.get("subscription") or obj.get("id")
        key = _create_license(email=email, plan="pro", quota=300, stripe_sub_id=sub_id)
        return {"action": "provisioned", "email": email, "api_key": key}

    if etype in {"customer.subscription.deleted", "invoice.payment_failed"}:
        sub_id = obj.get("id") or obj.get("subscription")
        with get_db() as conn:
            conn.execute("UPDATE licenses SET active = 0 WHERE stripe_sub_id = ?", (sub_id,))
            conn.commit()
        return {"action": "revoked", "stripe_sub_id": sub_id}

    return {"action": "ignored", "type": etype}
