#!/usr/bin/env python3
"""Tests de niche_score (script plano con assert). Sin red. DB temporal en .tmp_test_score."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import intel_db as db  # noqa: E402
import niche_score as ns  # noqa: E402

TMP = HERE / ".tmp_test_score"
FX = HERE / "fixtures"
NICHE = "fixture-yoga-reservas"


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = None
    try:
        cfg = common.load_config()
        assert sum(cfg["score_weights"].values()) == 100
        conn = db.connect(TMP / "intel.db")
        db.upsert_niche(conn, NICHE, language="es")
        db.ingest_ads_json(conn, NICHE, FX / "ads.json")
        db.ingest_teardowns_json(conn, NICHE, FX / "teardowns.json")
        db.ingest_objections_json(conn, NICHE, FX / "objections.json")
        db.ingest_radar_json(conn, NICHE, FX / "radar.json")

        # --- nicho fixture
        r = ns.score_niche(conn, NICHE, cfg)
        assert r["gates"]["persistent_competitors"]["status"] == "cumplido", r["gates"]
        assert r["gates"]["persistent_competitors"]["actual"] == 4
        assert r["gates"]["pain_evidence"]["status"] == "cumplido"
        assert set(r["components"]) == set(ns.COMPONENTS)
        for k, c in r["components"].items():
            assert set(c) == {"points", "max", "raw", "explanation", "no_data"}, k
            assert c["explanation"] and 0 <= c["points"] <= c["max"]
        assert abs(sum(c["max"] for c in r["components"].values()) - 100) < 0.01
        assert 0 < r["total"] <= 100
        assert r["components"]["demand"]["points"] == 30 * 4 / 8
        assert r["components"]["offer_gap"]["no_data"] is False  # solo idioma (es == es -> 0) pero hay dato
        assert r["verdict"] in ("ATACAR", "INVESTIGAR", "DESCARTAR")
        n = conn.execute("SELECT COUNT(*) FROM niche_scores WHERE niche_slug=?", (NICHE,)).fetchone()[0]
        assert n == 1
        saved = conn.execute("SELECT components_json, gates_json, config_json FROM niche_scores").fetchone()
        assert json.loads(saved["components_json"])["demand"]["points"] == 15
        assert json.loads(saved["gates_json"]) and json.loads(saved["config_json"])["persistent_days"] == 60
        print(f"fixture: total={r['total']} verdict={r['verdict']}")

        # --- un anunciante con 30 anuncios: volumen != demanda
        db.upsert_niche(conn, "solo-uno", language="es")
        ads = [{"ad_archive_id": f"s{i}", "page_name": "UnicoSA", "page_id": "1", "is_active": True, "days_active": 100 + i,
                "title": f"t{i}", "body": f"Cuerpo del anuncio numero {i} para reservas", "link_url": "https://uno.example/x",
                "copy_variant_count": 5, "duplicate_count": 5, "data_quality": "ok"} for i in range(30)]
        p = TMP / "solo.json"
        p.write_text(json.dumps({"meta": {"country": "ES"}, "ads": ads}), encoding="utf-8")
        db.ingest_ads_json(conn, "solo-uno", p)
        s = ns.score_niche(conn, "solo-uno", cfg)
        assert s["components"]["demand"]["raw"]["persistent_advertisers"] == 1
        assert s["components"]["demand"]["points"] == 30 / 8, s["components"]["demand"]
        assert s["components"]["demand"]["points"] < 5
        assert s["components"]["headroom"]["no_data"] is True  # 1 anunciante: top3 no informativo
        assert s["gates"]["persistent_competitors"]["status"] == "no_cumplido"
        assert s["verdict"] in ("INVESTIGAR", "DESCARTAR") and s["verdict"] != "ATACAR"
        assert s["verdict_reason"] and s["insufficient_data"] is True  # pain sin_datos

        # --- revision 2026-12-14: data_quality not_applicable (anuncio fuera de la UE) no penaliza la confianza
        confs = {}
        conn_dq = db.connect(TMP / "dq.db")
        for dqv in ("ok", "not_applicable", "missing"):
            sl = f"dq-{dqv.replace('_', '-')}"
            db.upsert_niche(conn_dq, sl, language="es")
            dads = [{"ad_archive_id": f"{sl}{i}", "page_name": nm, "page_id": nm, "is_active": True, "days_active": 120,
                     "title": f"t{i}", "body": f"Reserva tus clases con una agenda numero {i}", "link_url": f"https://{nm.lower()}.example/p",
                     "copy_variant_count": 2, "duplicate_count": 2, "data_quality": dqv} for i, nm in enumerate(["AA", "BB", "CC", "AA"])]
            dp = TMP / f"{sl}.json"
            dp.write_text(json.dumps({"meta": {"country": "US"}, "ads": dads}), encoding="utf-8")
            db.ingest_ads_json(conn_dq, sl, dp)
            confs[dqv] = ns.score_niche(conn_dq, sl, cfg)["components"]["confidence"]
        assert confs["ok"]["points"] == confs["not_applicable"]["points"] > confs["missing"]["points"], confs
        assert confs["not_applicable"]["raw"]["data_quality_usable"] == 1.0 and confs["not_applicable"]["raw"]["data_quality_ok"] == 0.0
        assert confs["missing"]["raw"]["data_quality_usable"] == 0.0 and "data_quality_ok" in confs["missing"]["raw"]
        assert "not_applicable" in confs["not_applicable"]["explanation"]
        # --- mejor caso: no descartar por datos que nunca se pidieron (pain sin consultar)
        base = ns.score_niche(conn_dq, "dq-ok", cfg, save=False)
        nd_max = sum(c["max"] for c in base["components"].values() if c["no_data"])
        assert base["components"]["pain"]["no_data"] and nd_max >= 15, base["components"]["pain"]
        assert base["best_case_total"] == round(base["total"] + nd_max, 2)
        t = base["total"]
        rA = ns.score_niche(conn_dq, "dq-ok", {**cfg, "score_investigate": t + 1}, save=True)  # total < umbral, mejor caso lo supera
        assert rA["total"] == t and rA["verdict"] == "INVESTIGAR" and rA["insufficient_data"] is True, rA
        assert "--subreddits" in rA["verdict_reason"] and rA["best_case_total"] >= t + 1
        saved = json.loads(conn_dq.execute("SELECT config_json FROM niche_scores WHERE niche_slug='dq-ok' ORDER BY id DESC LIMIT 1").fetchone()[0])
        assert saved["insufficient_data"] is True and saved["best_case_total"] == rA["best_case_total"]
        rB = ns.score_niche(conn_dq, "dq-ok", {**cfg, "score_investigate": base["best_case_total"] + 1}, save=False)  # ni el mejor caso alcanza
        assert rB["verdict"] == "DESCARTAR" and "mejor caso" in rB["verdict_reason"], rB
        conn_dq.close()

        # --- nicho vacio
        db.upsert_niche(conn, "vacio", language="es")
        e = ns.score_niche(conn, "vacio", cfg)
        assert all(c["no_data"] for c in e["components"].values()), e["components"]
        assert e["total"] == 0 and e["verdict"] == "INVESTIGAR" and e["insufficient_data"] is True
        assert "Faltan datos" in e["verdict_reason"]
        assert e["gates"]["persistent_competitors"]["status"] == "sin_datos"
        assert e["gates"]["pain_evidence"]["status"] == "sin_datos"
        assert ns.score_niche(conn, "no-existe", cfg, save=False)["total"] == 0

        # --- 2 persistentes y total alto (cfg permisivo): gate no cumplido impide ATACAR
        db.upsert_niche(conn, "dos-pers", language="es")
        ads = [{"ad_archive_id": f"d{i}", "page_name": nm, "page_id": nm, "is_active": True, "days_active": 100,
                "title": "t", "body": "Reserva tus clases con una agenda para tu estudio", "link_url": f"https://{nm}.example/p",
                "copy_variant_count": 5, "duplicate_count": 5, "data_quality": "ok"} for i, nm in enumerate(["aa", "bb"] * 10)]
        p = TMP / "dos.json"
        p.write_text(json.dumps({"ads": ads}), encoding="utf-8")
        db.ingest_ads_json(conn, "dos-pers", p)
        db.ingest_radar_json(conn, "dos-pers", FX / "radar.json")
        cfg_lo = dict(cfg, score_attack=10, score_investigate=5)
        d2 = ns.score_niche(conn, "dos-pers", cfg_lo, save=False)
        assert d2["total"] >= 10 and d2["gates"]["persistent_competitors"]["status"] == "no_cumplido"
        assert d2["verdict"] == "INVESTIGAR" and "persistent_competitors" in d2["verdict_reason"]

        # --- ofertas observadas y brecha de idioma
        db.upsert_niche(conn, "lang-gap", language="es")
        ads = []
        for j, nm in enumerate(["A1", "B2", "C3"]):
            ads.append({"ad_archive_id": f"l{j}", "page_name": nm, "page_id": str(j), "is_active": True, "days_active": 90,
                        "title": "x", "body": "Stop wasting time and get your bookings with the best tool for your studio",
                        "link_url": f"https://{nm.lower()}.example/p", "data_quality": "ok"})
        p = TMP / "lang.json"
        p.write_text(json.dumps({"ads": ads}), encoding="utf-8")
        db.ingest_ads_json(conn, "lang-gap", p)
        assert ns.detect_language(ads[0]["body"]) == "en"
        assert ns.detect_language("Deixe de perder tempo, você não precisa de uma agenda em papel para os seus alunos") == "pt"
        assert ns.detect_language("Deja de perder tiempo con una agenda en papel para tus alumnos y las clases") == "es"
        lg = ns.score_niche(conn, "lang-gap", cfg, save=False)
        assert lg["components"]["offer_gap"]["raw"]["language_gap"] == 1.0
        for i, (price, guar) in enumerate([(20, ""), (60, "30d"), (None, "")]):
            lid = conn.execute("SELECT id FROM landings WHERE niche_slug='lang-gap' ORDER BY id LIMIT 1 OFFSET ?", (i,)).fetchone()[0]
            conn.execute("INSERT INTO observed_offers(landing_id, price_amount, guarantee_type) VALUES(?,?,?)", (lid, price, guar))
        conn.commit()
        lg2 = ns.score_niche(conn, "lang-gap", cfg, save=False)
        raw = lg2["components"]["offer_gap"]["raw"]
        assert set(raw) == {"price_dispersion", "no_guarantee", "language_gap"}, raw  # no_price ya no puntua
        assert abs(lg2["components"]["offer_gap"]["points"] - 15 * sum(raw.values()) / len(raw)) < 0.01
        assert raw["no_guarantee"] == 0.5  # la oferta (None, "") es extraccion fallida: se ignora
        assert abs(lg2["components"]["confidence"]["raw"]["landing_coverage"] - 2 / 3) < 1e-3  # solo 2 de 3 con extraccion efectiva

        # --- M0-P3: extraccion fallida no suma (8 landings identicas, con vs sin precio/garantia)
        def _mk8(sl, price, guar):
            db.upsert_niche(conn, sl, language="es")
            a8 = [{"ad_archive_id": f"{sl}{i}", "page_name": f"P{i}", "page_id": str(i), "is_active": True, "days_active": 90,
                   "title": "x", "body": "Reserva tus clases con una agenda para tu estudio", "link_url": f"https://{sl}{i}.example/p",
                   "data_quality": "ok"} for i in range(8)]
            pp = TMP / f"{sl}.json"
            pp.write_text(json.dumps({"ads": a8}), encoding="utf-8")
            db.ingest_ads_json(conn, sl, pp)
            for i, (lid,) in enumerate(conn.execute("SELECT id FROM landings WHERE niche_slug=? ORDER BY id", (sl,)).fetchall()):
                conn.execute("INSERT INTO observed_offers(landing_id, price_amount, guarantee_type) VALUES(?,?,?)",
                             (lid, price + i if price else None, guar))
            conn.commit()
            return ns.score_niche(conn, sl, cfg, save=False)
        with_x = _mk8("ext-si", 50, "30d")
        sin_x = _mk8("ext-no", None, "")
        assert sin_x["total"] <= with_x["total"], (sin_x["total"], with_x["total"])
        assert sin_x["components"]["confidence"]["raw"]["landing_coverage"] == 0.0
        assert "no_guarantee" not in sin_x["components"]["offer_gap"]["raw"] and "no_price" not in sin_x["components"]["offer_gap"]["raw"]

        # --- M0-P3: dolor = evidencias distintas y con >= 6 palabras; gate pide 3
        db.upsert_niche(conn, "dolor-x", language="es")
        def _pains(quotes):
            conn.execute("DELETE FROM pains WHERE niche_slug='dolor-x'")
            for i, q in enumerate(quotes):
                conn.execute("INSERT INTO pains(niche_slug, quote) VALUES(?,?)", ("dolor-x", q))
            conn.commit()
            return ns.score_niche(conn, "dolor-x", cfg, save=False)
        same = "Pierdo horas cada semana respondiendo reservas por WhatsApp"
        r10 = _pains([same if i % 2 else same.upper() + "  " for i in range(10)])
        assert r10["components"]["pain"]["raw"]["pains"] == 1 and r10["gates"]["pain_evidence"]["status"] == "no_cumplido"
        r0 = _pains(["Muy caro", "no funciona"])
        assert r0["components"]["pain"]["no_data"] and r0["gates"]["pain_evidence"]["status"] == "sin_datos"
        r2 = _pains([same, "Los alumnos cancelan a ultima hora y nadie reemplaza el cupo"])
        assert r2["gates"]["pain_evidence"]["status"] == "no_cumplido" and r2["gates"]["pain_evidence"]["actual"] == 2
        r3 = _pains([same, "Los alumnos cancelan a ultima hora y nadie reemplaza el cupo", "El software actual es demasiado caro para estudios pequenos"])
        assert r3["gates"]["pain_evidence"]["status"] == "cumplido" and r3["gates"]["pain_evidence"]["actual"] == 3
        assert ns.score_niche(conn, "dolor-x", dict(cfg, pain_gate_min=2), save=False)["gates"]["pain_evidence"]["status"] == "cumplido"

        # --- relevancia: 3 relevantes + 10 irrelevantes persistentes
        db.upsert_niche(conn, "rel-nicho", language="es")
        names = [f"Rel{i}" for i in range(3)] + [f"Ruido{i}" for i in range(10)]
        dests = ["https://rel0.example/p", "https://wa.me/549111", "https://www.instagram.com/rel2"] + [f"https://ruido{i}.example/x" for i in range(10)]
        ads = [{"ad_archive_id": f"r{i}", "page_name": nm, "page_id": nm, "is_active": True, "days_active": 120,
                "title": "t", "body": "Gestion de flotas para talleres con control de mantenimiento", "link_url": dests[i],
                "copy_variant_count": 1, "duplicate_count": 1, "data_quality": "ok"} for i, nm in enumerate(names)]
        p = TMP / "rel.json"
        p.write_text(json.dumps({"ads": ads}), encoding="utf-8")
        db.ingest_ads_json(conn, "rel-nicho", p)
        base = ns.score_niche(conn, "rel-nicho", cfg, save=False)
        assert base["relevance_filtered"] is False and base["components"]["demand"]["raw"]["persistent_advertisers"] == 13
        assert "Sin filtro de relevancia" in base["components"]["demand"]["explanation"]
        conn.execute("UPDATE competitors SET relevance='irrelevant', relevance_source='ai' WHERE niche_slug='rel-nicho' AND page_name LIKE 'Ruido%'")
        conn.execute("UPDATE competitors SET relevance='relevant', relevance_source='ai' WHERE niche_slug='rel-nicho' AND page_name LIKE 'Rel%'")
        conn.commit()
        fl = ns.score_niche(conn, "rel-nicho", cfg, save=True)
        assert fl["relevance_filtered"] is True
        dm = fl["components"]["demand"]
        assert dm["raw"]["persistent_advertisers"] == 3 and dm["points"] == 30 * 3 / 8, dm
        assert "10 anunciantes excluidos" in dm["explanation"]
        assert fl["gates"]["persistent_competitors"]["actual"] == 3 and fl["relevance"]["excluded"][0].startswith("Ruido")
        assert fl["destinations"] == {"web_propia": 1, "whatsapp": 1, "redes_sociales": 1, "sin_destino": 0, "total": 3,
                                      "basis": "persistentes relevantes"}, fl["destinations"]
        assert fl["components"]["headroom"]["no_data"] is True and "Excluidos 10 irrelevantes" in fl["components"]["headroom"]["explanation"]
        assert ns.rank_niches(conn, cfg)[0] is not None
        # unknown cuenta a la mitad en demanda y baja la confianza
        conn.execute("UPDATE competitors SET relevance='unknown' WHERE niche_slug='rel-nicho' AND page_name='Rel2'")
        conn.commit()
        hf = ns.score_niche(conn, "rel-nicho", cfg, save=False)
        assert hf["components"]["demand"]["raw"]["persistent_advertisers"] == 2.5
        assert hf["components"]["confidence"]["points"] < fl["components"]["confidence"]["points"]
        # sin clasificar: menor confianza que el mismo nicho clasificado
        conn.execute("UPDATE competitors SET relevance='unknown' WHERE niche_slug='rel-nicho'")
        conn.commit()
        un = ns.score_niche(conn, "rel-nicho", cfg, save=False)
        assert un["relevance_filtered"] is False
        assert un["components"]["confidence"]["points"] < fl["components"]["confidence"]["points"]
        assert un["components"]["confidence"]["raw"]["relevance_factor"] == 0.6

        # --- dispersion de precios por moneda (no mezcla USD/EUR/$)
        db.upsert_niche(conn, "monedas", language="es")
        ads = [{"ad_archive_id": f"m{j}", "page_name": f"M{j}", "page_id": str(j), "is_active": True, "days_active": 90, "title": "x",
                "body": "Reserva tus clases con una agenda para tu estudio", "link_url": f"https://m{j}.example/p", "data_quality": "ok"}
               for j in range(5)]
        p = TMP / "mon.json"
        p.write_text(json.dumps({"ads": ads}), encoding="utf-8")
        db.ingest_ads_json(conn, "monedas", p)
        lids = [r[0] for r in conn.execute("SELECT id FROM landings WHERE niche_slug='monedas' ORDER BY id")]
        for lid, (price, cur) in zip(lids, [(100, "USD"), (100, "USD"), (10, "EUR"), (30, "EUR"), (50, "$")]):
            conn.execute("INSERT INTO observed_offers(landing_id, price_amount, price_currency) VALUES(?,?,?)", (lid, price, cur))
        conn.commit()
        mo = ns.score_niche(conn, "monedas", cfg, save=False)["components"]["offer_gap"]["raw"]
        assert abs(mo["price_dispersion"] - 0.5) < 1e-6, mo  # (CV 0 x2 + CV 0.5 x2)/4 = 0.25 -> /0.5
        conn.execute("UPDATE observed_offers SET price_currency='GBP' WHERE price_amount=10")
        conn.commit()  # EUR queda con 1 precio y GBP con 1: solo USD (CV 0)
        mo2 = ns.score_niche(conn, "monedas", cfg, save=False)["components"]["offer_gap"]["raw"]
        assert mo2["price_dispersion"] == 0.0, mo2
        conn.execute("UPDATE observed_offers SET price_currency=id||'x'")
        conn.commit()
        mo3 = ns.score_niche(conn, "monedas", cfg, save=False)["components"]["offer_gap"]["raw"]
        assert "price_dispersion" not in mo3, mo3

        # --- ATACAR exige confianza minima: total alto + confianza baja -> INVESTIGAR bloqueado
        cfg_hi = dict(cfg, score_attack=10, score_investigate=5)
        cb = ns.score_niche(conn, NICHE, cfg_hi, save=False)
        cc = cb["components"]["confidence"]
        assert all(g["status"] == "cumplido" for g in cb["gates"].values()) and cb["total"] >= 10
        assert cc["points"] / cc["max"] < 0.5, cc
        assert cb["verdict"] == "INVESTIGAR" and cb["blocked_by_confidence"] is True, cb["verdict"]
        assert "confianza" in cb["verdict_reason"] and "landings sin oferta" in cb["verdict_reason"], cb["verdict_reason"]
        ok = ns.score_niche(conn, NICHE, dict(cfg_hi, min_confidence_ratio_attack=0.0), save=False)
        assert ok["verdict"] == "ATACAR" and ok["blocked_by_confidence"] is False
        assert r["blocked_by_confidence"] is False

        # --- pesos desbalanceados: se reescalan, total <= 100
        cfg2 = common.load_config()
        cfg2["score_weights"] = {k: v * 3 for k, v in cfg["score_weights"].items()}
        r2 = ns.score_niche(conn, NICHE, cfg2, save=False)
        assert abs(sum(c["max"] for c in r2["components"].values()) - 100) < 0.01 and r2["total"] <= 100
        assert abs(r2["total"] - r["total"]) < 0.5

        # --- ranking y reporte
        ns.score_niche(conn, NICHE, cfg)
        rk = ns.rank_niches(conn, cfg)
        assert len(rk) == 4 and rk[0]["niche"] == NICHE and rk[0]["total"] >= rk[-1]["total"]
        assert sum(1 for x in rk if x["niche"] == NICHE) == 1  # solo el ultimo
        html = ns.ranking_html(rk, cfg)
        assert "sin calibrar" in html and NICHE in html and 'href="theme.css"' in html
        conn.close()
        conn = None
        rc = ns.main(["--all", "--db", str(TMP / "intel.db"), "--reports-dir", str(TMP / "rep")])
        assert rc == 0 and (TMP / "rep" / "ranking-nichos.html").exists()
        assert ns.main(["--niche", NICHE, "--db", str(TMP / "intel.db")]) == 0
        print("OK test_niche_score")
    finally:
        if conn is not None:
            conn.close()
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
