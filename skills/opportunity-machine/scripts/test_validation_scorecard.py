#!/usr/bin/env python3
"""Tests de validation_scorecard (script plano con assert). Sin red. DB temporal en .tmp_test_scorecard."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import intel_db as db  # noqa: E402
import validation_scorecard as vs  # noqa: E402

TMP = HERE / ".tmp_test_scorecard"
JUDGE = HERE.parent.parent / "meta-judge" / "scripts" / "sample_ads.json"
NICHE = "fixture-scorecard"


def fresh(conn, **kw):
    return vs.plan_experiment(conn, NICHE, CFG, **kw)


def main() -> None:
    global CFG
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        CFG = common.load_config()
        conn = db.connect(TMP / "t.db")
        db.upsert_niche(conn, NICHE, "Fixture")

        # plan crea criterios desde config
        eid = fresh(conn)
        row = conn.execute("SELECT * FROM experiments WHERE id=?", (eid,)).fetchone()
        crit = json.loads(row["kill_criteria_json"])
        assert row["status"] == "PLANIFICADO" and row["budget_cap_usd"] == 300.0
        assert any(c["metric"] == "ctr_pct" and c["value"] == 0.6 and c["n_metric"] == "impressions" for c in crit), crit
        assert all(set(c) == {"metric", "op", "value", "n_metric", "min_n"} for c in crit)
        assert len(vs.plan_requirements(CFG)) >= 4

        # metricas vacias -> SEGUIR_MIDIENDO, todo SIN_EVIDENCIA
        r = vs.evaluate(conn, eid, {}, CFG)
        assert r["decision"] == "SEGUIR_MIDIENDO" and r["status"] == "EN_CURSO"
        assert all(g["status"] == "SIN_EVIDENCIA" for g in r["gates"] if g["gate"] not in ("G0", "G1a")), r["gates"]
        assert {g["gate"]: g for g in r["gates"]}["G1a"]["status"] == "NO_APLICA"  # sin video no se exige hook rate
        assert conn.execute("SELECT COUNT(*) FROM learnings").fetchone()[0] == 0

        # 40 clics y 0 depositos -> SIN_EVIDENCIA, no MATAR
        e2 = fresh(conn)
        r = vs.evaluate(conn, e2, {"spend_usd": 20, "clicks": 40, "deposits": 0}, CFG)
        g = {x["gate"]: x for x in r["gates"]}
        assert g["G2b"]["status"] == "SIN_EVIDENCIA" and r["decision"] == "SEGUIR_MIDIENDO", r

        # muestra grande con CTR muy bajo -> criterio disparado y MATAR
        e3 = fresh(conn)
        r = vs.evaluate(conn, e3, {"spend_usd": 90, "impressions": 20000, "clicks": 60}, CFG)
        assert r["decision"] == "MATAR" and r["fired_criteria"][0]["metric"] == "ctr_pct", r
        lr = conn.execute("SELECT * FROM learnings WHERE source_experiment_id=?", (e3,)).fetchone()
        assert lr and lr["evidence_level"] == "baja" and "ctr_pct" in lr["rule"]
        assert conn.execute("SELECT status, decision FROM experiments WHERE id=?", (e3,)).fetchone()["status"] == "CERRADO"

        # caso bueno -> CONSTRUIR + learning
        e4 = fresh(conn)
        good = {"spend_usd": 200, "impressions": 20000, "clicks": 400, "video_3s_plays": 7000, "landing_views": 380,
                "quiz_starts": 200, "quiz_completions": 90, "deposits": 40, "presales": 6, "ltv_usd": 600,
                "margin_pct": 0.8, "interviews": 6}
        r = vs.evaluate(conn, e4, good, CFG)
        assert r["decision"] == "CONSTRUIR", r
        lr = conn.execute("SELECT * FROM learnings WHERE source_experiment_id=?", (e4,)).fetchone()
        assert lr["evidence_level"] == "media" and lr["n"] == 400 and lr["scope"] == "nicho"
        out = vs.write_scorecard_report(conn, e4, r, TMP / "rep")
        html = out.read_text(encoding="utf-8")
        assert out.name == f"scorecard-{NICHE}.html" and "CONSTRUIR" in html and "theme.css" in html

        # tope de gasto sin FALLA y sin muestra en G1/G2 -> NO se afirma muerte: SEGUIR_MIDIENDO + budget_exhausted
        e5 = fresh(conn, budget_cap_usd=150)
        r = vs.evaluate(conn, e5, {"spend_usd": 150, "impressions": 3000, "clicks": 50}, CFG)
        assert r["decision"] == "SEGUIR_MIDIENDO" and r["budget_capped"] and r["budget_exhausted"], r
        assert r["status"] == "EN_CURSO" and r["learning"] is None and "no alcanzo para medir" in r["next_action"], r
        assert conn.execute("SELECT COUNT(*) FROM learnings WHERE source_experiment_id=?", (e5,)).fetchone()[0] == 0

        # buen CTR con funnel malo -> ITERAR_FUNNEL
        e6 = fresh(conn)
        r = vs.evaluate(conn, e6, {"spend_usd": 80, "impressions": 10000, "clicks": 200, "video_3s_plays": 3500,
                                   "landing_views": 150, "deposits": 3}, CFG)
        g = {x["gate"]: x for x in r["gates"]}
        assert g["G1a"]["status"] == "PASA" and g["G1b"]["status"] == "PASA", g
        assert g["G2b"]["status"] == "FALLA" and r["decision"] == "ITERAR_FUNNEL", r
        assert conn.execute("SELECT scope FROM learnings WHERE source_experiment_id=?", (e6,)).fetchone()[0] == "funnel"

        # ITERAR_ANUNCIO: hook bajo sin disparar muerte (poca muestra para criterio)
        e7 = fresh(conn)
        r = vs.evaluate(conn, e7, {"spend_usd": 40, "impressions": 5000, "clicks": 20, "video_3s_plays": 900}, CFG)
        assert r["decision"] in ("ITERAR_ANUNCIO", "MATAR"), r

        # posterior coherente
        ps = [vs.posterior(k, 200, 0.05, CFG)["p_ge_threshold"] for k in (0, 5, 10, 15, 30)]
        assert ps == sorted(ps) and ps[0] < 0.01 and ps[-1] > 0.99, ps
        post = vs.posterior(500, 10000, 0.05, CFG)
        lo, hi = post["ci90"]
        assert lo < 0.05 < hi and hi - lo < 0.01, post
        assert vs.posterior(500, 10000, 0.05, CFG) == post  # determinista

        # margin 0.75 == 75 (con warning); fuera de rango -> error; tope con gate FALLA nombra el gate
        base = {"spend_usd": 100, "presales": 4, "ltv_usd": 600}
        ra = vs.evaluate(conn, fresh(conn), {**base, "margin_pct": 0.75}, CFG)
        rb = vs.evaluate(conn, fresh(conn), {**base, "margin_pct": 75}, CFG)
        ga = {x["gate"]: x for x in ra["gates"]}["G3a"]
        gb = {x["gate"]: x for x in rb["gates"]}["G3a"]
        assert ga["threshold"] == gb["threshold"] == 150.0 and not ra["warnings"] and rb["warnings"], (ga, gb)
        try:
            vs.evaluate(conn, fresh(conn), {**base, "margin_pct": 150}, CFG)
            raise AssertionError("debio fallar")
        except ValueError:
            pass
        rc = vs.evaluate(conn, fresh(conn, budget_cap_usd=150), {"spend_usd": 150, "impressions": 10000, "clicks": 200,
                         "landing_views": 150, "deposits": 3}, CFG)
        assert rc["decision"] == "MATAR" and "G2b" in rc["next_action"], rc["next_action"]

        # --- revision 2026-12-14 (1): tope alcanzado con G1+G2 en PASA y 2 preventas no mata
        cap_m = {"spend_usd": 300, "impressions": 10000, "video_3s_plays": 3500, "clicks": 300, "quiz_starts": 100,
                 "quiz_completions": 40, "deposits": 20, "presales": 2, "ltv_usd": 1800, "margin_pct": 0.75}
        e_cap = fresh(conn, budget_cap_usd=300)
        rx = vs.evaluate(conn, e_cap, cap_m, CFG)
        gx = {x["gate"]: x for x in rx["gates"]}
        assert all(gx[k]["status"] == "PASA" for k in ("G1a", "G1b", "G2a", "G2b", "G2c")), gx
        assert gx["G3a"]["status"] == gx["G3b"]["status"] == "SIN_EVIDENCIA"
        assert rx["decision"] == "SEGUIR_MIDIENDO" and rx["budget_exhausted"] and rx["status"] == "EN_CURSO", rx
        assert "150" in rx["next_action"] and "12" in rx["next_action"] and "no concluyente" in rx["next_action"].lower()
        assert "ampliar el tope" in rx["next_action"] and rx["fired_criteria"] == [], rx
        assert conn.execute("SELECT COUNT(*) FROM learnings WHERE source_experiment_id=?", (e_cap,)).fetchone()[0] == 0
        # con 3 preventas sigue siendo CONSTRUIR
        r3 = vs.evaluate(conn, fresh(conn, budget_cap_usd=300), {**cap_m, "presales": 3}, CFG)
        assert r3["decision"] == "CONSTRUIR" and not r3["budget_exhausted"], r3
        # tope + un gate en FALLA sigue siendo MATAR
        rf2 = vs.evaluate(conn, fresh(conn, budget_cap_usd=300), {**cap_m, "deposits": 6, "presales": 2}, CFG)
        assert rf2["decision"] == "MATAR" and "G2b" in rf2["next_action"] and not rf2["budget_exhausted"], rf2
        # extend_budget: solo sube, deja rastro, criterios intactos y el de preventas sigue contra el tope ORIGINAL
        crit_before = conn.execute("SELECT kill_criteria_json FROM experiments WHERE id=?", (e_cap,)).fetchone()[0]
        for bad_cap_v in (300, 200):
            try:
                vs.extend_budget(conn, e_cap, bad_cap_v, "x")
                raise AssertionError("debio rechazar bajar/igualar el tope")
            except ValueError:
                pass
        try:
            vs.extend_budget(conn, e_cap, 500, "  ")
            raise AssertionError("debio exigir motivo")
        except ValueError:
            pass
        ex = vs.extend_budget(conn, e_cap, 500, "senales positivas, falta muestra G3")
        row = conn.execute("SELECT budget_cap_usd, kill_criteria_json, posterior_json FROM experiments WHERE id=?", (e_cap,)).fetchone()
        assert row["budget_cap_usd"] == 500.0 and row["kill_criteria_json"] == crit_before
        ext = json.loads(row["posterior_json"])["budget_extensions"]
        assert len(ext) == 1 and ext[0]["from_usd"] == 300.0 and ext[0]["to_usd"] == 500.0 and ext[0]["reason"] and ext[0]["at"], ext
        assert ex["original_budget_cap_usd"] == 300.0
        pre_crit = [c for c in json.loads(crit_before) if c["metric"] == "presales"][0]
        assert pre_crit["min_n"] == 300  # tope original pre-registrado
        # re-evaluar con tope ampliado: ya no esta agotado y conserva el rastro
        rx2 = vs.evaluate(conn, e_cap, {**cap_m, "spend_usd": 400}, CFG)
        assert rx2["decision"] == "SEGUIR_MIDIENDO" and not rx2["budget_exhausted"] and rx2["budget_extensions"], rx2
        assert len(json.loads(conn.execute("SELECT posterior_json FROM experiments WHERE id=?", (e_cap,)).fetchone()[0])["budget_extensions"]) == 1
        # el criterio de preventas (n_metric spend >= 300 original) mata aunque el tope ampliado sea 500
        rx3 = vs.evaluate(conn, e_cap, {**cap_m, "spend_usd": 320, "presales": 1, "quiz_completions": 40}, CFG)
        assert rx3["decision"] in ("SEGUIR_MIDIENDO", "MATAR")
        try:
            vs.extend_budget(conn, e5, 100, "baja")
            raise AssertionError("debio rechazar bajar")
        except ValueError:
            pass

        # criterios inmutables tras evaluar; editables antes
        e8 = fresh(conn)
        vs.update_kill_criteria(conn, e8, crit[:1])
        assert len(json.loads(conn.execute("SELECT kill_criteria_json FROM experiments WHERE id=?", (e8,)).fetchone()[0])) == 1
        vs.evaluate(conn, e8, {"clicks": 10}, CFG)
        try:
            vs.update_kill_criteria(conn, e8, crit)
            raise AssertionError("debio rechazar")
        except ValueError:
            pass
        assert len(json.loads(conn.execute("SELECT kill_criteria_json FROM experiments WHERE id=?", (e8,)).fetchone()[0])) == 1

        # --judge-json con sample_ads.json
        jm = vs.metrics_from_judge(JUDGE)
        assert jm["impressions"] > 0 and jm["clicks"] > 0 and "spend_usd" in jm
        e9 = fresh(conn)
        r = vs.evaluate(conn, e9, jm, CFG)
        assert r["decision"] in ("SEGUIR_MIDIENDO", "MATAR", "ITERAR_ANUNCIO", "ITERAR_FUNNEL", "ITERAR_OFERTA", "CONSTRUIR")

        # --- defecto 1: un experimento CERRADO no se reescribe salvo force (deja reopened_at)
        ec = fresh(conn)
        rc1 = vs.evaluate(conn, ec, {"spend_usd": 90, "impressions": 20000, "clicks": 60}, CFG)
        assert rc1["decision"] == "MATAR"
        try:
            vs.evaluate(conn, ec, {"spend_usd": 10, "impressions": 100}, CFG)
            raise AssertionError("debio rechazar la reevaluacion de un CERRADO")
        except ValueError as exc:
            assert "CERRADO" in str(exc)
        row = conn.execute("SELECT status, decision, metrics_json FROM experiments WHERE id=?", (ec,)).fetchone()
        assert row["status"] == "CERRADO" and row["decision"] == "MATAR" and '"impressions": 20000' in row["metrics_json"]
        assert conn.execute("SELECT COUNT(*) FROM learnings WHERE source_experiment_id=?", (ec,)).fetchone()[0] == 1
        rf = vs.evaluate(conn, ec, {"spend_usd": 10, "impressions": 100}, CFG, force=True)
        assert rf["decision"] == "SEGUIR_MIDIENDO"
        post = json.loads(conn.execute("SELECT posterior_json FROM experiments WHERE id=?", (ec,)).fetchone()[0])
        assert post.get("reopened_at"), post
        assert any("reabierto" in w for w in rf["warnings"])

        # --- defecto 2: sin video no hay hook rate exigible; CONSTRUIR por CTR
        novid = {"spend_usd": 250, "impressions": 50000, "clicks": 1500, "landing_views": 1200, "quiz_starts": 300,
                 "quiz_completions": 200, "deposits": 120, "presales": 10, "ltv_usd": 300, "margin_pct": 0.7, "interviews": 6}
        rn = vs.evaluate(conn, fresh(conn), novid, CFG)
        gn = {x["gate"]: x for x in rn["gates"]}
        assert gn["G1a"]["status"] == "NO_APLICA" and gn["G1b"]["status"] == "PASA" and rn["stages"]["G1"] == "PASA", gn
        assert rn["decision"] == "CONSTRUIR", rn
        rv = vs.evaluate(conn, fresh(conn), {**novid, "format": "video"}, CFG)  # video declarado pero sin plays: falta evidencia
        assert {x["gate"]: x for x in rv["gates"]}["G1a"]["status"] == "SIN_EVIDENCIA" and rv["decision"] != "CONSTRUIR"

        # --- defecto 3: datos inconsistentes (> 100 %) -> SIN_EVIDENCIA + warning, nunca PASA
        ri = vs.evaluate(conn, fresh(conn), {"spend_usd": 300, "impressions": 10000, "clicks": 150, "video_3s_plays": 12000,
                                             "quiz_starts": 60, "quiz_completions": 80}, CFG)
        gi = {x["gate"]: x for x in ri["gates"]}
        assert gi["G1a"]["status"] == "SIN_EVIDENCIA" and gi["G1a"]["observed"] is None, gi["G1a"]
        assert gi["G2a"]["status"] == "SIN_EVIDENCIA" and ri["derived"]["hook_rate_pct"] is None
        assert any("G1a" in w for w in ri["warnings"]) and any("G2a" in w for w in ri["warnings"]), ri["warnings"]
        rk = vs.evaluate(conn, fresh(conn), {"spend_usd": 50, "impressions": 100, "clicks": 500}, CFG)  # clics > impresiones
        gk = {x["gate"]: x for x in rk["gates"]}
        assert gk["G1b"]["status"] == "SIN_EVIDENCIA" and any("G1b" in w for w in rk["warnings"])

        # --- M0-P4 defecto 11: 0 depositos sobre 2.000 visitas con USD 250 ya no es SEGUIR_MIDIENDO
        z = {"spend_usd": 250, "impressions": 100000, "clicks": 2500, "landing_views": 2000, "deposits": 0}
        rz = vs.evaluate(conn, fresh(conn), z, CFG)
        gz = {x["gate"]: x for x in rz["gates"]}
        assert gz["G2b"]["status"] == "FALLA" and rz["decision"] == "ITERAR_FUNNEL", rz
        assert rz["decision"] != "SEGUIR_MIDIENDO"

        # --- defecto 12: 3 preventas con USD 90 y embudo bueno ya no es CONSTRUIR (CPA puntual 30 <= 33, posterior < 0.8)
        three = {"spend_usd": 90, "impressions": 20000, "clicks": 400, "landing_views": 380, "quiz_starts": 200,
                 "quiz_completions": 90, "deposits": 40, "presales": 3, "ltv_usd": 165, "margin_pct": 0.6, "interviews": 6}
        r3b = vs.evaluate(conn, fresh(conn), three, CFG)
        g3 = {x["gate"]: x for x in r3b["gates"]}["G3a"]
        assert r3b["decision"] != "CONSTRUIR" and g3["status"] != "PASA", r3b
        assert g3["p_ge_threshold"] is not None and g3["p_ge_threshold"] < 0.8 and g3["observed"] <= g3["threshold"], g3

        # --- checkout directo: G2a NO_APLICA y los requisitos no piden quiz
        ecd = fresh(conn, funnel_type="checkout_directo")
        rcd = vs.evaluate(conn, ecd, {"spend_usd": 20, "clicks": 60, "quiz_starts": 100, "quiz_completions": 1}, CFG)
        assert {x["gate"]: x for x in rcd["gates"]}["G2a"]["status"] == "NO_APLICA" and rcd["funnel_type"] == "checkout_directo", rcd
        assert not any("quiz" in x.lower() for x in vs.plan_requirements(CFG, funnel_type="checkout_directo"))
        assert any("quiz" in x.lower() for x in vs.plan_requirements(CFG))

        # --- perfil infoproducto: evaluate delega en info_scorecard.evaluate_info con el experiment_id correcto
        import info_scorecard
        einf = fresh(conn, profile="infoproducto")
        calls = []
        real_eval_info = info_scorecard.evaluate_info
        info_scorecard.evaluate_info = lambda c, eid, m, cfg_, force=False: calls.append((eid, m, force)) or {"delegado": eid}
        try:
            out = vs.evaluate(conn, einf, {"spend_usd": 10}, CFG)
        finally:
            info_scorecard.evaluate_info = real_eval_info
        assert out == {"delegado": einf} and calls == [(einf, {"spend_usd": 10}, False)], (out, calls)
        # y un experimento b2b NO delega
        info_scorecard.evaluate_info = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debia delegar"))
        try:
            vs.evaluate(conn, fresh(conn), {"spend_usd": 10}, CFG)
        finally:
            info_scorecard.evaluate_info = real_eval_info

        # --- modulo ausente (simulado de verdad: oculto en sys.modules) -> ValueError claro de validation_scorecard
        saved_mod = sys.modules.get("info_scorecard")
        sys.modules["info_scorecard"] = None
        try:
            vs.evaluate(conn, einf, {"spend_usd": 10}, CFG)
            raise AssertionError("debio fallar con el modulo ausente")
        except ValueError as exc:
            assert "no esta disponible" in str(exc), exc
        finally:
            if saved_mod is None:
                sys.modules.pop("info_scorecard", None)
            else:
                sys.modules["info_scorecard"] = saved_mod

        # CLI
        dbp = TMP / "cli.db"
        assert vs.main(["plan", "--niche", NICHE, "--db", str(dbp)]) == 0
        mp = TMP / "m.json"
        mp.write_text(json.dumps({"spend_usd": 10, "clicks": 5}), encoding="utf-8")
        assert vs.main(["evaluate", "--experiment", "1", "--metrics-json", str(mp), "--judge-json", str(JUDGE),
                        "--db", str(dbp), "--reports-dir", str(TMP / "rep")]) == 0
        assert vs.main(["list", "--niche", NICHE, "--db", str(dbp)]) == 0
        assert vs.main(["plan", "--niche", NICHE, "--db", str(dbp), "--budget-cap", "100"]) == 0
        assert vs.main(["extend-budget", "--experiment", "2", "--new-cap", "250", "--reason", "mas muestra", "--db", str(dbp)]) == 0
        assert vs.main(["extend-budget", "--experiment", "2", "--new-cap", "200", "--reason", "baja", "--db", str(dbp)]) == 1
        # el experimento 1 ya quedo CERRADO por la evaluacion anterior: sin --force falla (exit 1), con --force reabre
        assert vs.main(["evaluate", "--experiment", "1", "--metrics-json", str(mp), "--db", str(dbp), "--reports-dir", str(TMP / "rep")]) == 1
        assert vs.main(["evaluate", "--experiment", "1", "--force", "--metrics-json", str(mp), "--db", str(dbp),
                        "--reports-dir", str(TMP / "rep")]) == 0
        conn.close()
        print("OK test_validation_scorecard")
    finally:
        shutil.rmtree(TMP, ignore_errors=False)  # main() cierra sus conexiones: en Windows no debe quedar bloqueado
    assert not TMP.exists(), "el directorio temporal debe borrarse"


if __name__ == "__main__":
    main()
