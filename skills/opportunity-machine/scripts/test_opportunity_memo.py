#!/usr/bin/env python3
"""Tests de opportunity_memo (script plano con assert). Sin red ni CLIs de IA. DB temporal en .tmp_test_memo."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ai  # noqa: E402
import common  # noqa: E402
import intel_db as db  # noqa: E402
import opportunity_memo as om  # noqa: E402

TMP = HERE / ".tmp_test_memo"
FX = HERE / "fixtures"
NICHE = "fixture-yoga-reservas"


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = None
    orig = ai.run_json
    try:
        cfg = common.load_config()
        conn = db.connect(TMP / "intel.db")
        db.upsert_niche(conn, NICHE, language="es")
        db.ingest_ads_json(conn, NICHE, FX / "ads.json")
        db.ingest_teardowns_json(conn, NICHE, FX / "teardowns.json")
        db.ingest_objections_json(conn, NICHE, FX / "objections.json")
        db.ingest_radar_json(conn, NICHE, FX / "radar.json")
        rep = TMP / "reportes"

        # --- offline: 9 secciones, sin IA
        def boom(*a, **k):
            raise AssertionError("no debe llamar a la IA con provider=none")
        ai.run_json = boom
        m = om.build_memo(conn, NICHE, cfg, provider="none", ltv_usd=600, margin_pct=0.7, reports_dir=rep)
        html_p, json_p = Path(m["paths"]["html"]), Path(m["paths"]["json"])
        assert html_p.exists() and json_p.exists() and html_p.name == f"memo-{NICHE}.html"
        assert rep in html_p.parents and rep in json_p.parents
        html = html_p.read_text(encoding="utf-8")
        for num, title in om.SECTIONS:
            assert f'<span class="sec-num">{num}</span><h2>{title}</h2>' in html, (num, title)
        assert html.count('class="sec-num"') == 9
        assert "generado sin IA" in html and "sin calibrar" in html
        assert "Zenturno" in html and "facebook.com/ads/library/?id=" in html
        assert m["economy"]["cpa_max_usd"] == 140.0  # 600 * 0.70 / 3
        assert "140" in html and "ctr_min" not in html and "1.2" in html
        # secciones sin datos (fixture sin landings extraidas): explicito y con comando
        assert "Ofertas observadas: sin datos todavia" in html and "funnel_spy.py" in html
        assert json.loads(json_p.read_text(encoding="utf-8"))["niche"] == NICHE
        assert m["claims"]["generated_by"] == "sin IA" and m["claims"]["wedge"]
        assert m["claims"]["wedge"][0]["quote"]

        m70 = om.build_memo(conn, NICHE, cfg, provider="none", ltv_usd=600, margin_pct=70, reports_dir=rep)
        assert m70["economy"]["cpa_max_usd"] == 140.0 and m70["warnings"] and not m["warnings"]
        assert "porcentaje" in Path(m70["paths"]["html"]).read_text(encoding="utf-8")
        for bad in (0, -1, 101):
            try:
                om.build_memo(conn, NICHE, cfg, provider="none", ltv_usd=1, margin_pct=bad, reports_dir=rep)
                raise SystemExit("debia fallar")
            except ValueError:
                pass
        assert "Motivo." in html

        # --- sin ltv/margin
        m2 = om.build_memo(conn, NICHE, cfg, provider="none", reports_dir=rep)
        assert "CPA maximo: sin datos todavia" in Path(m2["paths"]["html"]).read_text(encoding="utf-8")

        # --- IA: una cita real y una inventada
        real = "Por 49 euros al mes prefiero seguir con mi hoja de calculo."
        fake = "Esta frase jamas aparecio en ningun comentario real."
        seen = {}

        def fake_run_json(prompt, tier="fast", provider="auto", timeout_s=120, retries=1):
            seen["tier"] = tier
            return {"ok": True, "provider": "fake", "raw": "", "data": {
                "thesis": [{"claim": "El precio es la objecion dominante", "quote": real},
                           {"claim": "Afirmacion sin respaldo", "quote": fake}],
                "wedge": [{"claim": "Comparar con la hoja de calculo", "quote": "Tengo trescientos alumnos en un Excel y no quiero pasarlos a mano."}]}}
        ai.run_json = fake_run_json
        m3 = om.build_memo(conn, NICHE, cfg, provider="auto", reports_dir=rep)
        assert seen["tier"] == "smart"
        c = m3["claims"]
        assert c["kept"] == 2 and c["dropped"] == 1, c
        assert [x["claim"] for x in c["thesis"]] == ["El precio es la objecion dominante"]
        h3 = Path(m3["paths"]["html"]).read_text(encoding="utf-8")
        assert "Afirmacion sin respaldo" not in h3 and "descartadas por cita no verificable: 1" in h3
        assert "citas verificadas por codigo" in h3

        assert c["thesis"][0]["source_type"] == "objection" and c["wedge"][0]["source_type"] == "objection"
        assert "fuente: objection" in h3

        # --- verificacion de citas: cortas, contenidas, y copy de anuncio no prueba dolor
        ad_quote = "Deja de contestar WhatsApps para reservar clases."
        ai.run_json = lambda *a, **k: {"ok": True, "provider": "fake", "raw": "", "data": {
            "thesis": [{"claim": "El mercado es enorme y nadie compite", "quote": "a"},
                       {"claim": "Pierden horas cuadrando reservas", "quote": "Cada semana pierdo tres horas cuadrando reservas por mensaje", "kind": "dolor"},
                       {"claim": "Subconjunto de la anterior", "quote": "pierdo tres horas cuadrando reservas por mensaje", "kind": "dolor"},
                       {"claim": "El cliente sufre WhatsApps", "quote": ad_quote, "kind": "dolor"},
                       {"claim": "Competidores apelan al caos de WhatsApp", "quote": ad_quote, "kind": "anuncio"}],
            "wedge": [{"claim": "Cita de 3 terminos", "quote": "Cuesta mas que"}]}}
        m5 = om.build_memo(conn, NICHE, cfg, provider="auto", reports_dir=rep)
        c5 = m5["claims"]
        assert c5["kept"] == 2 and c5["dropped"] == 4, c5
        assert [x["source_type"] for x in c5["thesis"]] == ["pain", "ad"], c5["thesis"]
        assert c5["thesis"][1]["claim_kind"] == "anuncio"
        assert not any(x["quote"] == "a" for x in c5["thesis"] + c5["wedge"])
        assert om._verify_quote({"ads": []}, "a", [])[0] is None
        assert "fuente: ad" in Path(m5["paths"]["html"]).read_text(encoding="utf-8")

        # --- relevancia: excluidos fuera de secciones 02/03 y listados con rol y razon
        ai.run_json = boom
        conn.execute("UPDATE competitors SET relevance='irrelevant', relevance_role='cliente_del_competidor', "
                     "relevance_reason='es un taller cliente', relevance_source='ai' WHERE niche_slug=? AND page_name='Zenturno'", (NICHE,))
        conn.execute("UPDATE competitors SET relevance='relevant', relevance_source='ai' WHERE niche_slug=? AND page_name<>'Zenturno'", (NICHE,))
        conn.commit()
        mr = om.build_memo(conn, NICHE, cfg, provider="none", reports_dir=rep)
        assert all(p["page_name"] != "Zenturno" for p in mr["persistent_advertisers"])
        assert mr["excluded_by_relevance"][0]["page_name"] == "Zenturno" and mr["relevance_filtered"] is True
        hr = Path(mr["paths"]["html"]).read_text(encoding="utf-8")
        assert "Excluidos por relevancia" in hr and "cliente_del_competidor" in hr and "es un taller cliente" in hr
        assert "De " in hr and "Destinos de los anuncios" in hr
        conn.execute("UPDATE competitors SET relevance='unknown', relevance_role=NULL, relevance_reason=NULL, relevance_source=NULL")
        conn.commit()
        m_un = om.build_memo(conn, NICHE, cfg, provider="none", reports_dir=rep)
        assert m_un["relevance_filtered"] is False and "Sin filtro de relevancia" in Path(m_un["paths"]["html"]).read_text(encoding="utf-8")
        ai.run_json = orig

        # --- IA: todas inventadas -> cae a determinista
        ai.run_json = lambda *a, **k: {"ok": True, "provider": "fake", "raw": "", "data": {
            "thesis": [{"claim": "x", "quote": fake}], "wedge": []}}
        m4 = om.build_memo(conn, NICHE, cfg, provider="auto", reports_dir=rep)
        assert m4["claims"]["generated_by"] == "sin IA"
        assert "ninguna verifico" in Path(m4["paths"]["html"]).read_text(encoding="utf-8")

        # --- IA falla -> determinista
        ai.run_json = lambda *a, **k: {"ok": False, "provider": "none", "error": "x", "raw": ""}
        assert om.build_memo(conn, NICHE, cfg, provider="auto", reports_dir=rep)["claims"]["generated_by"] == "sin IA"
        ai.run_json = orig

        # --- nicho vacio: 9 secciones igualmente, todo "sin datos todavia"
        db.upsert_niche(conn, "vacio", language="es")
        me = om.build_memo(conn, "vacio", cfg, provider="none", reports_dir=rep)
        he = Path(me["paths"]["html"]).read_text(encoding="utf-8")
        assert he.count('class="sec-num"') == 9 and he.count("sin datos todavia") >= 4
        assert me["score"]["verdict"] != "ATACAR"

        # --- CLI
        conn.close()
        conn = None
        assert om.main(["--niche", NICHE, "--db", str(TMP / "intel.db"), "--provider", "none", "--ltv", "300", "--margin", "60",
                        "--reports-dir", str(rep)]) == 0  # porcentaje -> aviso, no error
        try:
            om.main(["--niche", NICHE, "--db", str(TMP / "intel.db"), "--provider", "none", "--margin", "150", "--reports-dir", str(rep)])
            raise SystemExit("debia fallar")
        except SystemExit as exc:
            assert exc.code == 2
        assert om.main(["--niche", NICHE, "--db", str(TMP / "intel.db"), "--provider", "none", "--ltv", "300", "--margin", "0.6",
                        "--reports-dir", str(rep)]) == 0
        print("OK test_opportunity_memo")
    finally:
        ai.run_json = orig
        if conn is not None:
            conn.close()
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
