#!/usr/bin/env python3
"""
Suite automatizada del Build 07 v2 — Operator Command Center (14 checks):
  1-10: runtime CLI, seeding/dashboard, UI, Quiz ingest con fbc/fbp/phone,
        Offline CAPI Purchase al pasar a GANADO, Judge ingest, Graveyard, Offers, Experiments
  11: Idempotencia real: dos POST /api/ingest/quiz-event idénticos -> 1 solo deal (deduped=True)
  12: Validación margin_pct (75 en vez de 0.75 -> HTTP 422)
  13: Cliente recurrente post-GANADO con mismo email y nueva session_id -> crea nueva oportunidad
  14: Concurrencia multi-hilo (6 POST simultáneos misma session_id) -> 0 errores 500, exactamente 1 deal
  Nota: usa directorio temporal local `.tmp_test_cc` para evitar errores ACL de Windows DSH.
"""

from __future__ import annotations

import concurrent.futures
import os
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

LOCAL_TMP = Path(__file__).resolve().parent / ".tmp_test_cc"
shutil.rmtree(LOCAL_TMP, ignore_errors=True)
LOCAL_TMP.mkdir(parents=True, exist_ok=True)
os.environ["COMMAND_CENTER_DB"] = str(LOCAL_TMP / "test_cc.db")
os.environ["DRY_RUN"] = "true"

import app as cc_app  # noqa: E402
from seed_demo import seed_database  # noqa: E402


def main() -> int:
    try:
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
        initial_cash = d["kpis"]["cash_revenue"]
        initial_deals_count = len(d["deals"])

        # 3. HTML UI and theme.css
        assert client.get("/").status_code == 200
        assert client.get("/theme.css").status_code == 200

        # 4 & 11. Ingest Quiz event twice (idempotency check -> must create ONLY 1 deal)
        quiz_payload = {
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
        }
        r1 = client.post("/api/ingest/quiz-event", json=quiz_payload)
        assert r1.status_code == 200 and r1.json()["deduped"] is False
        deal_id = r1.json()["deal_id"]
        assert deal_id is not None

        r2 = client.post("/api/ingest/quiz-event", json=quiz_payload)
        assert r2.status_code == 200
        assert r2.json()["deal_id"] == deal_id
        assert r2.json()["deduped"] is True
        assert len(client.get("/api/dashboard").json()["deals"]) == initial_deals_count + 1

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

        # 13. Returning customer after GANADO with new session_id -> MUST create a new opportunity (not merge into GANADO)
        renewal_payload = {**quiz_payload, "session_id": "sess_test_999_renewal", "score": 95}
        r_ren = client.post("/api/ingest/quiz-event", json=renewal_payload)
        assert r_ren.status_code == 200
        assert r_ren.json()["deduped"] is False
        assert r_ren.json()["deal_id"] != deal_id

        # 14. Concurrent multi-threaded POST with identical session_id -> 0 HTTP 500s, strictly 1 deal created
        before_conc = len(client.get("/api/dashboard").json()["deals"])
        conc_payload = {
            **quiz_payload,
            "session_id": "sess_concurrent_race_01",
            "lead_email": "concurrencia@flota.example",
            "company": "Flota Concurrencia",
        }

        def _fire(_idx: int) -> tuple[int, dict]:
            resp = client.post("/api/ingest/quiz-event", json=conc_payload)
            return resp.status_code, resp.json()

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_fire, range(6)))

        assert all(code == 200 for code, _ in results), f"Error en concurrencia: {results}"
        deal_ids = {body["deal_id"] for _, body in results}
        assert len(deal_ids) == 1, f"Se crearon múltiples deals en concurrencia: {deal_ids}"
        created_flags = [body["deduped"] for _, body in results]
        assert created_flags.count(False) == 1 and created_flags.count(True) == 5, f"Flags inesperados: {created_flags}"
        after_conc = len(client.get("/api/dashboard").json()["deals"])
        assert after_conc == before_conc + 1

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
        assert len(client.get("/api/dashboard").json()["graveyard"]) == 3

        # 8 & 12. Create offer + reject invalid margin_pct=75 with 422
        r_bad = client.post(
            "/api/offers",
            json={"id": "OFFER_BAD", "name": "Bad Margin", "price_usd": 100.0, "ltv_usd": 1000.0, "margin_pct": 75.0},
        )
        assert r_bad.status_code == 422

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
        assert r.status_code == 200 and r.json()["max_cpa_usd"] == 400.0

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
        assert client.patch(f"/api/experiments/{exp_id}", json={"status": "GANADOR", "result_summary": "+28% demos"}).status_code == 200

        print(f"[PASS] All 14 Operator Command Center v2 checks passed (including post-GANADO renewal, multi-thread concurrency & margin_pct validation)! (AI runtime: {rt['preferred']})")
        return 0
    finally:
        shutil.rmtree(LOCAL_TMP, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
