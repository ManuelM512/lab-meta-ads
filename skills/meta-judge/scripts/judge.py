#!/usr/bin/env python3
"""
Build 06 — El Juez v2 (Meta Ads Daily Auditor + Hook/Hold 2x2 Matrix + Persistent Memory)

Basado en:
- Benjamín Cordero (transcripts/META-ADS-con-CLAUDE...): reglas matemáticas de apagado y escalado.
- Dossier 05 (reportes/playbooks-y-arquitectura-tecnica.html): matriz 2x2 Hook Rate vs Hold Rate,
  arquitectura híbrida Graph API + Meta Ads MCP oficial y memoria persistente JSONL.

Uso offline (prueba):
  python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run

Uso live (Meta Graph API, version en META_GRAPH_API_VERSION, solo lectura):
  python skills/meta-judge/scripts/judge.py --live --date-preset last_7d
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MEMORY_FILE = REPO_ROOT / "memory" / "judge-learnings.jsonl"
REPORTES_DIR = REPO_ROOT / "reportes"
GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")


def safe_div(num: float, den: float) -> float | None:
    if den <= 0:
        return None
    return num / den


def extract_action_value(actions: list[dict[str, Any]] | None, action_types: set[str]) -> float:
    if not actions:
        return 0.0
    for item in actions:
        if item.get("action_type") in action_types:
            try:
                return float(item.get("value", 0))
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def _extract_meta_creative_copy(creative: dict[str, Any] | None) -> dict[str, str]:
    """
    Extrae textos de anuncio desde todos los nodos donde Meta Graph API los ubica:
    creative.body/title, object_story_spec (link_data/video_data/photo_data/child_attachments)
    y asset_feed_spec (bodies/titles/descriptions de Dynamic Creative).
    """
    if not isinstance(creative, dict):
        return {"title": "", "body": ""}

    titles: list[str] = []
    bodies: list[str] = []

    def _add(bucket: list[str], value: Any) -> None:
        txt = str(value or "").strip()
        if txt and txt not in bucket:
            bucket.append(txt)

    _add(titles, creative.get("title"))
    _add(bodies, creative.get("body"))

    oss = creative.get("object_story_spec")
    if isinstance(oss, dict):
        link_data = oss.get("link_data")
        if isinstance(link_data, dict):
            _add(bodies, link_data.get("message"))
            _add(titles, link_data.get("name"))
            _add(bodies, link_data.get("description"))
            for child in link_data.get("child_attachments") or []:
                if isinstance(child, dict):
                    _add(titles, child.get("name"))
                    _add(bodies, child.get("description"))
        video_data = oss.get("video_data")
        if isinstance(video_data, dict):
            _add(bodies, video_data.get("message"))
            _add(titles, video_data.get("title"))
            _add(bodies, video_data.get("link_description"))
        photo_data = oss.get("photo_data")
        if isinstance(photo_data, dict):
            _add(bodies, photo_data.get("caption"))

    afs = creative.get("asset_feed_spec")
    if isinstance(afs, dict):
        for item in afs.get("titles") or []:
            if isinstance(item, dict):
                _add(titles, item.get("text"))
        for key in ("bodies", "descriptions"):
            for item in afs.get(key) or []:
                if isinstance(item, dict):
                    _add(bodies, item.get("text"))

    return {
        "title": " | ".join(titles),
        "body": "\n".join(bodies),
    }


def _load_meta_insights():
    """Cliente Graph de solo lectura compartido con la maquina (opportunity-machine/scripts/meta_insights.py)."""
    scripts = str(REPO_ROOT / "skills" / "opportunity-machine" / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)  # al final: no tapa modulos propios del juez
    import meta_insights
    return meta_insights


def _preset_range(date_preset: str, today: dt.date) -> tuple[str, str]:
    """date_preset -> (desde, hasta) en la zona de la cuenta. El dia en curso es parcial y se excluye, salvo `today`."""
    yesterday = today - dt.timedelta(days=1)
    if date_preset == "today":
        return today.isoformat(), today.isoformat()
    if date_preset == "yesterday":
        return yesterday.isoformat(), yesterday.isoformat()
    m = re.fullmatch(r"last_(\d+)d", date_preset or "")
    if not m or int(m.group(1)) < 1:
        raise RuntimeError(f"date_preset no soportado en --live: {date_preset!r} (usar today, yesterday o last_Nd)")
    return (yesterday - dt.timedelta(days=int(m.group(1)) - 1)).isoformat(), yesterday.isoformat()


def fetch_meta_insights(account_id: str, access_token: str, date_preset: str) -> dict[str, Any]:
    """Lee Meta en vivo (solo GET) mediante meta_insights y lo adapta al formato `ads` del juez."""
    mi = _load_meta_insights()
    try:
        from info_config import load_info_config
        info_cfg = load_info_config()
    except Exception:  # noqa: BLE001 - sin configuracion se usan los valores por defecto del cliente
        info_cfg = {}
    normalized_id = mi.normalize_account_id(account_id)
    try:
        try:
            account = mi.fetch_account(normalized_id, access_token, info_cfg)
        except mi.GraphError as exc:  # sin permiso sobre la cuenta: se sigue con los insights, que traen la moneda
            print(f"[WARN] No se pudo leer la cuenta: {exc.message}", file=sys.stderr)
            account = {}
        since, until = _preset_range(date_preset, mi.account_today(account.get("timezone_name")))
        rows = mi.fetch_insights(normalized_id, access_token, since, until, info_cfg,
                                 extra_fields=("campaign_name", "clicks", "account_currency"))
        copy_map: dict[str, dict[str, str]] = {}
        live_copy_warning = ""
        try:
            params = {"fields": "id,creative{body,title,object_story_spec,asset_feed_spec}",
                      "limit": int(mi._val(info_cfg, "audit.page_limit", 200))}
            for item in mi._get_all(f"{normalized_id}/ads", params, access_token, info_cfg, None, None):
                cid = str(item.get("id", ""))
                if cid:
                    copy_map[cid] = _extract_meta_creative_copy(item.get("creative"))
        except mi.GraphError as exc:
            live_copy_warning = f"No se pudo hidratar el copy de creativos desde Meta Graph API ({exc.message}). El linter --claims-file podría estar incompleto."
            print(f"[WARN] {live_copy_warning}", file=sys.stderr)
    except mi.GraphError as exc:
        raise RuntimeError(f"Meta Graph API: {exc.message}") from None

    purchase_types = {"purchase", "omni_purchase", "offsite_conversion.fb_pixel_purchase"}
    video_3s_types = {"video_view"}
    thruplay_types = {"video_view", "thruplay"}

    by_ad: dict[str, dict[str, Any]] = {}
    account_currency = str(account.get("currency") or "").upper()
    for row in rows:  # una fila por anuncio y dia: se suman los dias
        if not account_currency and row.get("account_currency"):
            account_currency = str(row["account_currency"]).upper()
        ad_id = str(row.get("ad_id", ""))
        cr_copy = copy_map.get(ad_id, {})
        ad = by_ad.setdefault(ad_id, {
            "ad_id": ad_id, "ad_name": str(row.get("ad_name", "Sin nombre")),
            "campaign_name": str(row.get("campaign_name", "")),
            "angle": cr_copy.get("title", ""), "hook_0_3s": cr_copy.get("body", "")[:160], "body": cr_copy.get("body", ""),
            "spend": 0.0, "impressions": 0, "clicks": 0, "video_3s_plays": 0, "thruplays": 0, "purchases": 0, "revenue": 0.0})
        ad["spend"] += float(row.get("spend", 0) or 0)
        ad["impressions"] += int(float(row.get("impressions", 0) or 0))
        ad["clicks"] += int(float(row.get("clicks", 0) or 0))
        ad["video_3s_plays"] += int(extract_action_value(row.get("actions") or [], video_3s_types))
        ad["thruplays"] += int(extract_action_value(row.get("video_thruplay_watched_actions") or [], thruplay_types))
        ad["purchases"] += int(extract_action_value(row.get("actions") or [], purchase_types))
        ad["revenue"] += float(extract_action_value(row.get("action_values") or [], purchase_types))

    return {
        "account_name": str(account.get("name") or f"Meta Ads Account {normalized_id}"),
        "currency": account_currency or "USD",
        "date_range": date_preset,
        "live_copy_warning": live_copy_warning,
        "ads": list(by_ad.values()),
    }


def classify_creative_matrix(
    hook_rate: float | None,
    hold_rate: float | None,
    hook_threshold: float,
    hold_threshold: float,
) -> tuple[str, str]:
    if hook_rate is None or hold_rate is None:
        return ("SIN_VIDEO", "Sin datos suficientes de video (imagen estática o <1 vista de 3s).")
    high_hook = hook_rate >= hook_threshold
    high_hold = hold_rate >= hold_threshold
    if high_hook and high_hold:
        return (
            "ALTO_HOOK_ALTO_HOLD",
            "El video engancha y retiene. Si no convierte, revisar landing, quiz u oferta.",
        )
    if (not high_hook) and high_hold:
        return (
            "BAJO_HOOK_ALTO_HOLD",
            "Quien pasa los 3s se queda mirando. Mantener cuerpo y regrabar solo el gancho 0-3s.",
        )
    if high_hook and (not high_hold):
        return (
            "ALTO_HOOK_BAJO_HOLD",
            "Frena el scroll pero pierde gente en el desarrollo. Mostrar demo/prueba antes del segundo 8.",
        )
    return (
        "BAJO_HOOK_BAJO_HOLD",
        "Ni frena el scroll ni retiene. Descartar concepto y probar otro ángulo.",
    )


def bayesian_cpa_analysis(
    spend: float,
    clicks: int,
    purchases: int,
    max_cpa: float,
    scale_max_cpa: float,
    draws: int = 2000,
) -> dict[str, Any]:
    """
    Beta-Binomial posterior over click->purchase conversion rate (seeded for reproducibility).
    Computes P(CPA > max_cpa), P(CPA <= scale_max_cpa), 90% credible interval for CPA,
    and expected loss per conversion if the ad continues running.
    """
    if clicks <= 0 or spend <= 0:
        return {
            "prob_exceeds_max_cpa": None,
            "prob_scalable_cpa": None,
            "expected_loss_usd": None,
            "cpa_ci_low": None,
            "cpa_ci_high": None,
        }

    cpc = spend / clicks
    # Weakly informative prior centered around ~2.5% CVR
    alpha_post = 1.0 + max(0, purchases)
    beta_post = 39.0 + max(0, clicks - purchases)

    rng = random.Random(42 + clicks * 17 + purchases * 31)
    cpas: list[float] = []
    exceeds = 0
    scalable = 0
    loss_acc = 0.0
    cap_cpa = max_cpa * 5.0

    for _ in range(draws):
        cvr = rng.betavariate(alpha_post, beta_post)
        est_cpa = min(cpc / max(cvr, 1e-6), cap_cpa)
        cpas.append(est_cpa)
        if est_cpa > max_cpa:
            exceeds += 1
            loss_acc += est_cpa - max_cpa
        if est_cpa <= scale_max_cpa:
            scalable += 1

    cpas.sort()
    ci_low = round(cpas[int(draws * 0.05)], 2)
    ci_high = round(cpas[int(draws * 0.95)], 2)
    return {
        "prob_exceeds_max_cpa": round((exceeds / draws) * 100.0, 1),
        "prob_scalable_cpa": round((scalable / draws) * 100.0, 1),
        "expected_loss_usd": round(loss_acc / draws, 2),
        "cpa_ci_low": ci_low,
        "cpa_ci_high": ci_high,
    }


def check_claims_compliance(ad: dict[str, Any], rules: list[dict[str, Any]]) -> list[dict[str, str]]:
    if not rules:
        return []
    blob = " | ".join(
        str(ad.get(k, "") or "") for k in ("ad_name", "angle", "hook_0_3s", "copy", "body")
    )
    hits: list[dict[str, str]] = []
    for r in rules:
        pat = r.get("pattern", "")
        if not pat:
            continue
        if re.search(pat, blob, flags=re.IGNORECASE):
            hits.append({"id": str(r.get("id", "RULE")), "reason": str(r.get("reason", "Patrón prohibido"))})
    return hits


def resolve_offer_max_cpa(
    ad: dict[str, Any],
    offers_map: dict[str, dict[str, Any]],
    default_max_cpa: float,
) -> tuple[float, str]:
    if ad.get("offer_max_cpa") is not None:
        return float(ad["offer_max_cpa"]), str(ad.get("offer_id") or "custom")
    if ad.get("offer_ltv_usd") is not None:
        margin = float(ad.get("offer_margin_pct") or 0.75)
        return round(float(ad["offer_ltv_usd"]) * margin / 3.0, 2), str(ad.get("offer_id") or "ltv")
    oid = str(ad.get("offer_id") or "")
    if oid and oid in offers_map:
        o = offers_map[oid]
        if o.get("max_cpa_usd") is not None:
            return float(o["max_cpa_usd"]), oid
        if o.get("ltv_usd") is not None:
            margin = float(o.get("margin_pct") or 0.75)
            return round(float(o["ltv_usd"]) * margin / 3.0, 2), oid
    return default_max_cpa, oid or "global"


def evaluate_ad(
    ad: dict[str, Any],
    cfg: argparse.Namespace,
    offers_map: dict[str, dict[str, Any]] | None = None,
    claims_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    spend = float(ad.get("spend", 0.0) or 0.0)
    impressions = int(ad.get("impressions", 0) or 0)
    clicks = int(ad.get("clicks", 0) or 0)
    video_3s = int(ad.get("video_3s_plays", 0) or 0)
    thruplays = int(ad.get("thruplays", 0) or 0)
    purchases = int(ad.get("purchases", 0) or 0)
    revenue = float(ad.get("revenue", 0.0) or 0.0)

    ctr = (clicks / impressions * 100.0) if impressions > 0 else 0.0
    cpm = (spend / impressions * 1000.0) if impressions > 0 else 0.0
    cpa = (spend / purchases) if purchases > 0 else None
    roas = (revenue / spend) if spend > 0 and revenue > 0 else 0.0
    hook_rate = (video_3s / impressions * 100.0) if impressions > 0 and video_3s > 0 else None
    hold_rate = (thruplays / video_3s * 100.0) if video_3s > 0 else None

    quadrant, matrix_note = classify_creative_matrix(
        hook_rate, hold_rate, cfg.hook_threshold, cfg.hold_threshold
    )

    eff_max_cpa, offer_label = resolve_offer_max_cpa(ad, offers_map or {}, cfg.max_cpa)
    scale_max_cpa = cfg.scale_max_cpa if cfg.scale_max_cpa is not None else eff_max_cpa * 0.75
    bayes = bayesian_cpa_analysis(spend, clicks, purchases, eff_max_cpa, scale_max_cpa)
    violations = check_claims_compliance(ad, claims_rules or [])
    has_copy_text = any(
        str(ad.get(k, "") or "").strip() for k in ("angle", "hook_0_3s", "copy", "body")
    )
    if not (claims_rules or []):
        claims_audit_status = "disabled"
    elif violations:
        claims_audit_status = "blocked"
    elif not has_copy_text:
        claims_audit_status = "no_copy"
    else:
        claims_audit_status = "checked"

    cur = cfg_currency(cfg)
    p_bad = bayes["prob_exceeds_max_cpa"]
    p_scale = bayes["prob_scalable_cpa"]
    exp_loss = bayes["expected_loss_usd"]

    if violations:
        verdict = "CLAIM_BLOQUEADO"
        priority = "ALTA"
        v_txt = "; ".join(f"{v['id']} ({v['reason']})" for v in violations)
        reason = f"Violación de compliance en copy/hook: {v_txt}"
        action = "Pausar y reescribir copy antes de escalar o publicar."
    elif (purchases == 0 and spend < cfg.min_spend_eval) or (clicks < cfg.min_clicks_eval and spend < cfg.max_spend_no_sale):
        verdict = "MUESTRA_INSUFICIENTE" if clicks < cfg.min_clicks_eval and spend >= cfg.min_spend_eval else "ESPERAR_DATOS"
        priority = "BAJA"
        reason = f"Muestra chica (gasto {fmt_money(spend, cur)}, {clicks}/{cfg.min_clicks_eval} clics). P(CPA>{fmt_money(eff_max_cpa, cur)})={fmt_pct(p_bad)}."
        action = f"Bloquear decisión hasta alcanzar n_min={cfg.min_clicks_eval} clics o tope de gasto."
    elif (purchases == 0 and spend >= cfg.max_spend_no_sale) or (p_bad is not None and p_bad >= 80.0 and (purchases == 0 or (cpa is not None and cpa > eff_max_cpa))):
        verdict = "APAGAR"
        priority = "ALTA"
        reason = f"Riesgo Bayesiano alto: P(CPA>{fmt_money(eff_max_cpa, cur)})={fmt_pct(p_bad)}, pérdida esp. {fmt_money(exp_loss, cur)} (oferta {offer_label}). {matrix_note}"
        action = "Pausar anuncio hoy y registrar fallo en memoria."
    elif purchases >= cfg.scale_min_purchases and cpa is not None and cpa <= scale_max_cpa and (p_scale is None or p_scale >= 65.0):
        verdict = "ESCALAR"
        priority = "ALTA"
        reason = f"{purchases} compras a CPA {fmt_money(cpa, cur)} (tope oferta {fmt_money(eff_max_cpa, cur)}), P(escalable)={fmt_pct(p_scale)}, ROAS {roas:.2f}x."
        action = "Subir presupuesto +20% y producir 3 variaciones del gancho."
    elif purchases > 0 and cpa is not None and cpa > eff_max_cpa * 1.5:
        verdict = "REDUCIR"
        priority = "MEDIA"
        reason = f"CPA observado ({fmt_money(cpa, cur)}) excede >1.5x el tope de oferta ({fmt_money(eff_max_cpa, cur)}) con {purchases} compra(s); P(CPA>tope)={fmt_pct(p_bad)}."
        action = "Recortar presupuesto 50% mientras se junta muestra y auditar landing/ángulo."
    elif purchases == 0 and cfg.min_spend_eval <= spend < cfg.max_spend_no_sale:
        if quadrant == "BAJO_HOOK_ALTO_HOLD":
            verdict = "ITERAR_HOOK"
            priority = "MEDIA"
            reason = f"Sin ventas aún ({fmt_money(spend, cur)}), Hold alto ({hold_rate:.1f}%), P(CPA>tope)={fmt_pct(p_bad)}."
            action = "Grabar 3 nuevos hooks de 0-3s manteniendo exactamente el mismo cuerpo."
        elif quadrant == "ALTO_HOOK_BAJO_HOLD":
            verdict = "ITERAR_CUERPO"
            priority = "MEDIA"
            reason = f"Hook fuerte ({hook_rate:.1f}%), caída rápida (Hold {hold_rate:.1f}%)."
            action = "Recortar segundos 4-12 y mostrar demo del resultado antes."
        elif quadrant == "ALTO_HOOK_ALTO_HOLD":
            verdict = "REVISAR_LANDING"
            priority = "MEDIA"
            reason = f"Retención excelente (Hook {hook_rate:.1f}% / Hold {hold_rate:.1f}%) con 0 compras."
            action = "Auditar promesa del quiz/landing, fricción del email y oferta."
        else:
            verdict = "APAGAR"
            priority = "ALTA"
            reason = f"Sin compras ({fmt_money(spend, cur)}) y métricas creativas débiles ({quadrant})."
            action = "Pausar antes de quemar presupuesto completo."
    else:
        verdict = "MANTENER"
        priority = "BAJA"
        reason = f"Zona intermedia ({purchases} compras, CPA {fmt_money(cpa, cur)}, P(CPA>{fmt_money(eff_max_cpa, cur)})={fmt_pct(p_bad)})."
        action = "Mantener activo 24-48h más para estrechar intervalo Bayesiano."

    return {
        "ad_id": str(ad.get("ad_id", "")),
        "ad_name": str(ad.get("ad_name", "Sin nombre")),
        "campaign_name": str(ad.get("campaign_name", "")),
        "offer_id": offer_label,
        "offer_max_cpa": eff_max_cpa,
        "angle": str(ad.get("angle", "")),
        "hook_0_3s": str(ad.get("hook_0_3s", "")),
        "spend": spend,
        "impressions": impressions,
        "clicks": clicks,
        "ctr": ctr,
        "cpm": cpm,
        "video_3s_plays": video_3s,
        "thruplays": thruplays,
        "hook_rate": hook_rate,
        "hold_rate": hold_rate,
        "purchases": purchases,
        "revenue": revenue,
        "cpa": cpa,
        "roas": roas,
        "prob_exceeds_max_cpa": p_bad,
        "prob_scalable_cpa": p_scale,
        "expected_loss_usd": exp_loss,
        "cpa_ci_low": bayes["cpa_ci_low"],
        "cpa_ci_high": bayes["cpa_ci_high"],
        "compliance_violations": violations,
        "claims_audit_status": claims_audit_status,
        "quadrant": quadrant,
        "verdict": verdict,
        "priority": priority,
        "reason": reason,
        "action": action,
    }


def load_memory(memory_path: Path, limit: int = 12) -> list[dict[str, Any]]:
    if not memory_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with memory_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows[-limit:]


def append_memory(memory_path: Path, run_date: str, evaluated: list[dict[str, Any]]) -> int:
    """Escribe veredictos decisivos; una corrida repetida reemplaza la entrada del mismo (date, ad_id)."""
    memory_path.parent.mkdir(parents=True, exist_ok=True)
    decisive = {"APAGAR", "ESCALAR", "REDUCIR", "ITERAR_HOOK", "ITERAR_CUERPO", "REVISAR_LANDING"}
    new_records: dict[tuple[str, str], dict[str, Any]] = {}
    for row in evaluated:
        if row["verdict"] not in decisive:
            continue
        new_records[(run_date, row["ad_id"])] = {
            "date": run_date,
            "ad_id": row["ad_id"],
            "ad_name": row["ad_name"],
            "verdict": row["verdict"],
            "quadrant": row["quadrant"],
            "spend": round(row["spend"], 2),
            "purchases": row["purchases"],
            "cpa": round(row["cpa"], 2) if row["cpa"] is not None else None,
            "hook_rate": round(row["hook_rate"], 1) if row["hook_rate"] is not None else None,
            "hold_rate": round(row["hold_rate"], 1) if row["hold_rate"] is not None else None,
            "angle": row["angle"],
            "hook_0_3s": row["hook_0_3s"],
            "lesson": row["reason"],
        }
    kept: list[str] = []
    if memory_path.exists():
        with memory_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    old = json.loads(line)
                    key = (str(old.get("date", "")), str(old.get("ad_id", "")))
                except (json.JSONDecodeError, AttributeError):
                    kept.append(line)
                    continue
                if key not in new_records:
                    kept.append(line)
    kept.extend(json.dumps(r, ensure_ascii=False) for r in new_records.values())
    memory_path.write_text("".join(k + "\n" for k in kept), encoding="utf-8")
    return len(new_records)


def verdict_badge_class(verdict: str) -> str:
    if verdict == "ESCALAR":
        return "tag-ok"
    if verdict in {"APAGAR", "CLAIM_BLOQUEADO"}:
        return "tag-danger"
    if verdict in {"REDUCIR", "ITERAR_HOOK", "ITERAR_CUERPO", "REVISAR_LANDING"}:
        return "tag-warn"
    return "tag-neutral"


def fmt_pct(val: float | None) -> str:
    return f"{val:.1f}%" if val is not None else "—"


def fmt_money(val: float | None, currency: str = "USD") -> str:
    """USD conserva el simbolo `$`; otras monedas se muestran con su codigo (ej. `ARS 1,000.00`)."""
    if val is None:
        return "—"
    if (currency or "USD").upper() == "USD":
        return f"${val:,.2f}"
    return f"{currency.upper()} {val:,.2f}"


def cfg_currency(cfg: argparse.Namespace, meta: dict[str, Any] | None = None) -> str:
    cur = getattr(cfg, "currency", None) or (meta or {}).get("currency") or "USD"
    return str(cur).upper()


def render_html_report(
    meta: dict[str, Any],
    evaluated: list[dict[str, Any]],
    history: list[dict[str, Any]],
    cfg: argparse.Namespace,
    run_date: str,
) -> str:
    cur = cfg_currency(cfg, meta)
    total_spend = sum(r["spend"] for r in evaluated)
    total_purchases = sum(r["purchases"] for r in evaluated)
    total_revenue = sum(r["revenue"] for r in evaluated)
    blended_cpa = safe_div(total_spend, total_purchases)
    blended_roas = safe_div(total_revenue, total_spend)

    counts = {
        "ESCALAR": sum(1 for r in evaluated if r["verdict"] == "ESCALAR"),
        "APAGAR": sum(1 for r in evaluated if r["verdict"] in {"APAGAR", "CLAIM_BLOQUEADO"}),
        "ITERAR": sum(
            1
            for r in evaluated
            if r["verdict"] in {"REDUCIR", "ITERAR_HOOK", "ITERAR_CUERPO", "REVISAR_LANDING"}
        ),
        "ESPERAR": sum(1 for r in evaluated if r["verdict"] in {"ESPERAR_DATOS", "MUESTRA_INSUFICIENTE", "MANTENER"}),
    }
    no_copy_count = sum(1 for r in evaluated if r.get("claims_audit_status") == "no_copy")
    live_copy_warning = str(meta.get("live_copy_warning") or "").strip()
    audit_warnings: list[str] = []
    if live_copy_warning:
        audit_warnings.append(live_copy_warning)
    if no_copy_count > 0:
        audit_warnings.append(
            f"--claims-file activo, pero {no_copy_count}/{len(evaluated)} anuncio(s) llegaron sin copy/body hidratado (claims_audit_status=no_copy). Verificar permisos de creativos antes de asumir compliance OK."
        )
    warning_banner_html = (
        '<div style="border:1px solid #990F3D;border-left:4px solid #990F3D;background:#FBE9EE;color:#5A0B24;padding:12px 16px;margin:16px 0;border-radius:2px;font-size:14px;">'
        "<strong>Advertencia de auditoría de claims:</strong> "
        + " ".join(html.escape(w) for w in audit_warnings)
        + "</div>"
        if audit_warnings
        else ""
    )

    rows_html = []
    for r in evaluated:
        badge = verdict_badge_class(r["verdict"])
        ci_txt = (
            f"IC90: {fmt_money(r['cpa_ci_low'], cur)}–{fmt_money(r['cpa_ci_high'], cur)}"
            if r["cpa_ci_low"] is not None
            else "IC90: —"
        )
        loss_txt = f"Pérd. esp.: {fmt_money(r['expected_loss_usd'], cur)}"
        no_copy_badge = (
            ' <span class="tag tag-warn">SIN COPY CLAIMS</span>'
            if r.get("claims_audit_status") == "no_copy"
            else ""
        )
        rows_html.append(
            f"""
            <tr>
              <td>
                <strong>{html.escape(r['ad_name'])}</strong>{no_copy_badge}<br>
                <span class="muted">{html.escape(r['campaign_name'])} · ID {html.escape(r['ad_id'])} · Tope {fmt_money(r['offer_max_cpa'], cur)}</span>
              </td>
              <td class="num">{fmt_money(r['spend'], cur)}</td>
              <td class="num">{r['purchases']}</td>
              <td class="num">{fmt_money(r['cpa'], cur)}<br><span class="muted">P&gt;tope: {fmt_pct(r['prob_exceeds_max_cpa'])}</span><br><span class="muted">{ci_txt} · {loss_txt}</span></td>
              <td class="num">{fmt_pct(r['hook_rate'])} / {fmt_pct(r['hold_rate'])}</td>
              <td><span class="tag {badge}">{html.escape(r['verdict'])}</span></td>
              <td>{html.escape(r['action'])}<br><span class="muted">{html.escape(r['reason'])}</span></td>
            </tr>
            """
        )

    quadrant_groups: dict[str, list[dict[str, Any]]] = {
        "ALTO_HOOK_ALTO_HOLD": [],
        "BAJO_HOOK_ALTO_HOLD": [],
        "ALTO_HOOK_BAJO_HOLD": [],
        "BAJO_HOOK_BAJO_HOLD": [],
    }
    for r in evaluated:
        if r["quadrant"] in quadrant_groups:
            quadrant_groups[r["quadrant"]].append(r)

    def render_q_items(key: str) -> str:
        items = quadrant_groups[key]
        if not items:
            return '<p class="muted">Sin anuncios en este cuadrante en esta ventana.</p>'
        lis = "".join(
            f"<li><strong>{html.escape(x['ad_name'])}</strong> — Hook {fmt_pct(x['hook_rate'])} · Hold {fmt_pct(x['hold_rate'])} · <code>{html.escape(x['verdict'])}</code></li>"
            for x in items
        )
        return f"<ul>{lis}</ul>"

    history_rows = []
    for h in reversed(history):
        badge = verdict_badge_class(str(h.get("verdict", "")))
        history_rows.append(
            f"""
            <tr>
              <td class="num">{html.escape(str(h.get('date', '')))}</td>
              <td><strong>{html.escape(str(h.get('ad_name', '')))}</strong></td>
              <td><span class="tag {badge}">{html.escape(str(h.get('verdict', '')))}</span></td>
              <td class="num">{fmt_pct(h.get('hook_rate'))} / {fmt_pct(h.get('hold_rate'))}</td>
              <td>{html.escape(str(h.get('lesson', '')))}</td>
            </tr>
            """
        )
    history_tbody = (
        "".join(history_rows)
        if history_rows
        else '<tr><td colspan="5" class="muted">Sin historial previo en memory/judge-learnings.jsonl.</td></tr>'
    )

    mode_label = "MODO DRY-RUN (SOLO AUDITORÍA)" if cfg.dry_run else "AUDITORÍA ESTÁNDAR"

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Parte Diario del Juez — {html.escape(run_date)}</title>
  <link rel="stylesheet" href="theme.css">
  <style>
    .tag {{ display:inline-block; font-family:var(--font-mono); font-size:0.72rem; font-weight:700; padding:2px 7px; border-radius:2px; letter-spacing:0.04em; border:1px solid var(--border); }}
    .tag-ok {{ background:#E6F4F5; color:#0D7680; border-color:#0D7680; }}
    .tag-danger {{ background:#FBE9EE; color:#990F3D; border-color:#990F3D; }}
    .tag-warn {{ background:#FDF4E3; color:#8A5A00; border-color:#C9972C; }}
    .tag-neutral {{ background:#F4EFE6; color:#4A453F; border-color:#C8C0B4; }}
    .matrix-grid {{ display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:16px; margin-top:16px; }}
    @media (max-width: 780px) {{ .matrix-grid {{ grid-template-columns:1fr; }} }}
    .matrix-cell {{ border:1px solid var(--border); border-top:3px solid var(--ink); padding:16px; background:var(--surface); border-radius:2px; }}
    .matrix-cell.accent-teal {{ border-top-color:#0D7680; }}
    .matrix-cell.accent-burgundy {{ border-top-color:#990F3D; }}
    .matrix-cell h3 {{ font-family:var(--font-display); font-size:17px; margin-bottom:6px; }}
    .matrix-cell ul {{ margin-left:18px; margin-top:8px; font-size:14px; }}
    .muted {{ color:var(--muted); font-size:13px; }}
    td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; font-family:var(--font-mono); font-size:13px; }}
  </style>
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> META ADS &amp; AI RESEARCH</a>
      <nav class="top-nav">
        <a href="index.html">Índice</a>
        <a href="playbooks-y-arquitectura-tecnica.html">05 · Playbooks</a>
        <a href="guia-builds-tecnicos.html">06 · Builds</a>
      </nav>
    </div>
  </header>

  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">BUILD 06 · EL JUEZ V2</span> &nbsp;/&nbsp; {html.escape(mode_label)}</span>
      <span>{html.escape(run_date)}</span>
    </div>

    <h1>Parte Diario de Auditoría — {html.escape(run_date)}</h1>
    <p class="dek">
      Cuenta: <strong>{html.escape(meta.get('account_name', 'Sin especificar'))}</strong> ·
      Moneda: <strong>{html.escape(cur)}</strong> ·
      Ventana: <strong>{html.escape(meta.get('date_range', 'N/A'))}</strong> ·
      Reglas activas: Apagar si gasto &ge; {fmt_money(cfg.max_spend_no_sale, cur)} sin ventas o CPA &gt; {fmt_money(cfg.max_cpa, cur)};
      Hook &ge; {cfg.hook_threshold:.0f}% / Hold &ge; {cfg.hold_threshold:.0f}%.
    </p>
    {warning_banner_html}

    <div class="kpi-band">
      <div class="kpi-item">
        <div class="kpi-label">Gasto Total</div>
        <div class="kpi-num">{fmt_money(total_spend, cur)}</div>
        <div class="kpi-note">{len(evaluated)} anuncios auditados</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Compras / CPA Blended</div>
        <div class="kpi-num teal">{total_purchases} · {fmt_money(blended_cpa, cur)}</div>
        <div class="kpi-note">ROAS blended: {(f"{blended_roas:.2f}x" if blended_roas is not None else "—")}</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Escalar / Apagar</div>
        <div class="kpi-num accent">{counts['ESCALAR']} / {counts['APAGAR']}</div>
        <div class="kpi-note">Acciones inmediatas de presupuesto</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Iterar / En Espera</div>
        <div class="kpi-num">{counts['ITERAR']} / {counts['ESPERAR']}</div>
        <div class="kpi-note">Diagnóstico por matriz Hook/Hold</div>
      </div>
    </div>

    <section>
      <div class="sec-head">
        <span class="sec-num">01</span>
        <h2>Veredictos por Anuncio</h2>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Anuncio / Campaña</th>
              <th class="num">Gasto</th>
              <th class="num">Compras</th>
              <th class="num">CPA / Bayes</th>
              <th class="num">Hook / Hold</th>
              <th>Veredicto</th>
              <th>Acción y Diagnóstico</th>
            </tr>
          </thead>
          <tbody>
            {''.join(rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <div class="sec-head">
        <span class="sec-num">02</span>
        <h2>Matriz 2×2 Hook Rate vs. Hold Rate</h2>
      </div>
      <p class="lead-p">Diagnóstico creativo para separar problemas de atención inicial (0–3s), retención del argumento (4–15s) y conversión de landing/oferta.</p>
      <div class="matrix-grid">
        <div class="matrix-cell accent-teal">
          <h3>Alto Hook (&ge;{cfg.hook_threshold:.0f}%) + Alto Hold (&ge;{cfg.hold_threshold:.0f}%)</h3>
          <p class="muted">Video ganador en retención. Si vende, escalar. Si no vende, el cuello de botella es la landing/oferta.</p>
          {render_q_items('ALTO_HOOK_ALTO_HOLD')}
        </div>
        <div class="matrix-cell">
          <h3>Bajo Hook (&lt;{cfg.hook_threshold:.0f}%) + Alto Hold (&ge;{cfg.hold_threshold:.0f}%)</h3>
          <p class="muted">El cuerpo convence a quien pasa los 3 segundos. Producir 3 hooks nuevos y conservar el resto igual.</p>
          {render_q_items('BAJO_HOOK_ALTO_HOLD')}
        </div>
        <div class="matrix-cell">
          <h3>Alto Hook (&ge;{cfg.hook_threshold:.0f}%) + Bajo Hold (&lt;{cfg.hold_threshold:.0f}%)</h3>
          <p class="muted">Frena el scroll pero aburre o desconecta rápido. Adelantar la demo y recortar el intro.</p>
          {render_q_items('ALTO_HOOK_BAJO_HOLD')}
        </div>
        <div class="matrix-cell accent-burgundy">
          <h3>Bajo Hook (&lt;{cfg.hook_threshold:.0f}%) + Bajo Hold (&lt;{cfg.hold_threshold:.0f}%)</h3>
          <p class="muted">Concepto muerto. Apagar y no gastar ciclos regrabando detalles menores.</p>
          {render_q_items('BAJO_HOOK_BAJO_HOLD')}
        </div>
      </div>
    </section>

    <section>
      <div class="sec-head">
        <span class="sec-num">03</span>
        <h2>Memoria Persistente (Últimos Aprendizajes)</h2>
      </div>
      <p class="lead-p">Historial registrado en <code>memory/judge-learnings.jsonl</code> para evitar repetir ángulos o hooks ya invalidados.</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="num">Fecha</th>
              <th>Anuncio</th>
              <th>Veredicto</th>
              <th class="num">Hook / Hold</th>
              <th>Lección registrada</th>
            </tr>
          </thead>
          <tbody>
            {history_tbody}
          </tbody>
        </table>
      </div>
    </section>
  </main>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build 06 — El Juez v2 (Meta Ads Daily Auditor)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", type=Path, help="Archivo JSON local con métricas de anuncios")
    src.add_argument("--live", action="store_true", help="Consultar Meta Marketing API (version en META_GRAPH_API_VERSION)")
    p.add_argument("--date-preset", default="last_7d", help="Ventana temporal en modo --live")
    p.add_argument("--max-spend-no-sale", type=float, default=120.0)
    p.add_argument("--max-cpa", type=float, default=120.0)
    p.add_argument("--scale-max-cpa", type=float, default=None)
    p.add_argument("--scale-min-purchases", type=int, default=10, help="Compras minimas para ESCALAR")
    p.add_argument("--currency", default=None, help="Codigo de moneda (por defecto, el del JSON de entrada o de la cuenta)")
    p.add_argument("--target-cpa", type=float, default=None, help="CPA objetivo en la moneda de la cuenta: fija max_cpa=X y max_spend_no_sale=3X")
    p.add_argument("--min-spend-eval", type=float, default=30.0)
    p.add_argument("--min-clicks-eval", type=int, default=50, help="n_min de clics antes de emitir veredicto definitivo")
    p.add_argument("--offers-json", type=Path, default=None, help="JSON opcional con guardrails (ltv_usd, margin_pct, max_cpa_usd) por offer_id")
    p.add_argument("--claims-file", type=Path, default=None, help="JSON opcional con patrones de copy prohibidos (compliance)")
    p.add_argument("--hook-threshold", type=float, default=25.0)
    p.add_argument("--hold-threshold", type=float, default=15.0)
    p.add_argument("--memory-file", type=Path, default=DEFAULT_MEMORY_FILE)
    p.add_argument("--no-memory-write", action="store_true")
    p.add_argument("--output", type=Path, default=None, help="Ruta del HTML generado")
    p.add_argument("--dry-run", action="store_true", help="Garantiza ejecución solo-auditoría")
    p.add_argument(
        "--push-command-center",
        type=str,
        default="",
        help="URL opcional del Build 07 (ej. http://127.0.0.1:8070) para sincronizar métricas en el Command Center",
    )
    p.add_argument(
        "--ai-brief",
        action="store_true",
        help="Genera un brief matutino accionable auto-detectando CLI local `claude` o `agy` (sin API key)",
    )
    return p.parse_args()


def push_to_command_center(base_url: str, run_date: str, evaluated: list[dict[str, Any]]) -> int:
    endpoint = base_url.rstrip("/") + "/api/ingest/judge-metrics"
    synced = 0
    for r in evaluated:
        payload = {
            "date": run_date,
            "ad_id": r["ad_id"] or r["ad_name"],
            "name": r["ad_name"],
            "campaign_name": r["campaign_name"],
            "angle": r["angle"],
            "spend": r["spend"],
            "impressions": r["impressions"],
            "clicks": r["clicks"],
            "video_3s_plays": r["video_3s_plays"],
            "thruplays": r["thruplays"],
            "platform_purchases": r["purchases"],
            "platform_revenue": r["revenue"],
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    synced += 1
        except Exception as exc:
            print(f"[WARN] No se pudo sincronizar {r['ad_id']} con Command Center: {exc}", file=sys.stderr)
    return synced


def run_cli_morning_brief(evaluated: list[dict[str, Any]], currency: str = "USD") -> None:
    claude_exe = shutil.which("claude")
    agy_exe = shutil.which("agy")
    if not claude_exe and not agy_exe:
        print("[INFO] --ai-brief omitido: no se encontró `claude` ni `agy` en PATH.")
        return
    chosen = "claude" if claude_exe else "agy"
    exe = claude_exe or agy_exe
    lines = [
        f"- {r['ad_name']}: gasto={fmt_money(r['spend'], currency)}, compras={r['purchases']}, cpa={fmt_money(r['cpa'], currency)}, hook={fmt_pct(r['hook_rate'])}, hold={fmt_pct(r['hold_rate'])}, veredicto={r['verdict']}"
        for r in evaluated
    ]
    prompt = (
        "Sos El Juez de performance marketing. Con estos resultados diarios, devolvé 3 prioridades concretas "
        "(máximo 6 líneas en español rioplatense) para el operador hoy:\n" + "\n".join(lines)
    )
    print(f"\n[AI BRIEF] Invocando `{chosen}` (suscripción local, sin API key)...")
    if chosen == "claude":
        proc = subprocess.run([exe, "-p", "--output-format", "text"], input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    else:
        proc = subprocess.run([exe, "-p", prompt, "--output-format", "text", "--disable-slash-commands", "--print-timeout", "90s"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100)
    if proc.returncode == 0 and proc.stdout.strip():
        print(proc.stdout.strip())
    else:
        print(f"[WARN] `{chosen}` falló: {(proc.stderr or proc.stdout)[:250]}", file=sys.stderr)


def main() -> int:
    cfg = parse_args()
    run_date = dt.date.today().isoformat()

    if cfg.live:
        token = os.getenv("META_ACCESS_TOKEN", "").strip()
        account_id = os.getenv("META_AD_ACCOUNT_ID", "").strip()
        if not token or not account_id:
            print(
                "[ERROR] Modo --live requiere META_ACCESS_TOKEN y META_AD_ACCOUNT_ID en variables de entorno.",
                file=sys.stderr,
            )
            return 2
        data = fetch_meta_insights(account_id, token, cfg.date_preset)
    else:
        if not cfg.input.exists():
            print(f"[ERROR] Archivo no encontrado: {cfg.input}", file=sys.stderr)
            return 2
        data = json.loads(cfg.input.read_text(encoding="utf-8"))

    currency = str(cfg.currency or data.get("currency") or "USD").upper()
    cfg.currency = currency
    if cfg.target_cpa is not None:
        if cfg.target_cpa <= 0:
            print("[ERROR] --target-cpa debe ser mayor que 0.", file=sys.stderr)
            return 2
        cfg.max_cpa = cfg.target_cpa
        cfg.max_spend_no_sale = 3 * cfg.target_cpa
    elif currency != "USD":
        print(
            f"[ERROR] La cuenta factura en {currency} y los umbrales por defecto estan en USD: "
            f"definir --target-cpa en {currency} (CPA objetivo por compra).",
            file=sys.stderr,
        )
        return 2

    offers_map: dict[str, dict[str, Any]] = {}
    if cfg.offers_json and cfg.offers_json.exists():
        raw_offers = json.loads(cfg.offers_json.read_text(encoding="utf-8"))
        if isinstance(raw_offers, dict):
            offers_map = raw_offers
        elif isinstance(raw_offers, list):
            offers_map = {str(o["id"]): o for o in raw_offers if isinstance(o, dict) and o.get("id")}

    claims_rules: list[dict[str, Any]] = []
    if cfg.claims_file and cfg.claims_file.exists():
        raw_claims = json.loads(cfg.claims_file.read_text(encoding="utf-8"))
        claims_rules = raw_claims.get("forbidden_patterns", []) if isinstance(raw_claims, dict) else []

    ads = data.get("ads", [])
    evaluated = [evaluate_ad(ad, cfg, offers_map=offers_map, claims_rules=claims_rules) for ad in ads]

    written = 0
    if not cfg.no_memory_write:
        written = append_memory(cfg.memory_file, run_date, evaluated)

    history = load_memory(cfg.memory_file, limit=12)

    out_path = cfg.output or (REPORTES_DIR / f"juez-diario-{run_date}.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        render_html_report(data, evaluated, history, cfg, run_date),
        encoding="utf-8",
    )

    print(f"\n=== EL JUEZ v2 — Parte Diario ({run_date}) ===")
    print(f"Cuenta: {data.get('account_name', 'N/A')} | Moneda: {currency} | Anuncios: {len(evaluated)}")
    print("-" * 116)
    print(f"{'ANUNCIO':34} {'GASTO':>12} {'COMP':>4} {'CPA':>12} {'P>TOPE':>7} {'HOOK':>6} {'HOLD':>6}  {'VEREDICTO':20}")
    print("-" * 116)
    for r in evaluated:
        print(
            f"{r['ad_name'][:34]:34} "
            f"{fmt_money(r['spend'], currency):>12} "
            f"{r['purchases']:>4} "
            f"{fmt_money(r['cpa'], currency):>12} "
            f"{fmt_pct(r['prob_exceeds_max_cpa']):>7} "
            f"{fmt_pct(r['hook_rate']):>6} "
            f"{fmt_pct(r['hold_rate']):>6}  "
            f"{r['verdict']:20}"
        )
    print("-" * 116)
    no_copy_ads = [r["ad_name"] for r in evaluated if r.get("claims_audit_status") == "no_copy"]
    if data.get("live_copy_warning"):
        print(f"[WARN] {data['live_copy_warning']}", file=sys.stderr)
    if no_copy_ads:
        print(
            f"[WARN] --claims-file activo pero {len(no_copy_ads)}/{len(evaluated)} anuncio(s) no tienen copy hidratado (claims_audit_status=no_copy): {', '.join(no_copy_ads[:5])}",
            file=sys.stderr,
        )
    print(f"[OK] Memoria actualizada: +{written} registros en {cfg.memory_file}")
    print(f"[OK] Reporte HTML generado: {out_path}")
    if cfg.push_command_center:
        synced = push_to_command_center(cfg.push_command_center, run_date, evaluated)
        print(f"[OK] Command Center sincronizado: {synced}/{len(evaluated)} anuncios -> {cfg.push_command_center}")
    if cfg.ai_brief:
        run_cli_morning_brief(evaluated, currency)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
