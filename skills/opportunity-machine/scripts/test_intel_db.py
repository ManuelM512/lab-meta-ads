#!/usr/bin/env python3
"""Tests de intel_db / common (script plano con assert). Sin red. DB temporal en .tmp_test_intel."""
import json
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import intel_db as db  # noqa: E402

TMP = HERE / ".tmp_test_intel"
FX = HERE / "fixtures"
NICHE = "fixture-yoga-reservas"


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        # --- common
        assert common.REPO_ROOT.name == "meta-ads" or (common.REPO_ROOT / "CLAUDE.md").exists()
        assert common.slugify("Reservas Yoga ÁÉ!") == "reservas-yoga-ae"
        cfg = common.load_config()
        assert cfg["persistent_days"] == 60 and cfg["score_weights"]["demand"] == 30
        assert sum(cfg["score_weights"].values()) == 100
        part = TMP / "cfg.json"
        part.write_text(json.dumps({"persistent_days": 90, "score_weights": {"demand": 40}}), encoding="utf-8")
        c2 = common.load_config(part)
        assert c2["persistent_days"] == 90 and c2["score_weights"]["demand"] == 40 and c2["score_weights"]["pain"] == 15
        assert c2["min_persistent_competitors"] == 3
        assert common.load_config(TMP / "nope.json")["ctr_min_pct"] == 1.2
        html = common.render_page("T <x>", "K", "dek", [{"num": "01", "title": "S", "html": common.table(["a", "b"], [["<i>", 3]], numeric_cols=(1,))}])
        assert 'href="theme.css"' in html and "&lt;x&gt;" in html and "&lt;i&gt;" in html and 'class="num"' in html
        assert "kpi-band" in common.kpi_band([{"label": "L", "value": 1, "tone": "teal"}])
        rp = common.write_report("t_test", html, reports_dir=TMP)
        assert rp.name == "t_test.html" and rp.read_text(encoding="utf-8").startswith("<!DOCTYPE")

        # --- URLs
        assert db.canonicalize_url("HTTPS://www.Foo.com/a/?utm_source=x&b=2&fbclid=z&a=1#frag") == "https://www.foo.com/a?a=1&b=2"
        assert db.canonicalize_url("https://foo.com/") == "https://foo.com/"
        assert db.canonicalize_url("") == "" and db.canonicalize_url("mailto:x@y.z") == ""
        assert db.domain_of("https://www.Foo.com/x") == "foo.com"

        # --- esquema + ingestas
        conn = db.connect(TMP / "intel.db")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ["niches", "competitors", "ads", "ad_teardowns", "landings", "landing_snapshots", "observed_offers",
                  "change_events", "pains", "objections", "niche_scores", "offer_candidates", "hooks", "experiments", "learnings"]:
            assert t in tables, t
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        db.upsert_niche(conn, NICHE, name="Yoga fixture", country="ES", language="es")
        db.upsert_niche(conn, NICHE, notes="n")  # no pisa name
        assert conn.execute("SELECT name, notes FROM niches WHERE slug=?", (NICHE,)).fetchone()[:] == ("Yoga fixture", "n")

        r1 = db.ingest_ads_json(conn, NICHE, FX / "ads.json")
        assert r1["ads_new"] == 22 and r1["competitors_seen"] == 6, r1
        s1 = db.niche_summary(conn, NICHE)["counts"]
        assert s1["ads"] == 22 and s1["competitors"] == 6
        # landings: canonicalizadas (utm/fbclid fuera) -> menos que 22
        assert s1["landings"] == conn.execute("SELECT COUNT(DISTINCT canonical_url) FROM landings WHERE niche_slug=?", (NICHE,)).fetchone()[0]
        assert 0 < s1["landings"] < 22
        assert not any("utm_" in r[0] or "fbclid" in r[0] for r in conn.execute("SELECT canonical_url FROM landings"))
        zen = conn.execute("SELECT * FROM competitors WHERE page_name='Zenturno'").fetchone()
        assert zen["domain"] == "zenturno.example"
        ad = conn.execute("SELECT * FROM ads WHERE competitor_id=? ORDER BY days_active DESC", (zen["id"],)).fetchone()
        assert ad["landing_domain"] == "zenturno.example" and ad["country"] == "ES" and ad["days_active"] == 210
        persistent = conn.execute("SELECT COUNT(DISTINCT competitor_id) FROM ads WHERE days_active>=60").fetchone()[0]
        assert persistent >= 3

        # idempotencia: first_seen se conserva, last_seen avanza, sin duplicados
        conn.execute("UPDATE ads SET first_seen='2000-01-01T00:00:00+00:00', last_seen='2000-01-01T00:00:00+00:00'")
        conn.execute("UPDATE competitors SET first_seen='2000-01-01T00:00:00+00:00'")
        conn.commit()
        r2 = db.ingest_ads_json(conn, NICHE, FX / "ads.json")
        assert r2["ads_new"] == 0 and r2["landings_new"] == 0, r2
        assert db.niche_summary(conn, NICHE)["counts"]["ads"] == 22
        a = conn.execute("SELECT first_seen, last_seen FROM ads LIMIT 1").fetchone()
        assert a["first_seen"].startswith("2000") and not a["last_seen"].startswith("2000")
        assert conn.execute("SELECT first_seen FROM competitors LIMIT 1").fetchone()[0].startswith("2000")

        t1 = db.ingest_teardowns_json(conn, NICHE, FX / "teardowns.json")
        assert t1["teardowns"] == 5 and t1["hooks_new"] == 3, t1
        t2 = db.ingest_teardowns_json(conn, NICHE, FX / "teardowns.json")
        assert t2["hooks_new"] == 0
        c = db.niche_summary(conn, NICHE)["counts"]
        assert c["ad_teardowns"] == 5 and c["hooks"] == 3
        assert conn.execute("SELECT DISTINCT source FROM hooks").fetchone()[0] == "competitor"

        o1 = db.ingest_objections_json(conn, NICHE, FX / "objections.json")
        db.ingest_objections_json(conn, NICHE, FX / "objections.json")
        assert o1["objections"] == 3 and db.niche_summary(conn, NICHE)["counts"]["objections"] == 3

        p1 = db.ingest_radar_json(conn, NICHE, FX / "radar.json")
        p2 = db.ingest_radar_json(conn, NICHE, FX / "radar.json")
        assert p1["pains_new"] == 4 and p2["pains_new"] == 0
        assert db.niche_summary(conn, NICHE)["counts"]["pains"] == 4
        # post sin quote -> usa titulo
        assert conn.execute("SELECT quote FROM pains WHERE url LIKE '%fx3'").fetchone()[0].startswith("Software de reservas")

        # --- corpus / find_quote
        # insertar una oferta observada para probar offers
        lid = conn.execute("SELECT id FROM landings LIMIT 1").fetchone()[0]
        conn.execute("INSERT INTO observed_offers(landing_id, promise) VALUES(?,?)", (lid, "Reserva en 30 segundos, sin app"))
        conn.commit()
        corpus = db.niche_corpus(conn, NICHE)
        assert corpus["ads"] and corpus["pains"] and corpus["objections"] and corpus["offers"] and corpus["transcripts"]
        ref = db.find_quote(corpus, "  tengo   TRESCIENTOS alumnos en un excel ")
        assert ref and ref["kind"] == "objection", ref
        assert db.find_quote(corpus, "Cada semana pierdo tres horas")["kind"] == "pain"
        assert db.find_quote(corpus, "reserva en 30 segundos")["kind"] == "offer"
        assert db.find_quote(corpus, "Sigues contestando WhatsApps")["kind"] in ("ad", "transcript")
        assert db.find_quote(corpus, "frase inventada que no existe") is None
        assert db.find_quote(corpus, "") is None and db.find_quote(corpus, "   ") is None

        # --- migracion: DB vieja sin columnas extra
        old = TMP / "old.db"
        c0 = sqlite3.connect(str(old))
        c0.execute("CREATE TABLE pains(id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, source TEXT, quote TEXT, url TEXT, score REAL, UNIQUE(niche_slug,url))")
        c0.commit(); c0.close()
        c3 = db.connect(old)
        assert "title" in {r[1] for r in c3.execute("PRAGMA table_info(pains)")}
        c3.close()
        db.connect(old).close()  # idempotente

        # --- defectos de la revision: URLs invalidas, transaccion por archivo, objeciones, migracion
        for bad in ("http://a.com:abc/x", "http://a.com:99999999/x", "http://exa mple.com:zz", "http://[::1"):
            assert db.canonicalize_url(bad) == "", bad  # nunca lanza
        assert db.canonicalize_url("http://[::1]:8080/") == "http://[::1]:8080/"
        assert db.canonicalize_url("http://[2001:db8::1]/a") == "http://[2001:db8::1]/a"
        cx = db.connect(TMP / "fix.db")
        bj = TMP / "bad_ads.json"
        bj.write_text(json.dumps({"ads": [{"ad_archive_id": "1", "page_name": "A", "body": "hola", "link_url": "http://a.com:abc/x"},
                                          "oops", {"ad_archive_id": "3", "page_name": "C", "link_url": "http://ok.com/x"}]}), encoding="utf-8")
        rb = db.ingest_ads_json(cx, "nx", bj)
        assert rb["skipped_rows"] == 1 and len(rb["skipped_examples"]) == 1 and "fila 1" in rb["skipped_examples"][0], rb
        assert cx.execute("SELECT COUNT(*) FROM ads").fetchone()[0] == 2 and not cx.in_transaction
        assert cx.execute("SELECT landing_domain FROM ads WHERE ad_archive_id='1'").fetchone()[0] == ""  # sin landing
        assert cx.execute("SELECT COUNT(*) FROM landings").fetchone()[0] == 1
        # excepcion inesperada: rollback del archivo entero y se relanza
        orig_comp = db._competitor_id
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("inesperada")
            return orig_comp(*a, **k)
        db._competitor_id = boom
        bj.write_text(json.dumps({"ads": [{"ad_archive_id": "10", "page_name": "P"}, {"ad_archive_id": "11", "page_name": "Q"}]}), encoding="utf-8")
        try:
            db.ingest_ads_json(cx, "ny", bj)
            raise AssertionError("debio relanzar")
        except RuntimeError:
            pass
        finally:
            db._competitor_id = orig_comp
        db.upsert_niche(cx, "ny")  # la etapa siguiente comitea: no debe quedar nada pendiente
        assert cx.execute("SELECT COUNT(*) FROM ads WHERE niche_slug='ny'").fetchone()[0] == 0
        # objeciones: sin label no colapsan; mismo label con otro source se fusiona; re-ingestar no infla
        oj = TMP / "ob.json"
        oj.write_text(json.dumps({"source": "a", "objections": [
            {"category": "precio", "quotes": ["uno dos tres cuatro"], "count": 2},
            {"category": "tiempo", "quotes": ["otra cosa distinta aqui"]}]}), encoding="utf-8")
        db.ingest_objections_json(cx, "nz", oj)
        db.ingest_objections_json(cx, "nz", oj)
        rows_ = cx.execute("SELECT category, label, count FROM objections WHERE niche_slug='nz' ORDER BY category").fetchall()
        assert [tuple(r) for r in rows_] == [("precio", "precio", 2), ("tiempo", "tiempo", 1)], [tuple(r) for r in rows_]
        oj.write_text(json.dumps({"source": "b", "objections": [
            {"category": "precio", "quotes": ["uno dos tres cuatro", "una cita nueva"], "count": 3}]}), encoding="utf-8")
        db.ingest_objections_json(cx, "nz", oj)
        db.ingest_objections_json(cx, "nz", oj)
        r_ = cx.execute("SELECT count, quotes_json, source FROM objections WHERE niche_slug='nz' AND category='precio'").fetchall()
        assert len(r_) == 1 and r_[0]["count"] == 5 and len(json.loads(r_[0]["quotes_json"])) == 2 and r_[0]["source"] == "a, b", dict(r_[0])
        cx.close()
        # migracion: DB previa con objeciones duplicadas no rompe connect() y conserva la fila con mas citas
        oldp = TMP / "old_dup.db"
        c0 = sqlite3.connect(str(oldp))
        c0.execute("CREATE TABLE objections(id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, category TEXT, label TEXT, "
                   "count INTEGER, quotes_json TEXT, suggested_angle TEXT, source TEXT)")
        c0.execute("CREATE TABLE pains(id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, source TEXT, quote TEXT, url TEXT, score REAL)")
        for q in ('["x"]', '["x","y","z"]', "[]"):
            c0.execute("INSERT INTO objections(niche_slug,category,label,quotes_json,source) VALUES('n','c','l',?,'s')", (q,))
        c0.execute("INSERT INTO pains(niche_slug,url,quote) VALUES('n','u','a')")
        c0.execute("INSERT INTO pains(niche_slug,url,quote) VALUES('n','u','b')")
        c0.commit()
        c0.close()
        cm = db.connect(oldp)
        left = cm.execute("SELECT quotes_json FROM objections").fetchall()
        assert len(left) == 1 and left[0][0] == '["x","y","z"]' and cm.execute("SELECT COUNT(*) FROM pains").fetchone()[0] == 1
        rr = TMP / "radar.json"
        rr.write_text(json.dumps({"posts": [{"url": "u2", "title": "t", "quote": "q"}]}), encoding="utf-8")
        assert db.ingest_radar_json(cm, "n", rr)["pains_new"] == 1  # ON CONFLICT funciona en la DB migrada
        cm.close()

        # --- CLI
        dbp = TMP / "cli.db"
        rc = db.main(["ingest", "--niche", "cli-n", "--db", str(dbp), "--ads-json", str(FX / "ads.json"), "--radar-json", str(FX / "radar.json")])
        assert rc == 0
        rc = db.main(["summary", "--niche", "cli-n", "--db", str(dbp)])
        assert rc == 0
        cc = db.connect(dbp)
        assert db.niche_summary(cc, "cli-n")["counts"]["ads"] == 22
        assert db.niche_summary(cc, "no-existe")["exists"] is False
        cc.close()
        conn.close()
        print("test_intel_db OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    assert not TMP.exists(), "el directorio temporal debe borrarse"


if __name__ == "__main__":
    main()
