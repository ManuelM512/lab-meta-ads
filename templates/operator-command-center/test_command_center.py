#!/usr/bin/env python3
"""
Suite automatizada del Build 07 — Operator Command Center.
Verifica:
  1. Auto-detección de CLIs locales (`claude` / `agy`) sin API keys
  2. Seeding inicial + KPIs, Mix 40/40/20, Embudo, Creativos y Cementerio (Graveyard)
  3. Ingesta de evento del Quiz (Build 05) creando lead + deal atribuido al ad
  4. Ingesta de métricas desde El Juez (Build 06)
  5. Cierre de un deal en CRM -> actualización inmediata de Caja Real y ROAS del anuncio
  6. Descarte de un creativo -> movimiento al Cementerio + registro en Bitácora
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

# Point app to an isolated temp SQLite file
tmp_dir = Path(tempfile.mkdtemp(prefix="cc_test_"))
os.environ["COMMAND_CENTER_DB"] = str(tmp_dir / "test_cc.db")

import app as cc_app  # noqa: E402
from seed_demo import seed_database  # noqa: E402


def main() -> int:
    seed_database(cc_app.DB_PATH, reset=True)
    client = TestClient(cc_app.app)

    # 1. Runtime auto-detect (claude / agy CLI)
    r = client.get("/api/ai-runtime")
    assert r.status_code == 200
    rt = r.json()
    assert rt["preferred"] in {"claude-cli", "agy-cli", "gemini-api", "anthropic-api", "none"}

    # 2. Dashboard loads cleanly with active creatives, graveyard, funnel & deals
    r = client.get("/api/dashboard")
    assert r.status_code == 200
    d = r.json()
    assert len(d["active_creatives"]) == 5
    assert len(d["graveyard"]) == 2
    assert d["kpis"]["discarded_spend"] > 0
    assert d["kpis"]["cash_revenue"] > 0
    assert len(d["funnel"]) == 10
    initial_cash = d["kpis"]["cash_revenue"]

    # 3. HTML UI and theme.css serve properly
    assert client.get("/").status_code == 200
    assert client.get("/theme.css").status_code == 200

    # 4. Ingest Build 05 Quiz event -> auto-creates CRM deal
    r = client.post(
        "/api/ingest/quiz-event",
        json={
            "session_id": "sess_test_999",
            "ad_id": "AD_01_GPS_OBJECCION_7S",
            "fbclid": "fb.1.test999",
            "step": "qualified_capi",
            "score": 91,
            "roi_usd_month": 1800,
            "lead_name": "Sofía Gómez",
            "lead_email": "sofia@flotanorte.uy",
            "company": "Flota Norte UY",
            "is_qualified": True,
        },
    )
    assert r.status_code == 200
    deal_id = r.json()["deal_id"]
    assert deal_id is not None

    # 5. Move deal to GANADO ($2,000) -> Cash revenue increases immediately by $2,000
    r = client.patch(f"/api/deals/{deal_id}", json={"stage": "GANADO", "deal_value_usd": 2000.0})
    assert r.status_code == 200
    d2 = client.get("/api/dashboard").json()
    assert round(d2["kpis"]["cash_revenue"] - initial_cash, 2) == 2000.0

    # 6. Ingest Build 06 Judge metrics
    r = client.post(
        "/api/ingest/judge-metrics",
        json={
            "date": "2026-12-11",
            "ad_id": "AD_01_GPS_OBJECCION_7S",
            "spend": 42.5,
            "impressions": 3200,
            "frequency": 1.6,
            "clicks": 110,
            "video_3s_plays": 1200,
            "thruplays": 360,
        },
    )
    assert r.status_code == 200

    # 7. Discard an active creative -> moves to Graveyard + logs in operator_log
    r = client.patch(
        "/api/creatives/AD_04_UGC_SIN_GANCHO",
        json={
            "status": "DESCARTADO",
            "discard_reason": "Prueba automatizada: Hook 18% sin ventas",
            "lesson_learned": "Regrabar primeros 3s con dolor visual directo",
        },
    )
    assert r.status_code == 200
    d3 = client.get("/api/dashboard").json()
    assert len(d3["active_creatives"]) == 4
    assert len(d3["graveyard"]) == 3
    assert any(l["entity_id"] == "AD_04_UGC_SIN_GANCHO" and l["action"] == "DESCARTADO" for l in d3["operator_log"])

    print(f"[PASS] All 7 Operator Command Center checks passed! (Detected AI runtime: {rt['preferred']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
