#!/usr/bin/env python3
"""End-to-end automated verification for Build 04 (Remote MCP Server)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

# Use isolated temp DB for clean testing
tmp_db = Path(tempfile.gettempdir()) / "test_remote_mcp_licenses.db"
if tmp_db.exists():
    tmp_db.unlink()
os.environ["MCP_DB_PATH"] = str(tmp_db)
os.environ["ADMIN_SECRET"] = "test-secret"

from fastapi.testclient import TestClient
from server.app import app

client = TestClient(app)


def run_tests() -> None:
    # 1. Health check
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"

    # 2. Unauthenticated MCP call MUST fail with 401
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401, f"Expected 401, got {r.status_code}"

    # 3. Provision license via Stripe webhook simulation
    r = client.post(
        "/webhooks/stripe",
        json={
            "type": "checkout.session.completed",
            "data": {"object": {"id": "sub_test_123", "customer_email": "estudio@cliente.uy"}},
        },
    )
    assert r.status_code == 200
    api_key = r.json()["api_key"]
    headers = {"Authorization": f"Bearer {api_key}"}

    # 4. Initialize + tools/list
    r = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "lab-remote-mcp"

    r = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert r.status_code == 200 and len(r.json()["result"]["tools"]) == 2

    # 5. Execute server-side brain tools + verify metering
    r = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "plan_cad_hvac_layout", "arguments": {"room_name": "Oficina Norte", "area_m2": 45, "norm_country": "UY"}},
        },
    )
    assert r.status_code == 200
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["btu_required"] == 27000 and out["quota_remaining"] == 299

    r = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "validate_bank_balance_proof",
                "arguments": {"opening_balance": 1000, "closing_balance": 1250, "movements": [500, -250]},
            },
        },
    )
    assert r.status_code == 200
    out2 = json.loads(r.json()["result"]["content"][0]["text"])
    assert out2["balanced"] is True and out2["quota_remaining"] == 298

    # 6. Revoke subscription via Stripe webhook -> immediate 403
    r = client.post(
        "/webhooks/stripe",
        json={"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_test_123"}}},
    )
    assert r.status_code == 200 and r.json()["action"] == "revoked"

    r = client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 5, "method": "tools/list"},
    )
    assert r.status_code == 403, f"Expected 403 after revocation, got {r.status_code}"

    print("[PASS] All 6 Remote MCP security, metering & Stripe lifecycle checks passed!")


if __name__ == "__main__":
    run_tests()
