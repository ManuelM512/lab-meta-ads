#!/usr/bin/env python3
"""
Build 07 — Operator Command Center (FastAPI + SQLite + Monograph UI + CLI AI Auto-Detect).

Unifica en una sola pantalla para el responsable comercial / marketing:
  - Embudo End-to-End (Meta -> Hook 3s -> Quiz Q1..Q5 -> CAPI -> Demo -> Venta Cerrada $)
  - Creativos activos con ficha del PORQUÉ (hipótesis, tipo, ángulo, competidor ref, fatiga)
  - Cementerio de descartados (Graveyard) con P&L real y lecciones aprendidas
  - Rendimiento agregado por Tipo de Anuncio y por Ángulo
  - Pipeline comercial CRM editable en vivo (actualiza Caja Real y ROAS por anuncio)
  - Auto-detección de `claude` / `agy` CLI para generar briefs IA usando suscripción local sin API key

Uso:
  cd templates/operator-command-center
  uvicorn app:app --reload --port 8070
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from ai_runtime import detect_ai_runtime, run_ai_prompt
from db import connect, get_dashboard_data, init_db, log_action, utc_now
from seed_demo import seed_database

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
DB_PATH = Path(os.getenv("COMMAND_CENTER_DB", str(BASE_DIR / "command_center.db")))
PUBLIC_HTML = BASE_DIR / "public" / "index.html"
THEME_CSS = REPO_ROOT / "reportes" / "theme.css"

app = FastAPI(title="Operator Command Center — Build 07", version="1.0.0")


@app.on_event("startup")
def on_startup() -> None:
    init_db(DB_PATH)
    if os.getenv("AUTO_SEED_DEMO", "true").lower() != "false":
        seed_database(DB_PATH, reset=False)


class CreativePatch(BaseModel):
    status: str | None = None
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


class QuizEventIngest(BaseModel):
    session_id: str
    ad_id: str = "ORGANIC_DIRECT"
    fbclid: str = ""
    step: str = "qualified_capi"
    score: int = 0
    roi_usd_month: float = 0.0
    lead_name: str = ""
    lead_email: str = ""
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

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE deals SET {set_sql} WHERE id = ?", (*updates.values(), deal_id))
        log_action(
            conn,
            payload.actor,
            "deal",
            str(deal_id),
            payload.stage or "ACTUALIZAR",
            f"{row['company'] or row['lead_email']} | Etapa={payload.stage or row['stage']} | Valor=${updates.get('deal_value_usd', row['deal_value_usd']):.0f}",
        )
        conn.commit()
    return {"ok": True, "deal_id": deal_id, "updated": updates}


@app.post("/api/ingest/quiz-event")
def api_ingest_quiz(payload: QuizEventIngest) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        # Ensure creative placeholder exists if traffic came from a new utm_content
        exists = conn.execute("SELECT 1 FROM creatives WHERE ad_id = ?", (payload.ad_id,)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO creatives (ad_id, name, campaign_name, campaign_type, format, angle, hypothesis_why, status, created_at, updated_at)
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
        if payload.lead_email and (payload.is_qualified or payload.step in {"email_captured", "qualified_capi"}):
            cur = conn.execute(
                """
                INSERT INTO deals (
                    lead_name, lead_email, company, ad_id, fbclid, quiz_score,
                    estimated_roi_usd, stage, deal_value_usd, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'NUEVO', 0, ?, ?, ?)
                """,
                (
                    payload.lead_name,
                    payload.lead_email,
                    payload.company or payload.lead_email.split("@")[-1],
                    payload.ad_id,
                    payload.fbclid,
                    payload.score,
                    payload.roi_usd_month,
                    f"Ingresado desde Build 05 Quiz (score={payload.score}, qualified={payload.is_qualified})",
                    now,
                    now,
                ),
            )
            deal_id = cur.lastrowid
            log_action(conn, "quiz-capi", "deal", str(deal_id), "NUEVO_LEAD", f"{payload.lead_email} vía {payload.ad_id} (score {payload.score})")
        conn.commit()
    return {"ok": True, "deal_id": deal_id}


@app.post("/api/ingest/judge-metrics")
def api_ingest_judge(payload: JudgeMetricsIngest) -> dict[str, Any]:
    now = utc_now()
    with connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM creatives WHERE ad_id = ?", (payload.ad_id,)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO creatives (ad_id, name, campaign_name, campaign_type, format, angle, hypothesis_why, status, days_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVO', 1, ?, ?)
                """,
                (
                    payload.ad_id,
                    payload.name or payload.ad_id,
                    payload.campaign_name,
                    payload.campaign_type,
                    payload.format,
                    payload.angle,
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
        "Creativos activos:",
    ]
    for c in data["active_creatives"][:6]:
        summary_lines.append(
            f"- {c['ad_id']} ({c['format']} / {c['angle']}): estado={c['status']}, gasto=${c['spend']}, hook={c['hook_rate']}%, hold={c['hold_rate']}%, freq={c['max_frequency']}, leads={c['qualified_leads']}, caja=${c['cash_revenue']}, juez={c['judge_hint']}"
        )
    summary_lines.append("Cementerio (descartados):")
    for g in data["graveyard"][:4]:
        summary_lines.append(f"- {g['ad_id']}: quemó=${g['spend']}, caja=${g['cash_revenue']}, motivo={g['discard_reason']}")

    prompt = (
        "Sos un director comercial y de performance marketing. Leé estas métricas reales del embudo completo "
        "(Meta Ads + Quiz + CRM) y entregá en español rioplatense un brief ejecutivo de máximo 5 puntos accionables "
        "para hoy: 1) Qué escalar ya, 2) Qué apagar o iterar (y exactamente qué cambiar), 3) Dónde está el cuello de botella "
        "del embudo Quiz->CRM, y 4) Qué lección del cementerio no debemos repetir.\n\n"
        + "\n".join(summary_lines)
    )

    result = run_ai_prompt(prompt, provider=req.provider, timeout_s=90)
    if not result.get("ok"):
        # Deterministic fallback so UI always returns useful commercial guidance
        top = data["active_creatives"][0]["ad_id"] if data["active_creatives"] else "N/A"
        fallback = (
            f"[Resumen determinístico — {result.get('error', 'sin LLM')}]\n"
            f"1. Caja real: ${k['cash_revenue']:.0f} sobre ${k['total_spend']:.0f} invertidos (ROAS caja {k['cash_roas']}x).\n"
            f"2. Fuga en descartados: ${k['discarded_spend']:.0f} ({k['discarded_spend_pct']}% del gasto total).\n"
            f"3. Mejor creativo actual: {top}. Revisá los creativos en estado ITERAR_HOOK / REVISAR_LANDING antes de subir presupuesto."
        )
        return {"ok": True, "provider": "deterministic-fallback", "text": fallback, "warning": result.get("error", "")}

    return result
