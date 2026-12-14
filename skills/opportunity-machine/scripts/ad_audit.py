#!/usr/bin/env python3
"""Auditoria de campanas, solo lectura (M8-P1).

Carga insights de Meta ya descargados (JSON con forma de Graph, paginados por archivo), los cruza con las ventas
reales de la tabla ``sales`` y emite RECOMENDACIONES. Nunca escribe en Meta ni hace peticiones de red: una persona
aplica a mano lo que decida.

API publica:
    parse_asset_code(name) -> str | None
    normalize_row(row, info_cfg) -> dict
    load_insights(conn, paths, info_cfg, source="fixture") -> {"accounts", "ads", "rows"}
    ad_summary(conn, ad_id, info_cfg, until) -> dict
    evaluate_rules(conn, run_date, info_cfg) -> list[dict]      # R0 a R13
    reconcile(conn, since, until, info_cfg) -> dict               # Meta contra libro de ventas (M8-P3)
    write_audit_report(conn, run_date, reports_dir) -> Path
    run_stage(ctx) -> {"status", "summary", "data"}

Las cifras de dinero estan en la moneda de la cuenta publicitaria; el objetivo de CPA (que sale de la oferta) se
convierte con ``fx.rates`` (unidades locales por USD). Sin tasa no hay objetivo y R3/R4 no se evaluan.
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from common import esc, kpi_band, now_iso, note_box, render_page, table, write_report  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

DECIDED_STATUSES = ("CERRADO", "VALIDADO", "MATADO")  # estados terminales: decide.record escribe VALIDADO/MATADO
_LAST_CFG: dict = {}  # configuracion de la ultima evaluacion: write_audit_report no recibe info_cfg
_LAST_WARNINGS: list[str] = []  # avisos de la ultima evaluacion (reglas que no se pudieron evaluar)
ASSET_RE = re.compile(r"\[(A\d+)\]")
DEFAULT_ACTION_TYPES = {
    "link_click": ["link_click"],
    "landing_page_view": ["landing_page_view", "omni_landing_page_view"],
    "initiate_checkout": ["offsite_conversion.fb_pixel_initiate_checkout", "initiate_checkout", "omni_initiated_checkout"],
    "purchase": ["offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase"],
    "video_3s": ["video_view"],
}


# --------------------------------------------------------------------------- utilidades

def _q(conn: sqlite3.Connection, sql: str, args: tuple | list = ()) -> list[dict]:
    cur = conn.execute(sql, tuple(args))
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _q1(conn: sqlite3.Connection, sql: str, args: tuple | list = ()) -> dict | None:
    rows = _q(conn, sql, args)
    return rows[0] if rows else None


def _try(module: str, func: str) -> Callable | None:
    """Import perezoso de un gancho de otro paquete; None si el modulo o la funcion no existen."""
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return None
    return getattr(mod, func, None)


def _f(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _i(v: Any) -> int:
    return int(round(_f(v)))


def _today(tz_name: str | None) -> str:
    """Fecha de hoy en la zona de la cuenta; sin base de zonas horarias se usa UTC."""
    try:
        from zoneinfo import ZoneInfo
        if tz_name:
            return dt.datetime.now(ZoneInfo(tz_name)).date().isoformat()
    except Exception:  # noqa: BLE001 - zona desconocida o sin tzdata
        pass
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def _ratio(a: float, b: float) -> float | None:
    return (a / b) if b else None


def parse_asset_code(name: str) -> str | None:
    m = ASSET_RE.search(name or "")
    return m.group(1) if m else None


# --------------------------------------------------------------------------- carga

def _first_alias(items: Any, aliases: list[str]) -> float:
    """Valor del PRIMER alias presente (sin sumar alias, para no contar doble)."""
    by_type = {}
    for it in items or []:
        if isinstance(it, dict) and "action_type" in it:
            by_type.setdefault(it["action_type"], it.get("value"))
    for alias in aliases:
        if alias in by_type:
            return _f(by_type[alias])
    return 0.0


def normalize_row(row: dict, info_cfg: dict) -> dict:
    """Fila de insights de Graph -> columnas de ad_daily_metrics (mas ad_name, adset_id y campaign_id)."""
    types = {k: val(info_cfg, f"audit.action_types.{k}", d) or d for k, d in DEFAULT_ACTION_TYPES.items()}
    actions, values = row.get("actions"), row.get("action_values")
    link_clicks = row.get("inline_link_clicks")
    link_clicks = _i(link_clicks) if link_clicks not in (None, "") else _i(_first_alias(actions, types["link_click"]))
    thru = row.get("video_thruplay_watched_actions") or []
    thruplays = _i(sum(_f(x.get("value")) for x in thru if isinstance(x, dict)))
    return {
        "ad_id": str(row.get("ad_id", "")), "ad_name": row.get("ad_name") or "",
        "adset_id": row.get("adset_id"), "campaign_id": row.get("campaign_id"),
        "date": row.get("date_start"),
        "spend": _f(row.get("spend")), "impressions": _i(row.get("impressions")), "reach": _i(row.get("reach")),
        "frequency": _f(row.get("frequency")), "link_clicks": link_clicks,
        "landing_page_views": _i(_first_alias(actions, types["landing_page_view"])),
        "initiate_checkouts": _i(_first_alias(actions, types["initiate_checkout"])),
        "purchases": _i(_first_alias(actions, types["purchase"])),
        "purchase_value": _first_alias(values, types["purchase"]),
        "video_3s": _i(_first_alias(actions, types["video_3s"])), "thruplays": thruplays,
        "attribution_json": json.dumps(list(val(info_cfg, "audit.attribution_windows", []) or []), ensure_ascii=False),
    }


def _read_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _collect(paths: list[Path]) -> tuple[list[dict], list[dict]]:
    """(cuentas, filas de insights). ``paging.next`` es un nombre de archivo relativo; nunca una URL."""
    accounts: list[dict] = []
    rows: list[dict] = []
    seen: set[Path] = set()
    queue = [Path(p) for p in paths]
    while queue:
        p = queue.pop(0)
        key = p.resolve()
        if key in seen:
            continue
        seen.add(key)
        data = _read_json(p)
        if isinstance(data, dict) and "data" not in data and "id" in data:
            accounts.append(data)
            continue
        if isinstance(data, list):
            rows.extend(r for r in data if isinstance(r, dict))
            continue
        rows.extend(r for r in (data.get("data") or []) if isinstance(r, dict))
        nxt = ((data.get("paging") or {}).get("next"))
        if nxt and not re.match(r"^[a-z]+://", str(nxt)):  # una URL real seria una peticion de red: no se sigue
            queue.append(p.parent / Path(str(nxt)).name)
    return accounts, rows


def _feedback_json(raw: dict) -> str | None:
    """Motivos de revisión del anuncio (``ad_review_feedback`` de Graph) como JSON; None si el dato no vino."""
    fb = raw.get("ad_review_feedback", raw.get("review_feedback"))
    return None if fb in (None, "") else json.dumps(fb, ensure_ascii=False)


def load_insights(conn: sqlite3.Connection, paths: list[Path], info_cfg: dict, source: str = "fixture") -> dict:
    accounts, raw_rows = _collect([Path(p) for p in paths])
    acc = accounts[0] if accounts else {"id": "act_desconocida"}
    account_id = str(acc.get("id"))
    ts = now_iso()
    currency = acc.get("currency")
    for a in accounts:
        conn.execute(
            """INSERT INTO ad_accounts(account_id, name, currency, timezone_name, account_status, disable_reason, checked_at)
               VALUES(?,?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET name=excluded.name, currency=excluded.currency,
               timezone_name=excluded.timezone_name, account_status=excluded.account_status,
               disable_reason=excluded.disable_reason, checked_at=excluded.checked_at""",
            (str(a.get("id")), a.get("name"), a.get("currency"), a.get("timezone_name"),
             None if a.get("account_status") is None else str(a.get("account_status")),
             None if a.get("disable_reason") is None else str(a.get("disable_reason")), ts))
    if not accounts:
        conn.execute("INSERT OR IGNORE INTO ad_accounts(account_id, checked_at) VALUES(?,?)", (account_id, ts))
    row_acc = _q1(conn, "SELECT currency, timezone_name FROM ad_accounts WHERE account_id=?", (account_id,)) or {}
    currency = currency or row_acc.get("currency")
    today = _today(row_acc.get("timezone_name")) if val(info_cfg, "audit.exclude_today", True) else None

    ads: set[str] = set()
    keys: set[tuple[str, str]] = set()
    for raw in raw_rows:
        n = normalize_row(raw, info_cfg)
        if not n["ad_id"] or not n["date"]:
            continue
        if today and n["date"] >= today:  # el dia en curso es parcial (y no hay datos del futuro)
            continue
        ads.add(n["ad_id"])
        keys.add((n["ad_id"], n["date"]))
        conn.execute(
            """INSERT INTO ad_entities(ad_id, account_id, adset_id, campaign_id, name, effective_status, review_feedback_json,
                 asset_code, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(ad_id) DO UPDATE SET account_id=excluded.account_id,
               adset_id=COALESCE(excluded.adset_id, adset_id), campaign_id=COALESCE(excluded.campaign_id, campaign_id),
               name=excluded.name, effective_status=COALESCE(excluded.effective_status, effective_status),
               review_feedback_json=COALESCE(excluded.review_feedback_json, review_feedback_json),
               asset_code=excluded.asset_code, updated_at=excluded.updated_at""",
            (n["ad_id"], account_id, n["adset_id"], n["campaign_id"], n["ad_name"], raw.get("effective_status"),
             _feedback_json(raw), parse_asset_code(n["ad_name"]), ts))
        conn.execute(
            """INSERT INTO ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions, reach, frequency,
                 link_clicks, landing_page_views, initiate_checkouts, purchases, purchase_value, video_3s, thruplays,
                 attribution_json, source, fetched_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(account_id, ad_id, date) DO UPDATE SET currency=excluded.currency, spend=excluded.spend,
                 impressions=excluded.impressions, reach=excluded.reach, frequency=excluded.frequency,
                 link_clicks=excluded.link_clicks, landing_page_views=excluded.landing_page_views,
                 initiate_checkouts=excluded.initiate_checkouts, purchases=excluded.purchases,
                 purchase_value=excluded.purchase_value, video_3s=excluded.video_3s, thruplays=excluded.thruplays,
                 attribution_json=excluded.attribution_json, source=excluded.source, fetched_at=excluded.fetched_at""",
            (account_id, n["ad_id"], n["date"], currency, n["spend"], n["impressions"], n["reach"], n["frequency"],
             n["link_clicks"], n["landing_page_views"], n["initiate_checkouts"], n["purchases"], n["purchase_value"],
             n["video_3s"], n["thruplays"], n["attribution_json"], source, ts))
    conn.commit()
    return {"accounts": len(accounts), "ads": len(ads), "rows": len(keys)}


# --------------------------------------------------------------------------- resumen por anuncio

def _offer_for_asset(conn: sqlite3.Connection, asset_code: str | None) -> dict | None:
    if not asset_code:
        return None
    return _q1(conn, """SELECT o.* FROM info_assets a JOIN info_offers o ON o.id=a.offer_id WHERE a.asset_code=?""",
               (asset_code,))


def _target_cpa(conn: sqlite3.Connection, asset_code: str | None, account_currency: str | None,
                info_cfg: dict) -> tuple[float | None, list[str]]:
    """Objetivo de CPA en la moneda de la cuenta; (None, notas) si falta oferta o tasa."""
    from info_economics import unit_economics  # perezoso
    offer = _offer_for_asset(conn, asset_code)
    if offer is None:
        return None, ["sin oferta para el asset"]
    cur_offer = (offer.get("currency") or "USD").upper()
    try:
        econ = unit_economics(_f(offer.get("price")), _f(offer.get("bump_price")), cur_offer,
                              offer.get("platform") or "", info_cfg, upsell_price=_f(offer.get("upsell_price")))
    except ValueError as exc:
        msg = str(exc)
        return None, ["sin tasa" if msg.startswith("sin tasa") else f"sin objetivo: {msg}"]
    target = float(econ["target_cpa"])
    acc_cur = (account_currency or cur_offer).upper()
    if acc_cur != cur_offer:
        from info_economics import from_usd, to_usd  # perezoso
        usd = to_usd(target, cur_offer, info_cfg)
        conv = None if usd is None else from_usd(usd, acc_cur, info_cfg)
        if conv is None:
            return None, ["sin tasa"]
        target = conv
    return target, []


def ad_summary(conn: sqlite3.Connection, ad_id: str, info_cfg: dict, until: str) -> dict:
    """Totales del anuncio hasta ``until`` (inclusive), embudo, compras Meta vs reales y objetivo de CPA."""
    rows = _q(conn, "SELECT * FROM ad_daily_metrics WHERE ad_id=? AND date<=? ORDER BY date", (ad_id, until))
    ent = _q1(conn, "SELECT * FROM ad_entities WHERE ad_id=?", (ad_id,)) or {}
    account_id = ent.get("account_id") or (rows[0]["account_id"] if rows else None)
    acc = _q1(conn, "SELECT * FROM ad_accounts WHERE account_id=?", (account_id,)) or {}
    currency = acc.get("currency") or (rows[0]["currency"] if rows else None)
    asset = ent.get("asset_code")
    tot = {k: sum(_f(r[k]) for r in rows) for k in
           ("spend", "impressions", "link_clicks", "landing_page_views", "initiate_checkouts", "purchases",
            "purchase_value")}
    spend_rows = [r for r in rows if _f(r["spend"]) > 0]
    first = spend_rows[0]["date"] if spend_rows else None
    notes: list[str] = []
    real = 0
    if asset and first:
        real = _q1(conn, """SELECT COUNT(*) AS n FROM sales WHERE utm_content=? AND role='principal' AND status='aprobada'
                            AND substr(approved_at,1,10)>=? AND substr(approved_at,1,10)<=?""",
                   (asset, first, until))["n"]
    elif not asset:
        notes.append("anuncio sin asset_code: no se cruza con ventas")
    target, tnotes = _target_cpa(conn, asset, currency, info_cfg)
    notes += tnotes
    return {
        "ad_id": ad_id, "name": ent.get("name"), "asset_code": asset, "account_id": account_id, "currency": currency,
        "since": first, "until": until, "days": len(spend_rows),
        "spend": tot["spend"], "impressions": int(tot["impressions"]), "link_clicks": int(tot["link_clicks"]),
        "landing_page_views": int(tot["landing_page_views"]), "initiate_checkouts": int(tot["initiate_checkouts"]),
        "meta_purchases": int(tot["purchases"]), "purchase_value": tot["purchase_value"],
        "ctr_link_pct": (100 * tot["link_clicks"] / tot["impressions"]) if tot["impressions"] else None,
        "lpv_rate": _ratio(tot["landing_page_views"], tot["link_clicks"]),
        "ic_rate": _ratio(tot["initiate_checkouts"], tot["landing_page_views"]),
        "real_purchases": int(real),
        "cpa_real": (tot["spend"] / real) if real else None,
        "target_cpa": target, "notes": notes,
    }


# --------------------------------------------------------------------------- reglas

def _plan_approved(conn: sqlite3.Connection, experiment_id: int) -> bool:
    """La aprobacion vale solo para el plan ACTUAL (snapshot): si el plan cambio despues de aprobarse, ya no vale."""
    import approvals  # perezosos: modulos hermanos
    import info_test_plan
    row = _q1(conn, "SELECT * FROM experiments WHERE id=?", (experiment_id,))
    if row is None:
        return False
    return approvals.is_approved(conn, "experiment", int(experiment_id), "aprobar_plan_test",
                                 info_test_plan.plan_snapshot(row))


def _experiments_for_asset(conn: sqlite3.Connection, asset_code: str | None) -> list[dict]:
    if not asset_code:
        return []
    return _q(conn, """SELECT e.* FROM experiments e JOIN info_assets a ON a.offer_id=e.info_offer_id
                       WHERE a.asset_code=? AND e.info_offer_id IS NOT NULL ORDER BY e.id""", (asset_code,))


def _rec(ad_id: str, level: str, action: str, rule_id: str, reason: str, metrics: dict) -> dict:
    return {"ad_id": ad_id, "level": level, "action": action, "rule_id": rule_id, "reason": reason, "metrics": metrics}


def _money(x: float | None, cur: str | None) -> str:
    return "sin dato" if x is None else f"{x:,.2f} {cur or ''}".strip()


def _spend_days(conn: sqlite3.Connection, ad_id: str, until: str) -> list[dict]:
    return _q(conn, "SELECT * FROM ad_daily_metrics WHERE ad_id=? AND date<=? AND spend>0 ORDER BY date", (ad_id, until))


def _wfreq(rows: list[dict]) -> float | None:
    """Frecuencia media de los días dados, ponderada por impresiones."""
    imp = sum(_f(r["impressions"]) for r in rows)
    return (sum(_f(r["frequency"]) * _f(r["impressions"]) for r in rows) / imp) if imp else None


def _ctr(rows: list[dict]) -> float | None:
    imp = sum(_f(r["impressions"]) for r in rows)
    return (sum(_f(r["link_clicks"]) for r in rows) / imp) if imp else None


def _real_by_day(conn: sqlite3.Connection, asset: str) -> dict[str, int]:
    return {r["d"]: int(r["n"]) for r in _q(
        conn, """SELECT substr(approved_at,1,10) AS d, COUNT(*) AS n FROM sales
                 WHERE utm_content=? AND role='principal' AND status='aprobada' GROUP BY d""", (asset,))}


def _has_feedback(raw: Any) -> bool:
    if raw in (None, "", "null", "[]", "{}"):
        return False
    try:
        return bool(json.loads(raw))
    except (TypeError, ValueError):
        return True


def _approved_codes(conn: sqlite3.Connection) -> set[str]:
    """Códigos de piezas aprobadas de alguna oferta (texto o imagen)."""
    return {r["asset_code"] for r in _q(
        conn, """SELECT asset_code FROM info_assets WHERE asset_code IS NOT NULL AND offer_id IS NOT NULL
                 AND status IN ('aprobado','aprobada')""")}


def _unmatched_ads(conn: sqlite3.Connection, since: str | None, until: str) -> list[dict]:
    """Anuncios con gasto cuyo nombre no lleva código o lleva uno sin pieza aprobada: su gasto no entra en ninguna cuenta."""
    codes = _approved_codes(conn)
    out = []
    for r in _q(conn, """SELECT e.ad_id, e.name, e.asset_code, MAX(m.currency) AS currency, SUM(m.spend) AS spend
                         FROM ad_daily_metrics m JOIN ad_entities e ON e.ad_id=m.ad_id
                         WHERE m.date<=? AND m.date>=? GROUP BY e.ad_id HAVING SUM(m.spend)>0 ORDER BY e.ad_id""",
                (until, since or "")):
        if not r["asset_code"]:
            r["reason"] = "el nombre no lleva código [A<n>]"
        elif r["asset_code"] not in codes:
            r["reason"] = f"el código {r['asset_code']} no corresponde a ninguna pieza aprobada de una oferta"
        else:
            continue
        out.append(r)
    return out


def _sales_range(since: str | None, until: str) -> tuple[str, str]:
    return (since or "")[:10], until[:10]


def reconcile(conn: sqlite3.Connection, since: str | None, until: str, info_cfg: dict) -> dict:
    """Cruza lo que informa Meta con el libro de ventas (``sales``). Solo lee.

    Devuelve ``by_day`` y ``by_asset`` (compras Meta contra reales), ``orphans`` (ventas principales sin ``utm_content``
    que coincida con una pieza), ``ads_without_code`` y ``ads_unmatched`` (anuncios con gasto que no entran en ninguna
    cuenta), ``chargebacks`` (tasa por oferta y moneda contra ``audit.chargeback_warn`` y el techo de la plataforma),
    ``alerts`` (contracargos, regla R12) y ``money`` (gasto por moneda de cuenta contra ingresos netos de
    ``sales_core.summary`` por moneda de venta; convertido con ``info_economics`` o "sin tasa").
    """
    from info_economics import from_usd, to_usd  # perezosos
    import sales_core
    lo, hi = _sales_range(since, until)
    alert = float(val(info_cfg, "audit.meta_vs_real_alert", 1.4))
    codes_all = {r["asset_code"] for r in _q(conn, "SELECT asset_code FROM info_assets WHERE asset_code IS NOT NULL")}

    meta: dict[tuple[str, str | None], int] = {}
    for r in _q(conn, """SELECT m.date AS d, e.asset_code AS code, SUM(m.purchases) AS n FROM ad_daily_metrics m
                         LEFT JOIN ad_entities e ON e.ad_id=m.ad_id WHERE m.date>=? AND m.date<=? GROUP BY m.date, e.asset_code""",
                (lo, hi)):
        meta[(r["d"], r["code"])] = int(r["n"] or 0)
    real: dict[tuple[str, str | None], int] = {}
    for r in _q(conn, """SELECT substr(approved_at,1,10) AS d, utm_content AS code, COUNT(*) AS n FROM sales
                         WHERE role='principal' AND status='aprobada' AND substr(approved_at,1,10)>=?
                         AND substr(approved_at,1,10)<=? GROUP BY d, utm_content""", (lo, hi)):
        real[(r["d"], r["code"] or None)] = int(r["n"])
    by_day = [{"date": d, "asset_code": c, "meta_purchases": meta.get((d, c), 0), "real_purchases": real.get((d, c), 0)}
              for (d, c) in sorted(set(meta) | set(real), key=lambda k: (k[0], k[1] or ""))]
    by_asset: dict[str | None, dict] = {}
    for row in by_day:
        a = by_asset.setdefault(row["asset_code"], {"asset_code": row["asset_code"], "meta_purchases": 0, "real_purchases": 0})
        a["meta_purchases"] += row["meta_purchases"]
        a["real_purchases"] += row["real_purchases"]
    for a in by_asset.values():
        a["ratio"] = (a["meta_purchases"] / a["real_purchases"]) if a["real_purchases"] else None
        a["flagged"] = a["meta_purchases"] >= 3 and a["meta_purchases"] / max(a["real_purchases"], 1) > alert

    orphans = []
    for s in _q(conn, """SELECT platform, transaction_id, utm_content, gross, currency, approved_at, status FROM sales
                         WHERE role='principal' AND status!='cancelada' AND substr(COALESCE(approved_at,''),1,10)>=?
                         AND substr(COALESCE(approved_at,''),1,10)<=? ORDER BY approved_at, transaction_id""", (lo, hi)):
        code = (s["utm_content"] or "").strip()
        if code and code in codes_all:
            continue
        s["reason"] = "sin utm_content" if not code else f"utm_content {code} no coincide con ninguna pieza"
        orphans.append(s)

    unmatched = _unmatched_ads(conn, since, hi)
    chargebacks: list[dict] = []
    alerts: list[dict] = []
    warn = float(val(info_cfg, "audit.chargeback_warn", 0.005))
    for off in _q(conn, """SELECT DISTINCT o.id, o.platform FROM sales s JOIN info_offers o ON o.id=s.offer_id ORDER BY o.id"""):
        ceil = val(info_cfg, f"platforms.{off['platform']}.chargeback_ceiling")
        ceil = float(ceil) if isinstance(ceil, (int, float)) and not isinstance(ceil, bool) else None
        summ = sales_core.summary(conn, info_cfg, offer_id=off["id"], since=lo or None, until=f"{hi}T23:59:59")
        for cur, v in summ.items():
            orders = int(v["orders"])
            n_cb = int(round(v["chargeback_rate"] * orders))
            rate = v["chargeback_rate"]
            over_ceiling = ceil is not None and rate > ceil
            row = {"offer_id": off["id"], "platform": off["platform"], "currency": cur, "orders": orders,
                   "chargeback_orders": n_cb, "rate": rate, "warn": warn, "ceiling": ceil,
                   "over_warn": rate > warn, "over_ceiling": over_ceiling}
            chargebacks.append(row)
            if row["over_warn"] or over_ceiling:
                alerts.append({**row, "reason": (
                    f"contracargos: {n_cb} de {orders} pedidos ({rate * 100:.2f} %) en {off['platform']} ({cur}); aviso "
                    f"{warn * 100:.2f} %, techo de la plataforma "
                    f"{'sin dato' if ceil is None else f'{ceil * 100:.2f} %'}"
                    f"{'; supera el techo y la cuenta de cobro corre riesgo' if over_ceiling else ''}")})

    spend: dict[str, float] = {}
    for r in _q(conn, """SELECT currency, SUM(spend) AS s FROM ad_daily_metrics WHERE date>=? AND date<=? GROUP BY currency""",
                (lo, hi)):
        spend[r["currency"] or "?"] = float(r["s"] or 0)
    net = {cur: float(v["net"]) for cur, v in sales_core.summary(
        conn, info_cfg, since=lo or None, until=f"{hi}T23:59:59").items()}
    comparison = []
    for scur, sp in sorted(spend.items()):
        for rcur, rv in sorted(net.items()):
            if rcur.upper() == scur.upper():
                conv: float | None = rv
            else:
                usd = to_usd(rv, rcur, info_cfg)
                conv = None if usd is None else from_usd(usd, scur, info_cfg)
            comparison.append({"spend_currency": scur, "spend": sp, "revenue_currency": rcur, "net_revenue": rv,
                               "net_revenue_in_spend_currency": conv, "note": "" if conv is not None else "sin tasa"})
    return {"since": since, "until": until, "by_day": by_day,
            "by_asset": sorted(by_asset.values(), key=lambda a: a["asset_code"] or ""), "orphans": orphans,
            "ads_without_code": [a for a in unmatched if not a["asset_code"]], "ads_unmatched": unmatched,
            "chargebacks": chargebacks, "alerts": alerts,
            "money": {"spend": spend, "net_revenue": net, "comparison": comparison}}


def evaluate_rules(conn: sqlite3.Connection, run_date: str, info_cfg: dict) -> list[dict]:
    """Reglas R0 a R13. Inserta en ad_recommendations (sin duplicar por run_date, ad, regla).

    R1 aprobación del anuncio, R2 gasto sin plan, R3/R4 gasto sin ventas, R5 costo por compra sobre el objetivo, R6
    fatiga, R7 y R8 tramos del embudo por anuncio (consumidos de ``info_scorecard``), R9 inicio de pago bajo o checkout
    (nivel oferta: el checkout y la página son compartidos, así que se evalúa sobre el conjunto de anuncios de la oferta y
    sale una sola recomendación, ``ad_id`` = ``oferta:<id>``), R10 seguimiento dudoso, R11 candidato a escalar, R12
    contracargos (cuenta), R13 anuncio fuera de las cuentas del test por nombre. Con el seguimiento en duda (R10) no se
    aconseja apagar ni escalar ese anuncio (R3, R4, R5 y R11 suprimidas); en R9 sus cifras suman (misma cuenta que el
    scorecard) y la recomendación declara cuántos anuncios del conjunto tienen el seguimiento en duda.
    Un consejo principal por anuncio: si un anuncio tiene una recomendación de apagar, su diagnóstico de embudo (R7, R8)
    no sale aparte: va como nota dentro de la recomendación de apagar.
    """
    recs: list[dict] = []
    _LAST_CFG.clear()
    _LAST_CFG.update(info_cfg)
    _LAST_WARNINGS.clear()
    kill_x = float(val(info_cfg, "validate.kill_spend_multiple", 3))
    look_x = float(val(info_cfg, "validate.look_spend_multiple", 1.5))
    alert = float(val(info_cfg, "audit.meta_vs_real_alert", 1.4))
    over = val(info_cfg, "validate.cpa_over_target_kill", {})
    over_ratio = float(over.get("ratio", 0.5)) if isinstance(over, dict) else 0.5
    over_day = int(val(info_cfg, "audit.cpa_over_target_day", 10))
    fat_freq = float(val(info_cfg, "audit.fatigue_frequency", 3))
    fat_drop = float(val(info_cfg, "audit.fatigue_ctr_drop", 0.30))
    fat_win = int(val(info_cfg, "audit.fatigue_window_days", 3))
    min_clicks = int(val(info_cfg, "audit.min_clicks_lpv", 100))
    sc_days = int(val(info_cfg, "audit.scale_min_days", 3))
    sc_freq = float(val(info_cfg, "audit.scale_max_frequency", 2))
    sc_buys = int(val(info_cfg, "audit.scale_min_purchases", 10))
    sc_total = int(val(info_cfg, "audit.scale_min_total_days", 7))
    step = val(info_cfg, "audit.scale_step_pct", [20, 30]) or [20, 30]
    step_txt = f"{step[0]:g}–{step[-1]:g}"
    weekly_min = float(val(info_cfg, "validate.learning_events_week", 50))
    funnel_mod = _try("info_scorecard", "_funnel")
    diagnose = _try("info_scorecard", "_diagnose")
    if funnel_mod is None or diagnose is None:
        _LAST_WARNINGS.append("info_scorecard no disponible: R7, R8 y R9 (tramos del embudo) no se evaluaron")
    min_purch = int(val(info_cfg, "validate.min_purchases_validate", 10))
    rule_for = {"ITERAR_CREATIVO": ("R7", "iterar_creativo"), "ITERAR_PAGINA": ("R8", "revisar_pagina")}  # por anuncio
    rule_offer = {"ITERAR_OFERTA": "iterar_oferta", "REVISAR_CHECKOUT": "revisar_checkout"}                  # R9, por oferta
    offer_of = {r["asset_code"]: r["offer_id"] for r in _q(
        conn, "SELECT asset_code, offer_id FROM info_assets WHERE asset_code IS NOT NULL AND offer_id IS NOT NULL")}
    funnel_pending: dict[str, tuple[str, str, str, dict]] = {}
    by_offer: dict[int, dict] = {}

    for e in _q(conn, "SELECT * FROM ad_entities ORDER BY ad_id"):
        bad_status = str(e.get("effective_status") or "").upper() in ("DISAPPROVED", "WITH_ISSUES")
        if bad_status or _has_feedback(e.get("review_feedback_json")):
            fb = (e.get("review_feedback_json") or "")[:200] if _has_feedback(e.get("review_feedback_json")) else ""
            recs.append(_rec(e["ad_id"], "anuncio", "alerta", "R1",
                             f"Meta no tiene el anuncio en regla (estado {e.get('effective_status') or 'sin dato'}"
                             f"{'; motivos: ' + fb if fb else ''}); revisar en el administrador "
                             f"de anuncios antes de seguir gastando",
                             {"effective_status": e.get("effective_status"), "asset_code": e.get("asset_code")}))

    for acc in _q(conn, "SELECT * FROM ad_accounts ORDER BY account_id"):
        status = acc.get("account_status")
        if status is not None and str(status) != "1":
            recs.append(_rec(acc["account_id"], "cuenta", "alerta", "R0",
                             f"cuenta con estado {status} (distinto de 1 = activa); motivo de desactivación: "
                             f"{acc.get('disable_reason') or 'sin dato'}",
                             {"account_status": status, "disable_reason": acc.get("disable_reason")}))

    for e in _q(conn, "SELECT DISTINCT ad_id FROM ad_daily_metrics WHERE date<=? ORDER BY ad_id", (run_date,)):
        s = ad_summary(conn, e["ad_id"], info_cfg, run_date)
        if s["spend"] <= 0:
            continue
        cur = s["currency"]
        m = {k: s[k] for k in ("spend", "days", "meta_purchases", "real_purchases", "target_cpa", "currency",
                               "asset_code")}

        exps = _experiments_for_asset(conn, s["asset_code"])
        if exps and not any(_plan_approved(conn, x["id"]) for x in exps):
            recs.append(_rec(s["ad_id"], "anuncio", "alerta", "R2",
                             f"gasto sin plan aprobado: {_money(s['spend'], cur)} en {s['asset_code']}, del experimento "
                             f"{exps[0]['id']} que no tiene aprobar_plan_test vigente", m))

        r10 = False
        if s["meta_purchases"] >= 3 and s["meta_purchases"] / max(s["real_purchases"], 1) > alert:
            r10 = True
            recs.append(_rec(s["ad_id"], "anuncio", "revisar_seguimiento", "R10",
                             f"Meta cuenta {s['meta_purchases']} compras y las ventas reales son {s['real_purchases']} "
                             f"(razón {s['meta_purchases'] / max(s['real_purchases'], 1):.2f} > {alert}); revisar "
                             f"píxel, CAPI y utm_content; con el seguimiento en duda no se aconseja apagar ni escalar este "
                             f"anuncio (R3, R4, R5 y R11 suprimidas)", m))

        # R13: el gasto de un anuncio sin código (o con un código sin pieza aprobada) no entra en ninguna cuenta del test
        codes_ok = _approved_codes(conn)
        if not s["asset_code"] or s["asset_code"] not in codes_ok:
            why = ("el nombre no lleva código [A<n>]" if not s["asset_code"] else
                   f"el código {s['asset_code']} no corresponde a ninguna pieza aprobada de una oferta")
            recs.append(_rec(s["ad_id"], "anuncio", "revisar_nombre", "R13",
                             f"{_money(s['spend'], cur)} de gasto fuera de las cuentas del test: {why}; "
                             f"renombrar el anuncio con el código de su pieza", m))

        # R6: fatiga (frecuencia alta y caída del CTR de enlace entre los primeros y los últimos días)
        days_rows = _spend_days(conn, s["ad_id"], run_date)
        if len(days_rows) >= 2 * fat_win:
            first, last = days_rows[:fat_win], days_rows[-fat_win:]
            c0, c1, fq = _ctr(first), _ctr(last), _wfreq(last)
            if c0 and c1 is not None and fq is not None and fq > fat_freq and c1 <= (1 - fat_drop) * c0:
                recs.append(_rec(s["ad_id"], "anuncio", "renovar_creativo", "R6",
                                 f"frecuencia {fq:.2f} > {fat_freq:g} y el CTR de enlace bajó de {c0 * 100:.2f} % "
                                 f"a {c1 * 100:.2f} % (caída de {100 * (1 - c1 / c0):.0f} %, umbral {fat_drop * 100:.0f} %): "
                                 f"el público ya vio demasiado esta pieza", {**m, "frequency": fq}))

        # R7 a R9: primer tramo del embudo bajo su umbral (lógica de info_scorecard, no duplicada)
        if funnel_mod is not None and diagnose is not None:
            fm = {"impressions": s["impressions"], "link_clicks": s["link_clicks"],
                  "landing_page_views": s["landing_page_views"], "initiate_checkouts": s["initiate_checkouts"]}
            fun = funnel_mod(fm, s["real_purchases"])
            if s["link_clicks"] < min_clicks:
                fun["lpv_rate"] = None  # con pocos clics la tasa de carga no es confiable
            diag = diagnose(fun, fm, s["real_purchases"], min_purch, info_cfg)
            if diag and diag[0] in rule_for:
                rid, act = rule_for[diag[0]]
                funnel_pending[s["ad_id"]] = (rid, act, diag[1], {**m, "funnel": fun})
            # R9 se evalua sobre la oferta con todos sus anuncios con gasto (la misma cuenta que el scorecard del experimento);
            # los que tienen el seguimiento en duda (R10) suman, y la recomendacion lo declara
            oid = offer_of.get(s["asset_code"])
            if oid is not None:
                o = by_offer.setdefault(int(oid), {"ads": [], "r10": [], "codes": {}, "fm": {k: 0.0 for k in fm}})
                o["ads"].append(s["ad_id"])
                if r10:
                    o["r10"].append(s["ad_id"])
                o["codes"][s["asset_code"]] = s["real_purchases"]  # las ventas reales son por pieza: no se cuentan dos veces
                for k in fm:
                    o["fm"][k] += float(fm[k] or 0)

        t = s["target_cpa"]
        if r10:
            continue  # seguimiento en duda: ningun consejo de apagar/escalar (R3/R4/R5/R11) para este anuncio
        if t is None:
            continue  # sin objetivo R3/R4/R5/R11 no se evalúan; el motivo queda en s["notes"] y en el reporte

        # R5: costo por compra real muy por encima del objetivo desde el día configurado
        if s["real_purchases"] > 0 and s["days"] >= over_day and s["cpa_real"] > t * (1 + over_ratio):
            recs.append(_rec(s["ad_id"], "anuncio", "apagar", "R5",
                             f"día {s['days']} (desde el día {over_day}): costo por compra real {_money(s['cpa_real'], cur)} > "
                             f"{_money(t * (1 + over_ratio), cur)} (objetivo {_money(t, cur)} más {over_ratio * 100:.0f} %)", m))

        # R11: candidato a escalar (nunca devuelve otra acción)
        n_sharing = _q1(conn, """SELECT COUNT(DISTINCT e.ad_id) AS n FROM ad_entities e JOIN ad_daily_metrics d ON d.ad_id=e.ad_id
                                 WHERE e.asset_code=? AND d.spend>0 AND d.date<=?""", (s["asset_code"], run_date))["n"]
        if n_sharing > 1:
            s["notes"].append(f"código {s['asset_code']} compartido por {n_sharing} anuncios: R11 no se evalúa")
        elif s["real_purchases"] >= sc_buys and s["days"] >= sc_total and s["cpa_real"] is not None \
                and s["cpa_real"] <= t and len(days_rows) >= sc_days:
            real_day = _real_by_day(conn, s["asset_code"])
            tail = days_rows[-sc_days:]
            day_cpas = [(r["date"], (_f(r["spend"]) / real_day[r["date"]]) if real_day.get(r["date"]) else None)
                        for r in tail]
            fq = _wfreq(tail)
            if all(c is not None and c <= t for _, c in day_cpas) and fq is not None and fq < sc_freq:
                per_week = s["meta_purchases"] / (max(s["days"], 1) / 7.0)
                limited = per_week < weekly_min
                recs.append(_rec(s["ad_id"], "anuncio", "candidato_escalar", "R11",
                                 f"los últimos {sc_days} días con costo por compra real <= objetivo {_money(t, cur)} "
                                 f"({', '.join(f'{c:.2f}' for _, c in day_cpas)} {cur or ''}), frecuencia {fq:.2f} < {sc_freq:g}, "
                                 f"{s['real_purchases']} compras reales en {s['days']} días; subir +{step_txt} % a mano"
                                 f"{'; aprendizaje limitado: ' + f'{per_week:.1f} compras por semana, menos de {weekly_min:g}' if limited else ''}",
                                 {**m, "frequency": fq, "purchases_per_week": round(per_week, 2),
                                  "learning_limited": limited}))
        if s["real_purchases"] == 0:
            if s["spend"] >= kill_x * t:
                recs.append(_rec(s["ad_id"], "anuncio", "apagar", "R4",
                                 f"gasto {_money(s['spend'], cur)} >= {kill_x:g} x objetivo {_money(t, cur)} "
                                 f"y 0 ventas reales", m))
            elif s["spend"] >= look_x * t and s["spend"] < kill_x * t:
                recs.append(_rec(s["ad_id"], "anuncio", "mirar", "R3",
                                 f"gasto {_money(s['spend'], cur)} >= {look_x:g} x objetivo {_money(t, cur)} "
                                 f"y 0 ventas reales", m))

    # R7 y R8: un consejo principal por anuncio; si el anuncio se apaga, el diagnostico del embudo va como nota
    for ad_id, (rid, act, text, mtr) in funnel_pending.items():
        kill = [r for r in recs if r["ad_id"] == ad_id and r["action"] == "apagar"]
        if kill:
            kill[0]["reason"] += f". Nota del embudo ({rid}): {text}"
            kill[0]["metrics"] = {**kill[0]["metrics"], "funnel_note": {"rule_id": rid, "action": act, "reason": text}}
        else:
            recs.append(_rec(ad_id, "anuncio", act, rid, text, mtr))

    # R9: una sola recomendacion por oferta, sobre el conjunto de sus anuncios (el checkout y la oferta son compartidos)
    if funnel_mod is not None and diagnose is not None:
        for oid, o in sorted(by_offer.items()):
            orders = sum(o["codes"].values())
            fun = funnel_mod(o["fm"], orders)
            if o["fm"]["link_clicks"] < min_clicks:
                fun["lpv_rate"] = None
            diag = diagnose(fun, o["fm"], orders, min_purch, info_cfg)
            if diag and diag[0] in rule_offer:
                doubt = (f"; entre ellos, {len(o['r10'])} con el seguimiento en duda (R10): confirmar el píxel antes "
                         "de tocar el checkout" if o["r10"] else "")
                recs.append(_rec(f"oferta:{oid}", "oferta", rule_offer[diag[0]], "R9",
                                 f"oferta {oid}, sobre {len(o['ads'])} anuncio(s) con gasto: {diag[1]}{doubt}",
                                 {"offer_id": oid, "ads": o["ads"], "ads_r10": o["r10"], "funnel": fun, "orders": orders}))

    # R12: contracargos del libro de ventas (alerta de cuenta; el libro no distingue cuenta publicitaria)
    try:
        rec_alerts = reconcile(conn, None, run_date, info_cfg)["alerts"]
    except Exception as exc:  # noqa: BLE001 - la conciliación nunca tumba las demás reglas, pero se declara
        rec_alerts = []
        _LAST_WARNINGS.append(f"R12 no se evaluó: {exc}")
    if rec_alerts:
        first_acc = _q1(conn, "SELECT account_id FROM ad_accounts ORDER BY account_id") or {"account_id": "libro_de_ventas"}
        recs.append(_rec(first_acc["account_id"], "cuenta", "alerta", "R12", " | ".join(a["reason"] for a in rec_alerts),
                         {"chargebacks": [{k: a[k] for k in ("platform", "currency", "orders", "chargeback_orders", "rate",
                                                             "warn", "ceiling")} for a in rec_alerts]}))

    for r in recs:
        conn.execute(
            """INSERT OR IGNORE INTO ad_recommendations(run_date, ad_id, level, action, rule_id, reason, metrics_json, status)
               VALUES(?,?,?,?,?,?,?, 'pendiente')""",
            (run_date, r["ad_id"], r["level"], r["action"], r["rule_id"], r["reason"],
             json.dumps(r["metrics"], ensure_ascii=False)))
    conn.commit()
    return recs


# --------------------------------------------------------------------------- reporte

def _pct(x: float | None) -> str:
    return "sin dato" if x is None else f"{100 * x:.1f} %"


def _reconcile_html(rc: dict, info_cfg: dict) -> str:
    alert = float(val(info_cfg, "audit.meta_vs_real_alert", 1.4))
    out = "<h3>Compras que informa Meta contra ventas reales, por pieza</h3>" + table(
        ["Pieza", "Compras Meta", "Compras reales", "Razón Meta / real", "Estado"],
        [(a["asset_code"] or "sin código", a["meta_purchases"], a["real_purchases"],
          "sin ventas" if a["ratio"] is None else f"{a['ratio']:.2f}",
          f"Meta supera {alert:g} veces lo real" if a["flagged"] else "") for a in rc["by_asset"]],
        numeric_cols=(1, 2, 3)) if rc["by_asset"] else note_box("Sin compras en el período.", "teal")
    if rc["by_day"]:
        out += "<h3>Por día y pieza</h3>" + table(
            ["Fecha", "Pieza", "Compras Meta", "Compras reales"],
            [(r["date"], r["asset_code"] or "sin código", r["meta_purchases"], r["real_purchases"]) for r in rc["by_day"]],
            numeric_cols=(2, 3))
    out += f"<h3>Ventas huérfanas ({len(rc['orphans'])})</h3>"
    out += table(["Plataforma", "Transacción", "Fecha", "Importe", "Motivo"],
                 [(o["platform"], o["transaction_id"], (o["approved_at"] or "")[:10], _money(o["gross"], o["currency"]),
                   o["reason"]) for o in rc["orphans"]], numeric_cols=(3,)) if rc["orphans"] else note_box(
        "Todas las ventas principales traen un utm_content que coincide con una pieza.", "teal")
    out += f"<h3>Anuncios fuera de las cuentas del test ({len(rc['ads_unmatched'])})</h3>"
    out += table(["Anuncio", "Nombre", "Gasto", "Motivo"],
                 [(a["ad_id"], a["name"] or "", _money(a["spend"], a["currency"]), a["reason"]) for a in rc["ads_unmatched"]],
                 numeric_cols=(2,)) if rc["ads_unmatched"] else note_box(
        "Todos los anuncios con gasto llevan el código de una pieza aprobada.", "teal")
    out += "<h3>Contracargos</h3>" + (table(
        ["Plataforma", "Moneda", "Pedidos", "Contracargos", "Tasa", "Aviso", "Techo de la plataforma", "Estado"],
        [(c["platform"], c["currency"], c["orders"], c["chargeback_orders"], f"{c['rate'] * 100:.2f} %",
          f"{c['warn'] * 100:.2f} %", "sin dato" if c["ceiling"] is None else f"{c['ceiling'] * 100:.2f} %",
          "supera el techo" if c["over_ceiling"] else "supera el aviso" if c["over_warn"] else "normal")
         for c in rc["chargebacks"]], numeric_cols=(2, 3, 4, 5, 6)) if rc["chargebacks"] else note_box(
        "Sin ventas con oferta asignada.", "teal"))
    out += "<h3>Gasto contra ingresos netos</h3>" + (table(
        ["Gasto en", "Gasto", "Ingreso neto en", "Ingreso neto", "Ingreso neto en la moneda del gasto"],
        [(c["spend_currency"], _money(c["spend"], c["spend_currency"]), c["revenue_currency"],
          _money(c["net_revenue"], c["revenue_currency"]),
          "sin tasa" if c["net_revenue_in_spend_currency"] is None else
          _money(c["net_revenue_in_spend_currency"], c["spend_currency"])) for c in rc["money"]["comparison"]],
        numeric_cols=(1, 3, 4)) if rc["money"]["comparison"] else note_box("Sin gasto o sin ventas para comparar.", "teal"))
    return out


def write_audit_report(conn: sqlite3.Connection, run_date: str, reports_dir: Any) -> Path:
    accounts = _q(conn, "SELECT * FROM ad_accounts ORDER BY account_id")
    recs = _q(conn, "SELECT * FROM ad_recommendations WHERE run_date=? ORDER BY action, rule_id, ad_id", (run_date,))
    info_cfg: dict = dict(_LAST_CFG)
    if not info_cfg:
        try:
            info_cfg = load_info_config()
        except (OSError, ValueError):
            pass
    ads = [e["ad_id"] for e in _q(conn, "SELECT DISTINCT ad_id FROM ad_daily_metrics WHERE date<=? ORDER BY ad_id",
                                  (run_date,))]
    sums = [ad_summary(conn, a, info_cfg, run_date) for a in ads]

    sec1 = table(["Cuenta", "Nombre", "Moneda", "Zona horaria", "Estado", "Motivo"],
                 [(a["account_id"], a.get("name") or "", a.get("currency") or "", a.get("timezone_name") or "",
                   "activa" if str(a.get("account_status")) == "1" else f"estado {a.get('account_status')}",
                   a.get("disable_reason") or "") for a in accounts])
    n_kill = sum(1 for r in recs if r["action"] == "apagar")
    kpis = kpi_band([{"label": "Recomendaciones", "value": len(recs)},
                     {"label": "Apagar", "value": n_kill, "tone": "accent" if n_kill else ""},
                     {"label": "Anuncios con gasto", "value": len([s for s in sums if s["spend"] > 0])}])
    rec_html = ""
    for action in sorted({r["action"] for r in recs}):
        grp = [r for r in recs if r["action"] == action]
        rec_html += f"<h3>{esc(action)} ({len(grp)})</h3>" + table(
            ["Regla", "Anuncio", "Nivel", "Motivo", "Estado"],
            [(r["rule_id"], r["ad_id"], r["level"], r["reason"], r["status"]) for r in grp])
    if not recs:
        rec_html = note_box("Sin recomendaciones para esta fecha.", "teal")
    notes = [f"{s['ad_id']} ({s['asset_code'] or 'sin código'}): {'; '.join(s['notes'])}" for s in sums if s["notes"]]
    if notes:
        rec_html += note_box("Reglas no evaluadas por falta de dato: " + " | ".join(notes), "warn")
    sec3 = table(
        ["Anuncio", "Asset", "Gasto", "CTR enlace", "LPV / clics", "IC / LPV", "Compras Meta", "Compras reales",
         "CPA real", "CPA objetivo"],
        [(s["name"] or s["ad_id"], s["asset_code"] or "", _money(s["spend"], s["currency"]),
          "sin dato" if s["ctr_link_pct"] is None else f"{s['ctr_link_pct']:.2f} %",
          _pct(s["lpv_rate"]), _pct(s["ic_rate"]), s["meta_purchases"], s["real_purchases"],
          _money(s["cpa_real"], s["currency"]) if s["cpa_real"] is not None else "sin ventas",
          _money(s["target_cpa"], s["currency"])) for s in sums],
        numeric_cols=(2, 3, 4, 5, 6, 7, 8, 9))
    sec4 = note_box("Esta máquina no modifica campañas: aplicar a mano en Ads Manager.", "warn")
    first_day = min((r["date"] for r in _q(conn, "SELECT date FROM ad_daily_metrics")), default=None)
    try:
        sec5 = _reconcile_html(reconcile(conn, first_day, run_date, info_cfg), info_cfg)
    except Exception as exc:  # noqa: BLE001 - un fallo de la conciliación no impide el reporte
        sec5 = note_box(f"No se pudo conciliar con el libro de ventas: {exc}", "warn")
    html = render_page(
        f"Auditoría de campañas {run_date}", "AUDITORÍA META", "Solo lectura: recomendaciones con regla, motivo y cifras.",
        [{"num": "01", "title": "Cuenta", "html": sec1},
         {"num": "02", "title": "Recomendaciones por acción", "html": kpis + rec_html},
         {"num": "03", "title": "Por anuncio", "html": sec3},
         {"num": "04", "title": "Alcance", "html": sec4},
         {"num": "05", "title": "Conciliación", "html": sec5}],
        nav=[("Índice", "index.html")])
    return write_report(f"auditoria-{run_date}", html, reports_dir)


# --------------------------------------------------------------------------- etapa

def run_stage(ctx: Any) -> dict:
    args = getattr(ctx, "args", None)
    info_cfg = getattr(ctx, "info_cfg", None) or load_info_config()
    conn = ctx.conn
    warnings: list[str] = []
    if getattr(args, "live_meta", False):
        fetch = _try("meta_insights", "fetch_to_db")
        if fetch is None:
            return {"status": "skipped", "summary": "meta_insights no disponible: no se pudo leer Meta en vivo",
                    "data": {}}
        loaded = fetch(conn, info_cfg)
    elif getattr(args, "insights_json", None):
        loaded = load_insights(conn, [Path(p) for p in args.insights_json], info_cfg, source="fixture")
    else:
        return {"status": "skipped", "summary": "sin --insights-json ni --live-meta: no hay insights que auditar",
                "data": {}}

    last = _q1(conn, "SELECT MAX(date) AS d FROM ad_daily_metrics")
    run_date = (last or {}).get("d")
    if not run_date:
        return {"status": "skipped", "summary": "sin metricas diarias tras la carga", "data": {"loaded": loaded}}
    recs = evaluate_rules(conn, run_date, info_cfg)
    warnings.extend(_LAST_WARNINGS)

    running: list[int] = []
    for e in _q(conn, "SELECT * FROM experiments WHERE info_offer_id IS NOT NULL"):
        if not _plan_approved(conn, e["id"]):
            continue
        if e["status"] in DECIDED_STATUSES:  # lo que una persona decidio (decide.record) no se reabre ni se reevalua
            continue
        spent = _q1(conn, """SELECT COALESCE(SUM(m.spend),0) AS s FROM ad_daily_metrics m
                             JOIN ad_entities en ON en.ad_id=m.ad_id JOIN info_assets a ON a.asset_code=en.asset_code
                             WHERE a.offer_id=? AND m.date<=?""", (e["info_offer_id"], run_date))["s"]
        if spent > 0:
            if e["status"] not in ("EN_CURSO", "ITERANDO"):  # ITERANDO lo puso una persona: se sigue midiendo sin tocar el estado
                conn.execute("UPDATE experiments SET status='EN_CURSO', started_at=COALESCE(started_at, ?) WHERE id=?",
                             (now_iso(), e["id"]))
            running.append(int(e["id"]))
    conn.commit()

    evals: dict[str, Any] = {}
    if running:
        evaluate = _try("info_scorecard", "evaluate_info")
        if evaluate is None:
            warnings.append("info_scorecard no disponible: experimentos EN_CURSO sin evaluar")
        else:
            for xid in running:
                try:
                    evals[str(xid)] = evaluate(conn, xid, None, info_cfg)
                except Exception as exc:  # noqa: BLE001 - un experimento roto no tumba la auditoria
                    warnings.append(f"evaluate_info fallo en el experimento {xid}: {exc}")

    report = write_audit_report(conn, run_date, getattr(ctx, "reports_dir", None))
    n_kill = sum(1 for r in recs if r["action"] == "apagar")
    return {"status": "partial" if warnings else "ok",
            "summary": f"{len(recs)} recomendaciones ({n_kill} apagar)" + (f"; {'; '.join(warnings)}" if warnings else ""),
            "data": {"run_date": run_date, "loaded": loaded, "recommendations": recs, "experiments_running": running,
                     "evaluations": evals, "report": str(report), "warnings": warnings}}
