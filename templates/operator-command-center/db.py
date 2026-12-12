#!/usr/bin/env python3
"""
Capa SQLite del Build 07 — Operator Command Center (v2 — Upgrades P0.4 & P2.8).
Unifica 7 tablas:
  1. offers        (precio, garantía, bonus, escasez, risk reversal, LTV, margen, max_cpa)
  2. creatives     (ficha del anuncio, offer_id, tipo/formato, ángulo, hipótesis del PORQUÉ, estado)
  3. experiments   (hipótesis pre-registrada, variable, control, criterio de muerte, resultado)
  4. daily_metrics (métricas diarias de Meta Ads: gasto, impresiones, frecuencia, Hook/Hold)
  5. funnel_events (eventos del Quiz paso a paso + CAPI selectivo atribuidos por ad_id / fbclid)
  6. deals         (pipeline comercial CRM + fbc/fbp/phone + estado Meta CAPI Purchase offline)
  7. operator_log  (bitácora de decisiones humanas, del Juez y de disparos CAPI)
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path
from typing import Any


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_usd REAL NOT NULL DEFAULT 0,
    billing TEXT NOT NULL DEFAULT 'monthly',
    guarantee_type TEXT NOT NULL DEFAULT 'none',
    guarantee_days INTEGER NOT NULL DEFAULT 0,
    bonus_stack TEXT NOT NULL DEFAULT '',
    urgency_type TEXT NOT NULL DEFAULT 'none',
    risk_reversal TEXT NOT NULL DEFAULT '',
    proof_type TEXT NOT NULL DEFAULT '',
    ltv_usd REAL NOT NULL DEFAULT 0,
    margin_pct REAL NOT NULL DEFAULT 0.75,
    max_cpa_usd REAL NOT NULL DEFAULT 120,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS creatives (
    ad_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    campaign_name TEXT NOT NULL DEFAULT '',
    campaign_type TEXT NOT NULL DEFAULT 'lab',
    format TEXT NOT NULL DEFAULT 'video_7s',
    angle TEXT NOT NULL DEFAULT '',
    offer_id TEXT NOT NULL DEFAULT '',
    hypothesis_why TEXT NOT NULL DEFAULT '',
    competitor_ref TEXT NOT NULL DEFAULT '',
    hook_0_3s TEXT NOT NULL DEFAULT '',
    preview_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ACTIVO',
    discard_reason TEXT NOT NULL DEFAULT '',
    lesson_learned TEXT NOT NULL DEFAULT '',
    days_active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    hypothesis TEXT NOT NULL,
    variable_tested TEXT NOT NULL,
    control_ad_id TEXT NOT NULL DEFAULT '',
    variant_ad_id TEXT NOT NULL DEFAULT '',
    offer_id TEXT NOT NULL DEFAULT '',
    min_sample_n INTEGER NOT NULL DEFAULT 100,
    kill_criterion TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'EN_CURSO',         -- EN_CURSO | GANADOR | DESCARTADO | INCONCLUSO
    result_summary TEXT NOT NULL DEFAULT '',
    learning TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    ad_id TEXT NOT NULL,
    spend REAL NOT NULL DEFAULT 0,
    impressions INTEGER NOT NULL DEFAULT 0,
    frequency REAL NOT NULL DEFAULT 1.0,
    clicks INTEGER NOT NULL DEFAULT 0,
    video_3s_plays INTEGER NOT NULL DEFAULT 0,
    thruplays INTEGER NOT NULL DEFAULT 0,
    platform_purchases INTEGER NOT NULL DEFAULT 0,
    platform_revenue REAL NOT NULL DEFAULT 0,
    UNIQUE(date, ad_id),
    FOREIGN KEY(ad_id) REFERENCES creatives(ad_id)
);

CREATE TABLE IF NOT EXISTS funnel_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    ad_id TEXT NOT NULL,
    fbclid TEXT NOT NULL DEFAULT '',
    step TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    roi_usd_month REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL DEFAULT '',
    lead_name TEXT NOT NULL DEFAULT '',
    lead_email TEXT NOT NULL DEFAULT '',
    lead_phone TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    ad_id TEXT NOT NULL DEFAULT '',
    fbclid TEXT NOT NULL DEFAULT '',
    fbc TEXT NOT NULL DEFAULT '',
    fbp TEXT NOT NULL DEFAULT '',
    quiz_score INTEGER NOT NULL DEFAULT 0,
    estimated_roi_usd REAL NOT NULL DEFAULT 0,
    stage TEXT NOT NULL DEFAULT 'NUEVO',
    deal_value_usd REAL NOT NULL DEFAULT 0,
    loss_reason TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    capi_purchase_sent INTEGER NOT NULL DEFAULT 0,
    capi_event_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS operator_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'operador',
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(db_path: Path, isolation_level: str | None = "") -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0, isolation_level=isolation_level)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_SQL)
        # Safe migrations for pre-existing local DBs
        _ensure_column(conn, "creatives", "offer_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deals", "session_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deals", "lead_phone", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deals", "fbc", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deals", "fbp", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deals", "capi_purchase_sent", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "deals", "capi_event_id", "TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_deals_session_id ON deals(session_id) WHERE session_id != ''")
        conn.commit()


def log_action(conn: sqlite3.Connection, actor: str, entity_type: str, entity_id: str, action: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO operator_log (created_at, actor, entity_type, entity_id, action, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (utc_now(), actor, entity_type, str(entity_id), action, detail),
    )


def _safe_pct(num: float, den: float) -> float | None:
    return round((num / den) * 100.0, 1) if den > 0 else None


def _safe_div(num: float, den: float) -> float | None:
    return round(num / den, 2) if den > 0 else None


def compute_judge_hint(
    spend: float,
    hook_rate: float | None,
    hold_rate: float | None,
    qualified_leads: int,
    won_deals: int,
    max_cpa_usd: float = 140.0,
) -> str:
    if spend < 30 and won_deals == 0:
        return "ESPERAR_DATOS"
    if won_deals >= 2 and spend > 0 and (spend / won_deals) <= max_cpa_usd:
        return "ESCALAR"
    if spend >= max_cpa_usd and qualified_leads <= 1 and won_deals == 0:
        return "APAGAR"
    if hook_rate is not None and hold_rate is not None and won_deals == 0:
        if hook_rate < 25 and hold_rate >= 15:
            return "ITERAR_HOOK"
        if hook_rate >= 25 and hold_rate < 15:
            return "ITERAR_CUERPO"
        if hook_rate >= 25 and hold_rate >= 15:
            return "REVISAR_LANDING"
    return "MANTENER"


def get_dashboard_data(
    db_path: Path,
    ad_id: str | None = None,
    campaign_type: str | None = None,
) -> dict[str, Any]:
    with connect(db_path) as conn:
        where_clauses: list[str] = []
        params: list[Any] = []
        if ad_id:
            where_clauses.append("c.ad_id = ?")
            params.append(ad_id)
        if campaign_type and campaign_type != "all":
            where_clauses.append("c.campaign_type = ?")
            params.append(campaign_type)
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        creatives_rows = conn.execute(
            f"""
            SELECT c.*,
                   COALESCE(o.name, 'Sin oferta asignada') AS offer_name,
                   COALESCE(o.risk_reversal, '') AS offer_risk_reversal,
                   COALESCE(o.max_cpa_usd, 140.0) AS offer_max_cpa,
                   COALESCE(m.spend, 0) AS spend,
                   COALESCE(m.impressions, 0) AS impressions,
                   COALESCE(m.avg_freq, 1.0) AS frequency,
                   COALESCE(m.max_freq, 1.0) AS max_frequency,
                   COALESCE(m.clicks, 0) AS clicks,
                   COALESCE(m.video_3s, 0) AS video_3s_plays,
                   COALESCE(m.thruplays, 0) AS thruplays,
                   COALESCE(m.days_logged, 0) AS days_logged
            FROM creatives c
            LEFT JOIN offers o ON o.id = c.offer_id
            LEFT JOIN (
                SELECT ad_id,
                       SUM(spend) AS spend,
                       SUM(impressions) AS impressions,
                       AVG(frequency) AS avg_freq,
                       MAX(frequency) AS max_freq,
                       SUM(clicks) AS clicks,
                       SUM(video_3s_plays) AS video_3s,
                       SUM(thruplays) AS thruplays,
                       COUNT(DISTINCT date) AS days_logged
                FROM daily_metrics
                GROUP BY ad_id
            ) m ON c.ad_id = m.ad_id
            {where_sql}
            ORDER BY CASE c.status
                WHEN 'ESCALANDO' THEN 1
                WHEN 'ACTIVO' THEN 2
                WHEN 'ITERAR_HOOK' THEN 3
                WHEN 'ITERAR_CUERPO' THEN 4
                WHEN 'REVISAR_LANDING' THEN 5
                ELSE 6
            END, m.spend DESC
            """,
            params,
        ).fetchall()

        selected_ids = [r["ad_id"] for r in creatives_rows]

        funnel_by_ad: dict[str, dict[str, int]] = {}
        if selected_ids:
            qmarks = ",".join("?" for _ in selected_ids)
            for row in conn.execute(
                f"SELECT ad_id, step, COUNT(DISTINCT session_id) AS cnt FROM funnel_events WHERE ad_id IN ({qmarks}) GROUP BY ad_id, step",
                selected_ids,
            ).fetchall():
                funnel_by_ad.setdefault(row["ad_id"], {})[row["step"]] = int(row["cnt"])

        deals_rows = []
        if selected_ids:
            qmarks = ",".join("?" for _ in selected_ids)
            deals_rows = conn.execute(
                f"""
                SELECT d.*, COALESCE(c.name, d.ad_id) AS ad_name, COALESCE(c.angle, '') AS ad_angle
                FROM deals d
                LEFT JOIN creatives c ON c.ad_id = d.ad_id
                WHERE d.ad_id IN ({qmarks}) OR d.ad_id = ''
                ORDER BY d.updated_at DESC, d.id DESC
                """,
                selected_ids,
            ).fetchall()
        elif not ad_id and (not campaign_type or campaign_type == "all"):
            deals_rows = conn.execute(
                """
                SELECT d.*, COALESCE(c.name, d.ad_id) AS ad_name, COALESCE(c.angle, '') AS ad_angle
                FROM deals d
                LEFT JOIN creatives c ON c.ad_id = d.ad_id
                ORDER BY d.updated_at DESC, d.id DESC
                """
            ).fetchall()

        deals_by_ad: dict[str, list[dict[str, Any]]] = {}
        for d in deals_rows:
            dd = dict(d)
            deals_by_ad.setdefault(dd["ad_id"], []).append(dd)

        all_creatives: list[dict[str, Any]] = []
        active_creatives: list[dict[str, Any]] = []
        graveyard: list[dict[str, Any]] = []

        for r in creatives_rows:
            c = dict(r)
            aid = c["ad_id"]
            fmap = funnel_by_ad.get(aid, {})
            dlist = deals_by_ad.get(aid, [])
            won_deals = [x for x in dlist if x["stage"] == "GANADO"]
            demo_or_more = [x for x in dlist if x["stage"] in {"EXCEL_RECIBIDO", "DEMO_AGENDADA", "PROPUESTA", "GANADO"}]
            cash_revenue = round(sum(float(x["deal_value_usd"] or 0) for x in won_deals), 2)
            qualified_leads = fmap.get("qualified_capi", 0) or len(dlist)

            spend = round(float(c["spend"] or 0), 2)
            impr = int(c["impressions"] or 0)
            clicks = int(c["clicks"] or 0)
            v3s = int(c["video_3s_plays"] or 0)
            thru = int(c["thruplays"] or 0)

            hook_rate = _safe_pct(v3s, impr) if v3s > 0 else None
            hold_rate = _safe_pct(thru, v3s) if v3s > 0 else None
            ctr = _safe_pct(clicks, impr) or 0.0
            cpm = round((spend / impr) * 1000.0, 2) if impr > 0 else 0.0
            cpl_qualified = _safe_div(spend, qualified_leads)
            cash_cpa = _safe_div(spend, len(won_deals))
            cash_roas = _safe_div(cash_revenue, spend) or 0.0
            fatigue = "ALTA" if float(c["max_frequency"] or 1) >= 3.2 else ("MEDIA" if float(c["max_frequency"] or 1) >= 2.2 else "BAJA")

            c.update(
                {
                    "spend": spend,
                    "ctr": ctr,
                    "cpm": cpm,
                    "hook_rate": hook_rate,
                    "hold_rate": hold_rate,
                    "frequency": round(float(c["frequency"] or 1.0), 2),
                    "max_frequency": round(float(c["max_frequency"] or 1.0), 2),
                    "fatigue": fatigue,
                    "quiz_starts": fmap.get("quiz_start", 0),
                    "quiz_completed": fmap.get("email_captured", 0),
                    "qualified_leads": qualified_leads,
                    "demos_count": len(demo_or_more),
                    "won_count": len(won_deals),
                    "cash_revenue": cash_revenue,
                    "cpl_qualified": cpl_qualified,
                    "cash_cpa": cash_cpa,
                    "cash_roas": cash_roas,
                    "judge_hint": compute_judge_hint(
                        spend,
                        hook_rate,
                        hold_rate,
                        qualified_leads,
                        len(won_deals),
                        max_cpa_usd=float(c.get("offer_max_cpa") or 140.0),
                    ),
                }
            )
            all_creatives.append(c)
            if c["status"] == "DESCARTADO":
                graveyard.append(c)
            else:
                active_creatives.append(c)

        total_spend = round(sum(c["spend"] for c in all_creatives), 2)
        discarded_spend = round(sum(c["spend"] for c in graveyard), 2)
        discarded_revenue = round(sum(c["cash_revenue"] for c in graveyard), 2)
        total_impr = sum(c["impressions"] for c in all_creatives)
        total_v3s = sum(c["video_3s_plays"] for c in all_creatives)
        total_clicks = sum(c["clicks"] for c in all_creatives)
        total_cash_rev = round(sum(c["cash_revenue"] for c in all_creatives), 2)
        total_won = sum(c["won_count"] for c in all_creatives)
        total_qualified = sum(c["qualified_leads"] for c in all_creatives)
        total_demos = sum(c["demos_count"] for c in all_creatives)
        total_proposals = sum(1 for d in deals_rows if d["stage"] in {"PROPUESTA", "GANADO"})

        step_totals: dict[str, int] = {}
        for fmap in funnel_by_ad.values():
            for st, cnt in fmap.items():
                step_totals[st] = step_totals.get(st, 0) + cnt

        funnel_steps = [
            {"key": "impressions", "label": "1. Impresiones (Meta)", "count": total_impr},
            {"key": "hook_3s", "label": "2. Vistas Hook 3s", "count": total_v3s},
            {"key": "clicks", "label": "3. Clics al Quiz", "count": total_clicks},
            {"key": "quiz_start", "label": "4. Inicio Quiz (Q1)", "count": step_totals.get("quiz_start", 0)},
            {"key": "q3", "label": "5. Mitad Quiz (Q3)", "count": step_totals.get("q3", 0)},
            {"key": "email_captured", "label": "6. Quiz Completo (Email)", "count": step_totals.get("email_captured", 0)},
            {"key": "qualified_capi", "label": "7. QualifiedLead (CAPI)", "count": step_totals.get("qualified_capi", 0)},
            {"key": "demo", "label": "8. Excel / Demo Comercial", "count": total_demos},
            {"key": "proposal", "label": "9. Propuesta Enviada", "count": total_proposals},
            {"key": "won", "label": "10. Venta Cerrada (Caja)", "count": total_won},
        ]
        prev_cnt = None
        for st in funnel_steps:
            st["step_conv_pct"] = _safe_pct(st["count"], prev_cnt) if (prev_cnt and prev_cnt > 0) else 100.0
            prev_cnt = st["count"]

        mix_map = {"lab": 0.0, "scaling": 0.0, "remarketing": 0.0}
        for c in all_creatives:
            ctype = c["campaign_type"] if c["campaign_type"] in mix_map else "lab"
            mix_map[ctype] += c["spend"]
        budget_mix = [
            {
                "type": k,
                "label": {"lab": "Laboratorio (Testing)", "scaling": "Scaling (Ganadores)", "remarketing": "Remarketing (BOFU)"}[k],
                "target_pct": {"lab": 40, "scaling": 40, "remarketing": 20}[k],
                "spend": round(v, 2),
                "actual_pct": _safe_pct(v, total_spend) or 0.0,
            }
            for k, v in mix_map.items()
        ]

        def group_by(field: str) -> list[dict[str, Any]]:
            buckets: dict[str, dict[str, Any]] = {}
            for c in all_creatives:
                key = c.get(field) or "sin_definir"
                b = buckets.setdefault(
                    key,
                    {"key": key, "ads": 0, "discarded": 0, "spend": 0.0, "qualified": 0, "won": 0, "revenue": 0.0},
                )
                b["ads"] += 1
                if c["status"] == "DESCARTADO":
                    b["discarded"] += 1
                b["spend"] += c["spend"]
                b["qualified"] += c["qualified_leads"]
                b["won"] += c["won_count"]
                b["revenue"] += c["cash_revenue"]
            out = []
            for b in buckets.values():
                b["spend"] = round(b["spend"], 2)
                b["revenue"] = round(b["revenue"], 2)
                b["cpl"] = _safe_div(b["spend"], b["qualified"])
                b["roas"] = _safe_div(b["revenue"], b["spend"]) or 0.0
                out.append(b)
            out.sort(key=lambda x: (x["revenue"], -x["spend"]), reverse=True)
            return out

        offers_list = [dict(r) for r in conn.execute("SELECT * FROM offers ORDER BY ltv_usd DESC").fetchall()]
        offers_by_id = {o["id"]: o for o in offers_list}
        by_offer_raw = group_by("offer_id")
        by_offer = []
        for item in by_offer_raw:
            off = offers_by_id.get(item["key"], {})
            by_offer.append(
                {
                    **item,
                    "offer_name": off.get("name", "Sin oferta"),
                    "price_usd": off.get("price_usd", 0),
                    "risk_reversal": off.get("risk_reversal", "—"),
                    "max_cpa_usd": off.get("max_cpa_usd", 120),
                }
            )

        experiments_list = [dict(r) for r in conn.execute("SELECT * FROM experiments ORDER BY id DESC").fetchall()]

        trend_rows = []
        if selected_ids:
            qmarks = ",".join("?" for _ in selected_ids)
            for row in conn.execute(
                f"""
                SELECT date,
                       ROUND(SUM(spend), 2) AS spend,
                       SUM(impressions) AS impressions,
                       SUM(clicks) AS clicks,
                       ROUND(AVG(frequency), 2) AS avg_frequency
                FROM daily_metrics
                WHERE ad_id IN ({qmarks})
                GROUP BY date
                ORDER BY date ASC
                """,
                selected_ids,
            ).fetchall():
                trend_rows.append(dict(row))

        logs = [dict(r) for r in conn.execute("SELECT * FROM operator_log ORDER BY id DESC LIMIT 25").fetchall()]
        all_ad_options = [
            {"ad_id": r["ad_id"], "name": r["name"], "status": r["status"]}
            for r in conn.execute("SELECT ad_id, name, status FROM creatives ORDER BY name ASC").fetchall()
        ]

        return {
            "filters": {"ad_id": ad_id or "", "campaign_type": campaign_type or "all"},
            "ad_options": all_ad_options,
            "kpis": {
                "total_spend": total_spend,
                "active_spend": round(total_spend - discarded_spend, 2),
                "discarded_spend": discarded_spend,
                "discarded_spend_pct": _safe_pct(discarded_spend, total_spend) or 0.0,
                "discarded_revenue": discarded_revenue,
                "qualified_leads": total_qualified,
                "demos_count": total_demos,
                "won_deals": total_won,
                "cash_revenue": total_cash_rev,
                "cash_roas": _safe_div(total_cash_rev, total_spend) or 0.0,
                "cash_cpa": _safe_div(total_spend, total_won),
                "cpl_qualified": _safe_div(total_spend, total_qualified),
                "active_ads_count": len(active_creatives),
                "discarded_ads_count": len(graveyard),
            },
            "budget_mix": budget_mix,
            "funnel": funnel_steps,
            "active_creatives": active_creatives,
            "graveyard": graveyard,
            "by_format": group_by("format"),
            "by_angle": group_by("angle"),
            "offers": offers_list,
            "by_offer": by_offer,
            "experiments": experiments_list,
            "daily_trend": trend_rows,
            "deals": [dict(d) for d in deals_rows],
            "operator_log": logs,
        }
