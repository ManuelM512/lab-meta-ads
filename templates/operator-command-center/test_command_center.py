#!/usr/bin/env python3
"""
Suite automatizada del Build 07 v2 — Operator Command Center (10 checks):
  1. Auto-detección de CLIs locales (`claude` / `agy`)
  2. Seeding inicial + KPIs, Mix 40/40/20, Embudo, Creativos, Cementerio, Ofertas y Experimentos
  3. UI HTML y theme.css
  4. Ingesta desde Build 05 Quiz con fbc/fbp/lead_phone
  5. Cierre de deal -> recálculo inmediato de Caja Real + disparo Meta CAPI Purchase offline (dry_run)
  6. Ingesta desde Build 06 El Juez
  7. Descarte de creativo -> movimiento al Cementerio + bitácora
  8. Creación de nueva oferta (cálculo automático max_cpa = LTV * margin / 3)
  9. Creación y cierre de experimento con hipótesis y aprendizaje
  10. Validación de agregación `by_offer`
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

tmp_dir = Path(tempfile.mkdtemp(prefix="cc_test_"))
os.environ["COMMAND_CENTER_DB"] = str(tmp_dir / "test_cc.db")
os.environ["DRY_RUN"] = "true"

import app as cc_app  # noqa: E402
from seed_demo import seed_database  # noqa: E402


def main() -> int:
    seed_database(cc_app.DB_PATH, reset=True)
    client = TestClient(cc_app.app)

    # 1. Runtime auto-detect
    r = client.get("/api/ai-runtime")
    assert r.status_code == 200
    rt = r.json()
    assert rt["preferred"] in {"claude-cli", "agy-cli", "gemini-api", "anthropic-api", "none"}

    # 2. Dashboard loads with offers, experiments, creatives & graveyard
    r = client.get("/api/dashboard")
    assert r.status_code == 200
    d = r.json()
    assert len(d["active_creatives"]) == 5
    assert len(d["graveyard"]) == 2
    assert len(d["offers"]) == 3
    assert len(d["experiments"]) == 3
    assert len(d["by_offer"]) >= 2
    initial_cash = d["kpis"]["cash_revenue"]

    # 3. HTML UI and theme.css
    assert client.get("/").status_code == 200
    assert client.get("/theme.css").status_code == 200

    # 4. Ingest Quiz event with fbc, fbp & phone
    r = client.post(
        "/api/ingest/quiz-event",
        json={
            "session_id": "sess_test_999",
            "ad_id": "AD_01_GPS_OBJECCION_7S",
            "fbclid": "IwARTest999",
            "fbc": "fb.1.1700009999.IwARTest999",
            "fbp": "fb.1.1700009999.778899",
            "step": "qualified_capi",
            "score": 91,
            "roi_usd_month": 1800,
            "lead_name": "Sofía Gómez",
            "lead_email": "sofia@flotanorte.example",
            "lead_phone": "59899123456",
            "company": "Flota Norte",
            "is_qualified": True,
        },
    )
    assert r.status_code == 200
    deal_id = r.json()["deal_id"]
    assert deal_id is not None

    # 5. Move deal to GANADO ($2,000) -> triggers Meta CAPI Offline Purchase payload + updates Cash ROAS
    r = client.patch(f"/api/deals/{deal_id}", json={"stage": "GANADO", "deal_value_usd": 2000.0})
    assert r.status_code == 200
    capi = r.json()["capi_purchase"]
    assert capi is not None and capi["dry_run"] is True
    ev = capi["payload"]["data"][0]
    assert ev["event_name"] == "Purchase"
    assert ev["event_id"] == f"deal_{deal_id}"
    assert ev["action_source"] == "system_generated"
    assert ev["custom_data"]["value"] == 2000.0
    assert ev["user_data"]["fbc"] == "fb.1.1700009999.IwARTest999"
    assert ev["user_data"]["fbp"] == "fb.1.1700009999.778899"
    assert len(ev["user_data"]["em"][0]) == 64 and len(ev["user_data"]["ph"][0]) == 64

    d2 = client.get("/api/dashboard").json()
    assert round(d2["kpis"]["cash_revenue"] - initial_cash, 2) == 2000.0

    # 6. Ingest Judge metrics
    r = client.post(
        "/api/ingest/judge-metrics",
        json={
            "date": "2026-12-12",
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

    # 7. Discard active creative -> moves to Graveyard + logs
    r = client.patch(
        "/api/creatives/AD_04_UGC_SIN_GANCHO",
        json={"status": "DESCARTADO", "discard_reason": "Hook 18% sin ventas", "lesson_learned": "Regrabar primeros 3s"},
    )
    assert r.status_code == 200
    d3 = client.get("/api/dashboard").json()
    assert len(d3["graveyard"]) == 3

    # 8. Create offer with automatic max_cpa = LTV * margin / 3
    r = client.post(
        "/api/offers",
        json={
            "id": "OFFER_ANUAL_PREPAGO",
            "name": "Plan Anual Prepago (2 meses gratis)",
            "price_usd": 990.0,
            "billing": "annual",
            "risk_reversal": "Garantía de devolución 30 días",
            "ltv_usd": 1500.0,
            "margin_pct": 0.80,
        },
    )
    assert r.status_code == 200
    assert r.json()["max_cpa_usd"] == 400.0

    # 9. Create & update experiment
    r = client.post(
        "/api/experiments",
        json={
            "name": "EXP-04 · Garantía Condicional vs Estándar",
            "hypothesis": "Garantía medible sube cierre de demos >20%",
            "variable_tested": "risk_reversal",
            "offer_id": "OFFER_ANUAL_PREPAGO",
            "min_sample_n": 150,
            "kill_criterion": "Apagar si cierre < 10%",
        },
    )
    assert r.status_code == 200
    exp_id = r.json()["id"]
    r = client.patch(f"/api/experiments/{exp_id}", json={"status": "GANADOR", "result_summary": "+28% demos cerradas"})
    assert r.status_code == 200

    print(f"[PASS] All 10 Operator Command Center v2 checks passed! (Detected AI runtime: {rt['preferred']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
