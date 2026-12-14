#!/usr/bin/env python3
"""Tablero de decisión estático (M9-P1): ``reportes/tablero.html`` generado desde la base.

    collect(conn, info_cfg, niche_slug=None, reports_dir=None) -> dict
    render(data, token=None) -> str
    write_board(conn, info_cfg, reports_dir, niche_slug=None) -> Path
    run_stage(ctx) -> dict

Sin ``token`` no hay botones: cada ítem muestra el comando exacto de ``decide.py`` / ``approvals.py``.
Solo lee tablas; las cifras de ventas salen siempre de ``sales_core.summary`` (por moneda); si no se puede importar, el tablero lo declara.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hmac
import json
import secrets
import sqlite3
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO_ROOT, Raw, esc, kpi_band, note_box, now_iso, render_page, table, write_report  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

GATE_LABEL = {"elegir_traslado": "Elegir traslado", "firmar_producto": "Firmar producto",
              "aprobar_promesa": "Aprobar promesa", "aprobar_pieza": "Aprobar pieza",
              "aprobar_plan_test": "Aprobar plan de test"}
_ACTION_ORDER = {"apagar": 0, "iterar_creativo": 1, "escalar": 2, "mantener": 3}
_STAGES = ("detectado", "traslado", "producto", "oferta", "experimento")
ALERT_LABEL = {"auditoria_vieja": "auditoría vieja", "cuenta_inactiva": "cuenta inactiva", "ventas_huerfanas": "ventas huérfanas",
               "gasto_sin_plan": "gasto sin plan", "aprobaciones_simuladas": "aprobaciones simuladas",
               "decision_distinta_de_la_recomendada": "decisión distinta de la recomendada"}
_RUNNING = ("EN_CURSO", "ITERANDO")
_DECIDED = ("VALIDADO", "MATADO", "CERRADO")
# estado que una persona deja cuando sigue la recomendación del scorecard
_STATUS_FOR_REC = {"VALIDADO": "VALIDADO", "MATAR_PRODUCTO": "MATADO"}


# --------------------------------------------------------------------------- lectura

def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    except sqlite3.Error:
        return []


def _json(raw: Any) -> dict:
    try:
        v = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def _num(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _sales_totals(conn: sqlite3.Connection, info_cfg: dict, offer_id: int) -> tuple[dict, str]:
    """Cifras de ventas de una oferta POR MONEDA, solo desde ``sales_core.summary`` (unica cuenta de ingresos).

    Devuelve ``({moneda: resumen}, error)``; si sales_core no se puede importar o falla, ``({}, motivo)`` y el tablero
    lo muestra: nunca calcula por su cuenta."""
    try:  # import perezoso: sales_core lo construye otro paquete
        import sales_core  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return {}, f"sales_core no disponible ({type(exc).__name__}: {exc})"
    try:
        s = sales_core.summary(conn, info_cfg, offer_id=offer_id)
    except Exception as exc:  # noqa: BLE001
        return {}, f"sales_core.summary falló ({type(exc).__name__}: {exc})"
    if not isinstance(s, dict):
        return {}, "sales_core.summary devolvió un formato inesperado"
    return {str(cur): v for cur, v in s.items() if isinstance(v, dict)}, ""


def _scorecard(e: dict) -> dict:
    """Cifras del scorecard TAL COMO las dejó ``info_scorecard.evaluate_info`` en el experimento (sin recalcular).

    ``metrics_json`` trae pedidos netos, gasto y reembolsos; ``posterior_json.evaluation`` trae el costo por compra
    (``point``), la probabilidad de estar bajo el equilibrio y la recomendación. Sin evaluación guardada, ``evaluated``
    es False y los números quedan en None (el tablero dice "sin evaluar", no los inventa)."""
    m, post = _json(e.get("metrics_json")), _json(e.get("posterior_json"))
    ev = post.get("evaluation") if isinstance(post.get("evaluation"), dict) else {}
    plan = post.get("plan") if isinstance(post.get("plan"), dict) else {}
    evaluated = "orders" in m and bool(ev)
    return {
        "evaluated": evaluated, "plan": plan, "metrics": m,
        "orders": int(m["orders"]) if evaluated and m.get("orders") is not None else None,
        "orders_placed": int(m["orders_placed"]) if evaluated and m.get("orders_placed") is not None else None,
        "refund_orders": int(m.get("refunds") or 0) if evaluated else None,
        "spend": _num(m.get("spend")) if evaluated else None,
        "cpa": _num(ev.get("cost_per_purchase") if ev.get("cost_per_purchase") is not None else ev.get("point")) if evaluated else None,
        "p_le_breakeven": _num(ev.get("p_le_breakeven")) if evaluated else None,
        "reason": ev.get("reason") or "", "evaluated_at": ev.get("evaluated_at") or "",
    }


def _decision_of(conn: sqlite3.Connection, experiment_id: int) -> dict | None:
    rows = _rows(conn, "SELECT decision, decided_by, decided_at, why, simulated FROM decisions "
                       "WHERE subject_type='experiment' AND subject_id=? ORDER BY id DESC LIMIT 1", (experiment_id,))
    return rows[0] if rows else None


def _mismatch(status: str, recommended: str) -> bool:
    """True si una persona cerró el experimento (VALIDADO/MATADO) y el scorecard recomendaba otra cosa."""
    if status not in ("VALIDADO", "MATADO"):
        return False
    return bool(recommended) and _STATUS_FOR_REC.get(recommended) != status


def _tests(conn: sqlite3.Connection, info_cfg: dict, niche: str | None) -> list[dict]:
    sql = ("SELECT e.*, o.currency AS offer_currency, o.guarantee_days, o.product_id, p.name AS product_name "
           "FROM experiments e JOIN info_offers o ON o.id=e.info_offer_id LEFT JOIN info_products p ON p.id=o.product_id "
           "WHERE e.info_offer_id IS NOT NULL")
    args: tuple = ()
    if niche:
        sql += " AND e.niche_slug=?"
        args = (niche,)
    out = []
    today = dt.datetime.now(dt.timezone.utc)
    for e in _rows(conn, sql + " ORDER BY e.id", args):
        oid = int(e["info_offer_id"])
        sc = _scorecard(e)
        m, plan = sc["metrics"], sc["plan"]
        sp = _rows(conn, """SELECT COALESCE(SUM(d.spend),0) AS spend, MAX(d.currency) AS currency
                FROM ad_daily_metrics d JOIN ad_entities a ON a.ad_id=d.ad_id
                WHERE a.asset_code IN (SELECT asset_code FROM info_assets WHERE offer_id=?)""", (oid,))
        spend = float(sp[0]["spend"]) if sp else 0.0
        if not spend:
            spend = _num(m.get("spend")) or 0.0
        sales_cur = e.get("offer_currency") or ""
        spend_cur = (sp[0]["currency"] if sp and sp[0]["currency"] else "") or sales_cur
        by_cur, sales_error = _sales_totals(conn, info_cfg, oid)
        tot = by_cur.get(spend_cur) or by_cur.get(sales_cur) or {}
        sim = _rows(conn, "SELECT COUNT(*) AS n FROM sales WHERE offer_id=? AND COALESCE(simulated,0)=1", (oid,))
        provisional = bool(m.get("provisional"))
        gd = e.get("guarantee_days")
        if gd:
            for r in _rows(conn, "SELECT approved_at FROM sales WHERE offer_id=? AND status='aprobada'", (oid,)):
                try:
                    t = dt.datetime.fromisoformat(str(r["approved_at"]).replace("Z", "+00:00"))
                    if t.tzinfo is None:
                        t = t.replace(tzinfo=dt.timezone.utc)
                    if (today - t).days < int(gd):
                        provisional = True
                except (TypeError, ValueError):
                    continue
        status = e.get("status") or ""
        recommended = e.get("decision") or ""
        dec = _decision_of(conn, int(e["id"])) if status in _DECIDED else None
        out.append({
            "experiment_id": e["id"], "niche_slug": e["niche_slug"], "product": e.get("product_name") or "",
            "offer_id": oid, "offer_currency": sales_cur, "status": status, "spend": round(spend, 2), "spend_currency": spend_cur,
            "sales": by_cur, "sales_error": sales_error,
            "net": float(tot.get("net") or 0), "net_currency": spend_cur if spend_cur in by_cur else sales_cur,
            # pedidos netos, costo por compra y probabilidad: los da info_scorecard, no se recalculan aquí
            "evaluated": sc["evaluated"], "orders": sc["orders"], "orders_placed": sc["orders_placed"],
            "refund_orders": sc["refund_orders"], "cpa_real": sc["cpa"], "evaluated_at": sc["evaluated_at"],
            "scorecard_reason": sc["reason"],
            # brutos y reembolsos: sales_core.summary
            "orders_gross": int(tot.get("orders") or 0), "refunds": float(tot.get("refunds") or 0),
            "chargebacks": float(tot.get("chargebacks") or 0),
            "target_cpa": _num(plan.get("target_cpa", m.get("target_cpa"))),
            "breakeven_cpa": _num(plan.get("breakeven_cpa", m.get("breakeven_cpa"))),
            "p_le_breakeven": sc["p_le_breakeven"],
            "recommended": recommended, "decided": status in _DECIDED, "decision": dec,
            "mismatch": _mismatch(status, recommended),
            "provisional": provisional, "simulated": bool(sim and sim[0]["n"]),
        })
    return out


def _pipeline(conn: sqlite3.Connection, niche: str | None) -> list[dict]:
    where, args = (" WHERE niche_slug=?", (niche,)) if niche else ("", ())
    slugs = {r["slug"]: r["name"] for r in _rows(conn, "SELECT slug, name FROM niches" + (" WHERE slug=?" if niche else ""), args)}
    for t in ("info_detected", "info_products", "info_offers", "experiments"):
        for r in _rows(conn, f"SELECT DISTINCT niche_slug AS s FROM {t}{where}", args):
            if r["s"]:
                slugs.setdefault(r["s"], r["s"])
    out = []
    for slug, name in sorted(slugs.items()):
        det = _rows(conn, "SELECT COUNT(*) AS n FROM info_detected WHERE niche_slug=?", (slug,))[0]["n"]
        trf = _rows(conn, """SELECT COUNT(*) AS n FROM info_transfers t JOIN info_detected d ON d.id=t.detected_id
                 WHERE d.niche_slug=? OR t.dest_niche_slug=?""", (slug, slug))[0]["n"]
        prods = []
        for p in _rows(conn, "SELECT * FROM info_products WHERE niche_slug=? ORDER BY id", (slug,)):
            offers = _rows(conn, "SELECT id, platform, currency, price, status FROM info_offers WHERE product_id=?", (p["id"],))
            exps = _rows(conn, """SELECT e.id, e.status FROM experiments e JOIN info_offers o ON o.id=e.info_offer_id
                    WHERE o.product_id=?""", (p["id"],))
            stage = "experimento" if exps else "oferta" if offers else "producto"
            prods.append({"id": p["id"], "name": p["name"] or "", "format": p["format"] or "", "lifecycle": p["lifecycle"] or "",
                          "stage": stage, "offers": offers, "experiments": exps})
        best = "detectado"
        if trf:
            best = "traslado"
        for p in prods:
            if _STAGES.index(p["stage"]) > _STAGES.index(best):
                best = p["stage"]
        if det or trf or prods:
            out.append({"slug": slug, "name": name or slug, "detected": det, "transfers": trf, "products": prods,
                        "stage": best})
    return out


_REPORT_BY_GATE = {"firmar_producto": "control-{id}", "aprobar_promesa": "kit-{id}", "aprobar_pieza": "kit-{id}",
                   "aprobar_plan_test": "plan-test-{id}"}


def collect(conn: sqlite3.Connection, info_cfg: dict, niche_slug: str | None = None,
            reports_dir: str | Path | None = None) -> dict:
    stale_days = int(val(info_cfg, "board.stale_days", 3))
    today = dt.date.today()
    n_arg: tuple = (niche_slug,) if niche_slug else ()
    n_and = " AND niche_slug=?" if niche_slug else ""

    groups: dict[str, list[dict]] = {}
    for a in _rows(conn, "SELECT * FROM approvals WHERE status='pendiente'" + n_and + " ORDER BY id", n_arg):
        tpl = _REPORT_BY_GATE.get(a["gate"])
        report = tpl.format(id=a["subject_id"]) + ".html" if tpl else None
        if report and reports_dir is not None and not (Path(reports_dir) / report).exists():
            report = None
        a["report"] = report
        groups.setdefault(a["gate"], []).append(a)

    recs = _rows(conn, "SELECT * FROM ad_recommendations WHERE status='pendiente' ORDER BY id")
    recs.sort(key=lambda r: (_ACTION_ORDER.get(r.get("action"), 9), r["id"]))
    for r in recs:
        ent = _rows(conn, "SELECT name, asset_code FROM ad_entities WHERE ad_id=?", (r.get("ad_id"),))
        r["ad_name"] = (ent[0]["name"] if ent else "") or ""
        r["asset_code"] = (ent[0]["asset_code"] if ent else "") or ""

    tests = _tests(conn, info_cfg, niche_slug)

    alerts: list[dict] = []
    seen = _rows(conn, "SELECT MAX(run_date) AS d FROM ad_recommendations")[0]["d"]
    seen2 = _rows(conn, "SELECT MAX(SUBSTR(COALESCE(fetched_at, date),1,10)) AS d FROM ad_daily_metrics")[0]["d"]
    last = max((x for x in (seen, seen2) if x), default=None)
    running = [t for t in tests if t["status"] in _RUNNING]
    if last:
        try:
            age = (today - dt.date.fromisoformat(str(last)[:10])).days
            if age > stale_days:
                alerts.append({"kind": "auditoria_vieja", "tone": "warn",
                               "text": f"La última auditoría es de hace {age} días (límite {stale_days}): {last}."})
        except ValueError:
            pass
    elif running:
        alerts.append({"kind": "auditoria_vieja", "tone": "warn", "text": "Hay tests en curso y la auditoría nunca corrió."})
    for acc in _rows(conn, "SELECT * FROM ad_accounts"):
        if str(acc.get("account_status")) not in ("1", "ACTIVE", "None", ""):
            alerts.append({"kind": "cuenta_inactiva", "tone": "warn",
                           "text": f"Cuenta {acc['account_id']} inactiva (estado {acc.get('account_status')}, "
                                   f"motivo {acc.get('disable_reason') or 'sin dato'})."})
    orphans = _rows(conn, "SELECT COUNT(*) AS n FROM sales WHERE offer_id IS NULL")[0]["n"]
    if orphans:
        alerts.append({"kind": "ventas_huerfanas", "tone": "warn",
                       "text": f"{orphans} venta(s) sin oferta asociada: mapear el producto de la plataforma."})
    for t in tests:
        if t["spend"] > 0 and not _rows(conn, "SELECT 1 FROM approvals WHERE subject_type='experiment' AND subject_id=? "
                                        "AND gate='aprobar_plan_test' AND status='aprobado'", (t["experiment_id"],)):
            alerts.append({"kind": "gasto_sin_plan", "tone": "warn",
                           "text": f"Experimento {t['experiment_id']}: hay gasto ({_money(t['spend'], t['spend_currency'])}) "
                                   "sin plan de test aprobado."})
    for t in tests:
        if t["mismatch"]:
            d = t["decision"] or {}
            alerts.append({"kind": "decision_distinta_de_la_recomendada", "tone": "warn",
                           "text": f"Experimento {t['experiment_id']}: la persona dejó el estado {t['status']}"
                                   + (f" ({d.get('decision')}, {d.get('decided_by')}, {str(d.get('decided_at') or '')[:10]})"
                                      if d else "")
                                   + f" pero el scorecard recomendaba {t['recommended']}."})
    sim_rows = _rows(conn, "SELECT status, COUNT(*) AS n FROM approvals WHERE status IN ('aprobado','rechazado') "
                     "AND COALESCE(simulated,0)=1" + n_and + " GROUP BY status", n_arg)
    sim_by = {r["status"]: int(r["n"]) for r in sim_rows}
    sim_appr = sum(sim_by.values())
    if sim_appr:
        alerts.append({"kind": "aprobaciones_simuladas", "tone": "warn",
                       "text": f"{sim_appr} decisión(es) de aprobación SIMULADA(S) ({sim_by.get('aprobado', 0)} aprobada(s) y "
                               f"{sim_by.get('rechazado', 0)} rechazada(s)): el kit no cuenta como revisado por una persona."})

    decisions = _rows(conn, "SELECT * FROM decisions" + (" WHERE niche_slug=?" if niche_slug else "")
                      + " ORDER BY id DESC LIMIT 20", n_arg)
    simulated = bool(sim_appr or any(t["simulated"] for t in tests) or any(d.get("simulated") for d in decisions)
                     or _rows(conn, "SELECT 1 FROM sales WHERE COALESCE(simulated,0)=1 LIMIT 1"))
    return {"generated_at": now_iso(), "niche_slug": niche_slug, "stale_days": stale_days, "simulated": simulated,
            "pipeline": _pipeline(conn, niche_slug),
            "approvals": groups, "tests": tests, "recommendations": recs, "alerts": alerts, "decisions": decisions}


# --------------------------------------------------------------------------- render

def _sim(flag: Any) -> str:
    return ' <strong class="kicker-tag">SIMULADO</strong>' if flag else ""


def _money(v: Any, cur: str) -> str:
    n = _num(v)
    return "sin dato" if n is None else f"{n:,.2f} {cur}".strip()


def _cmd(text: str) -> Raw:
    return Raw(f'<code class="muted">{esc(text)}</code>')


def _hidden(token: str, **fields: Any) -> str:
    items = {"token": token, **fields}
    return "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}" />' for k, v in items.items())


def _approval_cell(a: dict, token: str | None) -> Raw:
    if not token:
        return Raw(f"<code>python approvals.py approve --id {int(a['id'])} --by TU_NOMBRE</code><br/>"
                   f"<code class=\"muted\">python approvals.py reject --id {int(a['id'])} --by TU_NOMBRE --note \"motivo\"</code>")
    return Raw(f'<form method="post" action="/approve">{_hidden(token, approval_id=a["id"], seen=a["snapshot_sha256"])}'
               '<input name="by" placeholder="tu nombre" required /> <input name="note" placeholder="nota" /> '
               '<button type="submit">Aprobar</button></form>'
               f'<form method="post" action="/reject">{_hidden(token, approval_id=a["id"], seen=a["snapshot_sha256"])}'
               '<input name="by" placeholder="tu nombre" required /> <input name="note" placeholder="motivo" required /> '
               '<button type="submit">Rechazar</button></form>')


def _rec_seen(r: dict) -> str:
    """Huella de lo que la persona ve de una recomendación: si cambia, la acción se rechaza."""
    from approvals import content_hash
    return content_hash({k: r.get(k) for k in ("id", "ad_id", "action", "rule_id", "reason", "run_date")})


def _rec_cell(r: dict, token: str | None) -> Raw:
    if not token:
        return Raw(f"<code>python decide.py record --subject recommendation --id {int(r['id'])} --decision aceptar "
                   f"--by TU_NOMBRE --why \"...\"</code>")
    forms = "".join(
        f'<form method="post" action="/decide">{_hidden(token, subject_type="recommendation", subject_id=r["id"], decision=d, seen=_rec_seen(r))}'
        f'<input name="by" placeholder="tu nombre" required /> <input name="why" placeholder="por qué" required /> '
        f'<button type="submit">{esc(d.capitalize())}</button></form>' for d in ("aceptar", "descartar"))
    return Raw(forms)


def _ad_cell(r: dict) -> Raw:
    name, ad_id = r.get("ad_name") or "", r.get("ad_id") or ""
    lvl = r.get("level")
    head = esc(name) if name else ("toda la oferta (todos sus anuncios)" if lvl == "oferta" else
                                   "cuenta publicitaria" if lvl == "cuenta" else "sin nombre registrado")
    return Raw(f'{head}<br/><span class="muted">id {esc(ad_id)}</span>')


def _sec_pending(data: dict, token: str | None) -> str:
    parts = []
    n_appr = sum(len(v) for v in data["approvals"].values())
    parts.append(f'<p class="lead-p">{n_appr} aprobación(es) pendiente(s) y {len(data["recommendations"])} '
                 "recomendación(es) del auditor esperan a una persona.</p>")
    if not data["approvals"]:
        parts.append(table(["Aprobación"], []))
    for gate, items in data["approvals"].items():
        rows = []
        for a in items:
            link = Raw(f'<a href="{esc(a["report"])}">{esc(a["report"])}</a>') if a.get("report") else "sin reporte"
            rows.append([a["id"], f'{a["subject_type"]} #{a["subject_id"]}', a.get("niche_slug") or "", link,
                         _approval_cell(a, token)])
        parts.append(f"<h3>{esc(GATE_LABEL.get(gate, gate))} ({len(items)})</h3>"
                     + table(["ID", "Sujeto", "Nicho", "Leer antes", "Decidir"], rows, numeric_cols=[0]))
    rrows = [[r["id"], r.get("action") or "", _ad_cell(r), f'[{r["asset_code"]}]' if r.get("asset_code") else "",
              r.get("rule_id") or "", r.get("reason") or "", _rec_cell(r, token)] for r in data["recommendations"]]
    parts.append("<h3>Recomendaciones del auditor</h3>"
                 + table(["ID", "Acción", "Anuncio", "Pieza", "Regla", "Motivo", "Decidir"], rrows, numeric_cols=[0]))
    return "".join(parts)


def _bar(value: float, scale: float, cls: str) -> str:
    # <meter> y no estilos en línea: la política CSP del modo serve prohíbe el atributo style
    top = scale if scale > 0 else 1.0
    return f'<meter class="{cls}" min="0" max="{top:.2f}" value="{max(0.0, min(top, value)):.2f}"></meter>'


def _p_text(p: float | None) -> str:
    return "sin dato" if p is None else f"{p:.2f}"


def _orders_cell(t: dict) -> str:
    prov = " (cifra provisoria)" if t["provisional"] else ""
    if t["evaluated"]:
        netos = (f'{t["orders"]} pedidos netos (scorecard; {t["orders_placed"]} hechos, '
                 f'{t["refund_orders"]} reembolsado(s))')
    else:
        netos = "sin evaluar por el scorecard"
    by_cur = t.get("sales") or {}
    brutos = "; ".join(f'{cur}: {int(v.get("orders") or 0)} pedidos brutos, reembolsos {_money(v.get("refunds"), cur)}, '
                       f'contracargos {_money(v.get("chargebacks"), cur)}' for cur, v in by_cur.items())
    return netos + (f" | ventas, {brutos}" if brutos else " | sin ventas registradas") + prov


def _test_row(t: dict) -> list:
    by_cur = t.get("sales") or {}
    same = t["spend_currency"] in by_cur
    scale = max(t["spend"] if same else 0, t["net"], 1.0)
    if t.get("sales_error"):
        net_html = f'<div class="muted">Cobrado neto: sin dato, {esc(t["sales_error"])}</div>'
    elif not by_cur:
        net_html = '<div class="muted">Cobrado neto: sin ventas registradas</div>'
    else:
        net_html = "".join(f'<div class="muted">Cobrado neto {esc(_money(v.get("net"), cur))}</div>'
                           for cur, v in by_cur.items())
    bars = Raw(f'<div class="muted">Gastado {esc(_money(t["spend"], t["spend_currency"]))}</div>'
               + _bar(t["spend"] if same else 0, scale, "accent") + net_html
               + (_bar(t["net"], scale, "accent-2") if same else ""))
    estado = esc(t["status"])
    if t["mismatch"]:
        estado = (f'<strong class="kicker-tag">DISTINTA DE LA RECOMENDADA</strong> {estado}: '
                  f'el scorecard recomendaba {esc(t["recommended"])}')
    cpa = _money(t["cpa_real"], t["spend_currency"] or t["offer_currency"]) if t["evaluated"] else "sin evaluar"
    return [Raw(esc(f'#{t["experiment_id"]} {t["product"]}') + _sim(t["simulated"])), Raw(estado), bars, _orders_cell(t), cpa,
            f'{_money(t["target_cpa"], t["offer_currency"])} / {_money(t["breakeven_cpa"], t["offer_currency"])}',
            _p_text(t["p_le_breakeven"]), t["recommended"] or "sin dato"]


_TEST_HEAD = ["Test", "Estado", "Cobrado contra gastado", "Pedidos", "Costo por compra (scorecard)",
              "Objetivo / equilibrio por compra", "Probabilidad de estar bajo el equilibrio", "Recomendada por el scorecard"]


def _sec_tests(data: dict) -> str:
    if not data["tests"]:
        return table(["Experimento"], [])
    running = [t for t in data["tests"] if not t["decided"]]
    decided = [t for t in data["tests"] if t["decided"]]
    parts = [f"<h3>En curso ({len(running)})</h3>" + table(_TEST_HEAD, [_test_row(t) for t in running])]
    drows = []
    for t in decided:
        d = t["decision"] or {}
        quien = (f'{d.get("decision")}, por {d.get("decided_by")}, el {str(d.get("decided_at") or "")[:10]}'
                 + (" (simulada)" if d.get("simulated") else "")) if d else "sin decisión registrada"
        r = _test_row(t)
        drows.append(r[:2] + [quien] + r[2:])
    parts.append(f"<h3>Decididos ({len(decided)})</h3>"
                 + table(_TEST_HEAD[:2] + ["Decisión, quién y cuándo"] + _TEST_HEAD[2:], drows))
    return "".join(parts)


def _sec_funnel(data: dict) -> str:
    rows, parts = [], []
    for n in data["pipeline"]:
        rows.append([n["name"], n["detected"], n["transfers"], len(n["products"]),
                     sum(len(p["offers"]) for p in n["products"]), sum(len(p["experiments"]) for p in n["products"]),
                     n["stage"]])
    parts.append(table(["Nicho", "Detectadas", "Traslados", "Productos", "Ofertas", "Experimentos", "Etapa actual"], rows,
                       numeric_cols=[1, 2, 3, 4, 5]))
    prow = []
    for n in data["pipeline"]:
        for p in n["products"]:
            prow.append([n["name"], f'#{p["id"]} {p["name"]}', p["format"], p["lifecycle"], p["stage"],
                         ", ".join(f'{_money(o["price"], o["currency"])} ({o["status"]})' for o in p["offers"]) or "sin oferta"])
    parts.append("<h3>Productos</h3>" + table(["Nicho", "Producto", "Formato", "Ciclo de vida", "Etapa", "Ofertas"], prow))
    return "".join(parts)


def _sec_alerts(data: dict) -> str:
    if not data["alerts"]:
        return note_box("Sin alertas.", "teal")
    return "".join(note_box(a["text"], "warn", ALERT_LABEL.get(a["kind"], a["kind"].replace("_", " "))) for a in data["alerts"])


def _sec_decisions(data: dict) -> str:
    rows = [[d["id"], f'{d.get("subject_type")} #{d.get("subject_id")}', d.get("decision") or "", d.get("decided_by") or "",
             (d.get("decided_at") or "")[:10], d.get("why") or "", d.get("lesson") or "",
             d.get("lesson_scope") or ""] for d in data["decisions"]]
    for r, d in zip(rows, data["decisions"]):
        if d.get("simulated"):
            r[2] = Raw(esc(d.get("decision") or "") + _sim(True))
    return table(["ID", "Sujeto", "Decisión", "Por", "Fecha", "Por qué", "Lección", "Alcance"], rows, numeric_cols=[0])


def render(data: dict, token: str | None = None) -> str:
    n_appr = sum(len(v) for v in data["approvals"].values())
    banner = (note_box("Hay datos SIMULADOS en esta base (ventas, aprobaciones o decisiones). No son resultados reales.",
                       "warn", "SIMULADO") if data.get("simulated") else "")
    kpis = kpi_band([
        {"label": "Aprobaciones pendientes", "value": n_appr, "tone": "accent" if n_appr else ""},
        {"label": "Recomendaciones", "value": len(data["recommendations"])},
        {"label": "Tests", "value": len(data["tests"])},
        {"label": "Alertas", "value": len(data["alerts"]), "tone": "warn" if data["alerts"] else ""},
    ])
    mode = ("Modo con acciones: los formularios llevan un token de sesión." if token
            else "Solo lectura: cada ítem muestra el comando para ejecutar la decisión.")
    sections = [
        {"num": "01", "title": "Qué espera tu decisión", "html": _sec_pending(data, token)},
        {"num": "02", "title": "Tests en curso y decididos", "html": _sec_tests(data)},
        {"num": "03", "title": "Embudo de productos por etapa", "html": _sec_funnel(data)},
        {"num": "04", "title": "Alertas", "html": _sec_alerts(data)},
        {"num": "05", "title": "Decisiones y aprendizajes", "html": _sec_decisions(data)},
    ]
    html = render_page("Tablero de decisión", "TABLERO", f"{mode} Generado {data['generated_at']}.", sections,
                       nav=[("Índice", "index.html"), ("Tablero", "tablero.html")])
    return _inject(html, kpis + banner)


def _inject(html: str, block: str) -> str:
    marker = "</p>"
    i = html.find('<p class="dek">')
    j = html.find(marker, i) + len(marker) if i >= 0 else -1
    return html if j < 0 else html[:j] + block + html[j:]


def write_board(conn: sqlite3.Connection, info_cfg: dict, reports_dir: str | Path, niche_slug: str | None = None) -> Path:
    data = collect(conn, info_cfg, niche_slug, reports_dir=reports_dir)
    return write_report("tablero", render(data), reports_dir)


def run_stage(ctx: Any) -> dict:
    try:
        path = write_board(ctx.conn, ctx.info_cfg, ctx.reports_dir, getattr(ctx, "slug", None) or None)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "summary": f"tablero: {e}", "data": {}}
    return {"status": "ok", "summary": f"tablero escrito en {path}", "data": {"path": str(path)}}


# --------------------------------------------------------------------------- serve

CSP = ("default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; base-uri 'none'; "
       "frame-ancestors 'none'")
_SEC_HEADERS = (("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store"))
_MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8"}
_ACTIONS = ("/approve", "/reject", "/decide")


class _Fail(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _error_page(msg: str) -> str:
    body = f'<p>{esc(msg)}</p><p><a href="/">Volver al tablero</a></p>'
    return render_page("No se pudo completar la acción", "TABLERO", "La acción no se aplicó.",
                       [{"num": "01", "title": "Motivo", "html": body}], nav=[("Tablero", "/")])


def _field(form: dict, name: str, limit: int, required: bool = True) -> str:
    v = (form.get(name) or [""])[0]
    if len(v) > limit:
        raise _Fail(400, f"El campo {name} es demasiado largo.")
    if required and not v.strip():
        raise _Fail(400, f"Falta el campo {name}.")
    return v


def _int(form: dict, name: str) -> int:
    try:
        return int(_field(form, name, 18).strip())
    except ValueError:
        raise _Fail(400, f"El campo {name} debe ser un número entero.") from None


def _apply(path: str, form: dict, conn: sqlite3.Connection, info_cfg: dict, limit: int) -> None:
    """Aplica una acción ya autenticada. Siempre exige el hash de lo que la persona vio (``seen``)."""
    import approvals
    import decide

    by = _field(form, "by", 200)
    seen = _field(form, "seen", 128)
    try:
        if path in ("/approve", "/reject"):
            aid = _int(form, "approval_id")
            row = conn.execute("SELECT status, snapshot_sha256 FROM approvals WHERE id=?", (aid,)).fetchone()
            if row is None:
                raise _Fail(400, f"No existe la aprobación {aid}.")
            if row["status"] != "pendiente":
                raise _Fail(409, f"La aprobación {aid} ya no está pendiente (estado: {row['status']}).")
            if not hmac.compare_digest(str(row["snapshot_sha256"]), seen):
                raise _Fail(409, f"El contenido de la aprobación {aid} cambió desde que se generó la página: "
                                 "recargá el tablero, leé la versión nueva y volvé a decidir.")
            approvals.decide(conn, aid, "aprobado" if path == "/approve" else "rechazado", by,
                             _field(form, "note", limit, required=False))
        else:
            if _field(form, "subject_type", 40) != "recommendation":
                raise _Fail(400, "Desde el tablero solo se deciden recomendaciones del auditor.")
            rid = _int(form, "subject_id")
            rows = conn.execute("SELECT * FROM ad_recommendations WHERE id=?", (rid,)).fetchall()
            if not rows:
                raise _Fail(400, f"No existe la recomendación {rid}.")
            r = dict(rows[0])
            if r.get("status") != "pendiente":
                raise _Fail(409, f"La recomendación {rid} ya no está pendiente (estado: {r.get('status')}).")
            if not hmac.compare_digest(_rec_seen(r), seen):
                raise _Fail(409, f"La recomendación {rid} cambió desde que se generó la página: recargá el tablero.")
            decide.record(conn, "recommendation", rid, _field(form, "decision", 40), by,
                          _field(form, "why", limit, required=False), info_cfg=info_cfg)
    except ValueError as exc:
        raise _Fail(400, str(exc)) from None


def _make_handler(db: str | Path | None, info_cfg: dict, reports_dir: Path, niche: str | None, token: str,
                  state: dict) -> type:
    import intel_db

    max_body = int(val(info_cfg, "board.serve_max_body", 65536))
    field_limit = int(val(info_cfg, "board.serve_field_max", 2000))
    root = reports_dir.resolve()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "Tablero"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:  # sin token ni cuerpo: solo método, ruta y código
            sys.stderr.write(f"[tablero] {self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}\n")

        # --- utilidades
        def _send(self, status: int, body: str | bytes, ctype: str = "text/html; charset=utf-8",
                  extra: tuple = ()) -> None:
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            for k, v in _SEC_HEADERS + tuple(extra):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _fail(self, status: int, msg: str) -> None:
            self._send(status, _error_page(msg))

        def _host_ok(self) -> bool:
            port = state["port"]
            return (self.headers.get("Host") or "").strip().lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _origin_ok(self) -> bool:
            port = state["port"]
            allowed = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
            origin = self.headers.get("Origin")
            if origin is not None and origin.strip().lower() not in allowed:
                return False
            ref = self.headers.get("Referer")
            if ref:
                p = urllib.parse.urlsplit(ref)
                if f"{p.scheme}://{p.netloc}".lower() not in allowed:
                    return False
            return True

        def _guard(self) -> bool:
            if not self._host_ok():
                self._fail(403, "Encabezado Host no permitido.")
                return False
            return True

        # --- GET (nunca cambia estado)
        def do_GET(self) -> None:  # noqa: N802
            try:
                if not self._guard():
                    return
                path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
                if path in ("/", "/tablero.html"):
                    conn = intel_db.connect(db)
                    try:
                        html = render(collect(conn, info_cfg, niche, reports_dir=reports_dir), token=token)
                    finally:
                        conn.close()
                    return self._send(200, html)
                self._static(path)
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write(f"[tablero] error interno en GET: {type(exc).__name__}\n")
                self._fail(500, "Error interno.")

        do_HEAD = do_GET  # noqa: N815

        def _static(self, path: str) -> None:
            parts = path.lstrip("/").split("/")
            if (not path.startswith("/") or "\\" in path or "\x00" in path
                    or any(p in ("", ".", "..") or p.startswith(".") for p in parts)):
                return self._fail(404, "No encontrado.")
            if Path(path).suffix.lower() not in _MIME:
                return self._fail(404, "No encontrado.")
            f = root.joinpath(*parts)
            if path == "/theme.css" and not f.is_file():
                f = REPO_ROOT / "reportes" / "theme.css"  # hoja compartida del repo
            else:
                try:
                    f.resolve().relative_to(root)  # nada fuera del directorio de reportes
                except (OSError, ValueError):
                    return self._fail(404, "No encontrado.")
            try:
                real = f.resolve()
                if not real.is_file():
                    raise OSError
            except OSError:
                return self._fail(404, "No encontrado.")
            self._send(200, real.read_bytes(), _MIME.get(real.suffix.lower(), "text/plain; charset=utf-8"))

        # --- POST (único camino que cambia estado)
        def do_POST(self) -> None:  # noqa: N802
            try:
                if not self._guard():
                    return
                if not self._origin_ok():
                    return self._fail(403, "Origen no permitido.")
                path = urllib.parse.urlsplit(self.path).path
                if path not in _ACTIONS:
                    return self._fail(404, "No encontrado.")
                raw_len = self.headers.get("Content-Length")
                if raw_len is None or not raw_len.strip().isdigit():
                    return self._fail(400, "Falta Content-Length válido.")
                if int(raw_len) > max_body:
                    self.close_connection = True
                    return self._fail(413, f"El cuerpo supera el límite de {max_body} bytes.")
                if "application/x-www-form-urlencoded" not in (self.headers.get("Content-Type") or "").lower():
                    return self._fail(400, "Se espera un formulario.")
                body = self.rfile.read(int(raw_len))
                try:
                    form = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=bool(body),
                                                 max_num_fields=60)
                except (UnicodeDecodeError, ValueError):
                    return self._fail(400, "Cuerpo del formulario mal formado.")
                sent = (form.get("token") or [""])[0]
                if not hmac.compare_digest(sent.encode("utf-8"), token.encode("utf-8")):
                    return self._fail(403, "Token inválido.")
                conn = intel_db.connect(db)
                try:
                    with lock:  # una acción a la vez: la verificación y el cambio no se pisan
                        _apply(path, form, conn, info_cfg, field_limit)
                        write_board(conn, info_cfg, reports_dir, niche)
                except _Fail as f:
                    return self._fail(f.status, f.msg)
                finally:
                    conn.close()
                self._send(303, "", extra=(("Location", "/"),))
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write(f"[tablero] error interno en POST: {type(exc).__name__}\n")
                self._fail(500, "Error interno.")

    return Handler


def make_server(db: str | Path | None, info_cfg: dict, reports_dir: str | Path | None = None, port: int = 0,
                niche_slug: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    """Crea (sin arrancar) el servidor en 127.0.0.1 y devuelve ``(servidor, token)``. ``port=0`` elige uno libre."""
    token = secrets.token_urlsafe(24)
    rdir = Path(reports_dir) if reports_dir else REPO_ROOT / "reportes"
    rdir.mkdir(parents=True, exist_ok=True)
    state: dict = {"port": 0}
    httpd = ThreadingHTTPServer(("127.0.0.1", int(port)), _make_handler(db, info_cfg, rdir, niche_slug, token, state))
    httpd.daemon_threads = True
    state["port"] = httpd.server_address[1]
    return httpd, token


def serve(db: str | Path | None, info_cfg: dict, host: str | None = None, port: int | None = None,
          reports_dir: str | Path | None = None, niche_slug: str | None = None) -> int:
    """Sirve el tablero con acciones, solo en 127.0.0.1. ``host`` existe solo para rechazar cualquier otro (exit 2)."""
    if host not in (None, "127.0.0.1"):
        print(f"error: el tablero solo escucha en 127.0.0.1 (se pidió {host}).", file=sys.stderr)
        return 2
    httpd, _token = make_server(db, info_cfg, reports_dir, int(port if port is not None else val(info_cfg, "board.serve_port", 8765)),
                                niche_slug)
    print(f"Tablero con acciones en http://127.0.0.1:{httpd.server_address[1]}/ (Ctrl+C para salir). "
          "El token de sesión va solo dentro de la página.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Tablero de decisión estático")
    ap.add_argument("--db")
    ap.add_argument("--out", help="carpeta de reportes (por defecto reportes/ del repo)")
    ap.add_argument("--niche")
    ap.add_argument("--serve", action="store_true", help="servir el tablero con acciones en 127.0.0.1")
    ap.add_argument("--port", type=int)
    a = ap.parse_args(argv)
    if a.serve:
        return serve(a.db, load_info_config(), port=a.port, reports_dir=a.out, niche_slug=a.niche)
    conn = intel_db.connect(a.db)
    try:
        print(write_board(conn, load_info_config(), a.out, a.niche))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
