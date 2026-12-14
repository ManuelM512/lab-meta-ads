#!/usr/bin/env python3
"""Plan de test del infoproducto con criterios de muerte pre-registrados (M7-P1).

API publica:
    kill_criteria_info(econ, info_cfg) -> list[dict]     K1..K5 con valores ya calculados en la moneda de la oferta
    plan_for_offer(conn, offer_id, info_cfg) -> int      crea el experimento (profile='infoproducto'); sin piezas aprobadas -> ValueError
    run_stage(ctx) -> dict                               etapa ``plan_test``: crea planes y pide ``aprobar_plan_test``

    write_plan_report(conn, experiment_id, reports_dir=None, evaluation=None) -> Path | None
                                                         reportes/plan-test-<id>.html (M7-P2)

``econ`` es el dict de ``info_economics.unit_economics``; si trae ``budget_cap`` (moneda de la oferta) se usa ese tope,
si no se toma ``validate.budget_cap_usd``. El experimento queda PLANIFICADO: el gasto exige la aprobación humana.

``plan_for_offer`` acepta ``reports_dir`` opcional (palabra clave): sin él, el reporte va a la carpeta ``reportes`` junto al
archivo de la base; con una base en memoria no se escribe. Un fallo al escribir el reporte nunca rompe el plan.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from info_config import load_info_config, val  # noqa: E402
from common import esc, render_page, table, write_report  # noqa: E402
from info_economics import fx_rate  # noqa: E402

APPROVED_ASSET_STATUS = ("aprobado", "aprobada")


def _over_target(info_cfg: dict) -> tuple[float, int]:
    v = val(info_cfg, "validate.cpa_over_target_kill", {"ratio": 0.5, "from_day": 10})
    if isinstance(v, dict):
        return float(v.get("ratio", 0.5)), int(v.get("from_day", 10))
    return float(v), 10


def kill_criteria_info(econ: dict, info_cfg: dict) -> list[dict]:
    target = float(econ["target_cpa"])
    breakeven = float(econ["breakeven_cpa"])
    cap = float(econ.get("budget_cap") if econ.get("budget_cap") is not None
                else val(info_cfg, "validate.budget_cap_usd", 300))
    k1_mult = float(val(info_cfg, "validate.kill_spend_multiple", 3))
    ratio, from_day = _over_target(info_cfg)
    n_ads = int(val(info_cfg, "validate.product_kill_creatives", 3))
    min_purch = int(val(info_cfg, "validate.min_purchases_validate", 10))
    refund_max = float(val(info_cfg, "validate.refund_rate_max", 0.10))
    refund_min = int(val(info_cfg, "validate.refund_min_orders", 10))
    return [
        {"id": "K1", "scope": "anuncio", "metric": "spend", "op": ">=", "value": round(k1_mult * target, 2),
         "note": f"gasto de {k1_mult:g} veces el CPA objetivo ({target:.2f}) con 0 compras reales"},
        {"id": "K2", "scope": "anuncio", "metric": "cpa_real", "op": ">", "value": round(target * (1 + ratio), 2),
         "from_day": from_day, "note": f"desde el día {from_day}, CPA real por encima del objetivo en {ratio:.0%}"},
        {"id": "K3", "scope": "producto", "metric": "ads_killed", "op": ">=", "value": n_ads,
         "note": f"{n_ads} o más anuncios con K1 o K2"},
        {"id": "K4", "scope": "producto", "metric": "spend", "op": ">=", "value": round(cap, 2),
         "min_purchases": min_purch, "breakeven_cpa": round(breakeven, 2), "p_below": 0.5,
         "note": f"gasto en el tope con menos de {min_purch} compras y P(CPA ≤ equilibrio {breakeven:.2f}) < 0,5"},
        {"id": "K5", "scope": "producto", "metric": "refund_rate", "op": ">", "value": refund_max,
         "min_orders": refund_min, "note": f"con {refund_min} o más pedidos, reembolsos por encima de {refund_max:.0%}"},
    ]


def approved_assets(conn: sqlite3.Connection, offer_id: int) -> list[str]:
    """Códigos de piezas aprobadas: ``info_assets.status`` aprobado, o una aprobación ``aprobar_pieza`` vigente."""
    codes = []
    for r in conn.execute("SELECT id, asset_code, status FROM info_assets WHERE offer_id=? AND asset_code IS NOT NULL "
                          "ORDER BY id", (offer_id,)):
        ok = (r["status"] or "").lower() in APPROVED_ASSET_STATUS
        if not ok:
            ok = conn.execute("SELECT 1 FROM approvals WHERE subject_type='asset' AND subject_id=? AND "
                              "gate='aprobar_pieza' AND status='aprobado'", (r["id"],)).fetchone() is not None
        if ok:
            codes.append(r["asset_code"])
    return codes


def plan_for_offer(conn: sqlite3.Connection, offer_id: int, info_cfg: dict, reports_dir: Any = None) -> int:
    from info_economics import unit_economics

    offer = conn.execute("SELECT * FROM info_offers WHERE id=?", (offer_id,)).fetchone()
    if offer is None:
        raise ValueError(f"la oferta {offer_id} no existe")
    codes = approved_assets(conn, offer_id)
    if not codes:
        raise ValueError(f"la oferta {offer_id} no tiene piezas aprobadas: aprobá al menos una antes de planificar el test")
    currency = (offer["currency"] or "USD").upper()
    econ = unit_economics(float(offer["price"] or 0), float(offer["bump_price"] or 0), currency, offer["platform"] or "hotmart",
                          info_cfg, float(offer["upsell_price"] or 0))
    cap_usd = float(val(info_cfg, "validate.budget_cap_usd", 300))
    rate = fx_rate(currency, info_cfg)
    if rate is None:
        raise ValueError(f"sin tasa fx.rates.{currency}: cargar a mano (unidades locales por USD)")
    cap = round(cap_usd * rate, 2)
    econ = {**econ, "budget_cap": cap}
    criteria = kill_criteria_info(econ, info_cfg)
    daily = float(val(info_cfg, "validate.daily_budget_multiple", 2)) * econ["target_cpa"]
    plan = {"target_cpa": round(econ["target_cpa"], 2), "breakeven_cpa": round(econ["breakeven_cpa"], 2),
            "daily_budget": round(daily, 2), "asset_codes": codes,
            "min_days": int(val(info_cfg, "validate.min_days_validate", 7))}
    hypothesis = (f"La oferta {offer_id} ({offer['platform']}, {float(offer['price'] or 0):.2f} {currency}) se vende con un "
                  f"costo por compra real por debajo del equilibrio de {econ['breakeven_cpa']:.2f} {currency}")
    cur = conn.execute(
        "INSERT INTO experiments(niche_slug, hypothesis, variable, metric_primary, kill_criteria_json, budget_cap_usd,"
        " status, posterior_json, profile, funnel_type, info_offer_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (offer["niche_slug"], hypothesis, "oferta+anuncio", "cpa_real", json.dumps(criteria, ensure_ascii=False), cap,
         "PLANIFICADO", json.dumps({"currency": currency, "plan": plan}, ensure_ascii=False), "infoproducto",
         "checkout_directo", offer_id))
    conn.commit()
    exp_id = int(cur.lastrowid)
    write_plan_report(conn, exp_id, reports_dir)
    return exp_id


def plan_snapshot(row: sqlite3.Row) -> dict:
    post = json.loads(row["posterior_json"] or "{}")
    return {"kill_criteria": json.loads(row["kill_criteria_json"] or "[]"), "budget_cap": row["budget_cap_usd"],
            "currency": post.get("currency"), "asset_codes": (post.get("plan") or {}).get("asset_codes", [])}


def _sync_offer_status(conn: sqlite3.Connection, offer_id: Any, plan_approved: bool) -> None:
    """Plan aprobado -> la oferta pasa a ``en_test``; si esa aprobacion deja de valer, la oferta sale de ``en_test``
    y ``info_offer.refresh_status`` decide si queda ``lista`` o ``borrador``."""
    if offer_id is None:
        return
    row = conn.execute("SELECT status FROM info_offers WHERE id=?", (offer_id,)).fetchone()
    if row is None:
        return
    if plan_approved and row["status"] != "en_test":
        conn.execute("UPDATE info_offers SET status='en_test' WHERE id=?", (offer_id,))
        conn.commit()
    elif not plan_approved and row["status"] == "en_test":
        conn.execute("UPDATE info_offers SET status='borrador' WHERE id=?", (offer_id,))
        conn.commit()
        import info_offer
        info_offer.refresh_status(conn, int(offer_id))


def run_stage(ctx: Any) -> dict:
    import approvals

    conn = ctx.conn
    icfg = getattr(ctx, "info_cfg", None) or load_info_config()
    created, errors = [], []
    for o in conn.execute("SELECT id FROM info_offers WHERE niche_slug=? AND id NOT IN "
                          "(SELECT info_offer_id FROM experiments WHERE info_offer_id IS NOT NULL) ORDER BY id",
                          (ctx.slug,)).fetchall():
        if not approved_assets(conn, o["id"]):
            continue
        try:
            created.append(plan_for_offer(conn, o["id"], icfg, getattr(ctx, "reports_dir", None)))
        except ValueError as exc:
            errors.append(f"oferta {o['id']}: {exc}")
    exps = conn.execute("SELECT * FROM experiments WHERE niche_slug=? AND profile='infoproducto' AND status IN ('PLANIFICADO','EN_CURSO') "
                        "ORDER BY id", (ctx.slug,)).fetchall()
    awaiting, approved = [], []
    for e in exps:
        snap = plan_snapshot(e)
        aid = approvals.request(conn, ctx.slug, "experiment", int(e["id"]), "aprobar_plan_test", snap)
        ok = approvals.is_approved(conn, "experiment", int(e["id"]), "aprobar_plan_test", snap)
        (approved if ok else awaiting).append(aid)
        _sync_offer_status(conn, e["info_offer_id"], ok)
    data = {"created_experiments": created, "awaiting_approvals": awaiting, "approved_approvals": approved,
            "errors": errors}
    if awaiting:
        return {"status": "blocked", "data": data,
                "summary": f"{len(awaiting)} plan(es) de test esperan 'aprobar_plan_test': sin esa aprobación no hay gasto"}
    if errors and not exps:
        return {"status": "error", "data": data, "summary": "; ".join(errors)}
    if not exps:
        return {"status": "skipped", "data": data, "summary": "sin ofertas con piezas aprobadas ni planes pendientes"}
    return {"status": "partial" if errors else "ok", "data": data,
            "summary": f"{len(exps)} plan(es) de test aprobados" + (f"; {len(errors)} con error" if errors else "")}


# --------------------------------------------------------------------------- reporte (M7-P2)

def _money(x: Any, cur: str | None) -> str:
    try:
        return f"{float(x):.2f} {cur or ''}".strip()
    except (TypeError, ValueError):
        return "sin dato"


def plain_criteria(criteria: list[dict], cur: str | None) -> list[tuple[str, str, str]]:
    """Criterios de muerte en lenguaje llano: ``(id, alcance, frase)``. Los valores ya vienen calculados en moneda."""
    out = []
    for c in criteria:
        cid, v = c.get("id"), c.get("value")
        if cid == "K1":
            txt = f"Se apaga un anuncio que gasta {_money(v, cur)} sin ninguna compra real."
        elif cid == "K2":
            txt = (f"Desde el día {int(c.get('from_day') or 10)}, se apaga un anuncio cuyo costo por compra real supera "
                   f"{_money(v, cur)}.")
        elif cid == "K3":
            txt = f"Se mata el producto si {int(v or 0)} o más anuncios cayeron por K1 o K2."
        elif cid == "K4":
            txt = (f"Se mata el producto si el gasto llega al tope de {_money(v, cur)} con menos de "
                   f"{int(c.get('min_purchases') or 0)} compras y menos de 50 % de probabilidad de quedar bajo el equilibrio "
                   f"({_money(c.get('breakeven_cpa'), cur)}).")
        elif cid == "K5":
            txt = (f"Se mata el producto si, con {int(c.get('min_orders') or 0)} o más pedidos, los reembolsos superan "
                   f"{float(v or 0):.0%}.")
        else:
            txt = str(c.get("note") or "")
        out.append((str(cid), str(c.get("scope") or ""), txt))
    return out


def _reports_dir_for(conn: sqlite3.Connection, reports_dir: Any) -> Path | None:
    if reports_dir:
        return Path(reports_dir)
    try:
        for r in conn.execute("PRAGMA database_list"):
            if r[1] == "main" and r[2]:
                return Path(r[2]).parent / "reportes"
    except sqlite3.Error:
        pass
    return None


def write_plan_report(conn: sqlite3.Connection, experiment_id: int, reports_dir: Any = None,
                      evaluation: dict | None = None) -> Path | None:
    """``reportes/plan-test-<exp>.html``. Sin carpeta resoluble (base en memoria) o ante un error de disco devuelve None."""
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        return None
    out_dir = _reports_dir_for(conn, reports_dir)
    if out_dir is None:
        return None
    post = json.loads(row["posterior_json"] or "{}")
    plan = post.get("plan") or {}
    cur = post.get("currency")
    criteria = json.loads(row["kill_criteria_json"] or "[]")
    ev = evaluation or post.get("evaluation")
    sec1 = (f"<p>{esc(row['hypothesis'] or '')}</p>" + table(
        ["Concepto", "Valor"],
        [["Costo por compra de equilibrio", _money(plan.get("breakeven_cpa"), cur)],
         ["Costo por compra objetivo", _money(plan.get("target_cpa"), cur)],
         ["Tope de gasto del test", _money(row["budget_cap_usd"], cur)],
         ["Moneda de la oferta", cur or "sin dato"]], numeric_cols=[1]))
    sec2 = ("<p>Estos criterios quedan registrados antes de gastar. Una persona los aprueba con <code>aprobar_plan_test</code>."
            "</p>" + table(["Criterio", "Alcance", "Regla"], [list(t) for t in plain_criteria(criteria, cur)]))
    codes = plan.get("asset_codes") or []
    sec3 = ("<p>" + esc(f"Presupuesto diario sugerido por conjunto: {_money(plan.get('daily_budget'), cur)}. "
                        "Estructura: 3 a 5 anuncios por conjunto, público amplio y objetivo Compra.") + "</p>"
            f"<p>Piezas aprobadas: {esc(', '.join(codes) if codes else 'ninguna')}. "
            '<a href="upload-guide.html">Guía de carga de anuncios</a></p>')
    if ev:
        rows = [["Decisión recomendada", ev.get("decision")], ["Motivo", ev.get("reason")]]
        if ev.get("provisional"):
            rows.append(["Cifra provisoria", ev.get("provisional_note") or "hay ventas dentro del plazo de reembolso"])
        if ev.get("learning_limited"):
            rows.append(["Aprendizaje limitado", "no sacar conclusiones fuertes por anuncio"])
        if ev.get("net_orders") is not None:
            rows.append(["Pedidos netos", ev.get("net_orders")])
        if ev.get("cost_per_purchase") is not None:
            rows.append(["Costo por compra", _money(ev.get("cost_per_purchase"), cur)])
        if ev.get("p_le_breakeven") is not None:
            rows.append(["Probabilidad de estar bajo el equilibrio", f"{float(ev['p_le_breakeven']):.0%}"])
        sec4 = table(["Dato", "Valor"], rows)
    else:
        sec4 = "<p>Todavía no hay evaluación: el test no empezó o no tiene gasto registrado.</p>"
    html = render_page(f"Plan de test {experiment_id}", "Validar", "Hipótesis, criterios de muerte y presupuesto del test.",
                       [{"num": "01", "title": "Hipótesis y economía", "html": sec1},
                        {"num": "02", "title": "Criterios de muerte", "html": sec2},
                        {"num": "03", "title": "Presupuesto diario y estructura sugerida", "html": sec3},
                        {"num": "04", "title": "Última evaluación", "html": sec4}])
    try:
        return write_report(f"plan-test-{experiment_id}", html, out_dir)
    except OSError:
        return None
