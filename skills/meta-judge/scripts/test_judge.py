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
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

import judge
from judge import _extract_meta_creative_copy, append_memory, evaluate_ad, render_html_report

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


def run_main(argv: list[str]) -> tuple[int, str, str]:
    old = sys.argv
    sys.argv = ["judge.py", *argv]
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = judge.main()
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


def check_m0_p5() -> None:
    peso_ad = {
        "ad_id": "ARS1", "ad_name": "AD_PESOS", "spend": 4000.0, "impressions": 20000,
        "clicks": 400, "purchases": 8, "revenue": 15200.0,
    }
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        inp = tmpd / "ars.json"
        inp.write_text(json.dumps({"account_name": "Cuenta ARS", "currency": "ARS", "ads": [peso_ad]}), encoding="utf-8")
        mem = tmpd / "mem.jsonl"
        out_html = tmpd / "r.html"
        base = ["--input", str(inp), "--memory-file", str(mem), "--output", str(out_html), "--dry-run"]

        # Moneda no USD sin objetivo -> exit 2 con mensaje claro, sin escribir nada
        code, _, err = run_main(base)
        assert code == 2 and "--target-cpa" in err and "ARS" in err
        assert not mem.exists() and not out_html.exists()

        # Con objetivo 1000: no APAGAR, montos con codigo de moneda
        code, out, _ = run_main(base + ["--target-cpa", "1000"])
        assert code == 0
        assert "APAGAR" not in out and "ARS 4,000.00" in out, out
        assert "ARS 4,000.00" in out_html.read_text(encoding="utf-8")

        # Tres corridas el mismo dia -> una sola fila por anuncio y dia
        inp2 = tmpd / "usd.json"
        inp2.write_text(json.dumps({"currency": "USD", "ads": [
            {"ad_id": "X1", "ad_name": "AD_X1", "spend": 300.0, "impressions": 9000, "clicks": 200, "purchases": 0},
            {"ad_id": "X2", "ad_name": "AD_X2", "spend": 90.0, "impressions": 9000, "clicks": 200, "purchases": 0, "video_3s_plays": 3000, "thruplays": 300},
        ]}), encoding="utf-8")
        for _ in range(3):
            code, _, _ = run_main(["--input", str(inp2), "--memory-file", str(mem), "--output", str(out_html), "--dry-run"])
            assert code == 0
        rows = [json.loads(x) for x in mem.read_text(encoding="utf-8").splitlines() if x.strip()]
        keys = [(r["date"], r["ad_id"]) for r in rows]
        assert len(keys) == len(set(keys)) and {k[1] for k in keys} == {"X1", "X2"}, keys

    # 2 compras ya no escalan por defecto (--scale-min-purchases = 10)
    old = sys.argv
    sys.argv = ["judge.py", "--input", "x"]
    try:
        default_cfg = judge.parse_args()
    finally:
        sys.argv = old
    assert default_cfg.scale_min_purchases == 10
    default_cfg.currency = "USD"
    two = evaluate_ad(
        {"ad_id": "T", "ad_name": "AD_DOS", "spend": 35.0, "impressions": 3000, "clicks": 80, "purchases": 2, "revenue": 200.0},
        default_cfg,
    )
    assert two["verdict"] != "ESCALAR", two["verdict"]

    # Version de Graph API unica y configurable
    assert judge.GRAPH_API_VERSION and "v21.0" not in Path(judge.__file__).read_text(encoding="utf-8").split("GRAPH_API_VERSION =", 1)[1]


def main() -> int:
    check_m0_p5()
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

    # 8. --live delega en meta_insights (solo GET, sin red real): suma los dias por anuncio y usa la moneda de la cuenta
    import datetime as _dt
    import httpx
    from urllib.parse import urlparse as _up

    seen: list[str] = []

    def _handler(request: "httpx.Request") -> "httpx.Response":
        seen.append(request.method)
        path = _up(str(request.url)).path
        if path.endswith("/insights"):
            day = lambda d, sp, pu: {"ad_id": "9", "ad_name": "Kit [A1]", "campaign_name": "C", "spend": sp, "impressions": "1000",
                                     "clicks": "40", "date_start": d,
                                     "actions": [{"action_type": "offsite_conversion.fb_pixel_purchase", "value": str(pu)}],
                                     "action_values": [{"action_type": "offsite_conversion.fb_pixel_purchase", "value": str(pu * 300)}]}
            return httpx.Response(200, json={"data": [day("2026-12-01", "50.5", 1), day("2026-12-02", "20", 2)]})
        if path.endswith("/ads"):
            return httpx.Response(200, json={"data": [{"id": "9", "creative": {"body": "Texto", "title": "Titulo"}}]})
        return httpx.Response(200, json={"id": "act_1", "name": "Cuenta MX", "currency": "MXN", "timezone_name": "America/Mexico_City"})

    real_client = httpx.Client
    httpx.Client = lambda **kw: real_client(**{**kw, "transport": httpx.MockTransport(_handler)})
    try:
        live = judge.fetch_meta_insights("1", "TOKEN_FALSO_XYZ", "last_7d")
    finally:
        httpx.Client = real_client
    assert set(seen) == {"GET"} and len(live["ads"]) == 1
    assert live["currency"] == "MXN" and live["account_name"] == "Cuenta MX"
    ad0 = live["ads"][0]
    assert abs(ad0["spend"] - 70.5) < 1e-9 and ad0["purchases"] == 3 and ad0["clicks"] == 80 and ad0["revenue"] == 900.0
    assert ad0["body"] == "Texto"
    assert judge._preset_range("last_7d", _dt.date(2026, 12, 14)) == ("2026-12-07", "2026-12-13")

    print("[PASS] judge.py v2 checks passed (moneda/target-cpa, escalar>=10 compras, memoria sin duplicados, Bayes CI90/loss, n_min lock, offer max_cpa, Graph API object_story_spec claims, no_copy warning & REDUCIR overshoot)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
