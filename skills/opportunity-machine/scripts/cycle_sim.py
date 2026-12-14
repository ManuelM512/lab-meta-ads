#!/usr/bin/env python3
"""Ciclo simulado de punta a punta del perfil infoproducto (M10-P1, esqueleto).

Recorre detectar -> trasladar -> crear -> oferta -> plan de test -> ventas -> auditoria -> tablero -> decision sobre
datos sinteticos (fixtures/info/), aprobando de forma simulada cada punto de aprobacion. Todo en un directorio dado,
sin red externa (solo un http.server en 127.0.0.1) y con ``--provider none``.

API publica:
    run_cycle(tmp, platform="hotmart", provider="none", until="2026-12-07", deep=False) -> dict
    approve_all_pending(conn, by="simulador") -> int
    milestone_rows(res) -> list[dict]          (M1 a M9 con su evidencia y estado ok / pendiente / falla)
    write_cycle_report(res, out_dir=None) -> Path   (ciclo-simulado.html)

CLI:
    python cycle_sim.py [--out DIR] [--platform hotmart|gumroad] [--deep] [--report]
Con ``--out`` deja la base, los datos y los reportes (incluido tablero.html) en DIR; sin ``--out`` usa un directorio
temporal que se borra al terminar. ``deep`` (M10-P2) agrega: ventas por HTTP al webhook local real (token malo -> 401,
duplicado -> 200), una segunda corrida con Gumroad (webhook con ``?k=`` y CSV), exportaciones reales si hay Chromium y
openpyxl, originalidad, validacion provisoria, conciliacion y el tablero en modo servidor aprobando por POST con token
(sobre una copia de la base: la base del ciclo no cambia). No cambia las cifras del ciclo esqueleto. ``--report``
implica ``--deep`` y escribe ``ciclo-simulado.html`` en el directorio de reportes de salida.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import http.client
import http.server
import io
import json
import os
import re
import shutil
import socketserver
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from common import esc  # noqa: E402

FIX = HERE / "fixtures" / "info"
SLUG = "wedding-fixture"
APPROVER = "simulador"
DEST_TOPIC = "organizar tu boda"  # tema en el idioma del destino: sin el, el producto queda "para [tema sin localizar]"
MAX_LOOPS = 8
FIXED_RATE_MXN = 18
TABLES = ["info_detected", "info_transfers", "info_products", "info_product_versions", "info_offers", "info_claims",
          "info_assets", "approvals", "platform_products", "sales_events", "sales", "ad_accounts", "ad_entities",
          "ad_daily_metrics", "ad_recommendations", "experiments", "decisions", "learnings"]
IDEMPOTENT_TABLES = [t for t in TABLES if t.startswith("info_")] + ["sales", "ad_daily_metrics", "ad_recommendations",
                                                                     "approvals"]


# --------------------------------------------------------------------------- servidor local de landings

class _Handler(http.server.BaseHTTPRequestHandler):
    root = FIX / "landings"

    def log_message(self, *a: Any) -> None:  # noqa: D401
        pass

    def do_GET(self) -> None:  # noqa: N802
        name = self.path.split("?")[0].lstrip("/")
        f = self.root / name
        if name == "robots.txt":
            body, ctype = b"User-agent: *\nAllow: /\n", "text/plain"
        elif name and f.is_file() and f.parent == self.root:
            body, ctype = f.read_bytes(), "text/html; charset=utf-8"
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def _landing_hooks(base: str, mapping: dict[str, str], state_file: Path) -> dict:
    """Ganchos del servidor local.

    ``before:funnel`` reescribe las landings del nicho hacia el servidor local usando map.json (lo no mapeado va a una
    ruta 404 local: sin DNS ni red) y guarda las URLs originales en ``state_file``. ``before:ingest`` las restaura: sin
    eso, repetir el ciclo sobre la misma base crearia landings duplicadas (la ingesta no encuentra la URL original)."""
    def load() -> dict:
        return json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}

    def to_local(conn: sqlite3.Connection, niche: str, cfg: dict) -> None:
        del cfg
        orig = load()
        for r in conn.execute("SELECT id, url, canonical_url FROM landings WHERE niche_slug=? ORDER BY id", (niche,)).fetchall():
            key = str(r["id"])
            if key not in orig:
                orig[key] = [r["url"], r["canonical_url"]]
            fname = mapping.get(orig[key][1]) or mapping.get(orig[key][0]) or f"no-existe-{r['id']}.html"
            u = f"{base}/{fname}"
            conn.execute("UPDATE landings SET url=?, canonical_url=? WHERE id=?", (u, u, r["id"]))
        conn.commit()
        state_file.write_text(json.dumps(orig, ensure_ascii=False), encoding="utf-8")

    def restore(conn: sqlite3.Connection, niche: str, cfg: dict) -> None:
        del cfg
        for key, (url, canon) in load().items():
            conn.execute("UPDATE landings SET url=?, canonical_url=? WHERE id=? AND niche_slug=?", (url, canon, int(key), niche))
        conn.commit()

    return {"before:funnel": to_local, "before:ingest": restore}


# --------------------------------------------------------------------------- aprobaciones

def approve_all_pending(conn: sqlite3.Connection, by: str = APPROVER, simulated: bool = True) -> int:
    """Aprueba todas las aprobaciones pendientes (simulated=True por defecto; ``simulated=False`` con ``by`` de una
    persona es el escenario del kit publicable). En ``elegir_traslado`` aprueba solo el rank=1 de cada nicho y rechaza
    el resto con la nota 'simulación: un solo traslado'. Devuelve cuantas decidio."""
    import approvals

    n = 0
    pend = approvals.pending(conn)
    best: dict[str, int] = {}
    for p in pend:
        if p["gate"] != "elegir_traslado":
            continue
        row = conn.execute("SELECT rank FROM info_transfers WHERE id=?", (p["subject_id"],)).fetchone()
        rk = row["rank"] if row else None
        key = p["niche_slug"]
        if rk is not None and (key not in best or rk < best[key]):
            best[key] = rk
    for p in pend:
        if p["gate"] == "elegir_traslado":
            row = conn.execute("SELECT rank FROM info_transfers WHERE id=?", (p["subject_id"],)).fetchone()
            rk = row["rank"] if row else None
            if rk is not None and rk == best.get(p["niche_slug"]) and rk == 1:
                approvals.decide(conn, p["id"], "aprobado", by, "simulación" if simulated else "aprobado en el escenario de persona",
                                 simulated=simulated)
            else:
                approvals.decide(conn, p["id"], "rechazado", by, "simulación: un solo traslado", simulated=simulated)
        else:
            approvals.decide(conn, p["id"], "aprobado", by, "simulación" if simulated else "aprobado en el escenario de persona",
                             simulated=simulated)
        n += 1
    return n


# --------------------------------------------------------------------------- decisión simulada

# recomendación del scorecard -> decisión de experimento que corresponde (decide.DECISIONS["experiment"])
DECISION_FOR_REC = {"VALIDADO": "validado", "SEGUIR": "seguir", "MATAR_PRODUCTO": "matar", "SIN_DATOS": "seguir",
                    "REVISAR_CHECKOUT": "iterar", "REVISAR_SEGUIMIENTO": "iterar"}


def _m(x: float, cur: str) -> str:
    return f"{x:,.2f} {cur}".strip()


def decision_for(recommendation: str | None) -> str:
    """Decisión que registra el simulador: la que corresponde a la recomendación del scorecard."""
    return DECISION_FOR_REC.get(recommendation or "", "seguir")


def build_lesson(recommendation: str | None, metrics: dict, posterior: dict) -> str:
    """Lección armada solo con cifras del ciclo (métricas y evaluación que dejó el scorecard); no afirma validación
    si el scorecard no la recomendó."""
    ev = posterior.get("evaluation") or {}
    plan = posterior.get("plan") or {}
    cur = posterior.get("currency") or ""
    be = plan.get("breakeven_cpa")
    point = ev.get("cost_per_purchase") if ev.get("cost_per_purchase") is not None else ev.get("point")
    p = ev.get("p_le_breakeven")
    per_ad = metrics.get("per_ad") or {}
    winners = sorted(((a["spend"] / a["purchases_real"], c, int(a["purchases_real"])) for c, a in per_ad.items()
                      if a.get("purchases_real") and a.get("spend")))
    losers = [(c, a["spend"]) for c, a in per_ad.items() if not a.get("purchases_real") and (a.get("spend") or 0) > 0]
    parts = ["kit de boda MX"]
    if recommendation == "VALIDADO":
        parts.append(f"el conjunto valida: {_m(point, cur)} por compra con {metrics.get('orders')} compras netas, "
                     f"bajo el equilibrio de {_m(be, cur)} (probabilidad {p:.2f})")
    elif recommendation == "MATAR_PRODUCTO":
        parts.append(f"el scorecard recomendó matar el producto: {ev.get('reason', '')}")
    else:
        if winners:
            cpa, code, n = winners[0]
            parts.append(f"el anuncio {code} gana con {_m(cpa, cur)} por compra ({n} compras)")
        if point is not None and be is not None:
            lado = "sobre" if point > be else "bajo"
            parts.append(f"el conjunto queda {lado} el equilibrio ({_m(point, cur)} por compra frente a {_m(be, cur)}, "
                         f"probabilidad de estar bajo el equilibrio {p:.2f})")
        if losers and point is not None and be is not None and point > be:
            parts.append("por los anuncios sin ventas: " + ", ".join(f"{c} ({_m(sp, cur)})" for c, sp in losers))
        if recommendation == "SEGUIR":
            parts.append("la evidencia no alcanza para validar: seguir")
        else:
            parts.append(f"el scorecard pide {str(recommendation).lower().replace('_', ' ')} antes de validar: "
                         + str(ev.get("reason", "")).split(". ")[0])
    return "; ".join(parts)


def _copy_theme(rep_dir: Path) -> None:
    """Copia reportes/theme.css del repo si el directorio de reportes de salida no lo tiene (sale sin estilo si no)."""
    dst = Path(rep_dir) / "theme.css"
    src = HERE.parent.parent.parent / "reportes" / "theme.css"
    if not dst.exists() and src.is_file():
        Path(rep_dir).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


# --------------------------------------------------------------------------- utilidades

def _connect(db: str | Path) -> sqlite3.Connection:
    import intel_db
    return intel_db.connect(str(db))


def _counts(db: str | Path) -> dict[str, int]:
    conn = _connect(db)
    try:
        out = {}
        for t in TABLES:
            try:
                out[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
            except sqlite3.OperationalError:
                out[t] = -1
        return out
    finally:
        conn.close()


def _read_state(ddir: Path) -> dict:
    return json.loads((ddir / "run_state.json").read_text(encoding="utf-8"))


def _stage_status(ddir: Path) -> dict[str, dict]:
    st = _read_state(ddir)["stages"]
    return {k: {"status": v.get("status"), "summary": v.get("summary") or v.get("error", "")} for k, v in st.items()}


def _write_cfgs(tmp: Path, platform: str, overrides: dict | None = None) -> tuple[Path, Path]:
    """cfg.json de la maquina e infoproduct.config.json temporal (copia con valores simulados).

    ``overrides``: ``{"seccion.clave": {"value": ..., "confidence": ...}}`` pisa campos de una hoja existente de la copia
    (nunca toca el JSON del repo); sirve para cargar datos reales de una persona (correo de soporte, hoja legal confirmada)."""
    import info_config

    cfg_path = tmp / "cfg.json"
    cfg_path.write_text(json.dumps({"spy_pause_s": 0, "funnel_allow_private_hosts": True}), encoding="utf-8")
    icfg = copy.deepcopy(info_config.load_info_config())

    def leaf(v: Any) -> dict:
        return {"value": v, "source": "simulado (cycle_sim)", "confidence": "dueño"}

    icfg.setdefault("fx", {}).setdefault("rates", {})["MXN"] = leaf(FIXED_RATE_MXN)
    icfg["create"]["support_email"] = leaf("soporte@example.com")
    icfg["offer"]["copies_per_offer"] = leaf(4)
    icfg["sales"]["platform"] = leaf(platform)
    for dotted, fields in (overrides or {}).items():
        node = icfg
        for part in dotted.split("."):
            node = node[part]
        node.update(fields)
    p = tmp / "infoproduct.config.json"
    p.write_text(json.dumps(icfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return cfg_path, p


def _machine(argv: list[str], hooks: dict | None = None) -> int:
    import machine
    return machine.main(argv, hooks=hooks or {})


# --------------------------------------------------------------------------- ciclo

def run_cycle(tmp: Path, platform: str = "hotmart", provider: str = "none", until: str = "2026-12-07",
              deep: bool = False, log: Any = None, by: str = APPROVER, simulated: bool = True,
              cfg_overrides: dict | None = None, _lite: bool = False) -> dict:
    """Ejecuta el ciclo en ``tmp`` (se crea si no existe). Devuelve un resumen con etapas, conteos y ids.

    ``by`` y ``simulated`` dicen quien aprueba y decide: por defecto el simulador (todo marcado como simulado);
    ``by="ana", simulated=False`` deja las aprobaciones como las daría una persona (camino publicable).
    ``cfg_overrides``: ver ``_write_cfgs``. ``deep=True`` agrega las comprobaciones de M10-P2 (``summary["deep"]``);
    ``_lite`` es interno: la corrida anidada de Gumroad, sin decisión ni tablero reescrito."""
    import approvals
    import decide
    import info_config
    import info_offer
    import sales_core
    import sales_sim

    say = log or (lambda *_a, **_k: None)
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    data_dir, rep_dir, db = tmp / "data", tmp / "reportes", tmp / "intel.db"
    cfg_path, icfg_path = _write_cfgs(tmp, platform, cfg_overrides)
    icfg = info_config.load_info_config(icfg_path)
    mapping = json.loads((FIX / "landings" / "map.json").read_text(encoding="utf-8"))
    ddir = data_dir / SLUG
    notes: list[str] = []
    deep_res: dict[str, Any] = {}

    port_file = tmp / "server.port"  # el mismo puerto en cada corrida: las claves de deteccion llevan la URL local
    srv = None
    if port_file.exists():
        try:
            srv = _Server(("127.0.0.1", int(port_file.read_text(encoding="utf-8"))), _Handler)
        except (OSError, ValueError):
            srv = None
    if srv is None:
        srv = _Server(("127.0.0.1", 0), _Handler)
    port_file.write_text(str(srv.server_address[1]), encoding="utf-8")
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    dirs = ["--db", str(db), "--reports-dir", str(rep_dir), "--data-dir", str(data_dir), "--config", str(cfg_path)]
    run_base = ["run", "--profile", "infoproducto", "--niche", "wedding-fixture", "--ads-json", str(FIX / "source_ads.json"),
                "--country", "US", "--language", "en", "--dest-country", "MX", "--dest-ads-json", str(FIX / "dest_ads_mx.json"),
                "--dest-queries", DEST_TOPIC, "--provider", provider,
                "--info-config", str(icfg_path), "--funnel-delay", "0", "--funnel-render", "httpx"] + dirs
    hooks = _landing_hooks(base, mapping, tmp / "landing_originals.json")
    summary: dict[str, Any] = {"loops": 0, "approvals_decided": 0, "notes": notes, "return_codes": [], "platform": platform}
    if deep:
        summary["deep"] = deep_res
    try:
        # ---- 2. bucle del perfil: aprobar lo pendiente y reanudar
        rc = _machine(run_base, hooks)
        summary["return_codes"].append(rc)
        for i in range(MAX_LOOPS):
            stages = _stage_status(ddir)
            if not any(s["status"] == "blocked" for s in stages.values()):
                break
            conn = _connect(db)
            try:
                summary["approvals_decided"] += approve_all_pending(conn, by, simulated)
            finally:
                conn.close()
            summary["loops"] += 1
            say(f"  vuelta {i + 1}: aprobaciones simuladas, reanudando")
            summary["return_codes"].append(_machine(run_base + ["--resume"], hooks))
        else:
            stages = _stage_status(ddir)
            if any(s["status"] == "blocked" for s in stages.values()):
                notes.append(f"quedan etapas blocked tras {MAX_LOOPS} vueltas")

        conn = _connect(db)
        try:
            offer = conn.execute("SELECT id FROM info_offers WHERE niche_slug=? ORDER BY id LIMIT 1", (SLUG,)).fetchone()
            if offer is None:
                notes.append("sin oferta: el ciclo no puede seguir")
                summary.update(stages=_stage_status(ddir), counts=_counts(db), elapsed_s=round(time.monotonic() - t0, 2))
                return summary
            offer_id = int(offer["id"])
            # ---- 3. checkout y plataforma
            info_offer.set_checkout(conn, offer_id, "https://pay.hotmart.com/X0000000B", by)
            info_offer.map_platform_product(conn, offer_id, platform, "P-MAIN", "principal")
            info_offer.map_platform_product(conn, offer_id, platform, "P-BUMP", "bump")
            codes = [r["asset_code"] for r in conn.execute(
                "SELECT asset_code FROM info_assets WHERE offer_id=? AND kind='ad_copy' AND status IN ('aprobado','aprobada') "
                "AND asset_code IS NOT NULL ORDER BY id", (offer_id,))]
            offer_row = dict(conn.execute("SELECT * FROM info_offers WHERE id=?", (offer_id,)).fetchone())
        finally:
            conn.close()
        summary["offer_id"] = offer_id
        summary["asset_codes"] = codes
        # la pagina de venta lleva la URL de cobro: al cargarla su contenido cambia y la aprobacion previa deja de valer;
        # se rehace la etapa de oferta para que pida la aprobacion nueva y se aprueba como el resto
        for i in range(MAX_LOOPS):
            summary["return_codes"].append(_machine(run_base + ["--resume", "--force", "--stages", "offer"], hooks))
            conn = _connect(db)
            try:
                if not approvals.pending(conn):
                    break
                summary["approvals_decided"] += approve_all_pending(conn, by, simulated)
            finally:
                conn.close()
            summary["loops"] += 1
            say(f"  vuelta {summary['loops']}: aprobación de la página con la URL de cobro, reanudando")
        else:
            notes.append("quedan aprobaciones pendientes tras recargar la oferta con la URL de cobro")
        if len(codes) < 2:
            notes.append(f"solo {len(codes)} asset_code ad_copy aprobados: se necesitan al menos 2 para el cruce de ventas")

        # ---- 4. ventas simuladas: utm_content = codigo que reemplaza a [A2]
        a2 = codes[1] if len(codes) > 1 else (codes[0] if codes else None)
        events = sales_sim.generate(offer_id, 12, bump_rate=0.3, refunds=1, duplicates=1, platform=platform,
                                    currency=offer_row["currency"], price=float(offer_row["price"]),
                                    bump_price=float(offer_row["bump_price"] or 0),
                                    asset_codes=[a2] if a2 else None, seed=7, start="2026-12-01", span_days=7)
        # el simulador usa sus propios ids de producto; el ciclo mapeo P-MAIN / P-BUMP (paso 3), asi que se reescriben
        sim_ids = sales_sim.product_ids(offer_id, platform)
        ext = {sim_ids["principal"]: "P-MAIN", sim_ids["bump"]: "P-BUMP"}
        for e in events:
            e["external_product_id"] = ext.get(e["external_product_id"], e["external_product_id"])
        inbox = ddir / "sales-inbox"
        if deep:
            # el ciclo profundo mete las ventas por HTTP al webhook local real; la bandeja queda vacía (la etapa sales la lee igual)
            if platform == "gumroad":  # Gumroad emite una venta (sale_id) por producto: el bump lleva su propio identificador
                for e in events:
                    if e["external_product_id"] == "P-BUMP":
                        e["transaction_id"] = f"{e['transaction_id']}-B"
            inbox.mkdir(parents=True, exist_ok=True)
            deep_res["webhook"] = _webhook_phase(db, icfg, events, platform)
            if platform == "gumroad":
                deep_res["csv"] = _csv_phase(events, icfg, tmp / "gumroad-ventas.csv")
            conn = _connect(db)
            try:  # el webhook real registra simulated=0; el simulador marca como simuladas las ventas que él mismo inventó
                conn.execute("UPDATE sales SET simulated=1 WHERE platform=?", (platform,))
                conn.commit()
            finally:
                conn.close()
        else:
            sales_sim.write_inbox(events, inbox)
        summary["sim_events"] = len(events)

        # ---- 5. insights con los nombres reemplazados
        ins_dir = tmp / "insights"
        ins_dir.mkdir(exist_ok=True)
        # el plan asume 4 codigos ad_copy, pero make_copies da un texto por angulo (3 plantillas): el [A4] queda sin renombrar
        rename = {f"[A{i + 1}]": f"[{c}]" for i, c in enumerate(codes[:4])}
        insight_files = []
        for f in ("account.json", "insights_p1.json", "insights_p2.json"):
            txt = (FIX / "insights" / f).read_text(encoding="utf-8")
            for k, v in rename.items():
                txt = txt.replace(k, v)
            (ins_dir / f).write_text(txt, encoding="utf-8")
            insight_files.append(str(ins_dir / f))
        # el primer archivo cargado es la pagina 1; account.json primero para la cuenta
        insight_args = ["--insights-json", str(ins_dir / "account.json"), str(ins_dir / "insights_p1.json")]

        # ---- 6. etapas finales
        summary["return_codes"].append(
            _machine(run_base + ["--resume", "--stages", "sales,audit,board"] + insight_args, hooks))

        # ---- 7. decision
        conn = _connect(db)
        try:
            exp = conn.execute("SELECT id, status FROM experiments WHERE info_offer_id=? ORDER BY id LIMIT 1",
                               (offer_id,)).fetchone()
            exp_id = int(exp["id"]) if exp else None
            summary["experiment_id"] = exp_id
            summary["experiment_status_before"] = exp["status"] if exp else None
            summary["learnings_before"] = conn.execute("SELECT COUNT(*) FROM learnings").fetchone()[0]
            er = conn.execute("SELECT decision, metrics_json, posterior_json FROM experiments WHERE id=?", (exp_id,)).fetchone() if exp_id else None
            summary["experiment_decision_before"] = er["decision"] if er else None
            summary["experiment_posterior"] = json.loads(er["posterior_json"] or "{}") if er else None
            already = exp_id is not None and conn.execute(
                "SELECT 1 FROM decisions WHERE subject_type='experiment' AND subject_id=? AND decided_by=?",
                (exp_id, by)).fetchone()
            if exp_id is not None and not already and not _lite:
                rec = er["decision"]
                chosen = decision_for(rec)
                lesson = build_lesson(rec, json.loads(er["metrics_json"] or "{}"),
                                      json.loads(er["posterior_json"] or "{}"))
                summary["decision_recorded"], summary["lesson"] = chosen, lesson
                decide.record(conn, "experiment", exp_id, chosen, by=by,
                              why=f"ciclo simulado: la recomendación del scorecard es {rec}", lesson=lesson,
                              lesson_scope="formato", simulated=simulated, info_cfg=icfg)
            exp2 = conn.execute("SELECT status FROM experiments WHERE id=?", (exp_id,)).fetchone() if exp_id else None
            summary["experiment_status_after"] = exp2["status"] if exp2 else None
            summary["learnings_after"] = conn.execute("SELECT COUNT(*) FROM learnings").fetchone()[0]
        finally:
            conn.close()
        # el tablero se reescribe despues de la decision
        if not _lite:
            summary["return_codes"].append(
                _machine(run_base + ["--resume", "--force", "--stages", "board"] + insight_args, hooks))
        _copy_theme(rep_dir)
    finally:
        srv.shutdown()
        srv.server_close()
    summary["stages"] = _stage_status(ddir)
    summary["counts"] = _counts(db)
    summary["paths"] = {"db": str(db), "data": str(data_dir), "reports": str(rep_dir),
                        "board": str(rep_dir / "tablero.html"), "inbox": str(inbox)}
    if deep and not _lite:
        if platform == "hotmart":  # segunda corrida, con Gumroad, en su propia carpeta
            gum_cols = {"sale_id": "ID de venta", "product_id": "ID de producto", "price": "Precio", "currency": "Moneda",
                        "email": "Correo", "refunded": "Reembolsada", "disputed": "En disputa", "sale_timestamp": "Fecha",
                        "utm_content": "utm_content"}
            say("  segunda corrida: Gumroad")
            deep_res["gumroad"] = run_cycle(tmp / "gumroad", platform="gumroad", provider=provider, until=until, deep=True,
                                            log=log, by=by, simulated=simulated, _lite=True,
                                            cfg_overrides={"sales.gumroad.csv_columns": {"value": gum_cols}})
        try:
            deep_res.update(_deep_after(summary, db, ddir, rep_dir, icfg, until, tmp, offer_id,
                                        summary.get("experiment_id")))
        except Exception as exc:  # noqa: BLE001 - se declara en el resultado, no se esconde
            deep_res["error"] = f"{type(exc).__name__}: {exc}"
    summary["elapsed_s"] = round(time.monotonic() - t0, 2)
    return summary


# --------------------------------------------------------------------------- ciclo profundo (M10-P2)

_CHROMIUM: list[bool] = []


def chromium_available() -> bool:
    """True si Playwright puede abrir Chromium (se prueba una vez por proceso)."""
    if not _CHROMIUM:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
            with sync_playwright() as p:
                p.chromium.launch().close()
            _CHROMIUM.append(True)
        except Exception:  # noqa: BLE001 - cualquier fallo significa "sin Chromium"
            _CHROMIUM.append(False)
    return _CHROMIUM[0]


def _http(port: int, method: str, path: str, body: bytes = b"", headers: dict | None = None) -> tuple[int, bytes]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def _ledger(db: str | Path) -> dict[str, int]:
    conn = _connect(db)
    try:
        return {"sales": int(conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]),
                "events": int(conn.execute("SELECT COUNT(*) FROM sales_events").fetchone()[0])}
    finally:
        conn.close()


def _webhook_phase(db: Path, icfg: dict, events: list[dict], platform: str, secret: str = "token-del-ciclo-simulado") -> dict:
    """Manda los eventos por HTTP a ``sales_webhook`` real (127.0.0.1, puerto libre). Un evento con token malo da 401 y no
    toca el libro; repetir uno ya recibido da 200 sin agregar nada."""
    import sales_gumroad
    import sales_hotmart
    import sales_webhook
    from info_config import val

    def build(e: dict, token: str) -> tuple[str, bytes, dict]:
        if platform == "gumroad":
            body = sales_gumroad.encode_payload(sales_gumroad.sample_payload(e, icfg))
            return (f"/webhook/gumroad?k={urllib.parse.quote(token)}", body,
                    {"Content-Type": "application/x-www-form-urlencoded"})
        body = json.dumps(sales_hotmart.sample_payload(e, icfg), ensure_ascii=False).encode("utf-8")
        head = str(val(icfg, "sales.hotmart.token_header", "X-HOTMART-HOTTOK"))
        return "/webhook/hotmart", body, {"Content-Type": "application/json", head: token}

    def post(port: int, e: dict, token: str) -> tuple[int, dict]:
        path, body, hdr = build(e, token)
        status, raw = _http(port, "POST", path, body, hdr)
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            return status, {}

    srv = sales_webhook.make_server(db, icfg, host="127.0.0.1", port=0, secrets={platform: secret})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    first = next(e for e in events if e["type"] == "compra_aprobada")
    out: dict[str, Any] = {"platform": platform, "host": "127.0.0.1", "sent": len(events), "responses": {}, "non_200": []}
    try:
        with contextlib.redirect_stderr(io.StringIO()):  # el servidor escribe una línea por petición en stderr
            before = _ledger(db)
            st, _ = post(port, first, "token-malo")
            out["bad_token"] = {"status": st, "ledger_before": before, "ledger_after": _ledger(db)}
            new = dup = 0
            for e in events:
                st, body = post(port, e, secret)
                out["responses"][st] = out["responses"].get(st, 0) + 1
                if st != 200:
                    out["non_200"].append((e["event_id"], st))
                new += int(body.get("new", 0))
                dup += int(body.get("duplicates", 0))
            out["new"], out["duplicates"] = new, dup
            mid = _ledger(db)
            st, body = post(port, first, secret)
            out["replay"] = {"status": st, "new": body.get("new"), "duplicates": body.get("duplicates"),
                             "ledger_before": mid, "ledger_after": _ledger(db)}
            out["ledger"] = _ledger(db)
            out["distinct_events"] = len({e["event_id"] for e in events})
    finally:
        srv.shutdown()
        srv.server_close()
    return out


def _csv_phase(events: list[dict], icfg: dict, path: Path) -> dict:
    """CSV de Gumroad armado con los eventos de ``sales_sim`` y leído con ``sales_gumroad.parse_csv`` (columnas de prueba)."""
    import sales_gumroad
    from info_config import val

    cols = val(icfg, "sales.gumroad.csv_columns", {}) or {}
    purchases: dict[tuple, dict] = {}
    for e in events:
        if e["type"] == "compra_aprobada":
            purchases.setdefault((e["transaction_id"], e["external_product_id"]), e)
    refunded = {(e["transaction_id"], e["external_product_id"]) for e in events if e["type"] == "reembolso"}
    disputed = {(e["transaction_id"], e["external_product_id"]) for e in events if e["type"] == "contracargo"}
    names = [k for k in sales_gumroad.FIELDS if k in cols]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([cols[k] for k in names])
        for key, e in purchases.items():
            vals = {"sale_id": e["transaction_id"], "product_id": e["external_product_id"], "price": f"{e['amount']:.2f}",
                    "currency": e["currency"].lower(), "email": e["buyer_email"],
                    "refunded": "true" if key in refunded else "false", "disputed": "true" if key in disputed else "false",
                    "sale_timestamp": e["occurred_at"], "utm_content": e.get("utm_content") or ""}
            w.writerow([vals[k] for k in names])
    parsed = sales_gumroad.parse_csv(path, icfg)
    types: dict[str, int] = {}
    for e in parsed:
        types[e["type"]] = types.get(e["type"], 0) + 1
    return {"rows": len(purchases), "parsed": len(parsed), "types": types, "expected_refunds": len(refunded),
            "amount_ok": abs(sum(e["amount"] for e in parsed) - sum(e["amount"] for e in purchases.values())) < 0.005}


def _export_phase(conn: sqlite3.Connection, ddir: Path) -> dict:
    """Qué dejó la exportación: manifiesto del producto (PDF, hoja de cálculo) e imágenes de anuncio."""
    import ad_images
    import product_export
    ver = conn.execute("SELECT * FROM info_product_versions ORDER BY id DESC LIMIT 1").fetchone()
    files = json.loads(ver["files_json"] or "[]")
    vdir = ddir / "products" / str(ver["product_id"]) / f"v{ver['version']}"
    by_status: dict[str, int] = {}
    by_kind: dict[str, dict[str, int]] = {}
    for f in files:
        by_status[f["status"]] = by_status.get(f["status"], 0) + 1
        k = by_kind.setdefault(f["kind"], {})
        k[f["status"]] = k.get(f["status"], 0) + 1
    problems: list[str] = []
    pdfs = [f for f in files if f["kind"] == "pdf" and f["status"] == "ok"]
    for f in pdfs:
        problems += [f"{f['path']}: {x}" for x in product_export.check_pdf((vdir / f["path"]).read_bytes())]
    xlsx: dict[str, Any] = {"present": 0, "sheets": 0, "formulas": 0}
    try:
        import openpyxl
        for f in (f for f in files if f["kind"] == "planilla_xlsx" and f["status"] == "ok"):
            wb = openpyxl.load_workbook(vdir / f["path"])
            xlsx["present"] += 1
            xlsx["sheets"] += len(wb.sheetnames)
            xlsx["formulas"] += sum(1 for ws in wb for row in ws.iter_rows() for c in row
                                    if isinstance(c.value, str) and c.value.startswith("="))
    except ImportError:
        xlsx["note"] = "openpyxl no instalado"
    imgs: dict[str, int] = {}
    sizes: list[tuple[int, int]] = []
    for a in conn.execute("SELECT status, path FROM info_assets WHERE kind='ad_image'").fetchall():
        imgs[a["status"]] = imgs.get(a["status"], 0) + 1
        if a["path"] and Path(a["path"]).is_file():
            sizes.append(ad_images.png_size(a["path"]))
    return {"chromium": chromium_available(), "files": len(files), "by_status": by_status, "by_kind": by_kind,
            "pdf_ok": len(pdfs), "problems": problems, "xlsx": xlsx, "images": imgs, "image_sizes": sizes}


def _board_phase(db: Path, icfg: dict, tmp: Path) -> dict:
    """Tablero en modo servidor sobre una COPIA de la base: crea una aprobación pendiente a propósito y la aprueba por POST
    con token (también prueba que un token malo da 403 y no cambia nada)."""
    import approvals
    import board

    work = tmp / "tablero-servidor"
    work.mkdir(parents=True, exist_ok=True)
    copy_db = work / "intel.db"
    src = sqlite3.connect(str(db))
    dst = sqlite3.connect(str(copy_db))
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    conn = _connect(copy_db)
    try:
        asset = conn.execute("SELECT id FROM info_assets WHERE kind='sales_page' ORDER BY id LIMIT 1").fetchone()
        aid = approvals.request(conn, SLUG, "asset", int(asset["id"]), "aprobar_pieza",
                                {"ciclo_profundo": "pendiente a propósito"}, requested_by="ciclo-profundo",
                                note="creada por el ciclo profundo para probar el POST con token")
    finally:
        conn.close()
    httpd, token = board.make_server(copy_db, icfg, work / "reportes", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    out: dict[str, Any] = {"approval_id": aid, "db_copy": str(copy_db)}

    def status_of() -> tuple[str, str | None]:
        c = _connect(copy_db)
        try:
            r = c.execute("SELECT status, decided_by FROM approvals WHERE id=?", (aid,)).fetchone()
            return r["status"], r["decided_by"]
        finally:
            c.close()

    try:
        with contextlib.redirect_stderr(io.StringIO()):
            st, page = _http(port, "GET", "/")
            html = page.decode("utf-8")
            m = re.search(r'name="approval_id" value="%d"\s*/>\s*<input type="hidden" name="seen" value="([0-9a-f]+)"' % aid,
                          html)
            out.update(get_status=st, form_found=bool(m), token_in_page=token in html, status_before=status_of()[0])
            seen = m.group(1) if m else ""
            hdr = {"Content-Type": "application/x-www-form-urlencoded"}

            def body(tok: str) -> bytes:
                return urllib.parse.urlencode({"token": tok, "approval_id": aid, "seen": seen, "by": "ana",
                                               "note": "aprobada por POST en el ciclo profundo"}).encode("utf-8")

            st, _ = _http(port, "POST", "/approve", body("token-malo"), hdr)
            out["bad_token_status"], out["after_bad_token"] = st, status_of()[0]
            st, _ = _http(port, "POST", "/approve", body(token), hdr)
            out["post_status"] = st
            out["after_post"], out["decided_by"] = status_of()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return out


def _deep_after(summary: dict, db: Path, ddir: Path, rep_dir: Path, icfg: dict, until: str, tmp: Path,
                offer_id: int, exp_id: int | None) -> dict:
    import ad_audit
    import info_kit
    import info_scorecard
    out: dict[str, Any] = {"chromium": chromium_available()}
    conn = _connect(db)
    try:
        out["export"] = _export_phase(conn, ddir)
        ver = conn.execute("SELECT originality_json FROM info_product_versions ORDER BY id DESC LIMIT 1").fetchone()
        out["originality"] = json.loads(ver["originality_json"] or "{}")
        if exp_id is not None:
            m = info_scorecard.collect_metrics(conn, exp_id, icfg)
            ev = (summary.get("experiment_posterior") or {}).get("evaluation") or {}
            out["validation"] = {"provisional": bool(ev.get("provisional")), "note": ev.get("provisional_note"),
                                 "provisional_orders": int(m.get("provisional_orders") or 0)}
        rc = ad_audit.reconcile(conn, None, until, icfg)
        out["reconcile"] = {"orphans": len(rc["orphans"]), "by_asset": rc["by_asset"], "alerts": len(rc["alerts"]),
                            "money": rc["money"]}
        kit = info_kit.build_kit(conn, offer_id, icfg, ddir, rep_dir)
        out["kit"] = {"publishable": bool(kit["publishable"]), "blockers": list(kit["blockers"])}
    finally:
        conn.close()
    out["board"] = _board_phase(db, icfg, tmp)
    return out


# --------------------------------------------------------------------------- reporte (ciclo-simulado.html)

CHECKLIST = [  # sección 6 de notas/planes-bucle/00-plan-maestro.md: todo sin confirmar
    ("Hotmart acepta vendedores residentes en Uruguay y qué documento pide", "Plataforma principal", "Dueño (alta real)"),
    ("Gumroad paga a Uruguay (banco en UYU o PayPal)", "Alternativa", "Dueño"),
    ("Payload real de Hotmart (compra, reembolso, contracargo, «enviar prueba»), nombre de la cabecera del hottok y si trae "
     "src/sck/UTM", "sales.hotmart.field_map", "Dueño captura; el agente ajusta el mapa"),
    ("Ping real de Gumroad y la forma de autenticarlo", "sales.gumroad.field_map", "Dueño y agente"),
    ("Comisión real de Hotmart (9,9 % más un fijo de 0,10, 0,50 o 1,00 USD)", "Punto de equilibrio", "Dueño (calculadora)"),
    ("Si el píxel nativo de Hotmart deduplica con event_id", "Modo de CAPI", "Agente, con cuenta real"),
    ("Versión vigente de Graph y nombres reales de action_type en Insights", "audit.graph_api_version y mapa de acciones",
     "Agente con token ads_read"),
    ("Moneda y zona horaria de la cuenta publicitaria", "Auditoría", "Dueño crea la cuenta; el agente lee"),
    ("Plazos de arrepentimiento para contenido digital en MX, CO y UY, e impuestos de exportación de servicios digitales",
     "offer.legal_withdrawal_days y economía", "Dueño con abogado o contador"),
    ("Que la Biblioteca web muestre anuncios comerciales activos de países fuera de la UE, y desde qué cuenta o IP se raspa",
     "M1 y M3 en real", "Dueño decide; el agente prueba spy_meta.py"),
    ("Dominios de checkout no confirmados (Kiwify, Eduzz, Ticto, Hubla, Braip, ClickBank)", "detect.checkout_domains",
     "Agente, contra capturas reales"),
    ("Topes del dueño: tasa de reembolso máxima, presupuesto por producto, cantidad de creativos muertos para abandonar un "
     "producto", "validate.* con confianza dueño", "Dueño"),
    ("Techo de contracargos de Hotmart (0,9 %)", "audit.chargeback_*", "Agente (página oficial)"),
    ("Chromium de Playwright instalado; LibreOffice opcional", "PDF e imágenes", "Agente"),
    ("Endpoint HTTPS público para webhooks (túnel o hosting); mientras no exista se importa CSV", "M6 en real", "Dueño"),
]


def milestone_rows(res: dict) -> list[dict]:
    """M1 a M9: ``{"id", "name", "evidence": [str], "status": ok|pendiente|falla, "reason": str}``. Cada línea de evidencia
    dice qué se consultó y qué conteo dio; el estado sale de esos conteos y del estado de las etapas del ciclo."""
    deep = res.get("deep") or {}
    st = res.get("stages") or {}
    conn = _connect(res["paths"]["db"])
    rows: list[dict] = []

    def add(mid: str, name: str, ev: list[str], status: str, reason: str = "") -> None:
        rows.append({"id": mid, "name": name, "evidence": ev, "status": status, "reason": reason})

    def stage_bad(*names: str) -> str:
        return ", ".join(n for n in names if (st.get(n) or {}).get("status") in ("error", "blocked", None))

    def n(sql: str, *args: Any) -> int:
        r = conn.execute(sql, args).fetchone()
        return int(r[0] or 0) if r else 0

    try:
        # M1
        det, inf = n("SELECT COUNT(*) FROM info_detected"), n("SELECT COUNT(*) FROM info_detected WHERE is_infoproduct=1")
        bad = stage_bad("ingest", "relevance", "funnel", "detect")
        add("M1", "Detectar", [f"Fichas en info_detected: {det}", f"Fichas con is_infoproduct=1: {inf}",
                               f"Etapa detect: {(st.get('detect') or {}).get('summary', 'sin dato')}"],
            "falla" if bad or not det else "ok", f"etapas con error: {bad}" if bad else ("sin fichas" if not det else ""))
        # M2
        s2 = st.get("estimate") or {}
        est = s2.get("status")
        add("M2", "Estimar desempeño ajeno", [f"Etapa estimate: {est}", f"Resumen: {str(s2.get('summary', ''))[:140]}"],
            "falla" if est in ("error", "blocked", None) else "ok" if est == "ok" else "pendiente",
            "" if est == "ok" else "la estimación necesita señales públicas que los datos de ejemplo no traen; sin ellas queda "
                                   "como «sin dato» con su motivo")
        # M3
        tr = n("SELECT COUNT(*) FROM info_transfers")
        trok = n("SELECT COUNT(*) FROM info_transfers WHERE status='aprobado'")
        trno = n("SELECT COUNT(*) FROM info_transfers WHERE status='rechazado'")
        add("M3", "Trasladar", [f"Traslados en info_transfers: {tr}", f"Traslados aprobados: {trok}",
                                f"Traslados rechazados: {trno}"],
            "ok" if trok == 1 and not stage_bad("transfer") else "falla", "" if trok == 1 else "debe haber un traslado aprobado")
        # M4
        prod = conn.execute("SELECT lifecycle FROM info_products ORDER BY id LIMIT 1").fetchone()
        ver = conn.execute("SELECT status, files_json, originality_json FROM info_product_versions ORDER BY id LIMIT 1").fetchone()
        files = json.loads(ver["files_json"] or "[]") if ver else []
        orig = json.loads(ver["originality_json"] or "{}") if ver else {}
        pend = [f for f in files if f["status"] == "pendiente"]
        errs = [f for f in files if f["status"] not in ("ok", "pendiente")]
        ev4 = [f"Producto en info_products: ciclo de vida {prod['lifecycle'] if prod else 'sin producto'}",
               f"Versión en info_product_versions: {ver['status'] if ver else 'sin versión'}",
               f"Archivos del manifiesto: {len(files)} ({len(pend)} pendientes, {len(errs)} con error)",
               f"Originalidad: passed={orig.get('passed')}, entre idiomas={orig.get('cross_language')}"]
        s4 = "falla" if (not prod or errs or orig.get("passed") is not True or (ver and ver["status"] != "firmado")) else \
            "pendiente" if pend else "ok"
        add("M4", "Crear el producto", ev4, s4, "faltan PDF o planilla por falta de Chromium u openpyxl" if s4 == "pendiente" else
            ("producto sin firmar, con error o sin originalidad" if s4 == "falla" else ""))
        # M5
        kinds = {r[0]: r[1] for r in conn.execute("SELECT kind, COUNT(*) FROM info_assets GROUP BY kind")}
        norender = n("SELECT COUNT(*) FROM info_assets WHERE status='pendiente_render'")
        kit = deep.get("kit") or {}
        ev5 = [f"Ofertas en info_offers: {n('SELECT COUNT(*) FROM info_offers')}",
               "Piezas en info_assets: " + (", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "ninguna"),
               f"Piezas aprobadas: {n('SELECT COUNT(*) FROM info_assets WHERE status=?', 'aprobado')}; sin render: {norender}"]
        if kit:
            ev5.append("Kit: " + ("publicable" if kit["publishable"] else
                                  f"no publicable ({len(kit['blockers'])} bloqueos, esperable con aprobaciones simuladas)"))
        s5 = "falla" if not kinds or stage_bad("offer") else "pendiente" if norender else "ok"
        add("M5", "Oferta y activos de venta", ev5, s5, "imágenes sin renderizar (falta Chromium)" if norender else
            ("sin piezas o la etapa de oferta falló" if s5 == "falla" else ""))
        # M6
        wh, gum = deep.get("webhook") or {}, deep.get("gumroad") or {}
        sales, ev_n = n("SELECT COUNT(*) FROM sales"), n("SELECT COUNT(*) FROM sales_events")
        ev6 = [f"Ventas en sales: {sales} (reembolsadas: {n('SELECT COUNT(*) FROM sales WHERE status=?', 'reembolsada')})",
               f"Eventos en sales_events: {ev_n}"]
        ok6 = sales > 0 and not stage_bad("sales")
        if wh:
            ev6.append(f"Webhook {wh['platform']} en 127.0.0.1: {wh['sent']} eventos enviados, respuestas {wh['responses']}; "
                       f"token malo: {wh['bad_token']['status']}; repetición: {wh['replay']['status']}, "
                       f"{wh['replay']['duplicates']} duplicado(s)")
            ok6 = ok6 and wh["bad_token"]["status"] == 401 and not wh["non_200"] and wh["replay"]["status"] == 200
        if gum:
            gd = gum.get("deep") or {}
            g = gd.get("webhook") or {}
            ev6.append(f"Segunda corrida con Gumroad: {(gum.get('counts') or {}).get('sales', 0)} ventas; webhook con token "
                       f"malo: {(g.get('bad_token') or {}).get('status')}; CSV leído: {(gd.get('csv') or {}).get('parsed')} filas")
            ok6 = ok6 and (g.get("bad_token") or {}).get("status") == 401
        add("M6", "Cobro, entrega y medición", ev6, "ok" if ok6 else "falla", "" if ok6 else "el libro de ventas no coincide")
        # M7
        exp = conn.execute("SELECT status, decision FROM experiments ORDER BY id LIMIT 1").fetchone()
        val7 = deep.get("validation") or {}
        n_dec = n("SELECT COUNT(*) FROM decisions")
        ev7 = [f"Experimentos en experiments: {n('SELECT COUNT(*) FROM experiments')}",
               f"Recomendación del scorecard: {exp['decision'] if exp else 'sin experimento'}; estado: {exp['status'] if exp else ''}",
               f"Decisiones registradas en decisions: {n_dec}"]
        if val7:
            ev7.append(f"Cifra provisoria: {'sí' if val7['provisional'] else 'no'} ({val7['provisional_orders']} pedido(s) dentro "
                       "del plazo de reembolso)")
        add("M7", "Validar", ev7, "ok" if exp and n_dec else "falla", "" if exp and n_dec else "sin experimento o sin decisión")
        # M8
        rec = deep.get("reconcile") or {}
        n_rec = n("SELECT COUNT(*) FROM ad_recommendations")
        ev8 = [f"Métricas en ad_daily_metrics: {n('SELECT COUNT(*) FROM ad_daily_metrics')}",
               f"Recomendaciones en ad_recommendations: {n_rec}"]
        if rec:
            a4 = next((a for a in rec["by_asset"] if a["asset_code"] == "A4"), None)
            ev8.append(f"Conciliación con el libro: {rec['orphans']} venta(s) huérfana(s)"
                       + (f"; A4: Meta {a4['meta_purchases']} compras frente a {a4['real_purchases']} reales (señalado)"
                          if a4 and a4["flagged"] else ""))
        ok8 = bool(n_rec) and not stage_bad("audit") and rec.get("orphans", 0) == 0
        add("M8", "Auditar campañas", ev8, "ok" if ok8 else "falla", "" if ok8 else "sin recomendaciones o con ventas huérfanas")
        # M9
        b = deep.get("board") or {}
        n_dec_appr = n("SELECT COUNT(*) FROM approvals WHERE status IN (?,?)", "aprobado", "rechazado")
        ev9 = [f"Tablero escrito: {'sí' if Path(res['paths']['board']).is_file() else 'no'}",
               f"Aprobaciones decididas en approvals: {n_dec_appr}",
               f"Aprendizajes en learnings: {n('SELECT COUNT(*) FROM learnings')}"]
        if b:
            ev9.append(f"Servidor local: GET {b['get_status']}, token malo {b['bad_token_status']} (la aprobación sigue "
                       f"{b['after_bad_token']}), POST con token {b['post_status']}: la aprobación {b['approval_id']} quedó "
                       f"{b['after_post']} por {b['decided_by']} (sobre una copia de la base)")
        ok9 = Path(res["paths"]["board"]).is_file() and not stage_bad("board") and (not b or (
            b["post_status"] == 303 and b["after_post"] == "aprobado" and b["bad_token_status"] == 403))
        add("M9", "Tablero y decisiones", ev9, "ok" if ok9 else "falla", "" if ok9 else "el tablero no se escribió o el POST falló")
    finally:
        conn.close()
    return rows


def _sec_recorrido(rows: list[dict]) -> str:
    from common import Raw, note_box, table
    body = []
    for r in rows:
        ev = "<br/>".join(esc(x) for x in r["evidence"])
        why = f'<br/><span class="muted">Motivo: {esc(r["reason"])}</span>' if r["reason"] else ""
        body.append([f"{r['id']} {r['name']}", Raw(ev + why), Raw(f"<strong>{esc(r['status'])}</strong>")])
    n_ok = sum(1 for r in rows if r["status"] == "ok")
    lead = note_box("Todo lo que muestra esta página es SIMULADO: datos sintéticos, ventas inventadas, aprobaciones del "
                    "simulador y una cuenta publicitaria de ejemplo. No hay dinero, cuentas ni clientes reales.", "warn", "SIMULADO")
    return (lead + f'<p class="lead-p">{n_ok} de {len(rows)} metas en ok; el resto queda pendiente con su motivo o falla.</p>'
            + table(["Meta", "Qué se consultó y qué conteo dio", "Estado"], body))


def _sec_aprobaciones(res: dict) -> str:
    from common import note_box, table
    conn = _connect(res["paths"]["db"])
    try:
        rows = [dict(r) for r in conn.execute("SELECT id, gate, subject_type, subject_id, status, decided_by, simulated, note "
                                              "FROM approvals ORDER BY id")]
    finally:
        conn.close()
    who: dict[str, int] = {}
    for r in rows:
        if r["status"] in ("aprobado", "rechazado"):
            k = r["decided_by"] or "sin nombre"
            who[k] = who.get(k, 0) + 1
    sim = sum(1 for r in rows if r["simulated"])
    head = note_box(f"{len(rows)} aprobaciones en total; decididas por: "
                    + (", ".join(f"{k} ({v})" for k, v in sorted(who.items())) or "nadie")
                    + f". {sim} marcadas como simuladas. Ninguna la dio una persona real: un kit con aprobaciones simuladas "
                      "no es publicable.", "teal", "Quién aprobó")
    return head + table(["ID", "Punto de aprobación", "Sujeto", "Estado", "Decidió", "Simulada", "Nota"],
                        [[r["id"], r["gate"], f"{r['subject_type']} #{r['subject_id']}", r["status"], r["decided_by"] or "",
                          "sí" if r["simulated"] else "no", r["note"] or ""] for r in rows], numeric_cols=[0])


def _sec_dinero(res: dict) -> str:
    import info_config
    import sales_core
    from common import note_box, table
    icfg = info_config.load_info_config(Path(res["paths"]["db"]).parent / "infoproduct.config.json")
    conn = _connect(res["paths"]["db"])
    try:
        spend = {r[0] or "?": float(r[1] or 0) for r in conn.execute(
            "SELECT currency, SUM(spend) FROM ad_daily_metrics GROUP BY currency")}
        summ = sales_core.summary(conn, icfg)
    finally:
        conn.close()
    rows = []
    for cur in sorted(set(spend) | set(summ)):
        s, v = spend.get(cur), summ.get(cur)
        diff = (v["net"] - s) if (s is not None and v is not None) else None
        rows.append([cur, _m(s, cur) if s is not None else "sin gasto", _m(v["gross"], cur) if v else "sin ventas",
                     _m(v["fees"], cur) if v else "", _m(v["refunds"], cur) if v else "", _m(v["net"], cur) if v else "",
                     _m(diff, cur) if diff is not None else "no comparable"])
    post = res.get("experiment_posterior") or {}
    ev = post.get("evaluation") or {}
    be = (post.get("plan") or {}).get("breakeven_cpa")
    cur0 = post.get("currency") or ""
    extra = ""
    if ev.get("cost_per_purchase") is not None and be is not None:
        extra = note_box(f"Según el scorecard: {ev.get('net_orders')} pedidos netos, {_m(ev['cost_per_purchase'], cur0)} por compra "
                         f"frente a un equilibrio de {_m(be, cur0)}; probabilidad de estar bajo el equilibrio "
                         f"{ev.get('p_le_breakeven'):.2f}. Cifra {'provisoria' if ev.get('provisional') else 'firme'}.", "teal")
    return (extra + table(["Moneda", "Gastado en Meta", "Cobrado bruto", "Comisiones", "Reembolsos", "Cobrado neto",
                           "Neto menos gastado"], rows, numeric_cols=[1, 2, 3, 4, 5, 6])
            + note_box("Cifras SIMULADAS. Las monedas no se suman entre sí; solo se comparan cuando coinciden.", "warn"))


def _sec_falta() -> str:
    from common import note_box, table
    rows = [[i + 1, a, b, c, "pendiente del dueño"] for i, (a, b, c) in enumerate(CHECKLIST)]
    return (note_box("Ninguno de estos puntos está confirmado: el ciclo real no debe gastar dinero hasta cerrarlos. Texto "
                     "tomado de la sección 6 de notas/planes-bucle/00-plan-maestro.md.", "warn", "Antes de gastar")
            + table(["#", "Hecho sin confirmar", "Condiciona", "Quién lo cierra", "Estado"], rows, numeric_cols=[0]))


def write_cycle_report(res: dict, out_dir: str | Path | None = None) -> Path:
    """Escribe ``ciclo-simulado.html`` (estilo Monograph) en ``out_dir`` (por omisión, el directorio de reportes del ciclo)."""
    from common import render_page, write_report
    rep = Path(out_dir) if out_dir else Path(res["paths"]["reports"])
    rows = milestone_rows(res)
    deep = bool(res.get("deep"))
    sections = [
        {"num": "01", "title": "Recorrido de M1 a M9", "html": _sec_recorrido(rows)},
        {"num": "02", "title": "Aprobaciones y quién las dio", "html": _sec_aprobaciones(res)},
        {"num": "03", "title": "Cobrado frente a gastado", "html": _sec_dinero(res)},
        {"num": "04", "title": "Qué falta para el ciclo real", "html": _sec_falta()},
    ]
    dek = (f"Ciclo SIMULADO de punta a punta ({'profundo' if deep else 'esqueleto'}), plataforma {res.get('platform', 'hotmart')}, "
           f"{res['elapsed_s']:.1f} s. Datos sintéticos, sin red externa ni IA.")
    html = render_page("Ciclo simulado del perfil infoproducto", "CICLO SIMULADO", dek, sections,
                       nav=[("Índice", "index.html"), ("Tablero", "tablero.html")])
    _copy_theme(rep)
    return write_report("ciclo-simulado", html, rep)


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ciclo simulado del perfil infoproducto (sin red externa)")
    ap.add_argument("--out", help="directorio donde dejar base, datos y reportes (sin --out: temporal, se borra)")
    ap.add_argument("--platform", default="hotmart", choices=["hotmart", "gumroad"])
    ap.add_argument("--until", default="2026-12-07")
    ap.add_argument("--deep", action="store_true", help="ciclo profundo: webhook real, Gumroad, exportación, tablero por POST")
    ap.add_argument("--report", action="store_true", help="escribe ciclo-simulado.html (implica --deep)")
    a = ap.parse_args(argv)
    a.deep = a.deep or a.report
    tmp_made = None
    if a.out:
        out = Path(a.out)
        if out.exists() and any(out.iterdir()):
            shutil.rmtree(out, ignore_errors=True)
    else:
        tmp_made = tempfile.mkdtemp(prefix="ciclo_sim_")
        out = Path(tmp_made)
    os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
    os.environ.setdefault("no_proxy", "127.0.0.1,localhost")
    try:
        res = run_cycle(out, platform=a.platform, until=a.until, deep=a.deep, log=print)
        print("\n=== Resumen por etapa ===")
        for name, st in res.get("stages", {}).items():
            print(f"{st['status']:<8} {name:<10} {st['summary'][:110]}")
        print("\n=== Conteos por tabla ===")
        for t, n in res.get("counts", {}).items():
            print(f"{t:<24} {n}")
        for n in res.get("notes", []):
            print(f"[aviso] {n}")
        print(f"\nDecisión: experimento {res.get('experiment_id')}: {res.get('experiment_status_before')} -> "
              f"{res.get('experiment_status_after')}; aprendizajes {res.get('learnings_before')} -> {res.get('learnings_after')}")
        print(f"Vueltas de aprobación: {res['loops']}; decisiones de aprobación simuladas: {res['approvals_decided']}; "
              f"tiempo: {res['elapsed_s']} s")
        if a.deep:
            for k, v in (res.get("deep") or {}).get("webhook", {}).items():
                if k in ("responses", "bad_token", "replay"):
                    print(f"webhook {k}: {v}")
            if (res.get("deep") or {}).get("error"):
                print(f"[error] ciclo profundo: {res['deep']['error']}")
        if a.report:
            rep = write_cycle_report(res, Path(res["paths"]["reports"]) if a.out else HERE / ".tmp_ciclo_reporte")
            print(f"Reporte: {rep}")
            for r in milestone_rows(res):
                print(f"{r['id']}  {r['status']:<9} {r['name']}")
        if a.out:
            for k, v in res.get("paths", {}).items():
                print(f"{k}: {v}")
        bad = [n for n, s in res.get("stages", {}).items() if s["status"] == "error"]
        return 1 if bad else 0
    finally:
        if tmp_made:
            shutil.rmtree(tmp_made, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
