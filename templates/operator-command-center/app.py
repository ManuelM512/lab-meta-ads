#!/usr/bin/env python3
"""
Build 07 — Operator Command Center v2 (FastAPI + SQLite + Offline Purchase CAPI + Offers/Experiments).

Upgrades P0.4 & P2.8:
  - Al mover un deal a `GANADO` con valor > 0, dispara Meta CAPI `Purchase` offline
    (`action_source="system_generated"`, `event_id="deal_<id>"`, SHA-256 email/phone, `fbc`/`fbp`, `value=deal_value_usd`)
    respetando `DRY_RUN=true` por defecto.
  - Endpoints CRUD para `offers` (precio, garantía, risk reversal, LTV, max_cpa) y `experiments`
    (hipótesis, variable, control, criterio de muerte, resultado).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ai_runtime import detect_ai_runtime, run_ai_prompt
from db import connect, get_dashboard_data, init_db, log_action, utc_now
from seed_demo import seed_database

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
DB_PATH = Path(os.getenv("COMMAND_CENTER_DB", str(BASE_DIR / "command_center.db")))
PUBLIC_HTML = BASE_DIR / "public" / "index.html"
THEME_CSS = REPO_ROOT / "reportes" / "theme.css"

app = FastAPI(title="Operator Command Center — Build 07 v2", version="2.0.0")


@app.on_event("startup")
def on_startup() -> None:
    init_db(DB_PATH)
    if os.getenv("AUTO_SEED_DEMO", "true").lower() != "false":
        seed_database(DB_PATH, reset=False)


def _sha256_norm(val: str) -> str:
    clean = (val or "").strip().lower()
    return hashlib.sha256(clean.encode("utf-8")).hexdigest() if clean else ""


def build_offline_purchase_payload(deal: dict[str, Any], currency: str = "USD") -> dict[str, Any]:
    event_id = f"deal_{deal['id']}"
    user_data: dict[str, Any] = {}
    if deal.get("lead_email"):
        user_data["em"] = [_sha256_norm(str(deal["lead_email"]))]
    phone_digits = "".join(ch for ch in str(deal.get("lead_phone") or "") if ch.isdigit())
    if phone_digits:
        user_data["ph"] = [_sha256_norm(phone_digits)]
    fbc = str(deal.get("fbc") or "").strip()
    if not fbc and deal.get("fbclid"):
        clid = str(deal["fbclid"]).strip()
        fbc = clid if clid.startswith("fb.") else f"fb.1.{int(time.time() * 1000)}.{clid}"
    if fbc:
        user_data["fbc"] = fbc
    if deal.get("fbp"):
        user_data["fbp"] = str(deal["fbp"]).strip()

    return {
        "data": [
            {
                "event_name": "Purchase",
                "event_time": int(time.time()),
                "event_id": event_id,
                "action_source": "system_generated",
                "user_data": user_data,
                "custom_data": {
                    "currency": currency,
                    "value": round(float(deal.get("deal_value_usd") or 0.0), 2),
                    "deal_id": str(deal["id"]),
                    "ad_id": str(deal.get("ad_id") or ""),
                },
            }
        ]
    }


def dispatch_offline_purchase_capi(deal: dict[str, Any]) -> dict[str, Any]:
    payload = build_offline_purchase_payload(deal)
    event_id = payload["data"][0]["event_id"]
    dry_run = os.getenv("DRY_RUN", "true").lower() != "false"
    pixel_id = os.getenv("META_PIXEL_ID", "").strip()
    capi_token = os.getenv("META_CAPI_TOKEN", "").strip()

    if dry_run or not pixel_id or not capi_token:
        return {
            "sent": False,
            "dry_run": True,
            "event_id": event_id,
            "reason": "DRY_RUN active or Meta credentials unset",
            "payload": payload,
        }

    url = f"https://graph.facebook.com/v21.0/{pixel_id}/events?access_token={urllib.parse.quote(capi_token)}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return {"sent": 200 <= resp.status < 300, "dry_run": False, "event_id": event_id, "status": resp.status, "response": body}
    except urllib.error.HTTPError as exc:
        return {"sent": False, "dry_run": False, "event_id": event_id, "status": exc.code, "error": exc.read().decode("utf-8", errors="replace")[:400]}
    except Exception as exc:
        return {"sent": False, "dry_run": False, "event_id": event_id, "error": str(exc)}


class CreativePatch(BaseModel):
    status: str | None = None
    offer_id: str | None = None
    hypothesis_why: str | None = None
    discard_reason: str | None = None
    lesson_learned: str | None = None
    actor: str = "operador"


class DealPatch(BaseModel):
    stage: str | None = None
    deal_value_usd: float | None = None
    loss_reason: str | None = None
    notes: str | None = None
    actor: str = "comercial"


class OfferCreate(BaseModel):
    id: str
    name: str
    price_usd: float
    billing: str = "monthly"
    guarantee_type: str = "conditional"
    guarantee_days: int = 30
    bonus_stack: str = ""
    urgency_type: str = "none"
    risk_reversal: str = ""
    proof_type: str = ""
    ltv_usd: float = Field(..., gt=0.0)
    margin_pct: float = Field(0.75, gt=0.0, le=1.0, description="Margen decimal entre 0 y 1 (ej. 0.75 = 75%)")
    max_cpa_usd: float | None = Field(default=None, gt=0.0)


class ExperimentCreate(BaseModel):
    name: str
    hypothesis: str
    variable_tested: str
    control_ad_id: str = ""
    variant_ad_id: str = ""
    offer_id: str = ""
    min_sample_n: int = 100
    kill_criterion: str = ""


class ExperimentPatch(BaseModel):
    status: str | None = None
    result_summary: str | None = None
    learning: str | None = None
    actor: str = "operador"


class QuizEventIngest(BaseModel):
    session_id: str
    ad_id: str = "ORGANIC_DIRECT"
    fbclid: str = ""
    fbc: str = ""
    fbp: str = ""
    step: str = "qualified_capi"
    score: int = 0
    roi_usd_month: float = 0.0
    lead_name: str = ""
    lead_email: str = ""
    lead_phone: str = ""
    company: str = ""
    is_qualified: bool = False


class JudgeMetricsIngest(BaseModel):
    date: str
    ad_id: str
    name: str = ""
    campaign_name: str = ""
    campaign_type: str = "lab"
    format: str = "video_7s"
    angle: str = ""
    offer_id: str = ""
    hypothesis_why: str = ""
    spend: float = 0.0
    impressions: int = 0
    frequency: float = 1.0
    clicks: int = 0
    video_3s_plays: int = 0
    thruplays: int = 0
    platform_purchases: int = 0
    platform_revenue: float = 0.0


class AiBriefRequest(BaseModel):
    provider: str = "auto"
    ad_id: str | None = None


@app.get("/", response_class=HTMLResponse)
def serve_ui() -> str:
    return PUBLIC_HTML.read_text(encoding="utf-8")


@app.get("/theme.css", response_class=PlainTextResponse)
def serve_theme() -> PlainTextResponse:
    css = THEME_CSS.read_text(encoding="utf-8") if THEME_CSS.exists() else ""
    return PlainTextResponse(css, media_type="text/css")


@app.get("/api/ai-runtime")
def api_ai_runtime() -> dict[str, Any]:
    return detect_ai_runtime()


@app.get("/api/dashboard")
def api_dashboard(ad_id: str | None = None, campaign_type: str | None = None) -> dict[str, Any]:
    data = get_dashboard_data(DB_PATH, ad_id=ad_id or None, campaign_type=campaign_type or None)
    data["ai_runtime"] = detect_ai_runtime()
    return data


@app.get("/api/offers")
def api_list_offers() -> dict[str, Any]:
    with connect(DB_PATH) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM offers ORDER BY ltv_usd DESC").fetchall()]
    return {"offers": rows}


@app.post("/api/offers")
def api_create_offer(payload: OfferCreate) -> dict[str, Any]:
    now = utc_now()
    max_cpa = payload.max_cpa_usd if payload.max_cpa_usd is not None else round(payload.ltv_usd * payload.margin_pct / 3.0, 2)
    with connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO offers (
                id, name, price_usd, billing, guarantee_type, guarantee_days,
                bonus_stack, urgency_type, risk_reversal, proof_type,
                ltv_usd, margin_pct, max_cpa_usd, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, price_usd=excluded.price_usd, billing=excluded.billing,
                guarantee_type=excluded.guarantee_type, guarantee_days=excluded.guarantee_days,
                bonus_stack=excluded.bonus_stack, urgency_type=excluded.urgency_type,
                risk_reversal=excluded.risk_reversal, proof_type=excluded.proof_type,
                ltv_usd=excluded.ltv_usd, margin_pct=excluded.margin_pct, max_cpa_usd=excluded.max_cpa_usd
            """,
            (
                payload.id, payload.name, payload.price_usd, payload.billing,
                payload.guarantee_type, payload.guarantee_days, payload.bonus_stack,
                payload.urgency_type, payload.risk_reversal, payload.proof_type,
                payload.ltv_usd, payload.margin_pct, max_cpa, now,
            ),
        )
        log_action(conn, "operador", "offer", payload.id, "CREAR_OFERTA", f"{payload.name} | LTV=${payload.ltv_usd:.0f} | max_cpa=${max_cpa:.0f}")
        conn.commit()
    return {"ok": True, "id": payload.id, "max_cpa_usd": max_cpa}


@app.get("/api/experiments")
def api_list_experiments() -> dict[str, Any]:
    with connect(DB_PATH) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM experiments ORDER BY id DESC").fetchall()]
    return {"experiments": rows}


@app.post("/api/experiments")
def api_create_experiment(payload: ExperimentCreate) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        cur = conn.execute(
            """
            INSERT INTO experiments (
                name, hypothesis, variable_tested, control_ad_id, variant_ad_id,
                offer_id, min_sample_n, kill_criterion, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'EN_CURSO', ?, ?)
            """,
            (
                payload.name, payload.hypothesis, payload.variable_tested, payload.control_ad_id,
                payload.variant_ad_id, payload.offer_id, payload.min_sample_n, payload.kill_criterion, now, now,
            ),
        )
        exp_id = cur.lastrowid
        log_action(conn, "operador", "experiment", str(exp_id), "NUEVO_EXP", f"{payload.name} (var={payload.variable_tested})")
        conn.commit()
    return {"ok": True, "id": exp_id}


@app.patch("/api/experiments/{exp_id}")
def api_update_experiment(exp_id: int, payload: ExperimentPatch) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        row = conn.execute("SELECT * FROM experiments WHERE id = ?", (exp_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Experimento no encontrado: {exp_id}")
        updates: dict[str, Any] = {"updated_at": now}
        if payload.status is not None:
            updates["status"] = payload.status
        if payload.result_summary is not None:
            updates["result_summary"] = payload.result_summary
        if payload.learning is not None:
            updates["learning"] = payload.learning
        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE experiments SET {set_sql} WHERE id = ?", (*updates.values(), exp_id))
        log_action(conn, payload.actor, "experiment", str(exp_id), payload.status or "ACTUALIZAR", payload.result_summary or payload.learning or "")
        conn.commit()
    return {"ok": True, "id": exp_id, "updated": updates}


@app.patch("/api/creatives/{ad_id}")
def api_update_creative(ad_id: str, payload: CreativePatch) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        row = conn.execute("SELECT * FROM creatives WHERE ad_id = ?", (ad_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Creativo no encontrado: {ad_id}")

        updates: dict[str, Any] = {"updated_at": now}
        if payload.status is not None:
            updates["status"] = payload.status
        if payload.offer_id is not None:
            updates["offer_id"] = payload.offer_id
        if payload.hypothesis_why is not None:
            updates["hypothesis_why"] = payload.hypothesis_why
        if payload.discard_reason is not None:
            updates["discard_reason"] = payload.discard_reason
        if payload.lesson_learned is not None:
            updates["lesson_learned"] = payload.lesson_learned

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE creatives SET {set_sql} WHERE ad_id = ?", (*updates.values(), ad_id))

        detail_parts = []
        if payload.status:
            detail_parts.append(f"Estado -> {payload.status}")
        if payload.discard_reason:
            detail_parts.append(f"Motivo: {payload.discard_reason}")
        if payload.lesson_learned:
            detail_parts.append(f"Lección: {payload.lesson_learned}")
        log_action(conn, payload.actor, "creative", ad_id, payload.status or "EDITAR", " | ".join(detail_parts))
        conn.commit()
    return {"ok": True, "ad_id": ad_id, "updated": updates}


@app.patch("/api/deals/{deal_id}")
def api_update_deal(deal_id: int, payload: DealPatch) -> dict[str, Any]:
    now = utc_now()
    capi_purchase: dict[str, Any] | None = None
    with connect(DB_PATH) as conn:
        row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Deal no encontrado: {deal_id}")

        updates: dict[str, Any] = {"updated_at": now}
        if payload.stage is not None:
            updates["stage"] = payload.stage
        if payload.deal_value_usd is not None:
            updates["deal_value_usd"] = float(payload.deal_value_usd)
        if payload.loss_reason is not None:
            updates["loss_reason"] = payload.loss_reason
        if payload.notes is not None:
            updates["notes"] = payload.notes

        merged = {**dict(row), **updates}
        # P0.4: Trigger Meta CAPI Offline Purchase when deal transitions to GANADO with positive value
        if merged["stage"] == "GANADO" and float(merged.get("deal_value_usd") or 0) > 0 and not int(row["capi_purchase_sent"] or 0):
            capi_purchase = dispatch_offline_purchase_capi(merged)
            updates["capi_event_id"] = capi_purchase["event_id"]
            if capi_purchase.get("sent"):
                updates["capi_purchase_sent"] = 1
            log_action(
                conn,
                "capi-offline",
                "deal",
                str(deal_id),
                "PURCHASE_CAPI",
                f"event_id={capi_purchase['event_id']} | value=${merged['deal_value_usd']:.0f} | dry_run={capi_purchase.get('dry_run')}",
            )

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE deals SET {set_sql} WHERE id = ?", (*updates.values(), deal_id))
        log_action(
            conn,
            payload.actor,
            "deal",
            str(deal_id),
            payload.stage or "ACTUALIZAR",
            f"{row['company'] or row['lead_email']} | Etapa={merged['stage']} | Valor=${float(merged['deal_value_usd'] or 0):.0f}",
        )
        conn.commit()
    return {"ok": True, "deal_id": deal_id, "updated": updates, "capi_purchase": capi_purchase}


def _update_existing_deal(conn: sqlite3.Connection, deal_id: int, payload: QuizEventIngest, now: str) -> None:
    conn.execute(
        """
        UPDATE deals SET
            session_id = CASE WHEN session_id = '' THEN ? ELSE session_id END,
            lead_name = CASE WHEN ? != '' THEN ? ELSE lead_name END,
            lead_phone = CASE WHEN ? != '' THEN ? ELSE lead_phone END,
            fbc = CASE WHEN ? != '' THEN ? ELSE fbc END,
            fbp = CASE WHEN ? != '' THEN ? ELSE fbp END,
            quiz_score = MAX(quiz_score, ?),
            estimated_roi_usd = MAX(estimated_roi_usd, ?),
            updated_at = ?
        WHERE id = ?
        """,
        (
            payload.session_id,
            payload.lead_name, payload.lead_name,
            payload.lead_phone, payload.lead_phone,
            payload.fbc, payload.fbc,
            payload.fbp, payload.fbp,
            payload.score,
            payload.roi_usd_month,
            now,
            deal_id,
        ),
    )


@app.post("/api/ingest/quiz-event")
def api_ingest_quiz(payload: QuizEventIngest) -> dict[str, Any]:
    now = utc_now()
    cutoff_48h = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)).strftime("%Y-%m-%d %H:%M:%S")
    conn = connect(DB_PATH, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT OR IGNORE INTO creatives (ad_id, name, campaign_name, campaign_type, format, angle, hypothesis_why, status, created_at, updated_at)
            VALUES (?, ?, 'Auto-Ingest Quiz', 'lab', 'unknown', 'Sin clasificar', 'Ingresado automáticamente desde Quiz utm_content', 'ACTIVO', ?, ?)
            """,
            (payload.ad_id, payload.ad_id, now, now),
        )

        conn.execute(
            """
            INSERT INTO funnel_events (session_id, ad_id, fbclid, step, score, roi_usd_month, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (payload.session_id, payload.ad_id, payload.fbclid, payload.step, payload.score, payload.roi_usd_month, now),
        )

        deal_id = None
        deduped = False
        if payload.lead_email and (payload.is_qualified or payload.step in {"email_captured", "qualified_capi"}):
            existing_deal = None
            if payload.session_id:
                existing_deal = conn.execute(
                    "SELECT id FROM deals WHERE session_id = ?",
                    (payload.session_id,),
                ).fetchone()
            if not existing_deal:
                # Fallback email+ad_id solo para deals abiertos (excluye GANADO y PERDIDO) dentro de las últimas 48h
                existing_deal = conn.execute(
                    """
                    SELECT id FROM deals
                    WHERE LOWER(lead_email) = LOWER(?)
                      AND ad_id = ?
                      AND stage NOT IN ('GANADO', 'PERDIDO')
                      AND updated_at >= ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (payload.lead_email, payload.ad_id, cutoff_48h),
                ).fetchone()

            if existing_deal:
                deal_id = int(existing_deal["id"])
                deduped = True
                _update_existing_deal(conn, deal_id, payload, now)
            else:
                try:
                    cur = conn.execute(
                        """
                        INSERT INTO deals (
                            session_id, lead_name, lead_email, lead_phone, company, ad_id, fbclid, fbc, fbp, quiz_score,
                            estimated_roi_usd, stage, deal_value_usd, notes, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NUEVO', 0, ?, ?, ?)
                        """,
                        (
                            payload.session_id,
                            payload.lead_name,
                            payload.lead_email,
                            payload.lead_phone,
                            payload.company or payload.lead_email.split("@")[-1],
                            payload.ad_id,
                            payload.fbclid,
                            payload.fbc,
                            payload.fbp,
                            payload.score,
                            payload.roi_usd_month,
                            f"Ingresado desde Build 05 Quiz (score={payload.score}, qualified={payload.is_qualified})",
                            now,
                            now,
                        ),
                    )
                    deal_id = cur.lastrowid
                    log_action(conn, "quiz-capi", "deal", str(deal_id), "NUEVO_LEAD", f"{payload.lead_email} vía {payload.ad_id} (score {payload.score})")
                except sqlite3.IntegrityError:
                    # Defensa en profundidad ante carrera simultánea por idx_deals_session_id
                    raced = conn.execute(
                        "SELECT id FROM deals WHERE session_id = ?",
                        (payload.session_id,),
                    ).fetchone()
                    if not raced:
                        raise
                    deal_id = int(raced["id"])
                    deduped = True
                    _update_existing_deal(conn, deal_id, payload, now)
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return {"ok": True, "deal_id": deal_id, "deduped": deduped}


@app.post("/api/ingest/judge-metrics")
def api_ingest_judge(payload: JudgeMetricsIngest) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM creatives WHERE ad_id = ?", (payload.ad_id,)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO creatives (ad_id, name, campaign_name, campaign_type, format, angle, offer_id, hypothesis_why, status, days_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVO', 1, ?, ?)
                """,
                (
                    payload.ad_id,
                    payload.name or payload.ad_id,
                    payload.campaign_name,
                    payload.campaign_type,
                    payload.format,
                    payload.angle,
                    payload.offer_id,
                    payload.hypothesis_why or "Sincronizado desde Build 06 El Juez",
                    now,
                    now,
                ),
            )
        conn.execute(
            """
            INSERT INTO daily_metrics (date, ad_id, spend, impressions, frequency, clicks, video_3s_plays, thruplays, platform_purchases, platform_revenue)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date, ad_id) DO UPDATE SET
                spend=excluded.spend,
                impressions=excluded.impressions,
                frequency=excluded.frequency,
                clicks=excluded.clicks,
                video_3s_plays=excluded.video_3s_plays,
                thruplays=excluded.thruplays,
                platform_purchases=excluded.platform_purchases,
                platform_revenue=excluded.platform_revenue
            """,
            (
                payload.date,
                payload.ad_id,
                payload.spend,
                payload.impressions,
                payload.frequency,
                payload.clicks,
                payload.video_3s_plays,
                payload.thruplays,
                payload.platform_purchases,
                payload.platform_revenue,
            ),
        )
        log_action(conn, "el-juez", "metrics", payload.ad_id, "SYNC", f"{payload.date}: spend=${payload.spend:.2f}, impr={payload.impressions}")
        conn.commit()
    return {"ok": True, "ad_id": payload.ad_id, "date": payload.date}


@app.post("/api/ai-brief")
def api_ai_brief(req: AiBriefRequest) -> dict[str, Any]:
    data = get_dashboard_data(DB_PATH, ad_id=req.ad_id or None)
    k = data["kpis"]
    summary_lines = [
        f"Gasto total: ${k['total_spend']} (descartados: ${k['discarded_spend']} = {k['discarded_spend_pct']}%)",
        f"Leads calificados CAPI: {k['qualified_leads']} | Demos: {k['demos_count']} | Ventas cerradas: {k['won_deals']} (${k['cash_revenue']} caja real, ROAS {k['cash_roas']}x)",
        "Rendimiento por Oferta:",
    ]
    for o in data["by_offer"][:4]:
        summary_lines.append(f"- {o['offer_name']}: gasto=${o['spend']}, caja=${o['revenue']}, ROAS={o['roas']}x, garantía='{o['risk_reversal']}'")
    summary_lines.append("Creativos activos:")
    for c in data["active_creatives"][:6]:
        summary_lines.append(
            f"- {c['ad_id']} ({c['format']} / {c['angle']}): estado={c['status']}, gasto=${c['spend']}, hook={c['hook_rate']}%, hold={c['hold_rate']}%, freq={c['max_frequency']}, leads={c['qualified_leads']}, caja=${c['cash_revenue']}, juez={c['judge_hint']}"
        )
    summary_lines.append("Cementerio (descartados):")
    for g in data["graveyard"][:4]:
        summary_lines.append(f"- {g['ad_id']}: quemó=${g['spend']}, caja=${g['cash_revenue']}, motivo={g['discard_reason']}")

    prompt = (
        "Sos un director comercial y de performance marketing. Leé estas métricas reales del embudo completo "
        "(Meta Ads + Ofertas + Quiz + CRM) y entregá en español rioplatense un brief ejecutivo de máximo 5 puntos accionables "
        "para hoy: 1) Qué oferta/anuncio escalar ya, 2) Qué apagar o iterar, 3) Dónde está el cuello de botella "
        "del embudo Quiz->CRM, y 4) Qué lección del cementerio no debemos repetir.\n\n"
        + "\n".join(summary_lines)
    )

    result = run_ai_prompt(prompt, provider=req.provider, timeout_s=90)
    if not result.get("ok"):
        top = data["active_creatives"][0]["ad_id"] if data["active_creatives"] else "N/A"
        fallback = (
            f"[Resumen determinístico — {result.get('error', 'sin LLM')}]\n"
            f"1. Caja real: ${k['cash_revenue']:.0f} sobre ${k['total_spend']:.0f} invertidos (ROAS caja {k['cash_roas']}x).\n"
            f"2. Fuga en descartados: ${k['discarded_spend']:.0f} ({k['discarded_spend_pct']}% del gasto total).\n"
            f"3. Mejor creativo actual: {top}. Revisá las ofertas y creativos en ITERAR_HOOK / REVISAR_LANDING antes de subir presupuesto."
        )
        return {"ok": True, "provider": "deterministic-fallback", "text": fallback, "warning": result.get("error", "")}

    return result
