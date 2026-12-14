#!/usr/bin/env python3
"""Estimacion indirecta del desempeno de un producto ajeno (M2-P1).

IMPORTANTE: esto es una INFERENCIA, no un dato. La Biblioteca de Anuncios no da gasto ni alcance fuera de la UE y que
un anuncio dure no prueba que venda. La salida siempre es un rango con su confianza y las senales que lo sostienen;
nunca una cifra de ventas. "Sin dato" se guarda como low/high NULL con su motivo, jamas como 0.

API publica:
    record_activity_snapshot(conn, niche_slug) -> int
    estimate_detected(conn, detected_id, info_cfg, rankings=None) -> list[dict]
    load_rankings(path) -> list[dict]
    run_stage(ctx) -> dict

Notas de esquema: info_estimates.detected_id es NOT NULL, asi que los snapshots de actividad (que el plan quiere con
NULL) se guardan con detected_id = 0 (centinela; no existe ficha 0). Se distinguen por signal='active_ads_snapshot'.
Opcional para el ciclo: ninguna etapa posterior depende de estas filas.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from common import esc, now_iso, render_page, slugify, table, write_report
from info_config import load_info_config, meta, val

SNAPSHOT_SIGNAL = "active_ads_snapshot"
SNAPSHOT_DETECTED_ID = 0  # centinela: detected_id es NOT NULL en el esquema
INFERENCE_NOTE = ("Inferencia, no dato: la permanencia mide supervivencia del anuncio, no venta; "
                  "fuera de la UE no hay gasto ni alcance.")
RANKING_METRICS = {"temperatura": "estimate.hotmart_temperature_band", "gravity": "estimate.clickbank_gravity_band"}


# ----------------------------------------------------------------------------- utilidades

def _conf_num(cfg: dict, label: str | None) -> float | None:
    """Etiqueta de confianza (A/B/C/opinion) -> REAL guardado en info_estimates.confidence (NULL = desconocida)."""
    if not label:
        return None
    scale = val(cfg, "estimate.confidence_scale", {"A": 0.9, "B": 0.7, "C": 0.5, "opinion": 0.3}) or {}
    v = scale.get(label)
    return float(v) if v is not None else None


def _conf_label(cfg: dict, dotted: str, default: str | None) -> str | None:
    m = meta(cfg, dotted)
    return m["confidence"] if m else default


def _date(s: str | None) -> str:
    return (s or now_iso())[:10]


def _days_between(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _json_obj(raw: Any) -> dict:
    try:
        obj = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


# ----------------------------------------------------------------------------- snapshots

def record_activity_snapshot(conn: sqlite3.Connection, niche_slug: str) -> int:
    """Una fila por competidor no irrelevante con sus anuncios activos de hoy. Devuelve cuantas filas inserto."""
    today = _date(None)
    comps = conn.execute("SELECT id FROM competitors WHERE niche_slug=? AND COALESCE(relevance,'unknown')!='irrelevant'",
                         (niche_slug,)).fetchall()
    inserted = 0
    for c in comps:
        src = f"competitor:{c['id']}"
        if conn.execute("SELECT 1 FROM info_estimates WHERE signal=? AND source=? AND substr(estimated_at,1,10)=?",
                        (SNAPSHOT_SIGNAL, src, today)).fetchone():
            continue
        n = conn.execute("SELECT COUNT(*) FROM ads WHERE niche_slug=? AND competitor_id=? AND is_active=1",
                         (niche_slug, c["id"])).fetchone()[0]
        conn.execute("INSERT INTO info_estimates(detected_id, estimated_at, signal, low, high, unit, method, source,"
                     " confidence, no_data_reason) VALUES(?,?,?,?,?,?,?,?,?,NULL)",
                     (SNAPSHOT_DETECTED_ID, now_iso(), SNAPSHOT_SIGNAL, n, n, "anuncios", "snapshot", src, None))
        inserted += 1
    conn.commit()
    return inserted


# ----------------------------------------------------------------------------- rankings

def _validate_ranking(r: Any, idx: int) -> dict:
    if not isinstance(r, dict):
        raise ValueError(f"ranking #{idx}: debe ser un objeto")
    if not str(r.get("captured_by") or "").strip():
        raise ValueError(f"ranking #{idx}: falta captured_by (quien lo cargo a mano)")
    if r.get("metric") not in RANKING_METRICS:
        raise ValueError(f"ranking #{idx}: metrica desconocida {r.get('metric')!r} (validas: {', '.join(RANKING_METRICS)})")
    if not str(r.get("product_key") or "").strip():
        raise ValueError(f"ranking #{idx}: falta product_key")
    try:
        float(r.get("value"))
    except (TypeError, ValueError):
        raise ValueError(f"ranking #{idx}: value debe ser numerico") from None
    return r


def load_rankings(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: la raiz debe ser una lista de rankings")
    return [_validate_ranking(r, i) for i, r in enumerate(data)]


# ----------------------------------------------------------------------------- estimacion

def _row(signal: str, low: float | None, high: float | None, unit: str | None, method: str | None, source: str | None,
         conf: str | None, reason: str | None = None) -> dict:
    return {"signal": signal, "low": low, "high": high, "unit": unit, "method": method, "source": source,
            "confidence_label": conf, "no_data_reason": reason}


def _trend(conn: sqlite3.Connection, competitor_id: int | None, cfg: dict) -> dict:
    nd = lambda why: _row("tendencia", None, None, "cociente", None, None, None, why)  # noqa: E731
    if competitor_id is None:
        return nd("sin competidor asociado: no hay snapshots")
    src = f"competitor:{competitor_id}"
    snaps = conn.execute("SELECT estimated_at, low FROM info_estimates WHERE signal=? AND source=? ORDER BY estimated_at DESC, id DESC",
                         (SNAPSHOT_SIGNAL, src)).fetchall()
    if len(snaps) < 2:
        return nd("un solo snapshot: la tendencia no se puntúa" if snaps else "sin snapshots de actividad")
    gap = int(val(cfg, "estimate.trend_min_gap_days", 3))
    last = snaps[0]
    prev = next((s for s in snaps[1:] if _days_between(s["estimated_at"], last["estimated_at"]) >= gap), None)
    if prev is None:
        return nd(f"snapshots separados por menos de {gap} días: la tendencia no se puntúa")
    a, b = float(prev["low"]), float(last["low"])
    if a == 0:
        if b == 0:
            ratio, word = 1.0, "estable"
        else:
            return nd("el snapshot previo tenía 0 anuncios: el cociente no está definido")
    else:
        ratio = b / a
        word = ("sube" if ratio >= float(val(cfg, "estimate.trend_up_ratio", 1.2))
                else "baja" if ratio <= float(val(cfg, "estimate.trend_down_ratio", 0.8)) else "estable")
    return _row("tendencia", round(ratio, 3), round(ratio, 3), "cociente", word,
                f"{src}: {prev['estimated_at'][:10]} ({int(a)}) -> {last['estimated_at'][:10]} ({int(b)})",
                _conf_label(cfg, "estimate.trend_up_ratio", "opinion"))


def _band_reading(value: float, band: Any) -> str:
    lo, hi = band[0], band[1]
    return "bajo_banda" if value < lo else "sobre_banda" if value > hi else "en_banda"


def estimate_detected(conn: sqlite3.Connection, detected_id: int, info_cfg: dict,
                      rankings: list[dict] | None = None) -> list[dict]:
    """Borra y reescribe las estimaciones de la ficha. Devuelve las filas escritas (con confidence_label)."""
    cfg = info_cfg
    rankings = [_validate_ranking(r, i) for i, r in enumerate(rankings or [])]
    d = conn.execute("SELECT * FROM info_detected WHERE id=?", (detected_id,)).fetchone()
    if d is None:
        raise ValueError(f"ficha {detected_id} inexistente")
    sig = _json_obj(d["signals_json"])
    try:
        ad_ids = json.loads(d["ad_ids_json"] or "[]")
    except ValueError:
        ad_ids = []
    ads = []
    if ad_ids:
        q = ",".join("?" * len(ad_ids))
        ads = conn.execute(f"SELECT * FROM ads WHERE niche_slug=? AND ad_archive_id IN ({q})",
                           [d["niche_slug"], *map(str, ad_ids)]).fetchall()
    out: list[dict] = []

    # permanencia
    days = max([a["days_active"] or 0 for a in ads] or [0])
    if days > 0:
        out.append(_row("permanencia", days, days, "días", sig.get("label") or "sin etiqueta",
                        f"ads:{len(ads)} anuncios de la ficha", "C"))
    else:
        out.append(_row("permanencia", None, None, "días", None, None, None, "ningún anuncio de la ficha trae fecha de inicio"))

    # variantes
    var = max([max(a["copy_variant_count"] or 0, a["duplicate_count"] or 0) for a in ads] or [0])
    if var > 0:
        out.append(_row("variantes", var, var, "copias", "máximo entre variantes de copy y duplicados",
                        f"ads:{len(ads)} anuncios de la ficha", "C"))
    else:
        out.append(_row("variantes", None, None, "copias", None, None, None, "sin variantes ni duplicados observados"))

    # tendencia
    out.append(_trend(conn, d["competitor_id"], cfg))

    # gasto UE modelado
    reach_ads = [a for a in ads if (a["eu_total_reach"] or 0) > 0]
    if reach_ads:
        reach = sum(a["eu_total_reach"] for a in reach_ads)
        fmin, fmax = val(cfg, "estimate.eu_frequency_range", [1.2, 2.5])
        cmin, cmax = val(cfg, "estimate.eu_cpm_eur_range", [4, 10])
        out.append(_row("gasto_ue_modelado", reach * fmin * cmin / 1000, reach * fmax * cmax / 1000, "EUR",
                        "modelado: alcance UE × frecuencia × CPM",
                        f"ads:{len(reach_ads)} anuncios con alcance UE (suma {reach}); supuestos de estimate.*", None))
    else:
        out.append(_row("gasto_ue_modelado", None, None, "EUR", None, None, None,
                        "no entregó en la UE: sin dato, no es cero"))

    # rankings cargados a mano
    keys = {k for k in (d["product_key"], d["checkout_url"]) if k}
    for r in rankings:
        if r["product_key"] not in keys:
            continue
        dotted = RANKING_METRICS[r["metric"]]
        band = val(cfg, dotted, None)
        v = float(r["value"])
        reading = _band_reading(v, band) if band else "sin_banda"
        note = "; Hotmart: incluye reembolsos, fórmula no publicada" if r.get("platform") == "hotmart" or r["metric"] == "temperatura" else ""
        out.append(_row("ranking_plataforma", v, v, "puntos", r["metric"],
                        f"manual:{r['captured_by']}@{r.get('captured_at') or 's/f'} | banda {band}: {reading}{note}",
                        _conf_label(cfg, dotted, "C")))
    if not any(o["signal"] == "ranking_plataforma" for o in out):
        out.append(_row("ranking_plataforma", None, None, None, None, None, None,
                        "sin ranking cargado a mano para este producto"))

    now = now_iso()
    conn.execute("DELETE FROM info_estimates WHERE detected_id=?", (detected_id,))
    for o in out:
        conn.execute("INSERT INTO info_estimates(detected_id, estimated_at, signal, low, high, unit, method, source,"
                     " confidence, no_data_reason) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (detected_id, now, o["signal"], o["low"], o["high"], o["unit"], o["method"], o["source"],
                      _conf_num(cfg, o["confidence_label"]), o["no_data_reason"]))
    with_data = [o["signal"] for o in out if o["low"] is not None]
    no_data = [o["signal"] for o in out if o["low"] is None]
    parts = []
    for o in out:
        if o["low"] is None:
            parts.append(f"{o['signal']}: sin dato ({o['no_data_reason']})")
        elif o["low"] == o["high"]:
            parts.append(f"{o['signal']}: {o['low']:g} {o['unit'] or ''}".strip())
        else:
            parts.append(f"{o['signal']}: {o['low']:.2f} a {o['high']:.2f} {o['unit']}")
    sig["estimate"] = {"signals_with_data": len(with_data), "no_data": no_data,
                       "summary": INFERENCE_NOTE + " " + "; ".join(parts) + ".",
                       "signals": [{"signal": o["signal"], "confidence": o["confidence_label"] or "desconocida"} for o in out]}
    conn.execute("UPDATE info_detected SET signals_json=?, updated_at=? WHERE id=?",
                 (json.dumps(sig, ensure_ascii=False), now, detected_id))
    conn.commit()
    return out


# ----------------------------------------------------------------------------- reporte

LIMITS = [
    "Todo lo que sigue es inferencia, no dato: cada fila es un rango con su método, su fuente y su confianza.",
    "La permanencia mide supervivencia, no venta: que un anuncio dure no prueba que el producto venda.",
    "Fuera de la UE no hay gasto: la Biblioteca de Anuncios no publica alcance ni gasto fuera de la UE. Donde no hay dato "
    "se escribe \"sin dato\" con el motivo, nunca cero.",
    "El gasto UE es un modelo (alcance × frecuencia × CPM con supuestos de configuración), no una medición.",
    "La tendencia compara dos fotos de actividad separadas por varios días; con una sola foto no se puntúa.",
    "Los rankings de plataforma se cargan a mano con quien los cargó y su fecha. La temperatura de Hotmart incluye "
    "reembolsos y su fórmula no está publicada.",
    "Las fotos de actividad del nicho cuentan anuncios por competidor; no son productos y aparecen aparte en la sección 02.",
    "El sistema no dice que un producto vende: decide la persona si una señal alcanza.",
]


def _fmt_value(x: float | None, unit: str | None) -> str:
    if x is None:
        return ""
    if unit == "EUR":
        return f"{x:.2f} EUR"
    return str(int(x)) if float(x).is_integer() else f"{x:.2f}"


def _fmt_range(o: sqlite3.Row) -> str:
    if o["low"] is None:
        return "sin dato"
    if o["low"] == o["high"]:
        return _fmt_value(o["low"], o["unit"])
    return f"{_fmt_value(o['low'], o['unit'])} a {_fmt_value(o['high'], o['unit'])}"


def _conf_text(conf: float | None, scale: dict) -> str:
    if conf is None:
        return "desconocida"
    for label, v in scale.items():
        if v is not None and abs(float(v) - float(conf)) < 1e-9:
            return label
    return f"{float(conf):g}"


def write_estimates_report(conn: sqlite3.Connection, niche_slug: str, reports_dir: str | Path | None = None,
                           info_cfg: dict | None = None) -> Path:
    """Genera reportes/estimaciones-<slug>.html (HTML de una persona; sin emojis, texto de terceros escapado)."""
    cfg = info_cfg or load_info_config()
    scale = val(cfg, "estimate.confidence_scale", {"A": 0.9, "B": 0.7, "C": 0.5, "opinion": 0.3}) or {}
    sections: list[dict[str, str]] = []

    # 01: como leer y limites
    items = "".join(f"<li>{esc(t)}</li>" for t in LIMITS)
    sections.append({"num": "01", "title": "Cómo leer estas estimaciones",
                     "html": f"<p>{esc(INFERENCE_NOTE)}</p><ul>{items}</ul>"})

    # 02: una tabla por producto
    prods = conn.execute("SELECT * FROM info_detected WHERE niche_slug=? AND is_infoproduct=1 AND status!='descartado' "
                         "ORDER BY id", (niche_slug,)).fetchall()
    comp_name = {c["id"]: c["page_name"] for c in conn.execute(
        "SELECT id, page_name FROM competitors WHERE niche_slug=?", (niche_slug,)).fetchall()}
    parts: list[str] = []
    for p in prods:
        ests = conn.execute("SELECT * FROM info_estimates WHERE detected_id=? ORDER BY id", (p["id"],)).fetchall()
        meta_line = (f"Plataforma: {p['checkout_platform'] or 'sin dato'} · "
                     f"Competidor: {comp_name.get(p['competitor_id']) or 'sin dato'} · "
                     f"Promesa: {p['promise'] or 'sin dato'}")
        head = f"<h3>Ficha {p['id']}: {esc(p['product_key'])}</h3><p class=\"muted\">{esc(meta_line)}</p>"
        if not ests:
            parts.append(head + "<p>Sin estimaciones: la ficha aún no pasó por esta etapa.</p>")
            continue
        rows = [(o["signal"], _fmt_range(o), o["unit"] or "", o["method"] or "", o["source"] or "",
                 _conf_text(o["confidence"], scale), o["no_data_reason"] or "")
                for o in ests]
        parts.append(head + table(["Señal", "Rango", "Unidad", "Método", "Fuente", "Confianza", "Motivo si no hay dato"],
                                  rows, numeric_cols=[1]))
    # fotos de actividad del nicho: no son productos
    snaps = conn.execute("SELECT * FROM info_estimates WHERE detected_id=? AND signal=? ORDER BY estimated_at, id",
                         (SNAPSHOT_DETECTED_ID, SNAPSHOT_SIGNAL)).fetchall()
    snap_rows = []
    for s in snaps:
        try:
            cid = int(str(s["source"]).split(":", 1)[1])
        except (IndexError, ValueError):
            continue
        if cid in comp_name:
            snap_rows.append((comp_name[cid], (s["estimated_at"] or "")[:10], _fmt_value(s["low"], s["unit"])))
    parts.append("<h3>Fotos de actividad del nicho (no son productos)</h3>"
                 "<p class=\"muted\">Anuncios activos por competidor en cada captura. Sirven para la tendencia, no para "
                 "atribuir ventas a un producto.</p>"
                 + table(["Competidor", "Fecha de la foto", "Anuncios activos"], snap_rows, numeric_cols=[2]))
    if not prods:
        parts.insert(0, "<p>No hay fichas de infoproducto en este nicho.</p>")
    sections.append({"num": "02", "title": "Estimaciones por producto", "html": "".join(parts)})

    # 03: rankings cargados (los que coincidieron con una ficha de este nicho)
    rk = conn.execute("SELECT e.*, d.product_key FROM info_estimates e JOIN info_detected d ON d.id=e.detected_id "
                      "WHERE d.niche_slug=? AND e.signal='ranking_plataforma' ORDER BY e.id", (niche_slug,)).fetchall()
    rk_rows = [(r["product_key"], r["method"] or "", _fmt_value(r["low"], r["unit"]) or "sin dato",
                r["source"] or "", _conf_text(r["confidence"], scale)) for r in rk]
    sections.append({"num": "03", "title": "Rankings cargados a mano",
                     "html": "<p class=\"muted\">Solo aparecen los rankings que coincidieron con una ficha de este nicho; "
                             "los demás no se guardan.</p>"
                             + table(["Producto", "Métrica", "Valor", "Fuente (quién y cuándo)", "Confianza"], rk_rows,
                                     numeric_cols=[2])})

    html = render_page(
        title=f"Estimaciones de desempeño: {niche_slug}",
        kicker="Inferencia, no dato",
        dek="Señales indirectas por ficha, cada una con su rango, método, fuente y confianza. Ninguna cifra es de ventas.",
        sections=sections,
    )
    return write_report(f"estimaciones-{slugify(niche_slug)}", html, reports_dir)


# ----------------------------------------------------------------------------- etapa

def run_stage(ctx: Any) -> dict[str, Any]:
    conn = ctx.conn
    cfg = getattr(ctx, "info_cfg", None) or load_info_config()
    rows = conn.execute("SELECT id FROM info_detected WHERE niche_slug=? AND is_infoproduct=1 AND status!='descartado'",
                        (ctx.slug,)).fetchall()
    if not rows:
        return {"status": "skipped", "summary": "sin estimación: no hay fichas de infoproducto", "data": {}}
    rankings: list[dict] = []
    rp = getattr(getattr(ctx, "args", None), "rankings_json", None)
    if rp:
        try:
            rankings = load_rankings(rp)
        except (OSError, ValueError) as exc:
            return {"status": "error", "summary": f"rankings inválidos: {exc}"[:300], "data": {}}
    snaps = record_activity_snapshot(conn, ctx.slug)
    with_range = 0
    no_data_n = 0
    for r in rows:
        out = estimate_detected(conn, r["id"], cfg, rankings)
        with_range += 1 if any(o["low"] is not None for o in out) else 0
        no_data_n += sum(1 for o in out if o["low"] is None)
    n = len(rows)
    base = f"{n} fichas, {with_range} con rango, {no_data_n} señales sin dato. {INFERENCE_NOTE}"
    report = write_estimates_report(conn, ctx.slug, getattr(ctx, "reports_dir", None), cfg)
    data = {"fichas": n, "con_rango": with_range, "senales_sin_dato": no_data_n, "snapshots": snaps,
            "rankings": len(rankings), "nota": INFERENCE_NOTE, "reporte": str(report)}
    if with_range == 0:
        return {"status": "partial", "summary": f"sin estimación: ninguna ficha tiene señales suficientes. {base}", "data": data}
    return {"status": "ok", "summary": base, "data": data}


# ----------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import intel_db
    ap = argparse.ArgumentParser(description="Estima señales indirectas de desempeño (inferencia, sin red).")
    ap.add_argument("--niche", required=True)
    ap.add_argument("--db")
    ap.add_argument("--rankings-json")
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    try:
        class _Ctx:
            args = a
            slug = a.niche
            info_cfg = load_info_config()
        _Ctx.conn = conn
        res = run_stage(_Ctx)
    finally:
        conn.close()
    print(res["summary"])
    return 0 if res["status"] in ("ok", "partial", "skipped") else 1


if __name__ == "__main__":
    sys.exit(main())
