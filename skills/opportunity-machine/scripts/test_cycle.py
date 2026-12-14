#!/usr/bin/env python3
"""Test del ciclo simulado punta a punta (M10-P1). Script plano con assert; sin red externa ni CLIs de IA.

Todo en .tmp_test_cycle_<pid>/ (un directorio por proceso: dos corridas simultaneas no se pisan; se borra al final,
aunque falle). Dos escenarios: el simulado (cifras fijadas) y otro con aprobaciones de una persona (kit publicable). Guardas: ``socket.create_connection``, ``socket.getaddrinfo`` y
``httpx.Client.send`` fallan fuera de 127.0.0.1; ``machine._run_cli`` y ``ai.run_json/run_text`` lanzan error.

Convenciones de salida:
    [PENDIENTE] <que>   aserciones del plan que dependen de un modulo que todavia no existe: se saltan, no pasan en silencio.
    [DESVIO] <que>      aserciones del plan que no se cumplen con los datos del propio plan: se documenta y se fija lo real.
    [DEFECTO] <archivo>: <que>   el ciclo profundo destapo un fallo en un modulo ajeno: el test lo imprime y termina en 1.
    [INFO] <que>        dato del entorno que cambia lo que se comprueba (por ejemplo, sin Chromium no hay imagenes).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import socket
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

import ai  # noqa: E402
import approvals  # noqa: E402
import cycle_sim  # noqa: E402
import httpx  # noqa: E402
import info_config  # noqa: E402
import info_offer  # noqa: E402
import intel_db  # noqa: E402
import machine  # noqa: E402

TMP = HERE / os.environ.get("TEST_CYCLE_TMP", f".tmp_test_cycle_{os.getpid()}")  # por proceso: dos corridas no se pisan
LOCAL = ("127.0.0.1", "localhost", "::1")
VIOLATIONS: list[str] = []


def pendiente(msg: str) -> None:
    print(f"[PENDIENTE] {msg}")


def desvio(msg: str) -> None:
    print(f"[DESVIO] {msg}")


def info(msg: str) -> None:
    print(f"[INFO] {msg}")


def _install_guards() -> list:
    real_cc, real_gai, real_send = socket.create_connection, socket.getaddrinfo, httpx.Client.send

    def host_of(addr):
        return str(addr[0]) if isinstance(addr, (tuple, list)) else str(addr)

    def cc(address, *a, **k):
        if host_of(address) not in LOCAL:
            VIOLATIONS.append(f"create_connection {address}")
            raise AssertionError(f"conexion fuera de 127.0.0.1: {address}")
        return real_cc(address, *a, **k)

    def gai(host, *a, **k):
        if str(host) not in LOCAL:
            VIOLATIONS.append(f"getaddrinfo {host}")
            raise AssertionError(f"resolucion DNS fuera de 127.0.0.1: {host}")
        return real_gai(host, *a, **k)

    def send(self, request, *a, **k):
        if request.url.host not in LOCAL:
            VIOLATIONS.append(f"httpx {request.url}")
            raise AssertionError(f"httpx fuera de 127.0.0.1: {request.url}")
        return real_send(self, request, *a, **k)

    def no_ai(*a, **k):
        VIOLATIONS.append("ai")
        raise AssertionError("--provider none no debe invocar IA")

    def no_cli(cmd, t):
        VIOLATIONS.append(f"cli {cmd}")
        raise AssertionError(f"subprocess inesperado: {cmd}")

    socket.create_connection, socket.getaddrinfo, httpx.Client.send = cc, gai, send
    saved = [(ai, "run_json", ai.run_json), (ai, "run_text", ai.run_text), (machine, "_run_cli", machine._run_cli)]
    ai.run_json = ai.run_text = no_ai
    machine._run_cli = no_cli
    return [(socket, "create_connection", real_cc), (socket, "getaddrinfo", real_gai),
            (httpx.Client, "send", real_send)] + saved


def _restore(saved: list) -> None:
    for obj, name, val in saved:
        setattr(obj, name, val)


def _q(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]


def _snapshot(db: Path) -> dict[str, int]:
    return {t: n for t, n in cycle_sim._counts(db).items() if t in cycle_sim.IDEMPOTENT_TABLES}


def _norm(text: str) -> str:
    from compliance_lint import words
    return " ".join(words(text))


def _visible_lines(text: str) -> list[str]:
    """Lineas y oraciones de un texto de venta o de producto, sin marcas de Markdown ni de HTML."""
    import re
    out = []
    for ln in re.split(r"[\r\n]+|(?<=[.!?])\s+", re.sub(r"<[^>]+>", "\n", str(text or ""))):
        ln = re.sub(r"^\s*(?:#{1,6}|[-*>]|\[[ xX]\])*\s*", "", ln).strip()
        if ln:
            out.append(ln)
    return out


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _strings(v)]
    if isinstance(obj, list):
        return [x for v in obj for x in _strings(v)]
    return []


def no_competitor_copy(conn, data_dir: Path) -> None:
    """Regla del proyecto: se traslada el modelo, no el contenido. Ni los titulos ni las vinetas del producto, de la
    pagina de venta, de los anuncios y de las imagenes coinciden con una linea del temario del competidor."""
    det = next(r for r in _q(conn, "SELECT * FROM info_detected") if "X0000000A" in r["product_key"])
    syllabus = json.loads(det["syllabus_json"])
    assert len(syllabus) == 6, syllabus
    theirs = {_norm(x) for x in syllabus} | {_norm(det["promise"])}
    mine: list[tuple[str, str]] = []
    ver = _q(conn, "SELECT * FROM info_product_versions ORDER BY id")[0]
    outline = json.loads(ver["outline_json"])
    for sec in outline["sections"]:
        mine += [("esquema", sec["title"])] + [("esquema", b) for b in sec["bullets"]]
    for md in sorted((Path(ver["content_dir"])).glob("*.md")):
        mine += [(md.name, ln) for ln in _visible_lines(md.read_text(encoding="utf-8"))]
    for a in _q(conn, "SELECT * FROM info_assets"):
        mine += [(f"{a['kind']} {a['variant']}", t) for t in _strings(json.loads(a["text_json"]))]
    for f in (data_dir / "info-kit").rglob("index.html"):
        mine += [(f.name, ln) for ln in _visible_lines(f.read_text(encoding="utf-8"))]
    assert len(mine) > 40, len(mine)
    copied = [(w, t) for w, t in mine if _norm(t) in theirs]
    assert not copied, f"se copio texto del competidor: {copied}"
    # y el temario sale en el idioma del destino, con el mismo numero de modulos que el del competidor
    titles = [s["title"] for s in outline["sections"] if s["kind"] == "texto"]
    assert len(titles) == len(syllabus), titles
    blob = " ".join(titles).lower()
    assert not any(w in blob for w in ("timeline", "tracker", "template", "schedule", "checklists", "budget")), titles
    # originalidad: una vineta copiada literal del competidor no pasa
    import originality
    cfg = info_config.load_info_config()
    src = [det["promise"]] + syllabus
    bad = {"s01": "# Punto de partida\n\n- Budget sheet with deposit tracker\n- Un punto propio de este producto"}
    r = originality.check(bad, src, cfg, "none", "en", "es")
    assert r["cross_language"] == "no_verificable" and r["passed"] is False, r      # tambien con idiomas distintos
    assert any(sp["via"] == "linea" and sp["text"] == "budget sheet with deposit tracker" for sp in r["spans"]), r
    good = {"s01": "# Punto de partida\n\n- Presupuesto con control de anticipos\n- Un punto propio de este producto"}
    assert originality.check(good, src, cfg, "none", "en", "es")["passed"] is True


def persona_scenario() -> None:
    """Segundo escenario, en otra base: las aprobaciones las da una persona (by='ana', simulated=False). El kit debe
    poder llegar a publicable; y si el texto de una pieza cambia despues de aprobada, deja de serlo."""
    import info_kit
    t2 = TMP / "persona"
    # una persona carga un correo de soporte real de prueba (dominio .test: reservado, no de ejemplo) y confirma la hoja legal
    res = cycle_sim.run_cycle(t2, by="ana", simulated=False, cfg_overrides={
        "create.support_email": {"value": "soporte@tienda-de-prueba.test", "confidence": "dueño", "source": "carga de una persona (test)"},
        "offer.legal_withdrawal_days": {"confidence": "dueño"}})
    assert not any(s["status"] in ("error", "blocked") for s in res["stages"].values()), res["stages"]
    icfg = info_config.load_info_config(t2 / "infoproduct.config.json")
    data_dir, rep_dir = t2 / "data" / cycle_sim.SLUG, t2 / "reportes"
    conn = intel_db.connect(str(t2 / "intel.db"))
    try:
        oid = res["offer_id"]
        assert _q(conn, "SELECT COUNT(*) n FROM approvals WHERE COALESCE(simulated,0)=1")[0]["n"] == 0
        assert {r["decided_by"] for r in _q(conn, "SELECT decided_by FROM approvals WHERE status IN ('aprobado','rechazado')")} == {"ana"}
        kit = info_kit.build_kit(conn, oid, icfg, data_dir, rep_dir)
        assets = _q(conn, "SELECT * FROM info_assets WHERE offer_id=? ORDER BY id", (oid,))
        images = [a for a in assets if a["kind"] == "ad_image"]
        sin_render = [a for a in images if a["status"] == "pendiente_render"]
        if sin_render:
            info("sin Chromium no hay imagenes renderizadas: se admite el bloqueo pendiente_render")
            assert not kit["publishable"] and any("sin render" in b for b in kit["blockers"]), kit["blockers"]
            print(f"[INFO] bloqueos del kit sin Chromium: {kit['blockers']}")
            assert all("sin render" in b or "imagen" in b for b in kit["blockers"]), kit["blockers"]
        else:
            assert kit["publishable"] is True and kit["blockers"] == [], kit["blockers"]
            kj = json.loads((data_dir / "info-kit" / str(oid) / "kit.json").read_text(encoding="utf-8"))
            by_kind: dict[str, list[str]] = {}
            for a in kj["assets"]:
                by_kind.setdefault(a["kind"], []).append(a["approval"])
            assert by_kind.keys() >= {"ad_copy", "ad_image", "sales_page"}, by_kind
            assert all(v == "aprobado" for vs in by_kind.values() for v in vs), by_kind  # textos, imagenes y pagina de venta
            assert not any("simulad" in str(b).lower() for b in kj["blockers"])
            assert {a["status"] for a in assets} == {"aprobado"}, [(a["asset_code"], a["status"]) for a in assets]
            copies = json.loads((data_dir / "info-kit" / str(oid) / "ads" / "copies.json").read_text(encoding="utf-8"))
            assert len(copies) == 3 and all(c["tracking_url"].startswith("https://pay.hotmart.com/") for c in copies), copies
            # el caso inverso: cambiar el texto de una pieza ya aprobada deja el kit no publicable
            copy_row = next(a for a in assets if a["kind"] == "ad_copy")
            tj = json.loads(copy_row["text_json"])
            tj["headline"] = str(tj.get("headline", "")) + " (editado)"
            conn.execute("UPDATE info_assets SET text_json=? WHERE id=?", (json.dumps(tj, ensure_ascii=False), copy_row["id"]))
            conn.commit()
            kit2 = info_kit.build_kit(conn, oid, icfg, data_dir, rep_dir)
            assert kit2["publishable"] is False, kit2
            assert any(copy_row["asset_code"] in b and "sin aprobación vigente" in b for b in kit2["blockers"]), kit2["blockers"]
    finally:
        conn.close()


DEFECTOS: list[str] = []


def defecto(archivo: str, msg: str) -> None:
    """El ciclo profundo destapó un defecto en un módulo ajeno: se imprime y el test falla al final (no se arregla acá)."""
    print(f"[DEFECTO] {archivo}: {msg}")
    DEFECTOS.append(f"{archivo}: {msg}")


def check(cond: bool, archivo: str, msg: str) -> bool:
    if not cond:
        defecto(archivo, msg)
    return bool(cond)


def _metrics(db: Path, icfg: dict) -> tuple[dict, dict]:
    import info_scorecard
    conn = intel_db.connect(str(db))
    try:
        exp = _q(conn, "SELECT * FROM experiments ORDER BY id")[0]
        return info_scorecard.collect_metrics(conn, exp["id"], icfg), exp
    finally:
        conn.close()


def deep_scenario() -> float:
    """Ciclo profundo (M10-P2): ventas por HTTP al webhook real, Gumroad, exportación, originalidad, validación provisoria,
    conciliación y tablero con POST. Las cifras del esqueleto no cambian. Devuelve el tiempo en segundos."""
    import re
    t2 = TMP / "deep"
    t0 = time.monotonic()
    res = cycle_sim.run_cycle(t2, deep=True)
    elapsed = time.monotonic() - t0
    deep = res["deep"]
    assert "error" not in deep, deep.get("error")
    stages = res["stages"]
    assert not any(s["status"] in ("error", "blocked") for s in stages.values()), stages
    for k in ("ingest", "relevance", "funnel", "detect", "transfer", "create", "offer", "plan_test", "sales", "audit", "board"):
        assert stages[k]["status"] in ("ok", "partial"), (k, stages[k])
    db = t2 / "intel.db"
    icfg = info_config.load_info_config(t2 / "infoproduct.config.json")

    # ---- las cifras del esqueleto no cambian con deep=True
    m, exp = _metrics(db, icfg)
    assert m["spend"] == 3710.00 and m["orders"] == 11 and m["orders_placed"] == 12 and m["refunds"] == 1, m
    ev = res["experiment_posterior"]["evaluation"]
    assert ev["cost_per_purchase"] == 337.27 and ev["net_orders"] == 11, ev
    assert res["experiment_decision_before"] == "REVISAR_CHECKOUT" and exp["status"] == "ITERANDO", (res["experiment_decision_before"], exp)
    conn = intel_db.connect(str(db))
    try:
        recs = _q(conn, "SELECT r.rule_id, r.action FROM ad_recommendations r ORDER BY r.id")
        assert sorted((r["rule_id"], r["action"]) for r in recs) == [("R10", "revisar_seguimiento"), ("R4", "apagar"),
                                                                     ("R7", "iterar_creativo"), ("R9", "revisar_checkout")], recs
        sales = _q(conn, "SELECT * FROM sales")
        assert len(sales) == 16 and all(s["simulated"] == 1 and s["buyer_hash"] for s in sales), sales[:2]
        assert sum(1 for s in sales if s["role"] == "principal" and s["status"] == "reembolsada") == 1
        dump = "\n".join(conn.iterdump())
        assert "@example.com" not in dump, "la base guarda datos personales"
        assert "token-del-ciclo-simulado" not in dump and "token-malo" not in dump, "la base guarda un token del webhook"
        n_appr = _q(conn, "SELECT COUNT(*) n FROM approvals")[0]["n"]
        assert _q(conn, "SELECT COUNT(*) n FROM approvals WHERE requested_by='ciclo-profundo'")[0]["n"] == 0, "el POST del tablero tocó la base del ciclo"
    finally:
        conn.close()

    # ---- webhook real: 401 con token malo (no toca el libro) y 200 sin duplicar
    wh = deep["webhook"]
    check(wh["host"] == "127.0.0.1", "sales_webhook.py", f"no escucha en 127.0.0.1: {wh['host']}")
    check(wh["bad_token"]["status"] == 401, "sales_webhook.py", f"un token malo debía dar 401 y dio {wh['bad_token']['status']}")
    check(wh["bad_token"]["ledger_before"] == wh["bad_token"]["ledger_after"], "sales_webhook.py",
          f"un evento con token malo tocó el libro: {wh['bad_token']}")
    check(not wh["non_200"] and wh["responses"] == {200: wh["sent"]}, "sales_webhook.py",
          f"respuestas inesperadas a eventos válidos: {wh['responses']} {wh['non_200'][:3]}")
    check(wh["replay"]["status"] == 200 and wh["replay"]["new"] == 0 and wh["replay"]["duplicates"] == 1, "sales_webhook.py",
          f"repetir un evento debía dar 200 con 0 nuevos y 1 duplicado: {wh['replay']}")
    check(wh["replay"]["ledger_before"] == wh["replay"]["ledger_after"], "sales_webhook.py", f"un duplicado agregó filas: {wh['replay']}")
    check(wh["duplicates"] == 1 and wh["new"] == wh["distinct_events"] == res["sim_events"] - 1, "sales_webhook.py",
          f"nuevos/duplicados: {wh['new']}/{wh['duplicates']} (eventos distintos {wh['distinct_events']})")
    check(wh["ledger"] == {"sales": 16, "events": wh["distinct_events"]}, "sales_core.py", f"libro tras el webhook: {wh['ledger']}")
    assert stages["sales"]["status"] in ("ok", "partial") and "0/0 archivos" in stages["sales"]["summary"], stages["sales"]

    # ---- segunda corrida: Gumroad (webhook con ?k= y CSV)
    gum = deep["gumroad"]
    assert not any(s["status"] in ("error", "blocked") for s in gum["stages"].values()), gum["stages"]
    gw, gc = gum["deep"]["webhook"], gum["deep"]["csv"]
    check(gw["bad_token"]["status"] == 401 and gw["bad_token"]["ledger_before"] == gw["bad_token"]["ledger_after"],
          "sales_gumroad.py", f"el ?k= malo debía dar 401 sin tocar el libro: {gw['bad_token']}")
    check(not gw["non_200"] and gw["replay"]["status"] == 200 and gw["replay"]["duplicates"] == 1, "sales_gumroad.py",
          f"respuestas del webhook de Gumroad: {gw['responses']} {gw['non_200'][:3]} {gw['replay']}")
    check(gum["counts"]["sales"] == 16 and gum["counts"]["sales_events"] == gw["distinct_events"], "sales_gumroad.py",
          f"libro de Gumroad: ventas {gum['counts']['sales']}, eventos {gum['counts']['sales_events']}")
    check(gc["parsed"] == gc["rows"] == 16 and gc["types"].get("reembolso") == gc["expected_refunds"] == 1 and gc["amount_ok"],
          "sales_gumroad.py", f"parse_csv no devolvió lo que generó sales_sim: {gc}")
    gm, gexp = _metrics(Path(gum["paths"]["db"]), info_config.load_info_config(Path(gum["paths"]["db"]).parent / "infoproduct.config.json"))
    check(gm["orders"] == 11 and gm["orders_placed"] == 12 and gm["refunds"] == 1, "info_scorecard.py",
          f"pedidos netos con Gumroad: {gm['orders']} de {gm['orders_placed']}, reembolsos {gm['refunds']}")

    # ---- exportación real (si hay Chromium y openpyxl); sin ellos queda 'pendiente', nunca 'error'
    ex = deep["export"]
    check(set(ex["by_status"]) <= {"ok", "pendiente"}, "product_export.py", f"el manifiesto tiene estados distintos de ok/pendiente: {ex['by_status']}")
    check(not ex["problems"], "product_export.py", f"PDF con problemas: {ex['problems']}")
    has_xl = "note" not in ex["xlsx"]
    if deep["chromium"]:
        check(ex["pdf_ok"] >= 1 and ex["by_kind"].get("pdf", {}).get("pendiente", 0) == 0, "product_export.py",
              f"con Chromium los PDF debían quedar ok: {ex['by_kind'].get('pdf')}")
        check(set(ex["images"]) == {"aprobado"} and len(ex["image_sizes"]) == sum(ex["images"].values()) >= 1, "ad_images.py",
              f"con Chromium las imágenes debían quedar renderizadas y aprobadas: {ex['images']} {ex['image_sizes']}")
        check(all(w > 0 and h > 0 for w, h in ex["image_sizes"]), "ad_images.py", f"tamaños de imagen inválidos: {ex['image_sizes']}")
    else:
        info("sin Chromium: los PDF y las imágenes quedan pendientes (no error)")
        check("error" not in ex["by_status"] and "error" not in ex["images"], "product_export.py", "sin Chromium debe haber 'pendiente', no 'error'")
    if has_xl:
        check(ex["xlsx"]["present"] >= 1 and ex["xlsx"]["sheets"] >= 1, "product_export.py", f"no hay una hoja de cálculo legible: {ex['xlsx']}")
        if not ex["xlsx"]["formulas"]:
            info("la planilla por defecto (--provider none, product_build) tiene dos columnas y ninguna fórmula; no es un fallo de la exportación")
    else:
        info("sin openpyxl: la hoja de cálculo queda pendiente")

    # ---- originalidad, validación provisoria, conciliación
    og = deep["originality"]
    check(og.get("passed") is True and og.get("cross_language") == "no_verificable", "originality.py", f"originalidad: {og}")
    va = deep["validation"]
    check(va["provisional"] is True and va["provisional_orders"] == 11, "info_scorecard.py", f"la validación debía ser provisoria con 11 pedidos: {va}")
    rc = deep["reconcile"]
    check(rc["orphans"] == 0, "ad_audit.py", f"ventas huérfanas en la conciliación: {rc['orphans']}")
    a4 = next((a for a in rc["by_asset"] if a["asset_code"] == "A4"), {})
    check(a4.get("flagged") is True and a4.get("meta_purchases") == 4 and a4.get("real_purchases") == 0, "ad_audit.py",
          f"A4 debía quedar señalado con 4 compras de Meta y 0 reales: {a4}")
    check(not next((a for a in rc["by_asset"] if a["asset_code"] == "A2"), {}).get("flagged"), "ad_audit.py", "A2 no debía quedar señalado")
    kit = deep["kit"]
    check(kit["publishable"] is False and any("simulad" in str(b).lower() for b in kit["blockers"]), "info_kit.py",
          f"el kit con aprobaciones simuladas debía quedar no publicable: {kit}")

    # ---- tablero en modo servidor: POST con token aprueba una pendiente creada a propósito
    b = deep["board"]
    check(b["get_status"] == 200 and b["form_found"] and b["token_in_page"] and b["status_before"] == "pendiente", "board.py",
          f"la página no ofrece el formulario con token de la aprobación pendiente: {b}")
    check(b["bad_token_status"] == 403 and b["after_bad_token"] == "pendiente", "board.py", f"un token malo debía dar 403 sin cambios: {b}")
    check(b["post_status"] == 303 and b["after_post"] == "aprobado" and b["decided_by"] == "ana", "board.py",
          f"el POST con token debía aprobar (303): {b}")
    conn = intel_db.connect(str(db))
    try:
        assert _q(conn, "SELECT COUNT(*) n FROM approvals")[0]["n"] == n_appr  # la base del ciclo no cambió
    finally:
        conn.close()

    # ---- reporte ciclo-simulado.html
    rep = cycle_sim.write_cycle_report(res)
    html = rep.read_text(encoding="utf-8")
    rows = cycle_sim.milestone_rows(res)
    assert [r["id"] for r in rows] == [f"M{i}" for i in range(1, 10)], rows
    for r in rows:
        assert r["status"] in ("ok", "pendiente", "falla") and r["evidence"], r
        if r["status"] != "ok":
            print(f"[INFO] {r['id']} {r['name']}: {r['status']} ({r['reason']})")
    falla = [r for r in rows if r["status"] == "falla"]
    check(not falla, "cycle_sim.py", f"metas en falla en el reporte: {[(r['id'], r['reason']) for r in falla]}")
    assert all(r["reason"] for r in rows if r["status"] != "ok"), rows  # pendiente con motivo
    assert "SIMULADO" in html and "Recorrido de M1 a M9" in html and "Qué falta para el ciclo real" in html
    assert [x for x in re.findall(r'<span class="sec-num">(\d\d)</span>', html)] == ["01", "02", "03", "04"]
    assert all(f"M{i} " in html for i in range(1, 10)) and html.count("pendiente del dueño") == 15, html.count("pendiente del dueño")
    assert "3,710.00 MXN" in html and "3,090.92 MXN" in html and "-619.08 MXN" in html and not re.search(r"\d\.\d MXN", html)
    assert "@example.com" not in html and not re.search("[\U0001F000-\U0001FAFF☀-➿]", html), "emoji o dato personal en el reporte"
    assert (rep.parent / "theme.css").is_file()
    return elapsed


def main() -> int:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    saved = _install_guards()
    try:
        t0 = time.monotonic()
        res = cycle_sim.run_cycle(TMP)
        elapsed = time.monotonic() - t0
        db = TMP / "intel.db"
        icfg = info_config.load_info_config(TMP / "infoproduct.config.json")
        conn = intel_db.connect(str(db))
        try:
            # ------------------------------------------------ etapas
            stages = res["stages"]
            assert res["notes"] == [] or all("[A4]" not in n for n in res["notes"]), res["notes"]
            errors = {k: v for k, v in stages.items() if v["status"] == "error"}
            assert not errors, errors
            assert not any(s["status"] == "blocked" for s in stages.values()), stages
            for k in ("ingest", "relevance", "funnel", "detect", "transfer", "create", "offer", "plan_test", "sales",
                      "audit", "board"):
                assert stages[k]["status"] in ("ok", "partial"), (k, stages[k])
            assert stages["create"]["summary"].startswith("1 producto"), stages["create"]  # contrato: cuenta la firma de la pasada
            if importlib.util.find_spec("perf_estimate") is None:
                assert stages["estimate"]["status"] == "skipped", stages["estimate"]
                pendiente("estimate: perf_estimate todavia no existe; la etapa queda skipped (M2)")
            else:
                assert stages["estimate"]["status"] in ("ok", "partial"), stages["estimate"]
            assert 1 <= res["loops"] <= cycle_sim.MAX_LOOPS, res["loops"]

            # ------------------------------------------------ deteccion
            det = {r["product_key"]: r for r in _q(conn, "SELECT * FROM info_detected")}
            kit_a = next(r for k, r in det.items() if "X0000000A" in k)
            assert kit_a["checkout_platform"] == "hotmart" and kit_a["is_infoproduct"] == 1, kit_a
            saas = next(r for k, r in det.items() if k.endswith("saas.html"))
            assert saas["is_infoproduct"] == 0, saas
            assert kit_a["price_amount"] == 27.0 and kit_a["price_currency"] == "USD", kit_a  # contrato funnel_spy -> detect

            # ------------------------------------------------ traslado MX aprobado
            appr_t = _q(conn, "SELECT * FROM info_transfers WHERE status='aprobado'")
            assert len(appr_t) == 1, appr_t
            tr = appr_t[0]
            assert tr["gap_class"] == "demanda_con_espacio" and tr["price_currency"] == "MXN" and tr["target_country"] == "MX", tr
            assert tr["price_amount"] is not None and int(round(tr["price_amount"])) % 10 in (7, 9), tr["price_amount"]
            assert tr["rank"] == 1 and tr["detected_id"] == kit_a["id"], tr
            rej = _q(conn, "SELECT a.note FROM approvals a WHERE gate='elegir_traslado' AND status='rechazado'")
            assert rej and all("un solo traslado" in r["note"] for r in rej), rej

            # ------------------------------------------------ producto
            prod = _q(conn, "SELECT * FROM info_products")[0]
            assert prod["lifecycle"] == "listo" and prod["niche_slug"] == cycle_sim.SLUG, prod
            ver = _q(conn, "SELECT * FROM info_product_versions WHERE product_id=?", (prod["id"],))[0]
            assert ver["status"] == "firmado" and prod["current_version_id"] == ver["id"], (ver["status"], prod)
            files = json.loads(ver["files_json"])
            assert files, "manifiesto vacio"
            vdir = TMP / "data" / cycle_sim.SLUG / "products" / str(prod["id"]) / f"v{ver['version']}"
            for f in files:
                fp = vdir / f["path"]
                assert fp.is_file(), fp
                assert hashlib.sha256(fp.read_bytes()).hexdigest() == f["sha256"], f["path"]

            # ------------------------------------------------ oferta
            offer = _q(conn, "SELECT * FROM info_offers")[0]
            plat_opts = [int(x) for x in info_config.val(icfg, "offer.platform_guarantee_options")[offer["platform"]]]
            assert offer["guarantee_days"] >= 5 and offer["guarantee_days"] >= min(plat_opts), offer
            assert offer["guarantee_days"] >= info_offer.guarantee_days("MX", offer["platform"], icfg), offer
            assert offer["currency"] == "MXN" and offer["price"] == tr["price_amount"], offer
            assert offer["checkout_url"] == "https://pay.hotmart.com/X0000000B"
            assets = _q(conn, "SELECT * FROM info_assets WHERE kind='ad_copy' ORDER BY id")
            assert len(assets) >= 3 and all(a["status"] == "aprobado" for a in assets), assets
            if len(assets) < 4:
                desvio(f"el plan espera 4 codigos ad_copy con copies_per_offer=4, pero make_copies da un texto por angulo "
                       f"(offer.angles tiene 3 plantillas): hay {len(assets)}; el [A4] de los insights coincide con la pieza "
                       f"de imagen A4 (asset_code compartido entre tipos de pieza)")
            assert len(assets) == 3, assets
            kinds = {a["asset_code"]: a["kind"] for a in _q(conn, "SELECT asset_code, kind FROM info_assets")}
            assert kinds.get("A4") in ("ad_image", None), kinds
            assert offer["status"] == "en_test", offer["status"]  # plan de test aprobado -> la oferta pasa a en_test
            assert prod["name"] == "Plantilla para organizar tu boda" and "sin localizar" not in prod["name"], prod["name"]
            pieces = {a["kind"]: a["status"] for a in _q(conn, "SELECT kind, status FROM info_assets")}
            assert pieces.get("sales_page") == "aprobado", pieces  # la aprobacion de la pagina se sincroniza con su estado

            # ------------------------------------------------ aprobaciones
            bad = _q(conn, "SELECT id, gate, status FROM approvals WHERE COALESCE(simulated,0)=0")
            assert not bad, bad
            assert _q(conn, "SELECT COUNT(*) n FROM approvals")[0]["n"] >= 7
            gates = {r["gate"] for r in _q(conn, "SELECT DISTINCT gate FROM approvals")}
            assert gates == set(approvals.GATES), gates
            assert not approvals.pending(conn)
            try:
                kit_mod = importlib.import_module("info_kit")
            except ModuleNotFoundError as exc:
                if exc.name != "info_kit":
                    raise
                kit_mod = None
            if kit_mod is None:
                pendiente("info_kit.build_kit(...)['publishable'] es False con un bloqueo que menciona 'simulad' (M5-P3)")
            else:
                kit = kit_mod.build_kit(conn, offer["id"], icfg, TMP / "data" / cycle_sim.SLUG, TMP / "reportes")
                assert kit["publishable"] is False, kit
                assert any("simulad" in str(b).lower() for b in kit["blockers"]), kit["blockers"]
                # y el correo de ejemplo del escenario simulado y la hoja legal sin confirmar tambien bloquean
                assert any("correo de soporte de ejemplo" in str(b) for b in kit["blockers"]), kit["blockers"]
                assert any("offer.legal_withdrawal_days" in str(b) for b in kit["blockers"]), kit["blockers"]

            no_competitor_copy(conn, TMP / "data" / cycle_sim.SLUG)

            # ------------------------------------------------ ventas
            sales = _q(conn, "SELECT * FROM sales")
            principal = [s for s in sales if s["role"] == "principal"]
            bump = [s for s in sales if s["role"] == "bump"]
            assert len(principal) == 12, len(principal)
            assert sum(1 for s in principal if s["status"] == "reembolsada") == 1
            assert 1 <= len(bump) <= 12, len(bump)
            assert all(s["offer_id"] == offer["id"] and s["simulated"] == 1 for s in sales), sales[:2]
            ing = json.loads((TMP / "data" / cycle_sim.SLUG / "run_state.json").read_text(encoding="utf-8"))["stages"]["sales"]
            assert ing["data"]["ingest"]["duplicates"] == 1 and ing["data"]["ingest"]["orphans"] == 0, ing["data"]["ingest"]
            n_ev = conn.execute("SELECT COUNT(*) FROM sales_events").fetchone()[0]
            assert n_ev == res["sim_events"] - 1, (n_ev, res["sim_events"])  # el duplicado no agrega fila al libro de eventos
            dump = "\n".join(conn.iterdump())
            assert "@example.com" not in dump, "la base guarda datos personales"
            assert all(s["buyer_hash"] for s in principal)
            pp = {r["external_product_id"]: r["role"] for r in _q(conn, "SELECT * FROM platform_products")}
            assert pp == {"P-MAIN": "principal", "P-BUMP": "bump"}, pp

            # ------------------------------------------------ auditoria
            assert conn.execute("SELECT COUNT(*) FROM ad_daily_metrics").fetchone()[0] == 28
            assert conn.execute("SELECT COUNT(*) FROM ad_entities").fetchone()[0] == 4
            acc = _q(conn, "SELECT * FROM ad_accounts")[0]
            assert acc["currency"] == "MXN", acc
            recs = _q(conn, "SELECT r.*, COALESCE(e.name, r.ad_id) AS name FROM ad_recommendations r "
                            "LEFT JOIN ad_entities e ON e.ad_id=r.ad_id")
            by_ad = {}
            for r in recs:
                by_ad.setdefault(r["name"], set()).add(r["action"])
            # un consejo principal por anuncio y UNA recomendacion de checkout para toda la oferta (conjunto exacto)
            cod = [a["asset_code"] for a in assets]
            assert by_ad == {f"Kit boda [{cod[0]}]": {"apagar"},                  # A1: gasto sin ventas (R4)
                             f"Kit boda [{cod[2]}]": {"iterar_creativo"},         # A3: CTR de enlace bajo (R7)
                             "Kit boda [A4]": {"revisar_seguimiento"},            # A4: Meta cuenta compras que no existen (R10)
                             "oferta:1": {"revisar_checkout"}}, by_ad             # R9 a nivel de oferta, no por anuncio
            assert len(recs) == 4 and {r["rule_id"] for r in recs} == {"R4", "R7", "R9", "R10"}, recs
            assert [r["level"] for r in recs if r["rule_id"] == "R9"] == ["oferta"]
            assert not [r for r in _q(conn, "SELECT * FROM ad_recommendations") if r["rule_id"] == "R2"], "R2: gasto sin plan aprobado"
            assert all("MXN" in r["reason"] for r in recs if r["rule_id"] == "R4"), recs

            # ------------------------------------------------ experimento y decision (cifras fijadas a mano)
            exp = _q(conn, "SELECT * FROM experiments")[0]
            import info_scorecard
            import sales_core
            m = info_scorecard.collect_metrics(conn, exp["id"], icfg)
            assert m["spend"] == 3710.00 and m["orders"] == 11 and m["orders_placed"] == 12 and m["refunds"] == 1, m  # los cuatro anuncios
            assert m["days"] == 7 and m["currencies"] == ["MXN"], m
            # una sola cuenta del neto: el scorecard toma el de sales_core.summary (incluye la comision de la venta reembolsada)
            core = sales_core.summary(conn, icfg, offer_id=offer["id"])["MXN"]
            assert round(core["net"], 2) == 3090.92 and m["net"] == 3090.92, (core, m["net"])
            a2m = m["per_ad"][assets[1]["asset_code"]]
            assert a2m["purchases_real"] == 11 and a2m["spend"] == 1050.00 and abs(a2m["spend"] / 11 - 95.45) < 0.01, a2m
            ev = res["experiment_posterior"]["evaluation"]
            be = res["experiment_posterior"]["plan"]["breakeven_cpa"]
            assert ev["cost_per_purchase"] == 337.27 and ev["net_orders"] == 11, ev
            assert abs(ev["p_le_breakeven"] - 0.19) < 0.005 and abs(be - 249.45) < 0.01, (ev["p_le_breakeven"], be)
            assert res["experiment_decision_before"] == "REVISAR_CHECKOUT", res["experiment_decision_before"]
            assert cycle_sim.decision_for("REVISAR_CHECKOUT") == "iterar"
            assert res["experiment_status_before"] == "EN_CURSO", res["experiment_status_before"]
            assert exp["status"] == "ITERANDO" == res["experiment_status_after"], (exp["status"], res)
            assert res["learnings_after"] == res["learnings_before"] + 1, res
            assert exp["profile"] == "infoproducto" and exp["info_offer_id"] == offer["id"], exp
            assert ev["ads_to_kill"] and ev["ads_to_kill"][0]["asset_code"] == assets[0]["asset_code"], ev
            dec = _q(conn, "SELECT * FROM decisions")
            assert len(dec) == 1 and dec[0]["decision"] == "iterar" and dec[0]["simulated"] == 1, dec
            assert cycle_sim.decision_for("VALIDADO") == "validado" and cycle_sim.decision_for("MATAR_PRODUCTO") == "matar"
            assert cycle_sim.decision_for("SEGUIR") == "seguir"
            assert "REVISAR_CHECKOUT" in dec[0]["why"], dec[0]["why"]
            learn = _q(conn, "SELECT * FROM learnings")
            assert len(learn) == 1 and learn[0]["scope"] == "formato" and learn[0]["source_experiment_id"] == exp["id"], learn
            # la lección solo afirma lo que dicen las cifras: A2 gana con 95.45 por compra; el conjunto queda sobre el
            # equilibrio por los anuncios sin ventas
            lesson = learn[0]["rule"]
            assert "valida con CPA bajo" not in lesson and "el conjunto valida" not in lesson, lesson
            assert f"{assets[1]['asset_code']} gana con 95.45 MXN por compra (11 compras)" in lesson, lesson
            assert "337.27 MXN por compra frente a 249.45 MXN" in lesson, lesson
            assert "sobre el equilibrio" in lesson and "probabilidad de estar bajo el equilibrio 0.19" in lesson, lesson
            assert f"{assets[0]['asset_code']} (1,750.00 MXN)" in lesson, lesson

            # ------------------------------------------------ tablero
            board = TMP / "reportes" / "tablero.html"
            assert board.is_file()
            html = board.read_text(encoding="utf-8")
            assert "SIMULADO" in html
            assert "@example.com" not in html
            # el tablero muestra la cuenta del scorecard (11 netos, 337.27, 0.19), no 12 brutos
            assert f"{ev['net_orders']} pedidos netos" in html and f"{ev['cost_per_purchase']:,.2f} MXN" in html, "cuenta"
            assert f"{ev['p_le_breakeven']:.2f}" in html and "12 pedidos brutos" in html and "Decididos (0)" in html and "En curso (1)" in html
            assert "DISTINTA DE LA RECOMENDADA" not in html and "Kit boda [A1]" in html and "id 940000001" in html
            assert "Tablero de decisión" in html and "Qué espera tu decisión" in html
            n_ok = _q(conn, "SELECT COUNT(*) n FROM approvals WHERE status='aprobado'")[0]["n"]
            n_no = _q(conn, "SELECT COUNT(*) n FROM approvals WHERE status='rechazado'")[0]["n"]
            assert n_no >= 1 and res["approvals_decided"] == n_ok + n_no, (n_ok, n_no, res["approvals_decided"])
            assert f"{n_ok + n_no} decisión(es) de aprobación SIMULADA(S) ({n_ok} aprobada(s) y {n_no} rechazada(s))" in html, "alerta"
            import re
            assert not re.search(r"\d\.\d MXN", html)
            # la hoja de estilos viaja junto al tablero (el directorio de salida está fuera del repo)
            css = TMP / "reportes" / "theme.css"
            assert css.is_file() and css.read_bytes() == (HERE.parent.parent.parent / "reportes" / "theme.css").read_bytes()
        finally:
            conn.close()

        counts1 = _snapshot(db)
        full1 = cycle_sim._counts(db)

        # ------------------------------------------------ idempotencia: repetir todo el ciclo sobre la misma base
        res2 = cycle_sim.run_cycle(TMP)
        counts2 = _snapshot(db)
        assert counts1 == counts2, {k: (counts1[k], counts2[k]) for k in counts1 if counts1[k] != counts2[k]}
        full2 = cycle_sim._counts(db)
        assert full1 == full2, {k: (full1[k], full2[k]) for k in full1 if full1[k] != full2[k]}
        assert not any(s["status"] in ("error", "blocked") for s in res2["stages"].values()), res2["stages"]
        conn = intel_db.connect(str(db))
        try:
            st2 = conn.execute("SELECT status FROM experiments").fetchone()[0]
            assert st2 == "ITERANDO", ("la auditoria cambio el estado que puso una persona", st2)
        finally:
            conn.close()

        persona_scenario()
        deep_elapsed = deep_scenario()
        assert not VIOLATIONS, VIOLATIONS
        limit = 240 if cycle_sim.chromium_available() else 120
        assert deep_elapsed < limit, f"el ciclo profundo tardó {deep_elapsed:.1f} s (límite {limit} s)"
        print(f"ciclo: {elapsed:.1f} s; ciclo profundo: {deep_elapsed:.1f} s; vueltas de aprobacion: {res['loops']}; conteos: "
              + ", ".join(f"{k}={v}" for k, v in res["counts"].items() if v))
        if DEFECTOS:
            print(f"FALLA test_cycle: {len(DEFECTOS)} defecto(s) en otros módulos (ver [DEFECTO] arriba)")
            return 1
        print("OK test_cycle")
        return 0
    finally:
        _restore(saved)
        time.sleep(0.05)
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
