#!/usr/bin/env python3
"""Scorecard de infoproducto: decide con el retorno real cobrado (M7-P1).

API publica:
    collect_metrics(conn, experiment_id, info_cfg, until=None) -> dict
    evaluate_info(conn, experiment_id, metrics, cfg, force=False) -> dict

El scorecard RECOMIENDA; el experimento queda EN_CURSO y no escribe ``learnings`` (lo hace M9 con una persona).
Decisión, en orden: SIN_DATOS, SEGUIR (pocos días), REVISAR_SEGUIMIENTO (Meta cuenta muchas más compras que las ventas
reales; las muertes quedan suspendidas), MATAR_PRODUCTO (K3/K4/K5), VALIDADO y, si nada de eso aplica, el diagnóstico por
tramo del embudo: ITERAR_CREATIVO, ITERAR_PAGINA, ITERAR_OFERTA, REVISAR_CHECKOUT o SEGUIR.

Marcas extra (M7-P2): ``provisional`` (hay ventas contadas dentro del plazo de reembolso: la cifra puede cambiar; una
validación así lo dice en el motivo) y ``learning_limited`` (menos compras por semana que ``validate.learning_events_week``).

Claves estables que lee el tablero (``board.py``). Se guardan en ``experiments.posterior_json`` al primer nivel y se repiten
dentro de ``posterior_json.evaluation``; también vienen en el dict que devuelve ``evaluate_info``:
    ``net_orders``         pedidos netos de reembolso (int; igual a ``metrics_json.orders``)
    ``cost_per_purchase``  gasto / pedidos netos en la moneda del anuncio (float con 2 decimales; None sin pedidos)
    ``p_le_breakeven``     probabilidad de que el costo por compra real esté por debajo del equilibrio (0 a 1)
También quedan ``provisional`` y ``learning_limited`` en ``posterior_json`` y en ``metrics_json``.
``cfg`` puede ser la configuracion de infoproducto o cualquier otra (validation_scorecard pasa la B2B): sin seccion
``validate`` se carga ``infoproduct.config.json``.
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
import datetime as dt
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import now_iso  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

REFUND_STATUSES = ("reembolsada", "contracargo")


def _icfg(cfg: dict | None) -> dict:
    return cfg if isinstance(cfg, dict) and "validate" in cfg else load_info_config()


def _load(raw: Any) -> dict:
    try:
        v = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _day(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def _parse_dt(s: Any) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _money(x: Any, cur: str | None) -> str:
    try:
        return f"{float(x):.2f} {cur or ''}".strip()
    except (TypeError, ValueError):
        return "sin dato"


def _qmarks(n: int) -> str:
    return ",".join("?" * n)


def collect_metrics(conn: sqlite3.Connection, experiment_id: int, info_cfg: dict, until: str | None = None) -> dict:
    """Totales desde ``ad_daily_metrics`` (anuncios cuyo asset_code es de la oferta) y ``sales``.

    ``per_ad`` va por pieza (asset_code): suma los anuncios que comparten codigo y sus ventas por ``utm_content``.
    ``orders`` = aprobadas netas de reembolso; ``refunds`` = reembolsadas o con contracargo (rol principal);
    ``orders_placed`` = orders + refunds. ``days`` = días corridos desde el primer gasto hasta el último dato.
    ``provisional_orders`` = pedidos netos aún dentro de los ``guarantee_days`` de la oferta (todavía se pueden devolver);
    la referencia de "ahora" es el fin de ``until`` o la hora actual.
    """
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    offer_id = row["info_offer_id"]
    codes = [r[0] for r in conn.execute("SELECT asset_code FROM info_assets WHERE offer_id=? AND asset_code IS NOT NULL",
                                        (offer_id,))] if offer_id is not None else []
    ads_by_code: dict[str, list[str]] = {c: [] for c in codes}
    if codes:
        for r in conn.execute(f"SELECT ad_id, asset_code FROM ad_entities WHERE asset_code IN ({_qmarks(len(codes))})", codes):
            ads_by_code[r["asset_code"]].append(r["ad_id"])
    fields = ("spend", "impressions", "link_clicks", "landing_page_views", "initiate_checkouts", "purchases")
    per_ad: dict[str, dict] = {}
    tot = {k: 0.0 for k in fields}
    dates: list[date] = []
    currencies: set[str] = set()
    for code, ad_ids in ads_by_code.items():
        if not ad_ids:
            continue
        sql = f"SELECT * FROM ad_daily_metrics WHERE ad_id IN ({_qmarks(len(ad_ids))})"
        args: list[Any] = list(ad_ids)
        if until:
            sql += " AND date<=?"
            args.append(until[:10])
        entry = {"asset_code": code, "ad_ids": ad_ids, **{k: 0.0 for k in fields}}
        for r in conn.execute(sql, args):
            for k in fields:
                entry[k] += float(r[k] or 0)
            if r["currency"]:
                currencies.add(r["currency"])
            d = _day(r["date"])
            if d and float(r["spend"] or 0) > 0:
                dates.append(d)
        for k in fields:
            tot[k] += entry[k]
        entry["meta_purchases"] = entry.pop("purchases")
        per_ad[code] = entry
    sale_sql = "SELECT * FROM sales WHERE offer_id=?"
    sale_args: list[Any] = [offer_id]
    if until:
        sale_sql += " AND substr(COALESCE(approved_at,''),1,10)<=?"
        sale_args.append(until[:10])
    orders = refunds = bump_orders = unattributed = provisional_orders = 0
    guar = None
    if offer_id is not None:
        g = conn.execute("SELECT guarantee_days FROM info_offers WHERE id=?", (offer_id,)).fetchone()
        guar = int(g[0]) if g and g[0] else None
    now_dt = (_parse_dt(until[:10] + "T23:59:59") if until else None) or dt.datetime.now(dt.timezone.utc)
    gross = fees = 0.0
    for s in conn.execute(sale_sql, sale_args) if offer_id is not None else []:
        approved = s["status"] == "aprobada"
        if s["role"] == "principal":
            if approved:
                orders += 1
                start = _parse_dt(s["approved_at"])
                if guar and start is not None and start + dt.timedelta(days=guar) > now_dt:
                    provisional_orders += 1
                if s["utm_content"] in per_ad:
                    per_ad[s["utm_content"]]["purchases_real"] = per_ad[s["utm_content"]].get("purchases_real", 0) + 1
                else:
                    unattributed += 1
            elif s["status"] in REFUND_STATUSES:
                refunds += 1
        elif s["role"] == "bump" and approved:
            bump_orders += 1
        if approved:
            gross += float(s["gross"] or 0)
            fees += float(s["fee"] or 0)
    for e in per_ad.values():
        e.setdefault("purchases_real", 0)
    placed = orders + refunds
    days = 0
    if dates:
        days = (max(dates) - min(dates)).days + 1
    net = round(gross - fees, 2)  # solo si no hay ventas con las que contrastar; el neto real sale de sales_core.summary
    if offer_id is not None:
        import sales_core  # una sola cuenta del ingreso neto (incluye la comisión que la plataforma retiene al reembolsar)
        by_cur = sales_core.summary(conn, info_cfg, offer_id=offer_id, until=(until[:10] + "T23:59:59") if until else None)
        og = conn.execute("SELECT currency FROM info_offers WHERE id=?", (offer_id,)).fetchone()
        cur = og[0] if og and og[0] in by_cur else (next(iter(by_cur)) if len(by_cur) == 1 else None)
        if cur in by_cur:
            net = round(by_cur[cur]["net"], 2)
    return {
        "spend": round(tot["spend"], 2), "impressions": int(tot["impressions"]), "link_clicks": int(tot["link_clicks"]),
        "landing_page_views": int(tot["landing_page_views"]), "initiate_checkouts": int(tot["initiate_checkouts"]),
        "meta_purchases": int(tot["purchases"]), "orders": orders, "orders_placed": placed, "refunds": refunds,
        "refund_rate": round(refunds / placed, 4) if placed else 0.0, "bump_orders": bump_orders,
        "gross": round(gross, 2), "net": net, "days": days, "per_ad": per_ad,
        "unattributed_orders": unattributed, "currencies": sorted(currencies),
        "guarantee_days": guar, "provisional_orders": provisional_orders, "provisional": provisional_orders > 0,
        "first_spend_date": min(dates).isoformat() if dates else None,
        "last_spend_date": max(dates).isoformat() if dates else None,
    }


def _num(m: dict, k: str) -> float:
    try:
        return float(m.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def _finite(x: float) -> float | None:
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), 4)


def _crit(criteria: list[dict], cid: str) -> dict | None:
    return next((c for c in criteria if c.get("id") == cid), None)


def evaluate_info(conn: sqlite3.Connection, experiment_id: int, metrics: dict | None, cfg: dict, force: bool = False,
                  reports_dir: Any = None) -> dict:
    from info_stats import cpa_posterior

    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    if row["status"] in ("CERRADO", "VALIDADO", "MATADO") and not force:  # los dos ultimos los escribe decide.record
        raise ValueError(f"el experimento {experiment_id} está {row['status']} ({row['decision']}): usar force=True para reabrirlo")
    icfg = _icfg(cfg)
    warnings: list[str] = []
    post = _load(row["posterior_json"])
    plan = post.get("plan") or {}
    m = dict(metrics) if metrics else collect_metrics(conn, experiment_id, icfg)
    if metrics:
        warnings.append("métricas manuales: se usó el JSON informado en lugar de la base")
    breakeven = plan.get("breakeven_cpa", m.get("breakeven_cpa"))
    target = plan.get("target_cpa", m.get("target_cpa"))
    if breakeven is None or target is None:
        raise ValueError(f"info_scorecard: el experimento {experiment_id} no tiene plan (breakeven_cpa/target_cpa): crearlo con plan_for_offer")
    breakeven, target = float(breakeven), float(target)
    criteria = _load_list(row["kill_criteria_json"])
    spend, orders = _num(m, "spend"), int(_num(m, "orders"))
    days = int(_num(m, "days"))
    refunds = int(_num(m, "refunds"))
    placed = int(_num(m, "orders_placed")) or orders + refunds
    refund_rate = _num(m, "refund_rate") if m.get("refund_rate") is not None else (refunds / placed if placed else 0.0)
    cap = float(row["budget_cap_usd"] or 0)
    if breakeven <= 0:
        warnings.append("el equilibrio es ≤ 0: con esta oferta ningún costo por compra es rentable")
    cur = post.get("currency")
    if cur and m.get("currencies") and any(c != cur for c in m["currencies"]):
        warnings.append(f"las métricas del anuncio están en {m['currencies']} y el plan en {cur}: revisar la conversión")

    k1, k2, k3 = _crit(criteria, "K1"), _crit(criteria, "K2"), _crit(criteria, "K3")
    k4, k5 = _crit(criteria, "K4"), _crit(criteria, "K5")
    k1_val = float(k1["value"]) if k1 else float(val(icfg, "validate.kill_spend_multiple", 3)) * target
    ratio, from_day = 0.5, 10
    v = val(icfg, "validate.cpa_over_target_kill", {})
    if isinstance(v, dict):
        ratio, from_day = float(v.get("ratio", ratio)), int(v.get("from_day", from_day))
    k2_val = float(k2["value"]) if k2 else target * (1 + ratio)
    k2_day = int(k2.get("from_day", from_day)) if k2 else from_day
    min_ads = int(k3["value"]) if k3 else int(val(icfg, "validate.product_kill_creatives", 3))
    min_purch = int(k4.get("min_purchases", 0) or 0) if k4 else 0
    min_purch = min_purch or int(val(icfg, "validate.min_purchases_validate", 10))
    refund_max = float(k5["value"]) if k5 else float(val(icfg, "validate.refund_rate_max", 0.10))
    refund_min = int(k5.get("min_orders", 0) or 0) if k5 else 0
    refund_min = refund_min or int(val(icfg, "validate.refund_min_orders", 10))
    if k4 and k4.get("value") is not None:
        cap = float(k4["value"])

    ads_to_kill: list[dict] = []
    for code, a in (m.get("per_ad") or {}).items():
        a_spend, a_real = _num(a, "spend"), int(_num(a, "purchases_real"))
        if a_real == 0 and a_spend >= k1_val:
            ads_to_kill.append({"asset_code": code, "rule": "K1", "spend": round(a_spend, 2), "purchases_real": 0,
                                "reason": f"gasto {_money(a_spend, cur)} ≥ {_money(k1_val, cur)} sin compras reales"})
        elif a_real > 0 and days >= k2_day and a_spend / a_real > k2_val:
            ads_to_kill.append({"asset_code": code, "rule": "K2", "spend": round(a_spend, 2), "purchases_real": a_real,
                                "cpa": round(a_spend / a_real, 2),
                                "reason": f"costo por compra {_money(a_spend / a_real, cur)} > {_money(k2_val, cur)} desde el día {k2_day}"})
    post_cpa = cpa_posterior(orders, spend)
    p_be, p_tg = post_cpa["p_le"](breakeven), post_cpa["p_le"](target)
    posterior = {"point": _finite(post_cpa["point"]) if post_cpa["point"] is not None else None,
                 "ci90": [_finite(x) for x in post_cpa["ci90"]], "p_le_breakeven": round(p_be, 4),
                 "p_le_target": round(p_tg, 4)}

    fired: list[dict] = []
    if len(ads_to_kill) >= min_ads:
        fired.append({"id": "K3", "reason": f"{len(ads_to_kill)} anuncios con K1 o K2 (límite {min_ads})"})
    if cap > 0 and spend >= cap and orders < min_purch and p_be < 0.5:
        fired.append({"id": "K4", "reason": f"gasto {_money(spend, cur)} en el tope {_money(cap, cur)} con {orders} compras y "
                                            f"P(costo por compra ≤ equilibrio) = {p_be:.2f}"})
    if placed >= refund_min and refund_rate > refund_max:
        fired.append({"id": "K5", "reason": f"reembolsos {refund_rate:.0%} sobre {placed} pedidos (máximo {refund_max:.0%})"})

    pass_prob = float(val(icfg, "validate.pass_prob", 0.8))
    min_dec = int(val(icfg, "validate.min_days_decide", 5))
    min_val = int(val(icfg, "validate.min_days_validate", 7))
    meta_p = int(_num(m, "meta_purchases"))
    alert = float(val(icfg, "audit.meta_vs_real_alert", 1.4))
    tracking_bad = (orders == 0 and meta_p >= 3) or (orders > 0 and meta_p / orders > alert)
    provisional = bool(m.get("provisional")) or int(_num(m, "provisional_orders")) > 0
    prov_n = int(_num(m, "provisional_orders"))
    guar = m.get("guarantee_days")
    prov_note = (f"{prov_n} venta(s) contada(s) todavía están dentro de la garantía de {guar} días: pueden devolverse"
                 if provisional and prov_n and guar else
                 "hay ventas contadas dentro del plazo de reembolso: pueden devolverse" if provisional else "")
    weeks = max(days, 1) / 7.0
    per_week = round(meta_p / weeks, 2)
    learning_limited = spend > 0 and per_week < float(val(icfg, "validate.learning_events_week", 50))
    funnel = _funnel(m, orders)
    cur_txt = cur or ""
    if spend <= 0:
        decision, why = "SIN_DATOS", "no hay gasto registrado: todavía no se puede evaluar"
    elif days < min_dec:
        decision = "SEGUIR"
        why = f"{days} día(s) de datos, mínimo {min_dec} para decidir; los anuncios con K1 se listan igual"
    elif tracking_bad:
        decision = "REVISAR_SEGUIMIENTO"
        why = (f"Meta cuenta {meta_p} compra(s) y las ventas reales son {orders} (alerta si supera {alert:g} veces): "
               "revisar el pixel, la API de conversiones y las etiquetas utm antes de matar nada; las muertes quedan suspendidas")
    elif fired:
        decision, why = "MATAR_PRODUCTO", "; ".join(f"{f['id']}: {f['reason']}" for f in fired)
    elif orders >= min_purch and days >= min_val and p_be >= pass_prob:
        decision = "VALIDADO"
        why = (f"{orders} compras reales en {days} días; P(costo por compra ≤ equilibrio {_money(breakeven, cur_txt)}) = {p_be:.2f} "
               f"≥ {pass_prob:g}; costo por compra {_money(posterior['point'], cur_txt)}, "
               f"IC90 {posterior['ci90'][0]:.2f}-{posterior['ci90'][1]:.2f}")
        if provisional:
            why += f". Validación provisoria: {prov_note}"
    else:
        decision = "SEGUIR"
        faltan = []
        if orders < min_purch:
            faltan.append(f"compras {orders}/{min_purch}")
        if days < min_val:
            faltan.append(f"días {days}/{min_val}")
        if p_be < pass_prob:
            faltan.append(f"P(costo por compra ≤ equilibrio) {p_be:.2f}/{pass_prob:g}")
        why = "falta evidencia: " + ", ".join(faltan)
        diag = _diagnose(funnel, m, orders, min_purch, icfg)
        if diag:
            decision, dwhy = diag
            why = f"{dwhy}. {why}"
    if provisional and decision != "VALIDADO" and decision != "SIN_DATOS":
        why += f". Cifra provisoria: {prov_note}"
    if learning_limited and decision != "SIN_DATOS":
        why += ". Aprendizaje limitado: no sacar conclusiones fuertes por anuncio"
    cpp = round(spend / orders, 2) if orders > 0 else None

    result = {
        "experiment_id": experiment_id, "niche_slug": row["niche_slug"], "decision": decision, "reason": why,
        "status": "EN_CURSO", "profile": "infoproducto", "funnel_type": row["funnel_type"] or "checkout_directo",
        "breakeven_cpa": breakeven, "target_cpa": target, "posterior": posterior, "ads_to_kill": ads_to_kill,
        "kills_suspended": decision == "REVISAR_SEGUIMIENTO",
        "fired_criteria": fired, "kill_criteria": criteria, "metrics": m, "warnings": warnings,
        "net_orders": orders, "cost_per_purchase": cpp, "p_le_breakeven": round(p_be, 4),
        "provisional": provisional, "provisional_note": prov_note, "learning_limited": learning_limited,
        "purchases_per_week": per_week, "funnel": funnel, "currency": cur,
        "next_action": "Una persona decide el cierre (el scorecard solo recomienda).",
    }
    stable = {"net_orders": orders, "cost_per_purchase": cpp, "p_le_breakeven": round(p_be, 4),
              "provisional": provisional, "learning_limited": learning_limited}
    m_store = {**m, "provisional": provisional, "learning_limited": learning_limited}
    post_new = {**post, **stable,
                "evaluation": {**posterior, **stable, "decision": decision, "reason": why, "evaluated_at": now_iso(),
                               "ads_to_kill": ads_to_kill, "fired": fired, "provisional_note": prov_note,
                               "funnel": funnel}}
    if force:
        post_new["reopened_at"] = now_iso()
    # el estado ITERANDO lo puso una persona (decide.record): se actualizan métricas y recomendación, no el estado
    keep = row["status"] == "ITERANDO" and not force
    if keep:
        result["status"] = "ITERANDO"
    conn.execute("UPDATE experiments SET metrics_json=?, posterior_json=?, decision=?, "
                 "status=CASE WHEN ? THEN status ELSE 'EN_CURSO' END, "
                 "started_at=COALESCE(started_at, ?), ended_at=NULL WHERE id=?",
                 (json.dumps(m_store, ensure_ascii=False), json.dumps(post_new, ensure_ascii=False), decision, int(keep),
                  now_iso(), experiment_id))
    conn.commit()
    try:
        import info_test_plan

        info_test_plan.write_plan_report(conn, experiment_id, reports_dir, post_new["evaluation"])
    except Exception as exc:  # el reporte nunca rompe la evaluación, pero se declara
        result["warnings"].append(f"no se pudo escribir el reporte del plan: {exc}")
    return result


def _funnel(m: dict, orders: int) -> dict:
    imp, clk = _num(m, "impressions"), _num(m, "link_clicks")
    lpv, ic = _num(m, "landing_page_views"), _num(m, "initiate_checkouts")
    return {"ctr_link_pct": round(clk / imp * 100, 3) if imp else None,
            "lpv_rate": round(lpv / clk, 4) if clk else None,
            "ic_rate": round(ic / lpv, 4) if lpv else None,
            "checkout_rate": round(orders / ic, 4) if ic else None}


def _diagnose(f: dict, m: dict, orders: int, min_purch: int, icfg: dict) -> tuple[str, str] | None:
    """Primer tramo del embudo por debajo de su umbral (``audit``). None si el embudo se ve sano."""
    min_imp = float(val(icfg, "audit.min_impressions_ctr", 2000))
    ctr_min = float(val(icfg, "audit.ctr_link_min_pct", 1.0))
    lpv_min = float(val(icfg, "audit.lpv_rate_min", 0.7))
    ic_min = float(val(icfg, "audit.ic_rate_min", 0.05))
    co_min = float(val(icfg, "audit.checkout_rate_min", 0.2))
    if f["ctr_link_pct"] is not None and _num(m, "impressions") >= min_imp and f["ctr_link_pct"] < ctr_min:
        return "ITERAR_CREATIVO", f"CTR de enlace {f['ctr_link_pct']:.2f} % por debajo de {ctr_min:g} %: el anuncio no atrae clics"
    if f["lpv_rate"] is not None and f["lpv_rate"] < lpv_min:
        return "ITERAR_PAGINA", (f"solo {f['lpv_rate']:.0%} de los clics llega a ver la página (mínimo {lpv_min:.0%}): "
                                 "revisar velocidad y carga de la página")
    if f["ic_rate"] is not None and f["ic_rate"] < ic_min:
        return "ITERAR_OFERTA", (f"solo {f['ic_rate']:.1%} de quienes ven la página inicia el pago (mínimo {ic_min:.0%}): "
                                 "revisar la oferta y la página de ventas")
    ic = _num(m, "initiate_checkouts")
    if f["checkout_rate"] is not None and ic >= min_purch and f["checkout_rate"] < co_min:
        return "REVISAR_CHECKOUT", (f"inicios de pago sanos pero solo {f['checkout_rate']:.0%} termina comprando "
                                    f"(mínimo {co_min:.0%}): revisar el checkout, los medios de pago y los errores")
    return None


def _load_list(raw: Any) -> list[dict]:
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [c for c in v if isinstance(c, dict)] if isinstance(v, list) else []
