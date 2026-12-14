#!/usr/bin/env python3
"""Tests de perf_estimate (script plano con assert; sin red)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intel_db  # noqa: E402
import perf_estimate as P  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_perf_estimate"
NICHE = "wedding-fixture"
FIX = HERE / "fixtures" / "info"


def est(conn, did):
    return {r["signal"]: r for r in conn.execute("SELECT * FROM info_estimates WHERE detected_id=?", (did,))}


def main() -> None:
    cfg = load_info_config()
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = intel_db.connect(TMP / "intel.db")
    try:
        intel_db.upsert_niche(conn, NICHE, "Wedding fixture")
        intel_db.ingest_ads_json(conn, NICHE, FIX / "source_ads.json")
        ads = conn.execute("SELECT * FROM ads WHERE niche_slug=? ORDER BY ad_archive_id", (NICHE,)).fetchall()
        assert len(ads) >= 2
        a_eu, a_us = ads[0], ads[1]
        conn.execute("UPDATE ads SET eu_total_reach=10000 WHERE ad_archive_id=?", (a_eu["ad_archive_id"],))
        conn.execute("UPDATE ads SET eu_total_reach=NULL WHERE ad_archive_id=?", (a_us["ad_archive_id"],))
        conn.commit()

        def ficha(ad, key, url):
            cid = ad["competitor_id"]
            return conn.execute(
                "INSERT INTO info_detected(niche_slug, product_key, competitor_id, ad_ids_json, checkout_url, is_infoproduct,"
                " signals_json) VALUES(?,?,?,?,?,1,?)",
                (NICHE, key, cid, json.dumps([ad["ad_archive_id"]]), url, json.dumps({"label": "persistente"}))).lastrowid

        d_eu = ficha(a_eu, "https://pay.hotmart.com/X0000000A", "https://pay.hotmart.com/X0000000A")
        d_us = ficha(a_us, "https://us.example/kit", "https://us.example/kit")
        conn.commit()
        cid = a_eu["competitor_id"]

        # un snapshot: tendencia sin dato
        assert P.record_activity_snapshot(conn, NICHE) >= 1
        assert P.record_activity_snapshot(conn, NICHE) == 0  # mismo dia: no duplica
        out = P.estimate_detected(conn, d_eu, cfg)
        e = est(conn, d_eu)
        assert e["tendencia"]["low"] is None and e["tendencia"]["no_data_reason"] == "un solo snapshot: la tendencia no se puntúa"
        assert len(out) == 5 and e["permanencia"]["unit"] == "días"

        # dos snapshots separados 4 dias, 4 -> 6
        conn.execute("UPDATE info_estimates SET estimated_at='2026-12-01T10:00:00', low=4, high=4 WHERE signal=? AND source=?",
                     (P.SNAPSHOT_SIGNAL, f"competitor:{cid}"))
        conn.execute("INSERT INTO info_estimates(detected_id, estimated_at, signal, low, high, unit, method, source)"
                     " VALUES(0,'2026-12-05T10:00:00',?,6,6,'anuncios','snapshot',?)", (P.SNAPSHOT_SIGNAL, f"competitor:{cid}"))
        conn.commit()
        P.estimate_detected(conn, d_eu, cfg)
        t = est(conn, d_eu)["tendencia"]
        assert t["method"] == "sube" and abs(t["low"] - 1.5) < 1e-9 and t["no_data_reason"] is None, dict(t)

        # gasto UE modelado vs US
        g = est(conn, d_eu)["gasto_ue_modelado"]
        assert g["low"] is not None and g["low"] < g["high"] and g["method"].startswith("modelado"), dict(g)
        P.estimate_detected(conn, d_us, cfg)
        gu = est(conn, d_us)["gasto_ue_modelado"]
        assert gu["low"] is None and gu["high"] is None and gu["no_data_reason"], dict(gu)
        assert conn.execute("SELECT COUNT(*) FROM info_estimates WHERE low=0 AND no_data_reason IS NOT NULL").fetchone()[0] == 0

        # rankings
        rk = [{"product_key": "https://pay.hotmart.com/X0000000A", "platform": "hotmart", "metric": "temperatura",
               "value": 64, "captured_at": "2026-12-14", "captured_by": "Persona"}]
        P.estimate_detected(conn, d_eu, cfg, rk)
        r = est(conn, d_eu)["ranking_plataforma"]
        assert r["low"] == r["high"] == 64 and r["method"] == "temperatura" and "en_banda" in r["source"], dict(r)
        assert r["source"].startswith("manual:Persona@2026-12-14") and "reembolsos" in r["source"]
        P.estimate_detected(conn, d_eu, cfg, [dict(rk[0], value=90)])
        assert "sobre_banda" in est(conn, d_eu)["ranking_plataforma"]["source"]
        for bad in (dict(rk[0], captured_by=""), {k: v for k, v in rk[0].items() if k != "captured_by"},
                    dict(rk[0], metric="ventas")):
            try:
                P.estimate_detected(conn, d_eu, cfg, [bad])
                raise AssertionError("debia fallar")
            except ValueError:
                pass
        rj = TMP / "rankings.json"
        rj.write_text(json.dumps([{k: v for k, v in rk[0].items() if k != "captured_by"}]), encoding="utf-8")
        try:
            P.load_rankings(rj)
            raise AssertionError("debia fallar")
        except ValueError:
            pass
        rj.write_text(json.dumps(rk), encoding="utf-8")
        assert len(P.load_rankings(rj)) == 1

        # idempotencia + resumen
        P.estimate_detected(conn, d_eu, cfg, rk)
        P.estimate_detected(conn, d_eu, cfg, rk)
        assert conn.execute("SELECT COUNT(*) FROM info_estimates WHERE detected_id=?", (d_eu,)).fetchone()[0] == 5
        s = json.loads(conn.execute("SELECT signals_json FROM info_detected WHERE id=?", (d_eu,)).fetchone()[0])
        assert s["label"] == "persistente" and s["estimate"]["signals_with_data"] == 5 and "Inferencia" in s["estimate"]["summary"]

        # etapa
        ctx = SimpleNamespace(conn=conn, slug=NICHE, info_cfg=cfg, args=SimpleNamespace(rankings_json=str(rj)),
                              reports_dir=TMP / "reportes")
        res = P.run_stage(ctx)
        assert res["status"] == "ok" and "2 fichas" in res["summary"] and "Inferencia" in res["summary"], res
        before = conn.execute("SELECT COUNT(*) FROM info_estimates").fetchone()[0]
        P.run_stage(ctx)
        assert conn.execute("SELECT COUNT(*) FROM info_estimates").fetchone()[0] == before
        res = P.run_stage(SimpleNamespace(conn=conn, slug="otro", info_cfg=cfg, args=SimpleNamespace()))
        assert res["status"] == "skipped" and "sin estimación" in res["summary"]
        rj.write_text("[{}]", encoding="utf-8")
        assert P.run_stage(ctx)["status"] == "error"

        # reporte HTML: una persona lo lee, asi que sin dato, limites y escape
        rj.write_text(json.dumps(rk, ensure_ascii=False), encoding="utf-8")
        d_x = conn.execute(
            "INSERT INTO info_detected(niche_slug, product_key, competitor_id, ad_ids_json, checkout_url, is_infoproduct,"
            " promise, checkout_platform, signals_json) VALUES(?,?,?,?,?,1,?,?,?)",
            (NICHE, "https://evil.example/<b>x</b>", cid, "[]", None,
             '<script>alert("x")</script> Kit & más', "hotmart", "{}")).lastrowid
        conn.commit()
        P.estimate_detected(conn, d_x, cfg)
        rep_dir = TMP / "reportes"
        assert P.run_stage(ctx)["status"] == "ok"
        rep = rep_dir / f"estimaciones-{NICHE}.html"
        assert rep.exists(), rep
        html = rep.read_text(encoding="utf-8")
        assert "sin dato" in html and "no entregó en la UE: sin dato, no es cero" in html
        assert "La permanencia mide supervivencia, no venta" in html and "Fuera de la UE no hay gasto" in html
        assert "manual:Persona@2026-12-14" in html and "en_banda" in html and "reembolsos" in html
        assert "Fotos de actividad del nicho (no son productos)" in html
        assert "<script>" not in html and "&lt;script&gt;" in html and "https://evil.example/&lt;b&gt;x&lt;/b&gt;" in html
        assert 'href="theme.css"' in html and "<html lang=\"es\">" in html
        # el reporte no se escribe en la carpeta del repo
        assert str(rep).startswith(str(TMP))
        rep2 = P.write_estimates_report(conn, NICHE, rep_dir, cfg)
        assert rep2 == rep
        # el archivo de ejemplo de rankings es valido y sintetico
        ex = P.load_rankings(FIX / "rankings.example.json")
        assert len(ex) == 2 and all(r.get("_synthetic") is True for r in ex)
    finally:
        conn.close()
    shutil.rmtree(TMP, ignore_errors=True)
    print("test_perf_estimate OK")


if __name__ == "__main__":
    main()
