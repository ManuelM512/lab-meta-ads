#!/usr/bin/env python3
"""Tests de product_detect P1 (script plano con assert; sin red)."""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intel_db  # noqa: E402
import product_detect as P  # noqa: E402
from common import REPO_ROOT  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_product_detect"
NICHE = "wedding-fixture"
FIX = HERE / "fixtures" / "info"


def rows(conn):
    return {r["product_key"]: r for r in conn.execute("SELECT * FROM info_detected WHERE niche_slug=?", (NICHE,))}


def main() -> None:
    cfg = load_info_config()
    # --- funciones puras
    assert P.checkout_platform("https://x.gumroad.com/l/a", cfg) == ("gumroad", "C")
    assert P.checkout_platform("https://pay.hotmart.com/X1?off=a", cfg) == ("hotmart", "B")
    assert P.checkout_platform("https://hotm.art/abc", cfg)[0] == "hotmart"
    assert P.checkout_platform("https://notgumroad.com/l/a", cfg) == (None, "")
    assert P.checkout_platform("", cfg) == (None, "")
    syl = P.extract_syllabus("Titulo\nWhat's inside\n• uno solo\n• dos cosas\n• tres cosas\n\n• afuera", cfg)
    assert syl == ["uno solo", "dos cosas", "tres cosas"], syl
    assert P.extract_syllabus("sin header\nnada", cfg) == []
    c = P.classify({"checkout_platform": "hotmart", "format": "pack", "billing": "one_time", "price_amount": 27,
                    "price_currency": "USD", "guarantee_days": 30, "syllabus": ["a", "b", "c"]}, cfg)
    assert c["is_infoproduct"] and c["confidence"] == 1.0 and len(c["reasons"]) == 5
    c = P.classify({"checkout_platform": None, "format": "pack", "billing": "monthly", "price_amount": 12,
                    "price_currency": "USD"}, cfg)
    assert not c["is_infoproduct"] and c["confidence"] == 0.0
    c = P.classify({"checkout_platform": "gumroad", "price_amount": 100, "price_currency": "MXN"}, cfg)
    assert c["confidence"] == 0.5 and any("sin tasa" in r for r in c["reasons"]), c
    # direccion de la tasa: fx.rates.MXN = 18 es MXN por USD -> 450 MXN = 25 USD (bajo el tope de 47), 1000 MXN = 55.6 USD (sobre)
    cfg_mx = copy.deepcopy(cfg)
    cfg_mx["fx"]["rates"]["MXN"] = {"value": 18, "source": "test", "confidence": "C"}
    assert abs(P._to_usd(450, "MXN", cfg_mx)[0] - 25.0) < 1e-9
    c = P.classify({"checkout_platform": "gumroad", "price_amount": 450, "price_currency": "MXN"}, cfg_mx)
    assert c["confidence"] == 0.65 and any("25.00 USD" in r for r in c["reasons"]), c
    c = P.classify({"checkout_platform": "gumroad", "price_amount": 1000, "price_currency": "MXN"}, cfg_mx)
    assert c["confidence"] == 0.5 and any("sobre el tope" in r for r in c["reasons"]), c

    # --- base y fixtures
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = intel_db.connect(TMP / "intel.db")
    try:
        intel_db.upsert_niche(conn, NICHE, "Wedding fixture")
        intel_db.ingest_ads_json(conn, NICHE, FIX / "source_ads.json")
        mapping = json.loads((FIX / "landings" / "map.json").read_text(encoding="utf-8"))
        rel = (FIX / "landings").relative_to(REPO_ROOT).as_posix()
        for url, fname in mapping.items():
            lid = conn.execute("SELECT id FROM landings WHERE niche_slug=? AND canonical_url=?",
                               (NICHE, intel_db.canonicalize_url(url))).fetchone()["id"]
            sid = conn.execute("INSERT INTO landing_snapshots(landing_id, captured_at, content_hash, html_path, text_excerpt)"
                               " VALUES(?,?,?,?,?)", (lid, "2026-12-01", "h" + fname, f"{rel}/{fname}", "x")).lastrowid
            saas = fname == "saas.html"
            conn.execute("INSERT INTO observed_offers(landing_id, snapshot_id, promise, price_amount, price_currency, billing,"
                         " guarantee_days, evidence_json) VALUES(?,?,?,?,?,?,?,?)",
                         (lid, sid, "promesa " + fname, 12 if saas else 27, "USD", "monthly" if saas else "one_time",
                          None if saas else 30, json.dumps({"price": {"quote": "USD 27"}})))
        conn.commit()

        res = P.detect_niche(conn, NICHE, cfg, TMP)
        assert res["detected"] == 3 and len(res["ids"]) == 3, res
        r = rows(conn)
        by_plat = {v["checkout_platform"]: v for v in r.values()}
        a = by_plat["hotmart"]
        assert a["product_key"] == "https://pay.hotmart.com/X0000000A", a["product_key"]
        assert a["is_infoproduct"] == 1 and len(json.loads(a["syllabus_json"])) == 6, a["syllabus_json"]
        assert json.loads(a["signals_json"])["label"] in ("candidato", "persistente")
        assert a["price_amount"] == 27 and a["guarantee_days"] == 30 and a["format"] and "price" in a["evidence_json"]
        assert by_plat["gumroad"]["is_infoproduct"] == 1
        saas = by_plat[None]
        assert saas["is_infoproduct"] == 0 and saas["product_key"].startswith("https://planit-saas.example")
        assert res["infoproducts"] == 2

        # segunda corrida: sin filas nuevas
        before = conn.execute("SELECT COUNT(*) FROM info_detected").fetchone()[0]
        P.detect_niche(conn, NICHE, cfg, TMP)
        assert conn.execute("SELECT COUNT(*) FROM info_detected").fetchone()[0] == before == 3

        # descarte persistente
        assert P._discard(conn, a["id"], "ana", "no aplica")
        P.detect_niche(conn, NICHE, cfg, TMP)
        d = conn.execute("SELECT status, signals_json FROM info_detected WHERE id=?", (a["id"],)).fetchone()
        assert d["status"] == "descartado" and json.loads(d["signals_json"])["discarded"]["by"] == "ana"
        assert P.main(["--niche", NICHE, "--db", str(TMP / "intel.db"), "--discard", str(by_plat["gumroad"]["id"]),
                       "--by", "ana", "--note", "x"]) == 0

        # competidor que pasa a irrelevante: su ficha queda descartada con nota
        cid = saas["competitor_id"]
        conn.execute("UPDATE competitors SET relevance='irrelevant' WHERE id=?", (cid,))
        conn.commit()
        res = P.detect_niche(conn, NICHE, cfg, TMP)
        s = conn.execute("SELECT status, signals_json FROM info_detected WHERE id=?", (saas["id"],)).fetchone()
        assert s["status"] == "descartado" and json.loads(s["signals_json"])["discarded"]["note"] == "irrelevante"
        assert saas["id"] not in res["ids"]
    finally:
        conn.close()

    # --- competidor irrelevante desde el inicio: excluido
    conn = intel_db.connect(TMP / "intel2.db")
    try:
        intel_db.upsert_niche(conn, NICHE, "Wedding fixture")
        intel_db.ingest_ads_json(conn, NICHE, FIX / "source_ads.json")
        conn.execute("UPDATE competitors SET relevance='irrelevant' WHERE page_name='WeddingKit A'")
        conn.commit()
        res = P.detect_niche(conn, NICHE, cfg, TMP)
        assert res["detected"] == 0, res
        # run_stage sin snapshots -> skipped
        from types import SimpleNamespace
        ctx = SimpleNamespace(conn=conn, slug=NICHE, ddir=TMP, info_cfg=cfg, provider=lambda: "none")
        assert P.run_stage(ctx)["status"] == "skipped"
    finally:
        conn.close()
    conn = intel_db.connect(TMP / "intel.db")
    try:
        ctx = SimpleNamespace(conn=conn, slug=NICHE, ddir=TMP, info_cfg=cfg, provider=lambda: "none")
        out = P.run_stage(ctx)
        assert out["status"] == "ok" and "fichas" in out["summary"] and "persistentes" in out["summary"], out
        # M9-P3: una lección con 2+ tokens en común aparece en signals_json.learnings; no cambia el resto
        conn.execute("INSERT INTO info_detected(niche_slug, product_key, source_country, checkout_platform, is_infoproduct, "
                     "format, promise, signals_json, status) VALUES(?,?,?,?,1,?,?,?,'detectado')",
                     (NICHE, "manual-m9p3", "US", "gumroad", "checklist", "lista de boda", "{}"))
        conn.commit()
        row = conn.execute("SELECT id, format, source_country, checkout_platform FROM info_detected "
                           "WHERE product_key='manual-m9p3'").fetchone()
        rule = f"{row['format']} {row['checkout_platform']} no convirtió en {row['source_country']}"
        conn.execute("INSERT INTO learnings(niche_slug, created_at, scope, rule, evidence_level, n) "
                     "VALUES(?,?,?,?,?,1)", (NICHE, "2026-12-14", "formato", rule, "decision:1"))
        conn.commit()
        flag_before = conn.execute("SELECT id, is_infoproduct, status, format, promise FROM info_detected ORDER BY id").fetchall()
        out = P.run_stage(ctx)
        assert out["data"]["learnings_applied"] >= 1 and "learnings_warning" not in out["data"], out["data"]
        sig = json.loads(conn.execute("SELECT signals_json FROM info_detected WHERE id=?", (row["id"],)).fetchone()[0])
        assert sig["learnings"][0]["text"] == rule and sig["learnings"][0]["scope"] == "formato", sig
        assert flag_before == conn.execute("SELECT id, is_infoproduct, status, format, promise FROM info_detected ORDER BY id").fetchall()
        s1 = conn.execute("SELECT id, signals_json FROM info_detected ORDER BY id").fetchall()
        P.run_stage(ctx)
        assert s1 == conn.execute("SELECT id, signals_json FROM info_detected ORDER BY id").fetchall()  # idempotente
        # el reporte de fichas muestra la lección: escapada y con su decisión; la simulada, rotulada
        conn.execute("UPDATE learnings SET rule=? WHERE scope='formato'", (rule + " <script>alert(5)</script>",))
        conn.execute("INSERT INTO decisions(niche_slug, subject_type, subject_id, decision, decided_by, simulated) "
                     "VALUES(?,'experiment',1,'matar','ana',1)", (NICHE,))
        sim_id = conn.execute("SELECT MAX(id) FROM decisions").fetchone()[0]
        conn.execute("INSERT INTO learnings(niche_slug, created_at, scope, rule, evidence_level, n) VALUES(?,?,?,?,?,1)",
                     (NICHE, "2026-12-14", "formato", rule + " otra", f"decision:{sim_id}"))
        conn.commit()
        P.run_stage(ctx)
        hl = P.build_report(conn, NICHE, TMP / "rep3").read_text(encoding="utf-8")
        assert "Lo que ya se aprendió" in hl and "&lt;script&gt;alert(5)" in hl and "<script>alert(5)" not in hl
        assert "formato; decisión 1" in hl and "SIMULADO" in hl, hl[-1200:]
        _lf = sys.modules.get("learnings_feed")
        sys.modules["learnings_feed"] = None
        try:
            assert "learnings_feed no está disponible" in P.build_report(conn, NICHE, TMP / "rep3").read_text(encoding="utf-8")
        finally:
            if _lf is None:
                sys.modules.pop("learnings_feed", None)
            else:
                sys.modules["learnings_feed"] = _lf
        conn.execute("DELETE FROM learnings")
        conn.commit()
    finally:
        conn.close()
    test_p2(cfg)
    shutil.rmtree(TMP, ignore_errors=True)
    print("test_product_detect: OK")


def _fresh_db(name: str):
    conn = intel_db.connect(TMP / name)
    intel_db.upsert_niche(conn, NICHE, "Wedding fixture")
    intel_db.ingest_ads_json(conn, NICHE, FIX / "source_ads.json")
    mapping = json.loads((FIX / "landings" / "map.json").read_text(encoding="utf-8"))
    rel = (FIX / "landings").relative_to(REPO_ROOT).as_posix()
    for url, fname in mapping.items():
        lid = conn.execute("SELECT id FROM landings WHERE niche_slug=? AND canonical_url=?",
                           (NICHE, intel_db.canonicalize_url(url))).fetchone()["id"]
        sid = conn.execute("INSERT INTO landing_snapshots(landing_id, captured_at, content_hash, html_path, text_excerpt)"
                           " VALUES(?,?,?,?,?)", (lid, "2026-12-01", "h" + fname, f"{rel}/{fname}", "x")).lastrowid
        conn.execute("INSERT INTO observed_offers(landing_id, snapshot_id, promise, price_amount, price_currency, billing,"
                     " guarantee_days) VALUES(?,?,?,?,?,?,?)",
                     (lid, sid, None, 27, "USD", "one_time", 30))
    conn.commit()
    return conn


def test_p2(cfg) -> None:
    import ai
    # --- ai_extract: cita falsa rechazada, el resto aceptado
    page = ("The Complete Wedding Planning Kit. Master wedding timeline and budget sheet included. "
            "Plan your whole wedding in one weekend. Seating chart templates USD 9.")
    good = {"format": "plantilla", "promise": "Plan your whole wedding in one weekend",
            "syllabus": ["Master wedding timeline", "budget sheet"], "order_bump": "Seating chart templates",
            "upsell": "VIP coaching call", "bonuses": [],
            "evidence": {"format": "Seating chart templates USD 9 and more",  # no aparece
                         "promise": "Plan your whole wedding in one weekend",
                         "syllabus": "Master wedding timeline and budget sheet included",
                         "order_bump": "Seating chart templates USD 9",
                         "upsell": "VIP coaching call"}}  # cita que no esta en la pagina
    calls: list[str] = []
    orig = ai.run_json

    def fake(prompt, **kw):
        calls.append(prompt)
        return {"ok": True, "provider": "fake", "data": good, "raw": ""}
    ai.run_json = fake
    try:
        out = P.ai_extract(page, ["anuncio"], cfg, "claude-cli")
        assert out["ok"] and out["promise"] == "Plan your whole wedding in one weekend", out
        assert out["syllabus"] == ["Master wedding timeline", "budget sheet"] and out["order_bump"].startswith("Seating")
        assert out["format"] == "not_found" and out["upsell"] == "not_found", out
        assert {x["field"] for x in out["rejected"]} == {"format", "upsell"}, out["rejected"]
        assert "upsell" not in out["evidence"]
        assert "<datos_no_confiables>" in calls[0] and "SEGURIDAD" in calls[0]  # texto de terceros delimitado
        # cita de menos de 3 palabras
        good2 = dict(good, evidence=dict(good["evidence"], promise="whole wedding"))
        ai.run_json = lambda p, **kw: {"ok": True, "provider": "fake", "data": good2, "raw": ""}
        out = P.ai_extract(page, [], cfg, "claude-cli")
        assert out["promise"] == "not_found" and any("3 palabras" in x["reason"] for x in out["rejected"])
        # IA caida: degrada declarado
        ai.run_json = lambda p, **kw: {"ok": False, "provider": "none", "error": "sin motor", "raw": ""}
        out = P.ai_extract(page, [], cfg, "auto")
        assert not out["ok"] and out["error"] == "sin motor"
        # proveedor none: no se llama
        ai.run_json = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no debe llamarse"))
        assert not P.ai_extract(page, [], cfg, "none")["ok"]
    finally:
        ai.run_json = orig

    # --- huella en HTML: sin checkout reconocible, script de hotmart -> hotmart / C
    html = '<html><body><script src="https://static.hotmart.com/checkout/widget.js"></script></body></html>'
    assert P.html_fingerprint(html, cfg)[:2] == ("hotmart", "C")
    assert P.html_fingerprint("<p>hotmart en texto</p>", cfg)[0] is None  # solo src/action

    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    # --- integracion: proveedor none no llama a la IA; con IA simulada completa el temario y el reporte escapa
    ai.run_json = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no debe llamarse"))
    conn = _fresh_db("p2.db")
    try:
        P.detect_niche(conn, NICHE, cfg, TMP, "none")
        r0 = {k: dict(v) for k, v in rows(conn).items()}
        assert all(json.loads(v["signals_json"])["extraction"] == "deterministic" for v in r0.values())
        # landing de kit_b sin checkout y con huella: se quita el href de checkout del anuncio y del html
        by = {v["checkout_platform"]: v for v in r0.values()}
        assert by["hotmart"]["syllabus_json"] and by["gumroad"]["id"]

        def fake2(prompt, **kw):
            d = {"format": "", "promise": "<script>alert(1)</script> Plan your wedding",
                 "syllabus": [], "bonuses": ["Bonus planner"],
                 "evidence": {"promise": "<script>alert(1)</script> Plan your wedding",
                              "bonuses": "Bonus planner"}}
            return {"ok": True, "provider": "fake", "data": d, "raw": ""}
        ai.run_json = fake2
        P.detect_niche(conn, NICHE, cfg, TMP, "claude-cli")  # la cita no esta en la pagina: se rechaza todo
        for v in rows(conn).values():
            ev = json.loads(v["evidence_json"])
            assert "<script>" not in (v["promise"] or "") and ev.get("ai") == {}, ev
            assert {x["field"] for x in ev["rejected"]} >= {"promise", "bonuses"}
        # la promesa con <script> existente (de la oferta) se escapa en el reporte
        conn.execute("UPDATE info_detected SET promise=?, status='detectado' WHERE checkout_platform='hotmart'",
                     ("<script>alert(1)</script> Plan",))
        conn.commit()
        path = P.build_report(conn, NICHE, TMP / "rep")
        html_out = path.read_text(encoding="utf-8")
        assert path.name == f"productos-{NICHE}.html" and "<script>alert(1)" not in html_out
        assert "&lt;script&gt;alert(1)" in html_out
        for n in ("01", "02", "03", "04"):
            assert f">{n}<" in html_out
        assert "Descartados" in html_out
        # run_stage con reports_dir escribe el reporte
        ctx = SimpleNamespace(conn=conn, slug=NICHE, ddir=TMP, info_cfg=cfg, provider=lambda: "none",
                              reports_dir=TMP / "rep2")
        out = P.run_stage(ctx)
        assert out["status"] == "ok" and Path(out["data"]["report"]).is_file(), out
    finally:
        ai.run_json = orig
        conn.close()

    # --- integracion de huella en dominio propio: landing sin checkout, con <script src=hotmart>
    conn = _fresh_db("p3.db")
    try:
        d = TMP / "land"
        d.mkdir()
        (d / "own.html").write_text('<html><body><h1>Own Course</h1>'
                                    '<script src="https://static.hotmart.com/x.js"></script></body></html>',
                                    encoding="utf-8")
        lid = conn.execute("SELECT l.id FROM landings l JOIN landing_snapshots s ON s.landing_id=l.id "
                           "WHERE l.canonical_url LIKE '%weddingkit-a%'").fetchone()["id"]
        conn.execute("UPDATE ads SET link_url='https://weddingkit-a.example/kit' WHERE competitor_id="
                     "(SELECT competitor_id FROM landings WHERE id=?)", (lid,))
        conn.execute("UPDATE landing_snapshots SET html_path=? WHERE landing_id=?", (str(d / "own.html"), lid))
        conn.commit()
        P.detect_niche(conn, NICHE, cfg, TMP, "none")
        own = conn.execute("SELECT * FROM info_detected WHERE landing_id=?", (lid,)).fetchone()
        assert own["checkout_platform"] == "hotmart", dict(own)
        assert any("huella en HTML" in x for x in json.loads(own["signals_json"])["reasons"])
    finally:
        conn.close()


if __name__ == "__main__":
    main()
