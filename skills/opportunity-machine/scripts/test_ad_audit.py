#!/usr/bin/env python3
"""Tests de ad_audit (script plano con assert). Sin red. DB y reportes temporales en .tmp_test_ad_audit."""
import copy
import datetime as dt
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ad_audit as aa  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_ad_audit"
INS = HERE / "fixtures" / "info" / "insights"
RUN = "2026-12-07"


def cfg_with_rates() -> dict:
    cfg = copy.deepcopy(load_info_config())
    cfg["fx"]["rates"] = {"MXN": 18}
    return cfg


def count(conn, sql, *a):
    return conn.execute(sql, a).fetchone()[0]


def add_offer(conn, price=470):
    conn.execute("INSERT INTO info_offers(id, niche_slug, platform, currency, price, bump_price, status) "
                 "VALUES(1,'n','hotmart','MXN',?,0,'borrador')", (price,))
    for i in (1, 2, 3, 4, 9):
        conn.execute("INSERT INTO info_assets(offer_id, asset_code, kind, status) VALUES(1,?, 'texto','aprobado')",
                     (f"A{i}",))
    conn.commit()


def add_sales(conn, utm, n, day="2026-12-05"):
    for i in range(n):
        conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, currency, status, approved_at, "
                     "utm_content, simulated) VALUES('hotmart',?,'principal',1,470,'MXN','aprobada',?,?,1)",
                     (f"{utm}-{i}", f"{day}T12:00:00", utm))
    conn.commit()


def add_metric(conn, ad, name, spend, day="2026-12-06", purchases=0, account="act_000000001"):
    conn.execute("INSERT OR IGNORE INTO ad_entities(ad_id, account_id, name, asset_code) VALUES(?,?,?,?)",
                 (ad, account, name, aa.parse_asset_code(name)))
    conn.execute("INSERT INTO ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions, link_clicks, "
                 "landing_page_views, initiate_checkouts, purchases) VALUES(?,?,?,'MXN',?,5000,50,40,3,?)",
                 (account, ad, day, spend, purchases))
    conn.commit()


def recs_of(recs, ad, rule=None):
    return [r for r in recs if r["ad_id"] == ad and (rule is None or r["rule_id"] == rule)]


def fresh(name: str, extra_codes=()):
    """Base nueva con cuenta MXN, oferta 1 (hotmart, 470 MXN: objetivo 301,50 MXN) y piezas A1-A4 y A9 aprobadas."""
    conn = intel_db.connect(TMP / f"{name}.db")
    conn.execute("INSERT INTO ad_accounts(account_id, name, currency, timezone_name, account_status) "
                 "VALUES('act_000000001','t','MXN','America/Mexico_City','1')")
    add_offer(conn)
    for code, kind in extra_codes:
        conn.execute("INSERT INTO info_assets(offer_id, asset_code, kind, status) VALUES(1,?,?, 'aprobado')", (code, kind))
    conn.commit()
    return conn


def days(conn, ad, name, start, n, spend=100, imp=5000, clicks=100, lpv=80, ic=10, freq=1.5, purchases=0, status=None,
         first_clicks=None, daily_purchases=None):
    """n dias consecutivos desde ``start``. ``purchases`` va el primer dia (o ``daily_purchases`` cada dia);
    ``first_clicks`` fija los clics de los 3 primeros dias."""
    conn.execute("INSERT OR IGNORE INTO ad_entities(ad_id, account_id, name, asset_code, effective_status) "
                 "VALUES(?,'act_000000001',?,?,?)", (ad, name, aa.parse_asset_code(name), status))
    d0 = dt.date.fromisoformat(start)
    for i in range(n):
        c = first_clicks if (first_clicks is not None and i < 3) else clicks
        conn.execute("INSERT INTO ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions, frequency, "
                     "link_clicks, landing_page_views, initiate_checkouts, purchases) VALUES('act_000000001',?,?,'MXN',?,?,?,?,?,?,?)",
                     (ad, (d0 + dt.timedelta(days=i)).isoformat(), spend, imp, freq, c, lpv, ic,
                      daily_purchases if daily_purchases is not None else (purchases if i == 0 else 0)))
    conn.commit()


def sale(conn, utm, day, tx, status="aprobada", n=1):
    for i in range(n):
        conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status, approved_at, "
                     "utm_content, simulated) VALUES('hotmart',?,'principal',1,470,10,'MXN',?,?,?,1)",
                     (f"{tx}-{i}", status, f"{day}T12:00:00", utm))
    conn.commit()


def has(recs, ad, rule):
    return bool(recs_of(recs, ad, rule))


def rules_tests() -> None:
    cfg = cfg_with_rates()
    run = "2026-12-07"

    # --- R1: anuncio desaprobado o con motivos de revision (dispara) y anuncio activo sin motivos (no dispara)
    conn = fresh("r1")
    try:
        for ad, st, fb in (("d1", "DISAPPROVED", None), ("d2", "ACTIVE", '[{"title":"politica"}]'),
                           ("d3", "WITH_ISSUES", None), ("ok", "ACTIVE", "[]")):
            conn.execute("INSERT INTO ad_entities(ad_id, account_id, name, effective_status, review_feedback_json) "
                         "VALUES(?,?,?,?,?)", (ad, "act_000000001", ad, st, fb))
        conn.commit()
        recs = aa.evaluate_rules(conn, run, cfg)
        assert has(recs, "d1", "R1") and has(recs, "d2", "R1") and has(recs, "d3", "R1") and not has(recs, "ok", "R1")
        assert recs_of(recs, "d1", "R1")[0]["action"] == "alerta"
    finally:
        conn.close()

    # --- R5: desde el dia 10 con costo por compra real > objetivo x 1,5 (452,25); no antes, ni dentro del limite
    conn = fresh("r5")
    try:
        days(conn, "a", "Kit [A1]", "2026-11-25", 10, spend=300, purchases=5)   # 3000 / 5 = 600 > 452,25
        sale(conn, "A1", "2026-11-26", "a", n=5)
        days(conn, "b", "Kit [A2]", "2026-11-25", 9, spend=300, purchases=5)    # solo 9 dias
        sale(conn, "A2", "2026-11-26", "b", n=5)
        days(conn, "c", "Kit [A3]", "2026-11-25", 10, spend=300, purchases=8)   # 3000 / 8 = 375 <= 452,25
        sale(conn, "A3", "2026-11-26", "c", n=8)
        days(conn, "d", "Kit [A4]", "2026-11-25", 10, spend=300, purchases=20)  # Meta 20 vs real 5: R10 suprime R5
        sale(conn, "A4", "2026-11-26", "d", n=5)
        recs = aa.evaluate_rules(conn, "2026-12-05", cfg)
        assert has(recs, "a", "R5") and recs_of(recs, "a", "R5")[0]["action"] == "apagar"
        assert "MXN" in recs_of(recs, "a", "R5")[0]["reason"]
        assert not has(recs, "b", "R5") and not has(recs, "c", "R5")
        assert has(recs, "d", "R10") and not has(recs, "d", "R5"), recs_of(recs, "d")
    finally:
        conn.close()

    # --- R6: fatiga (frecuencia > 3 y CTR de los ultimos 3 dias <= 70 % del de los primeros 3)
    for name, freq, last, fire in (("r6a", 3.5, 50, True), ("r6b", 2.5, 50, False), ("r6c", 3.5, 90, False)):
        conn = fresh(name)
        try:
            days(conn, "f", "Kit [A1]", "2026-12-01", 6, spend=10, imp=5000, clicks=last, lpv=40, ic=3, freq=freq,
                 first_clicks=100)
            recs = aa.evaluate_rules(conn, run, cfg)
            assert has(recs, "f", "R6") == fire, (name, recs_of(recs, "f"))
            if fire:
                assert recs_of(recs, "f", "R6")[0]["action"] == "renovar_creativo"
        finally:
            conn.close()

    # --- R7 (CTR bajo), R8 (carga baja, con >= 100 clics), R9 (inicio de pago bajo o checkout)
    cases = [
        ("r7a", dict(clicks=30, lpv=25, ic=3), "R7", "iterar_creativo"),
        ("r7b", dict(clicks=60, lpv=50, ic=5), "R7", None),
        ("r8a", dict(clicks=200, lpv=100, ic=20), "R8", "revisar_pagina"),
        ("r8b", dict(clicks=200, lpv=160, ic=30), "R8", None),
        ("r8c", dict(clicks=50, lpv=10, ic=5), "R8", None),                    # menos de 100 clics: no se evalua
        ("r9a", dict(clicks=200, lpv=150, ic=3), "R9", "iterar_oferta"),
        ("r9b", dict(clicks=200, lpv=150, ic=30), "R9", "revisar_checkout"),    # inicio de pago sano, 0 compras reales
        ("r9c", dict(clicks=200, lpv=150, ic=30), "R9", None),                  # con 8 compras reales de 30: sano
    ]
    for name, kw, rule, action in cases:
        conn = fresh(name)
        try:
            days(conn, "x", "Kit [A1]", "2026-12-06", 1, spend=10, imp=5000, purchases=8 if name == "r9c" else 0, **kw)
            if name == "r9c":
                sale(conn, "A1", "2026-12-06", "x", n=8)
            recs = aa.evaluate_rules(conn, run, cfg)
            # R9 es de nivel oferta: una sola recomendacion con ad_id "oferta:<id>"; R7 y R8 son por anuncio
            got = recs_of(recs, "oferta:1" if rule == "R9" else "x", rule)
            if action is None:
                assert not got, (name, got)
            else:
                assert got and got[0]["action"] == action, (name, got)
        finally:
            conn.close()

    # --- R11: candidato a escalar (7 dias, CPA real <= objetivo los ultimos 3, frecuencia < 2, >= 10 compras reales)
    def r11_case(name, n_days=7, freq=1.5, per_day=2, meta=None):
        conn = fresh(name)
        try:
            days(conn, "e", "Kit [A2]", "2026-12-01", n_days, spend=200, freq=freq,
                 daily_purchases=per_day if meta is None else meta, lpv=80, ic=10)
            for i in range(n_days):
                sale(conn, "A2", (dt.date(2026, 12, 1) + dt.timedelta(days=i)).isoformat(), f"e{i}", n=per_day)
            return aa.evaluate_rules(conn, f"2026-12-{n_days:02d}", cfg)
        finally:
            conn.close()

    recs = r11_case("r11a")
    r = recs_of(recs, "e", "R11")
    assert r and r[0]["action"] == "candidato_escalar" and "subir +20–30 % a mano" in r[0]["reason"], recs_of(recs, "e")
    assert "aprendizaje limitado" in r[0]["reason"] and "MXN" in r[0]["reason"]
    assert all(x["action"] == "candidato_escalar" for x in recs if x["rule_id"] == "R11")
    assert not has(r11_case("r11b", freq=2.5), "e", "R11")                 # frecuencia alta
    assert not has(r11_case("r11c", n_days=6), "e", "R11")                 # menos de 7 dias
    assert not has(r11_case("r11d", per_day=1), "e", "R11")                # 7 compras reales < 10
    recs = r11_case("r11e", meta=6)                                        # Meta 42 contra 14 reales: R10 suprime R11
    assert has(recs, "e", "R10") and not has(recs, "e", "R11")

    # --- R12: contracargos 1/100 con techo 0,9 % -> alerta de cuenta; sin contracargos no dispara
    conn = fresh("r12")
    try:
        sale(conn, "A1", "2026-12-05", "ok", n=99)
        recs = aa.evaluate_rules(conn, run, cfg)
        assert not has(recs, "act_000000001", "R12")
        sale(conn, "A1", "2026-12-05", "cb", status="contracargo")
        recs = aa.evaluate_rules(conn, run, cfg)
        r12 = recs_of(recs, "act_000000001", "R12")
        assert r12 and r12[0]["action"] == "alerta" and r12[0]["level"] == "cuenta", recs
        assert "1 de 100" in r12[0]["reason"] and "0.90 %" in r12[0]["reason"], r12[0]["reason"]
        rc = aa.reconcile(conn, None, run, cfg)
        assert rc["alerts"] and rc["chargebacks"][0]["chargeback_orders"] == 1 and rc["chargebacks"][0]["orders"] == 100
    finally:
        conn.close()

    # --- R13 y conciliacion: nombres sin codigo / sin pieza aprobada, ventas huerfanas, compras Meta contra reales, dinero
    conn = fresh("rec", extra_codes=(("A5", "imagen"),))
    try:
        conn.execute("UPDATE info_assets SET status='borrador' WHERE asset_code='A9'")
        days(conn, "n1", "Kit sin codigo", "2026-12-05", 2, spend=100)
        days(conn, "n2", "Kit [A7]", "2026-12-05", 2, spend=100)           # A7 no existe
        days(conn, "n3", "Kit [A9]", "2026-12-05", 2, spend=100)           # A9 existe pero sin aprobar
        days(conn, "ok1", "Kit [A3]", "2026-12-05", 2, spend=100, purchases=1)
        days(conn, "img", "Imagen [A5]", "2026-12-05", 2, spend=100)       # pieza de imagen aprobada: coincide
        sale(conn, "A3", "2026-12-06", "m", n=2)
        sale(conn, None, "2026-12-06", "h1")                               # sin utm_content
        sale(conn, "ZZ9", "2026-12-06", "h2")                              # codigo desconocido
        conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status, approved_at, "
                     "utm_content, simulated) VALUES('hotmart','e1','principal',1,20,1,'EUR','aprobada','2026-12-06T10:00:00','A3',1)")
        conn.commit()
        recs = aa.evaluate_rules(conn, run, cfg)
        for ad in ("n1", "n2", "n3"):
            r = recs_of(recs, ad, "R13")
            assert r and r[0]["action"] == "revisar_nombre" and "MXN" in r[0]["reason"], (ad, recs_of(recs, ad))
        assert not has(recs, "ok1", "R13") and not has(recs, "img", "R13")
        rc = aa.reconcile(conn, "2026-12-05", run, cfg)
        assert sorted(o["transaction_id"] for o in rc["orphans"]) == ["h1-0", "h2-0"], rc["orphans"]
        assert {a["ad_id"] for a in rc["ads_without_code"]} == {"n1"}
        assert {a["ad_id"] for a in rc["ads_unmatched"]} == {"n1", "n2", "n3"}
        a3 = next(a for a in rc["by_asset"] if a["asset_code"] == "A3")
        assert a3["meta_purchases"] == 1 and a3["real_purchases"] == 3, a3          # 2 de MXN y 1 de EUR, todas aprobadas
        assert any(r["date"] == "2026-12-06" and r["asset_code"] == "A3" and r["real_purchases"] == 3 for r in rc["by_day"])
        comp = {c["revenue_currency"]: c for c in rc["money"]["comparison"]}
        assert comp["MXN"]["note"] == "" and abs(comp["MXN"]["net_revenue_in_spend_currency"] - comp["MXN"]["net_revenue"]) < 1e-9
        assert comp["EUR"]["note"] == "sin tasa" and comp["EUR"]["net_revenue_in_spend_currency"] is None
        html = aa.write_audit_report(conn, run, TMP).read_text(encoding="utf-8")
        assert "Conciliación" in html and "h1-0" in html and "sin tasa" in html and "revisar_nombre" in html
    finally:
        conn.close()


def one_advice_tests() -> None:
    """Un consejo principal por anuncio; R9 una sola vez por oferta."""
    cfg = cfg_with_rates()
    run = "2026-12-07"

    # anuncio con gasto >= 3x y 0 ventas Y CTR bajo: apagar con el diagnostico del embudo como nota, sin R7 aparte
    conn = fresh("uno")
    try:
        days(conn, "k", "Kit [A1]", "2026-12-06", 1, spend=1000, imp=5000, clicks=30, lpv=25, ic=3)
        recs = aa.evaluate_rules(conn, run, cfg)
        assert [(r["action"], r["rule_id"]) for r in recs_of(recs, "k")] == [("apagar", "R4")], recs_of(recs, "k")
        r = recs_of(recs, "k", "R4")[0]
        assert "Nota del embudo (R7)" in r["reason"] and "no atrae clics" in r["reason"], r["reason"]
        assert r["metrics"]["funnel_note"]["rule_id"] == "R7", r["metrics"]
        assert not [x for x in recs if x["rule_id"] in ("R7", "R8", "R9")], recs
        # la misma nota queda guardada en la base
        row = conn.execute("SELECT reason FROM ad_recommendations WHERE ad_id='k'").fetchall()
        assert len(row) == 1 and "Nota del embudo (R7)" in row[0][0]
    finally:
        conn.close()

    # sin apagar, el diagnostico del embudo sigue saliendo como recomendacion propia
    conn = fresh("dos")
    try:
        days(conn, "k", "Kit [A1]", "2026-12-06", 1, spend=10, imp=5000, clicks=30, lpv=25, ic=3)
        recs = aa.evaluate_rules(conn, run, cfg)
        assert [(r["action"], r["rule_id"]) for r in recs_of(recs, "k")] == [("iterar_creativo", "R7")], recs_of(recs, "k")
    finally:
        conn.close()

    # dos anuncios de la misma oferta con el checkout roto: una sola recomendacion de oferta, ninguna por anuncio
    conn = fresh("tres")
    try:
        days(conn, "p", "Kit [A1]", "2026-12-06", 1, spend=10, imp=5000, clicks=200, lpv=150, ic=30)
        days(conn, "q", "Kit [A2]", "2026-12-06", 1, spend=10, imp=5000, clicks=200, lpv=150, ic=30)
        recs = aa.evaluate_rules(conn, run, cfg)
        r9 = [r for r in recs if r["rule_id"] == "R9"]
        assert len(r9) == 1 and r9[0]["action"] == "revisar_checkout" and r9[0]["level"] == "oferta" \
            and r9[0]["ad_id"] == "oferta:1", r9
        assert sorted(r9[0]["metrics"]["ads"]) == ["p", "q"] and r9[0]["metrics"]["orders"] == 0
        assert not recs_of(recs, "p") and not recs_of(recs, "q"), recs
        assert conn.execute("SELECT COUNT(*) FROM ad_recommendations WHERE rule_id='R9'").fetchone()[0] == 1
    finally:
        conn.close()

    # el problema debe verse en el conjunto: un anuncio con checkout roto y otro que vende, sano en conjunto, no emite R9
    conn = fresh("cuatro")
    try:
        days(conn, "p", "Kit [A1]", "2026-12-06", 1, spend=10, imp=5000, clicks=200, lpv=150, ic=30)
        days(conn, "q", "Kit [A2]", "2026-12-06", 1, spend=10, imp=5000, clicks=200, lpv=150, ic=30, purchases=20)
        sale(conn, "A2", "2026-12-06", "q", n=20)
        recs = aa.evaluate_rules(conn, run, cfg)
        assert not [r for r in recs if r["rule_id"] == "R9"], recs
    finally:
        conn.close()


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        assert aa.parse_asset_code("Kit [A3] v2") == "A3" and aa.parse_asset_code("sin codigo") is None
        cfg = cfg_with_rates()

        # --- carga: 2 paginas = 28 filas; recarga idempotente
        conn = intel_db.connect(TMP / "intel.db")
        try:
            paths = [INS / "account.json", INS / "insights_p1.json"]  # p2 se alcanza por paging.next
            r = aa.load_insights(conn, paths, cfg)
            assert r == {"accounts": 1, "ads": 4, "rows": 28}, r
            assert count(conn, "SELECT COUNT(*) FROM ad_daily_metrics") == 28
            r2 = aa.load_insights(conn, paths + [INS / "insights_p2.json"], cfg)
            assert r2["rows"] == 28 and count(conn, "SELECT COUNT(*) FROM ad_daily_metrics") == 28
            assert count(conn, "SELECT COUNT(*) FROM ad_entities WHERE asset_code IS NOT NULL") == 4
            acc = conn.execute("SELECT currency, timezone_name FROM ad_accounts").fetchone()
            assert tuple(acc) == ("MXN", "America/Mexico_City")
            assert count(conn, "SELECT SUM(purchases) FROM ad_daily_metrics WHERE ad_id='940000002'") == 10
            assert count(conn, "SELECT source FROM ad_daily_metrics LIMIT 1") == "fixture"

            # fila de hoy descartada; sin sumar alias
            today = aa._today("America/Mexico_City")
            row = {"ad_id": "x1", "ad_name": "Z [A9]", "date_start": today, "spend": "10", "impressions": "100",
                   "actions": [{"action_type": "offsite_conversion.fb_pixel_purchase", "value": "2"},
                               {"action_type": "omni_purchase", "value": "2"}]}
            n = aa.normalize_row(row, cfg)
            assert n["purchases"] == 2 and n["link_clicks"] == 0 and json.loads(n["attribution_json"]) == ["7d_click", "1d_view"]
            p = TMP / "hoy.json"
            p.write_text(json.dumps({"data": [row]}), encoding="utf-8")
            assert aa.load_insights(conn, [INS / "account.json", p], cfg)["rows"] == 0

            # --- reglas sobre fixtures (objetivo = 301,5 MXN; 1,5x = 452; 3x = 904,5)
            add_offer(conn)
            add_sales(conn, "A2", 10)
            summ = aa.ad_summary(conn, "940000002", cfg, RUN)
            assert summ["real_purchases"] == 10 and summ["meta_purchases"] == 10 and summ["days"] == 7
            assert abs(summ["target_cpa"] - 301.5) < 1.0, summ["target_cpa"]
            recs = aa.evaluate_rules(conn, RUN, cfg)
            def acts(ad: str) -> list[str]:
                return sorted(r["action"] for r in recs_of(recs, ad))

            # un consejo principal por anuncio: conjunto exacto de acciones
            assert acts("940000001") == ["apagar"], recs_of(recs, "940000001")          # 1750 >= 3x, 0 ventas
            assert [r["rule_id"] for r in recs_of(recs, "940000001")] == ["R4"]
            assert acts("940000002") == [], recs_of(recs, "940000002")                  # A2 con ventas y embudo sano
            assert acts("940000003") == ["iterar_creativo"], recs_of(recs, "940000003")  # 210 < 1,5x: solo el CTR bajo
            a4 = recs_of(recs, "940000004")                                             # 4 Meta, 0 reales
            assert [r["rule_id"] for r in a4] == ["R10"] and a4[0]["action"] == "revisar_seguimiento", a4  # R10 suprime R3/R4
            assert "no se aconseja apagar ni escalar" in a4[0]["reason"], a4
            # el checkout es de la oferta: una sola recomendacion para el conjunto (16 % < 20 %), no una por anuncio
            of = [r for r in recs if r["level"] == "oferta"]
            assert len(of) == 1 and (of[0]["ad_id"], of[0]["rule_id"], of[0]["action"]) == ("oferta:1", "R9", "revisar_checkout"), of
            assert of[0]["metrics"]["ads"] == ["940000001", "940000002", "940000003", "940000004"], of[0]["metrics"]
            assert of[0]["metrics"]["ads_r10"] == ["940000004"] and "1 con el seguimiento en duda" in of[0]["reason"], of
            assert sorted(r["action"] for r in recs) == ["apagar", "iterar_creativo", "revisar_checkout", "revisar_seguimiento"], recs
            n1 = count(conn, "SELECT COUNT(*) FROM ad_recommendations")
            aa.evaluate_rules(conn, RUN, cfg)
            assert count(conn, "SELECT COUNT(*) FROM ad_recommendations") == n1          # sin duplicados

            # --- umbrales: 3x -> apagar, 1,5x -> mirar (anuncios sinteticos)
            add_metric(conn, "s3", "Kit [A1]", 1000, purchases=0)   # asset A1 compartido: resumen por asset, 0 ventas
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert recs_of(recs, "s3", "R4")
            conn.execute("DELETE FROM ad_daily_metrics WHERE ad_id='s3'")
            add_metric(conn, "s15", "Kit [A3]", 500, purchases=0)    # 500 = 1,66x el objetivo
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert [r["action"] for r in recs_of(recs, "s15")] == ["mirar"]
            assert not [r for r in recs_of(recs, "940000003") if r["action"] in ("apagar", "mirar")]
            conn.execute("DELETE FROM ad_daily_metrics WHERE ad_id='s15'")
            conn.commit()

            # --- R10: Meta 6 vs real 1 -> revisar_seguimiento sin R4
            add_metric(conn, "r10", "Kit [A9]", 1200, purchases=6)
            add_sales(conn, "A9", 1)
            recs = aa.evaluate_rules(conn, RUN, cfg)
            rr = recs_of(recs, "r10")
            assert [r["rule_id"] for r in rr] == ["R10"] and rr[0]["action"] == "revisar_seguimiento", rr

            # --- R0
            conn.execute("UPDATE ad_accounts SET account_status='2', disable_reason='1'")
            conn.commit()
            recs = aa.evaluate_rules(conn, RUN, cfg)
            r0 = recs_of(recs, "act_000000001", "R0")
            assert r0 and r0[0]["action"] == "alerta" and r0[0]["level"] == "cuenta" and "1" in r0[0]["reason"]
            conn.execute("UPDATE ad_accounts SET account_status='1'")
            conn.commit()

            # --- R2: experimento sin plan aprobado con gasto
            conn.execute("INSERT INTO experiments(id, niche_slug, status, profile, info_offer_id) "
                         "VALUES(1,'n','PLANIFICADO','infoproducto',1)")
            conn.commit()
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert recs_of(recs, "940000002", "R2")
            import approvals
            import info_test_plan
            snap = info_test_plan.plan_snapshot(conn.execute("SELECT * FROM experiments WHERE id=1").fetchone())
            aid = approvals.request(conn, "n", "experiment", 1, "aprobar_plan_test", {"k": 1})  # snapshot ajeno: no vale
            approvals.decide(conn, aid, "aprobado", "dueno")
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert recs_of(recs, "940000002", "R2")
            aid = approvals.request(conn, "n", "experiment", 1, "aprobar_plan_test", snap)  # snapshot del plan actual
            approvals.decide(conn, aid, "aprobado", "dueno")
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert not [r for r in recs if r["rule_id"] == "R2"]
            # plan modificado despues de aprobarse -> la aprobacion ya no vale
            conn.execute("UPDATE experiments SET budget_cap_usd=999 WHERE id=1")
            conn.commit()
            recs = aa.evaluate_rules(conn, RUN, cfg)
            assert recs_of(recs, "940000002", "R2")
            conn.execute("UPDATE experiments SET budget_cap_usd=? WHERE id=1", (snap["budget_cap"],))  # restaurar el plan
            conn.commit()
            assert not [r for r in aa.evaluate_rules(conn, RUN, cfg) if r["rule_id"] == "R2"]

            # --- report + stage
            rep = aa.write_audit_report(conn, RUN, TMP)
            html = rep.read_text(encoding="utf-8")
            assert rep.name == f"auditoria-{RUN}.html" and "no modifica campañas" in html and "MXN" in html
            ctx = SimpleNamespace(args=SimpleNamespace(insights_json=paths, live_meta=False), conn=conn,
                                  info_cfg=cfg, reports_dir=TMP)
            res = aa.run_stage(ctx)
            assert res["status"] in ("ok", "partial") and "recomendaciones" in res["summary"], res
            assert conn.execute("SELECT status FROM experiments WHERE id=1").fetchone()[0] == "EN_CURSO"
            # contrato de union (M10-P1): lo que una persona decidio (decide.record) no se reabre en la proxima auditoria
            conn.execute("UPDATE experiments SET status='VALIDADO' WHERE id=1")
            conn.commit()
            aa.run_stage(ctx)
            assert conn.execute("SELECT status FROM experiments WHERE id=1").fetchone()[0] == "VALIDADO"
            conn.execute("UPDATE experiments SET status='EN_CURSO' WHERE id=1")
            conn.commit()
            ctx.args = SimpleNamespace(insights_json=None, live_meta=False)
            assert aa.run_stage(ctx)["status"] == "skipped"
        finally:
            conn.close()

        # --- moneda MXN sin tasa: R3/R4 no evaluadas, nota "sin tasa"
        conn = intel_db.connect(TMP / "sintasa.db")
        try:
            nofx = load_info_config()
            aa.load_insights(conn, [INS / "account.json", INS / "insights_p1.json"], nofx)
            add_offer(conn)
            s = aa.ad_summary(conn, "940000001", nofx, RUN)
            assert s["target_cpa"] is None and "sin tasa" in s["notes"], s["notes"]
            recs = aa.evaluate_rules(conn, RUN, nofx)
            assert not [r for r in recs if r["rule_id"] in ("R3", "R4")]
            html = aa.write_audit_report(conn, RUN, TMP).read_text(encoding="utf-8")
            assert "sin tasa" in html
        finally:
            conn.close()

        rules_tests()
        one_advice_tests()

        # --- solo lectura
        src = (HERE / "ad_audit.py").read_text(encoding="utf-8")
        for bad in (".post(", '"POST"', "requests"):
            assert bad not in src, bad
        print("test_ad_audit: OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
