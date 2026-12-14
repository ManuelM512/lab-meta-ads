#!/usr/bin/env python3
"""Tests de info_test_plan e info_scorecard (script plano con assert; sin red)."""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approvals  # noqa: E402
import common  # noqa: E402
import info_scorecard as sc  # noqa: E402
import info_test_plan as tp  # noqa: E402
import intel_db  # noqa: E402
import validation_scorecard as vs  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_info_scorecard"
CFG = load_info_config()
CFG.setdefault("fx", {})["rates"] = {"MXN": 18}
SLUG = "fixture-info"
_n = {"ad": 0, "tx": 0}


def new_db(name):
    return intel_db.connect(TMP / f"{name}.db")


def make_offer(conn, price=47.0, bump=17.0, currency="USD", platform="hotmart", codes=("A1", "A2", "A3", "A4"),
               approve=True, ads_per_code=1):
    cur = conn.execute("INSERT INTO info_offers(niche_slug, platform, currency, price, bump_price, status) VALUES(?,?,?,?,?,?)",
                       (SLUG, platform, currency, price, bump, "borrador"))
    oid = int(cur.lastrowid)
    for c in codes:
        conn.execute("INSERT INTO info_assets(offer_id, asset_code, kind, status) VALUES(?,?,?,?)",
                     (oid, c, "texto", "aprobado" if approve else "borrador"))
        for i in range(ads_per_code):
            conn.execute("INSERT INTO ad_entities(ad_id, account_id, name, asset_code) VALUES(?,?,?,?)",
                         (f"ad-{oid}-{c}-{i}", "act1", f"Anuncio [{c}]", c))
    conn.commit()
    return oid


def spend_row(conn, oid, code, day, spend, purchases=0, i=0, currency="USD", **kw):
    conn.execute("INSERT OR REPLACE INTO ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions, link_clicks,"
                 " landing_page_views, initiate_checkouts, purchases) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 ("act1", f"ad-{oid}-{code}-{i}", day, currency, spend, kw.get("imp", 1000), kw.get("clk", 20),
                  kw.get("lpv", 15), kw.get("ic", 2), purchases))
    conn.commit()


def sale(conn, oid, code, n=1, role="principal", status="aprobada", gross=47.0, fee=5.0, day="2026-12-05"):
    for _ in range(n):
        _n["tx"] += 1
        conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status, approved_at,"
                     " utm_content) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     ("hotmart", f"T{_n['tx']}", role, oid, gross, fee, "USD", status, day + "T10:00:00", code))
    conn.commit()


def planned(conn, oid, cfg=CFG):
    eid = tp.plan_for_offer(conn, oid, cfg)
    return eid


def days_spend(conn, oid, code, n_days, per_day, start=1):
    for d in range(n_days):
        spend_row(conn, oid, code, f"2026-12-{start + d:02d}", per_day)


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        # ---- plan ----
        conn = new_db("plan")
        oid = make_offer(conn)
        eid = planned(conn, oid)
        row = conn.execute("SELECT * FROM experiments WHERE id=?", (eid,)).fetchone()
        assert (row["profile"], row["funnel_type"], row["info_offer_id"], row["metric_primary"], row["status"]) == \
            ("infoproducto", "checkout_directo", oid, "cpa_real", "PLANIFICADO")
        post = json.loads(row["posterior_json"])
        crit = json.loads(row["kill_criteria_json"])
        assert [c["id"] for c in crit] == ["K1", "K2", "K3", "K4", "K5"]
        assert all({"id", "scope", "metric", "op", "value", "note"} <= set(c) for c in crit)
        assert {c["id"]: c["scope"] for c in crit} == {"K1": "anuncio", "K2": "anuncio", "K3": "producto",
                                                       "K4": "producto", "K5": "producto"}
        plan = post["plan"]
        assert post["currency"] == "USD" and row["budget_cap_usd"] == 300.0
        assert plan["asset_codes"] == ["A1", "A2", "A3", "A4"] and plan["min_days"] == 7
        assert abs(plan["daily_budget"] - 2 * plan["target_cpa"]) < 0.02
        k = {c["id"]: c for c in crit}
        assert abs(k["K1"]["value"] - 3 * plan["target_cpa"]) < 0.02
        assert abs(k["K2"]["value"] - 1.5 * plan["target_cpa"]) < 0.02
        assert k["K3"]["value"] == 3 and k["K5"]["value"] == 0.1
        assert plan["breakeven_cpa"] > plan["target_cpa"] > 0
        # moneda local: tope convertido
        oid_mx = make_offer(conn, price=800, bump=200, currency="MXN", codes=("A9",))
        e2 = planned(conn, oid_mx)
        r2 = conn.execute("SELECT budget_cap_usd, posterior_json FROM experiments WHERE id=?", (e2,)).fetchone()
        assert r2["budget_cap_usd"] == 5400.0 and json.loads(r2["posterior_json"])["currency"] == "MXN"
        # sin pieza aprobada -> ValueError
        bad = make_offer(conn, approve=False, codes=("B1",))
        try:
            tp.plan_for_offer(conn, bad, CFG)
            raise AssertionError("debio fallar sin piezas aprobadas")
        except ValueError as exc:
            assert "piezas aprobadas" in str(exc)
        # una aprobacion aprobar_pieza tambien vale
        aid = conn.execute("SELECT id FROM info_assets WHERE offer_id=?", (bad,)).fetchone()[0]
        conn.execute("INSERT INTO approvals(subject_type, subject_id, gate, snapshot_sha256, status) VALUES('asset',?,"
                     "'aprobar_pieza','x','aprobado')", (aid,))
        conn.commit()
        assert tp.approved_assets(conn, bad) == ["B1"]
        conn.close()

        # ---- gate (run_stage) ----
        conn = new_db("gate")
        ctx = SimpleNamespace(conn=conn, slug=SLUG, info_cfg=CFG)
        assert tp.run_stage(ctx)["status"] == "skipped"
        make_offer(conn, approve=False, codes=("C1",))
        assert tp.run_stage(ctx)["status"] == "skipped"
        oid = make_offer(conn)
        res = tp.run_stage(ctx)
        assert res["status"] == "blocked" and len(res["data"]["awaiting_approvals"]) == 1, res
        eid = res["data"]["created_experiments"][0]
        assert conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] == 1
        assert tp.run_stage(ctx)["status"] == "blocked"
        assert conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] == 1, "no debe duplicar el plan"
        approvals.decide(conn, res["data"]["awaiting_approvals"][0], "aprobado", "dueno")
        assert tp.run_stage(ctx)["status"] == "ok"
        # el plan cambia (criterios) -> el hash cambia y la aprobacion caduca
        crit = json.loads(conn.execute("SELECT kill_criteria_json FROM experiments WHERE id=?", (eid,)).fetchone()[0])
        crit[0]["value"] += 1
        conn.execute("UPDATE experiments SET kill_criteria_json=? WHERE id=?", (json.dumps(crit), eid))
        conn.commit()
        assert tp.run_stage(ctx)["status"] == "blocked"
        conn.close()

        # ---- decision ----
        def scenario(name, build, **offer_kw):
            c = new_db(name)
            o = make_offer(c, **offer_kw)
            e = planned(c, o)
            build(c, o)
            return c, o, e

        # 40 ventas a CPA 7,5 (300 de gasto) sin quiz, 8 dias -> VALIDADO
        def b40(c, o):
            for code in ("A1", "A2"):
                days_spend(c, o, code, 8, 18.75)
                sale(c, o, code, 20)
        c, o, e = scenario("v40", b40)
        r = vs.evaluate(c, e, {}, common.load_config())  # delegacion desde el scorecard B2B
        assert r["decision"] == "VALIDADO" and r["status"] == "EN_CURSO", r
        assert r["posterior"]["p_le_breakeven"] >= 0.8 and r["posterior"]["point"] == 7.5
        assert r["metrics"]["orders"] == 40 and r["metrics"]["days"] == 8 and r["metrics"]["spend"] == 300.0
        st = c.execute("SELECT status, decision, metrics_json, posterior_json FROM experiments WHERE id=?", (e,)).fetchone()
        assert st["status"] == "EN_CURSO" and st["decision"] == "VALIDADO"
        assert json.loads(st["posterior_json"])["plan"] and json.loads(st["metrics_json"])["orders"] == 40
        assert c.execute("SELECT COUNT(*) FROM learnings").fetchone()[0] == 0
        assert sc.evaluate_info(c, e, None, CFG)["decision"] == "VALIDADO"
        c.close()

        # ticket 47, CPA 25, 20 ventas, 8 dias, Hotmart -> VALIDADO, nunca MATAR
        def b20(c, o):
            for code in ("A1", "A2"):
                days_spend(c, o, code, 8, 31.25)
                sale(c, o, code, 10)
        c, o, e = scenario("v20", b20, bump=0.0)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["decision"] == "VALIDADO" and r["posterior"]["point"] == 25.0, r
        assert r["breakeven_cpa"] > 25 and not r["fired_criteria"]
        c.close()

        # 3 ventas con 90 de gasto -> SEGUIR
        def b3(c, o):
            days_spend(c, o, "A1", 6, 15)
            sale(c, o, "A1", 3)
        c, o, e = scenario("v3", b3)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["decision"] == "SEGUIR" and "compras 3/10" in r["reason"], r
        c.close()

        # 0 ventas, 4 anuncios de 62,5 con objetivo 18 -> K1 x4 y K3 -> MATAR_PRODUCTO
        def b0(c, o):
            for code in ("A1", "A2", "A3", "A4"):
                days_spend(c, o, code, 5, 12.5)
        c = new_db("v0")
        o = make_offer(c)
        econ_cfg = copy.deepcopy(CFG)
        econ_cfg["economics"]["target_cpa_factor"]["value"] = 1.0
        # precio sin bump tal que el equilibrio sea 18: price - fee - 8% reembolso
        c.execute("UPDATE info_offers SET price=?, bump_price=0 WHERE id=?", (22.53, o))
        c.commit()
        e = planned(c, o, econ_cfg)
        plan = json.loads(c.execute("SELECT posterior_json FROM experiments WHERE id=?", (e,)).fetchone()[0])["plan"]
        assert abs(plan["target_cpa"] - 18) < 0.05, plan
        b0(c, o)
        r = sc.evaluate_info(c, e, None, econ_cfg)
        assert r["decision"] == "MATAR_PRODUCTO", r
        assert [a["rule"] for a in r["ads_to_kill"]] == ["K1"] * 4 and any(f["id"] == "K3" for f in r["fired_criteria"])
        c.close()

        # dia 3 con 0 ventas -> SEGUIR y K1 listado
        def b_d3(c, o):
            days_spend(c, o, "A1", 3, 40)
        c, o, e = scenario("d3", b_d3)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["decision"] == "SEGUIR" and r["metrics"]["days"] == 3
        assert [a["asset_code"] for a in r["ads_to_kill"]] == ["A1"], r["ads_to_kill"]
        c.close()

        # sin gasto -> SIN_DATOS
        c, o, e = scenario("nodata", lambda c, o: None)
        assert sc.evaluate_info(c, e, None, CFG)["decision"] == "SIN_DATOS"
        c.close()

        # K4: gasto en el tope con pocas compras y mal posterior
        def b_k4(c, o):
            for code in ("A1", "A2"):
                days_spend(c, o, code, 8, 20)  # 320 > 300
            sale(c, o, "A1", 1)
        c, o, e = scenario("k4", b_k4)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["decision"] == "MATAR_PRODUCTO" and any(f["id"] == "K4" for f in r["fired_criteria"]), r
        c.close()

        # K5: reembolsos 30 % con 12 pedidos (aunque el CPA sea bueno)
        def b_k5(c, o):
            days_spend(c, o, "A1", 8, 10)
            sale(c, o, "A1", 8)
            sale(c, o, "A1", 4, status="reembolsada")
        c, o, e = scenario("k5", b_k5)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["metrics"]["orders"] == 8 and r["metrics"]["refunds"] == 4 and r["metrics"]["orders_placed"] == 12
        assert r["decision"] == "MATAR_PRODUCTO" and any(f["id"] == "K5" for f in r["fired_criteria"]), r
        c.close()

        # K2 desde el dia 10: CPA > objetivo x 1,5
        def b_k2(c, o):
            days_spend(c, o, "A1", 10, 30)  # 300
            sale(c, o, "A1", 3)             # CPA 100
        c, o, e = scenario("k2", b_k2)
        r = sc.evaluate_info(c, e, None, CFG)
        assert [a["rule"] for a in r["ads_to_kill"]] == ["K2"] and r["metrics"]["days"] == 10
        c.close()

        # metricas manuales y JSON del fixture
        c, o, e = scenario("manual", lambda c, o: None)
        mj = json.loads((HERE / "fixtures" / "info" / "metrics_validado.json").read_text(encoding="utf-8"))
        r = sc.evaluate_info(c, e, mj, CFG)
        assert r["decision"] == "VALIDADO" and r["status"] == "EN_CURSO", r
        # CERRADO no se reevalua sin force
        c.execute("UPDATE experiments SET status='CERRADO' WHERE id=?", (e,))
        c.commit()
        try:
            sc.evaluate_info(c, e, mj, CFG)
            raise AssertionError("debio rechazar un CERRADO")
        except ValueError:
            pass
        assert sc.evaluate_info(c, e, mj, CFG, force=True)["status"] == "EN_CURSO"
        # contrato de union (M10-P1): VALIDADO/MATADO los escribe decide.record y tampoco se reevaluan sin force
        for st in ("VALIDADO", "MATADO"):
            c.execute("UPDATE experiments SET status=? WHERE id=?", (st, e))
            c.commit()
            try:
                sc.evaluate_info(c, e, mj, CFG)
                raise AssertionError(f"debio rechazar un {st}")
            except ValueError:
                pass
            assert c.execute("SELECT status FROM experiments WHERE id=?", (e,)).fetchone()[0] == st
        c.close()

        # ---- collect_metrics sobre los fixtures de insights + ventas ----
        c = new_db("fixt")
        cur = c.execute("INSERT INTO info_offers(niche_slug, platform, currency, price, bump_price) VALUES(?,?,?,?,?)",
                        (SLUG, "hotmart", "MXN", 800, 200))
        o = int(cur.lastrowid)
        tot = {"spend": 0.0, "impressions": 0, "link_clicks": 0, "lpv": 0, "ic": 0, "purchases": 0}
        seen = set()
        for f in ("insights_p1.json", "insights_p2.json"):
            for r in json.load(open(HERE / "fixtures" / "info" / "insights" / f, encoding="utf-8"))["data"]:
                code = r["ad_name"].split("[")[1].rstrip("]")
                acts = {a["action_type"]: float(a["value"]) for a in r["actions"]}
                if code not in seen:
                    seen.add(code)
                    c.execute("INSERT INTO info_assets(offer_id, asset_code, kind, status) VALUES(?,?,?,?)",
                              (o, code, "texto", "aprobado"))
                    c.execute("INSERT INTO ad_entities(ad_id, account_id, name, asset_code) VALUES(?,?,?,?)",
                              (r["ad_id"], "act000", r["ad_name"], code))
                c.execute("INSERT OR REPLACE INTO ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions,"
                          " link_clicks, landing_page_views, initiate_checkouts, purchases) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          ("act000", r["ad_id"], r["date_start"], "MXN", float(r["spend"]), int(r["impressions"]),
                           int(r["inline_link_clicks"]), int(acts["landing_page_view"]),
                           int(acts["offsite_conversion.fb_pixel_initiate_checkout"]),
                           int(acts["offsite_conversion.fb_pixel_purchase"])))
                tot["spend"] += float(r["spend"])
                tot["impressions"] += int(r["impressions"])
                tot["link_clicks"] += int(r["inline_link_clicks"])
                tot["lpv"] += int(acts["landing_page_view"])
                tot["ic"] += int(acts["offsite_conversion.fb_pixel_initiate_checkout"])
                tot["purchases"] += int(acts["offsite_conversion.fb_pixel_purchase"])
        c.commit()
        sale(c, o, "A2", 5, gross=800, fee=80)
        sale(c, o, "A2", 2, role="bump", gross=200, fee=20)
        sale(c, o, "A1", 1, status="reembolsada", gross=800, fee=80)
        e = planned(c, o)
        m = sc.collect_metrics(c, e, CFG)
        assert m["spend"] == round(tot["spend"], 2) and m["impressions"] == tot["impressions"]
        assert m["link_clicks"] == tot["link_clicks"] and m["landing_page_views"] == tot["lpv"]
        assert m["initiate_checkouts"] == tot["ic"] and m["meta_purchases"] == tot["purchases"]
        assert m["orders"] == 5 and m["refunds"] == 1 and m["bump_orders"] == 2 and m["orders_placed"] == 6
        assert m["gross"] == 5 * 800 + 2 * 200
        # una sola cuenta del neto: la de sales_core.summary (la comisión de la venta reembolsada la retiene la plataforma)
        import sales_core
        core_net = sales_core.summary(c, CFG, offer_id=o)["USD"]["net"]
        assert m["net"] == core_net == m["gross"] - 5 * 80 - 2 * 20 - 80, (m["net"], core_net)
        # y con la fecha de corte
        m_cut = sc.collect_metrics(c, e, CFG, until="2026-12-05")
        assert m_cut["net"] == sales_core.summary(c, CFG, offer_id=o, until="2026-12-05T23:59:59")["USD"]["net"]
        assert m["per_ad"]["A2"]["purchases_real"] == 5
        assert sum(a["spend"] for a in m["per_ad"].values()) == m["spend"]
        assert m["days"] == 7 and m["first_spend_date"] == "2026-12-01"
        m_until = sc.collect_metrics(c, e, CFG, until="2026-12-03")
        assert m_until["days"] == 3 and m_until["spend"] < m["spend"]
        # el estado ITERANDO lo puso una persona: evaluate_info actualiza métricas y recomendación, no el estado
        c.execute("UPDATE experiments SET status='ITERANDO' WHERE id=?", (e,))
        c.commit()
        r_it = sc.evaluate_info(c, e, None, CFG)
        assert r_it["status"] == "ITERANDO", r_it["status"]
        st_it = c.execute("SELECT status, decision, metrics_json FROM experiments WHERE id=?", (e,)).fetchone()
        assert st_it[0] == "ITERANDO" and st_it[1] == r_it["decision"] and json.loads(st_it[2])["orders"] == 5
        sc.evaluate_info(c, e, None, CFG, force=True)  # reabrir de forma explicita si vuelve a EN_CURSO
        assert c.execute("SELECT status FROM experiments WHERE id=?", (e,)).fetchone()[0] == "EN_CURSO"
        c.close()

        # dos anuncios con el mismo codigo suman en una pieza
        c = new_db("shared")
        o = make_offer(c, codes=("A1",), ads_per_code=2)
        e = planned(c, o)
        spend_row(c, o, "A1", "2026-12-01", 10, i=0)
        spend_row(c, o, "A1", "2026-12-01", 5, i=1)
        sale(c, o, "A1", 2)
        sale(c, o, "ZZ", 1)  # huerfana: cuenta en el total, no en una pieza
        m = sc.collect_metrics(c, e, CFG)
        assert m["per_ad"]["A1"]["spend"] == 15 and m["per_ad"]["A1"]["purchases_real"] == 2 and m["unattributed_orders"] == 1
        assert m["orders"] == 3
        c.close()
        # ---- M7-P2: seguimiento, embudo, provisorios, reporte ----
        # Meta 10 y reales 5 -> REVISAR_SEGUIMIENTO sin muertes (aunque K1 x4 pudiera dispararse)
        def b_track(c, o):
            for code in ("A1", "A2", "A3", "A4"):
                days_spend(c, o, code, 6, 20)
            spend_row(c, o, "A1", "2026-12-01", 20, purchases=10)
            sale(c, o, "A1", 5)
        c, o, e = scenario("track", b_track)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["metrics"]["meta_purchases"] == 10 and r["metrics"]["orders"] == 5
        assert r["decision"] == "REVISAR_SEGUIMIENTO" and r["kills_suspended"] and "suspendidas" in r["reason"], r
        assert not any(f["id"] == "K3" for f in r["fired_criteria"]) or r["decision"] != "MATAR_PRODUCTO"
        c.close()
        # 0 pedidos y 3 compras en Meta tambien
        c, o, e = scenario("track0", lambda c, o: [days_spend(c, o, "A1", 6, 5), spend_row(c, o, "A1", "2026-12-01", 5, purchases=3)])
        assert sc.evaluate_info(c, e, None, CFG)["decision"] == "REVISAR_SEGUIMIENTO"
        c.close()

        # LPV 50 % -> ITERAR_PAGINA
        def b_lpv(c, o):
            for d in range(6):
                spend_row(c, o, "A1", f"2026-12-{1 + d:02d}", 15, lpv=10)
            sale(c, o, "A1", 3)
        c, o, e = scenario("lpv", b_lpv)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["decision"] == "ITERAR_PAGINA" and r["funnel"]["lpv_rate"] == 0.5, r
        assert "falta evidencia" in r["reason"]
        c.close()
        # CTR bajo -> ITERAR_CREATIVO; IC bajo -> ITERAR_OFERTA; checkout flojo -> REVISAR_CHECKOUT
        for name, kw, want, nsales in (("ctr", {"clk": 5, "lpv": 4, "ic": 1}, "ITERAR_CREATIVO", 3),
                                       ("ic", {"clk": 20, "lpv": 18, "ic": 0}, "ITERAR_OFERTA", 3),
                                       ("co", {"clk": 20, "lpv": 18, "ic": 5}, "REVISAR_CHECKOUT", 3)):
            def b_f(c, o, kw=kw, nsales=nsales):
                for d in range(6):
                    spend_row(c, o, "A1", f"2026-12-{1 + d:02d}", 15, **kw)
                sale(c, o, "A1", nsales)
            c, o, e = scenario("f" + name, b_f)
            assert sc.evaluate_info(c, e, None, CFG)["decision"] == want, (name, want)
            c.close()

        # provisorio: una venta de ayer con garantia de 15 dias
        import datetime as _dt
        yesterday = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).strftime("%Y-%m-%d")

        def b_prov(c, o):
            c.execute("UPDATE info_offers SET guarantee_days=15 WHERE id=?", (o,))
            c.commit()
            for code in ("A1", "A2"):
                days_spend(c, o, code, 8, 18.75)
                sale(c, o, code, 19, day="2026-06-01")
                sale(c, o, code, 1, day=yesterday)
        c, o, e = scenario("prov", b_prov)
        r = sc.evaluate_info(c, e, None, CFG)
        assert r["metrics"]["provisional_orders"] == 2 and r["provisional"], r["metrics"]
        assert r["decision"] == "VALIDADO" and "provisoria" in r["reason"], r["reason"]
        # sin garantia dentro del plazo (fecha de corte posterior) -> definitivo
        m_late = sc.collect_metrics(c, e, CFG, until="2027-02-01")
        assert m_late["provisional_orders"] == 0 and not m_late["provisional"]
        # claves estables que lee el tablero
        stored = json.loads(c.execute("SELECT posterior_json FROM experiments WHERE id=?", (e,)).fetchone()[0])
        assert stored["net_orders"] == 40 and stored["cost_per_purchase"] == 7.5 and stored["p_le_breakeven"] >= 0.8, stored
        assert stored["evaluation"]["net_orders"] == 40 and stored["provisional"] is True
        assert r["net_orders"] == 40 and r["cost_per_purchase"] == 7.5
        c.close()

        # aprendizaje limitado: 10 compras de Meta en 8 dias < 50 por semana
        c, o, e = scenario("learn", lambda c, o: [days_spend(c, o, "A1", 8, 10), spend_row(c, o, "A1", "2026-12-01", 10, purchases=10)])
        assert sc.evaluate_info(c, e, None, CFG)["learning_limited"] is True
        c.close()

        # reporte: existe, escapa el texto y se regenera con la evaluacion
        rdir = TMP / "rep"
        c = new_db("rep")
        o = make_offer(c)
        c.execute("UPDATE info_offers SET platform='hotmart' WHERE id=?", (o,))
        e = tp.plan_for_offer(c, o, CFG, reports_dir=rdir)
        f = rdir / f"plan-test-{e}.html"
        assert f.is_file() and "upload-guide.html" in f.read_text(encoding="utf-8")
        c.execute("UPDATE experiments SET hypothesis=? WHERE id=?", ("<script>alert(1)</script>", e))
        c.commit()
        days_spend(c, o, "A1", 6, 15)
        sale(c, o, "A1", 3)
        sc.evaluate_info(c, e, None, CFG, reports_dir=rdir)
        html = f.read_text(encoding="utf-8")
        assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
        assert "Última evaluación" in html and "SEGUIR" in html and "USD" in html
        assert "<h2>Criterios de muerte</h2>" in html and "sin ninguna compra real" in html
        c.close()
        print("test_info_scorecard OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
