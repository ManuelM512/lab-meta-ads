#!/usr/bin/env python3
"""
Tests unitarios para Build 06 — El Juez v2 Bayesiano (judge.py):
  1. Beta-Binomial posterior (P>tope, IC 90% CPA, expected_loss_usd)
  2. Bloqueo MUESTRA_INSUFICIENTE cuando clicks < n_min
  3. Guardrails por oferta (offer_max_cpa = LTV * margin / 3)
  4. Compliance claims linter (CLAIM_BLOQUEADO sobre patrones de sample_claims.json)
  5. Renderizado HTML incluyendo IC 90% y Pérdida esperada en la tabla
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from judge import _extract_meta_creative_copy, evaluate_ad, render_html_report

HERE = Path(__file__).resolve().parent


def make_cfg() -> argparse.Namespace:
    return argparse.Namespace(
        max_spend_no_sale=120.0,
        max_cpa=120.0,
        scale_max_cpa=None,
        scale_min_purchases=2,
        min_spend_eval=30.0,
        min_clicks_eval=50,
        hook_threshold=25.0,
        hold_threshold=15.0,
        dry_run=True,
    )


def main() -> int:
    cfg = make_cfg()
    claims_rules = json.loads((HERE / "sample_claims.json").read_text(encoding="utf-8"))["forbidden_patterns"]
    offers_map = {"OFFER_HIGH_TICKET": {"ltv_usd": 1800.0, "margin_pct": 0.80}}  # max_cpa = 480

    # 1. Winner escalable con Bayes sólido
    winner = evaluate_ad(
        {
            "ad_id": "1",
            "ad_name": "AD_WINNER",
            "spend": 140.0,
            "impressions": 10000,
            "clicks": 300,
            "video_3s_plays": 3500,
            "thruplays": 1000,
            "purchases": 4,
            "revenue": 1200.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert winner["verdict"] == "ESCALAR"
    assert winner["cpa_ci_low"] is not None and winner["cpa_ci_high"] is not None
    assert winner["expected_loss_usd"] is not None

    # 2. Muestra insuficiente bloquea veredicto prematuro si clicks < 50
    small_n = evaluate_ad(
        {
            "ad_id": "2",
            "ad_name": "AD_SMALL_SAMPLE",
            "spend": 45.0,
            "impressions": 2000,
            "clicks": 22,
            "video_3s_plays": 700,
            "thruplays": 200,
            "purchases": 1,
            "revenue": 100.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert small_n["verdict"] == "MUESTRA_INSUFICIENTE"

    # 3. Guardrail por oferta: CPA $200 falla contra global $120 pero escala bajo OFFER_HIGH_TICKET ($480)
    high_ticket = evaluate_ad(
        {
            "ad_id": "3",
            "ad_name": "AD_DFY_SETUP",
            "offer_id": "OFFER_HIGH_TICKET",
            "spend": 600.0,
            "impressions": 18000,
            "clicks": 220,
            "video_3s_plays": 6000,
            "thruplays": 1600,
            "purchases": 3,
            "revenue": 5400.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert high_ticket["offer_max_cpa"] == 480.0
    assert high_ticket["verdict"] == "ESCALAR"

    # 4. Claims compliance linter dispara CLAIM_BLOQUEADO
    bad_claim = evaluate_ad(
        {
            "ad_id": "4",
            "ad_name": "AD_BAD_COPY",
            "body": "Resultados garantizados en 7 días con nuestro software.",
            "spend": 90.0,
            "impressions": 5000,
            "clicks": 120,
            "purchases": 3,
            "revenue": 600.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert bad_claim["verdict"] == "CLAIM_BLOQUEADO"
    assert bad_claim["claims_audit_status"] == "blocked"
    assert len(bad_claim["compliance_violations"]) >= 1

    # 5. Extracción de copy en Graph API (object_story_spec + asset_feed_spec) + warning no_copy
    oss_copy = _extract_meta_creative_copy(
        {
            "object_story_spec": {
                "link_data": {"message": "Ahorra sin esfuerzo con 100% garantizado hoy", "name": "Titulo Link"},
                "video_data": {"message": "Demo en 7 segundos", "title": "Video Title"},
            },
            "asset_feed_spec": {
                "bodies": [{"text": "Body dinamico"}],
                "titles": [{"text": "Headline dinamico"}],
            },
        }
    )
    assert "100% garantizado" in oss_copy["body"]
    assert "Body dinamico" in oss_copy["body"]
    assert "Titulo Link" in oss_copy["title"]

    live_blocked = evaluate_ad(
        {
            "ad_id": "4b",
            "ad_name": "AD_LIVE_OSS",
            "angle": oss_copy["title"],
            "body": oss_copy["body"],
            "spend": 100.0,
            "impressions": 6000,
            "clicks": 110,
            "purchases": 2,
            "revenue": 400.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert live_blocked["verdict"] == "CLAIM_BLOQUEADO"

    # Anuncio sin copy con --claims-file activo -> debe marcar claims_audit_status="no_copy"
    assert winner["claims_audit_status"] == "no_copy"

    # 6. Overshoot guardrail: 1 compra a CPA $215 (>1.5x tope $120) -> REDUCIR (no MANTENER pasivo)
    overshoot = evaluate_ad(
        {
            "ad_id": "5",
            "ad_name": "AD_OVERSHOOT_CPA",
            "body": "Calculá tu ahorro real en planos HVAC.",
            "spend": 215.0,
            "impressions": 11200,
            "clicks": 170,
            "video_3s_plays": 3100,
            "thruplays": 620,
            "purchases": 1,
            "revenue": 299.0,
        },
        cfg,
        offers_map=offers_map,
        claims_rules=claims_rules,
    )
    assert overshoot["verdict"] == "REDUCIR", f"Esperaba REDUCIR, obtuvo {overshoot['verdict']}"
    assert overshoot["claims_audit_status"] == "checked"

    # 7. HTML report explicitly displays IC90, Expected Loss, REDUCIR y warning banner de no_copy/live_copy_warning
    html_out = render_html_report(
        {
            "account_name": "Test",
            "date_range": "last_7d",
            "live_copy_warning": "Timeout simulado consultando /ads",
        },
        [winner, small_n, high_ticket, bad_claim, overshoot],
        [],
        cfg,
        "2026-12-12",
    )
    assert "IC90:" in html_out and "Pérd. esp.:" in html_out and "CLAIM_BLOQUEADO" in html_out
    assert "REDUCIR" in html_out and "SIN COPY CLAIMS" in html_out and "Timeout simulado" in html_out

    print("[PASS] judge.py v2 checks passed (Bayes CI90/loss, n_min lock, offer max_cpa, Graph API object_story_spec claims, no_copy warning & REDUCIR overshoot)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
