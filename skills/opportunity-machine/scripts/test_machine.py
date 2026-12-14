#!/usr/bin/env python3
"""Test integrado de machine.py (script plano con assert). Sin red real ni CLIs reales.

Todo en .tmp_test_machine/ (DB, data-dir, reports-dir; se limpia al final). La etapa funnel corre contra un
http.server local con fixtures/landings/: el hook explicito ``before:funnel`` de machine.main reescribe las
landings del nicho (url y canonical_url) hacia ese servidor justo antes de la etapa.
"""

from __future__ import annotations

import http.server
import json
from contextlib import closing
import os
import shutil
import socketserver
import sys
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

import ai  # noqa: E402
import funnel_spy  # noqa: E402
import intel_db  # noqa: E402
import machine  # noqa: E402
import offer_forge  # noqa: E402

FIX = HERE / "fixtures"
TMP = HERE / ".tmp_test_machine"
ROUTES = ["/oferta-es", "/oferta-en", "/factura", "/desde", "/privado"]
PRODUCT = "Agenda con reservas y cobro de bonos para estudios de yoga; cuna: migracion hecha por nosotros en 48 horas"


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # noqa: D401
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        files = {"/oferta-es": "oferta_es_v1.html", "/oferta-en": "oferta_en.html", "/factura": "factura_nav.html",
                 "/desde": "desde.html", "/privado": "privado.html"}
        if path == "/robots.txt":
            return self._send(200, b"User-agent: *\nDisallow: /privado\n", "text/plain")
        if path in files:
            return self._send(200, (FIX / "landings" / files[path]).read_bytes())
        self._send(404, b"nope", "text/plain")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def read_state(slug: str) -> dict:
    return json.loads((TMP / "data" / slug / "run_state.json").read_text(encoding="utf-8"))


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    srv = Server(("127.0.0.1", 0), Handler)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    # relevance.py lo escribe otro agente: se simula con un modulo falso para probar orden de etapas y argumentos
    rel_calls: list[dict] = []
    fake_rel = types.ModuleType("relevance")

    def classify_niche(conn, niche_slug, cfg, provider="auto", product=None, queries=None):
        rel_calls.append({"slug": niche_slug, "provider": provider, "product": product, "queries": queries,
                          "ads_at_call": conn.execute("SELECT COUNT(*) FROM ads WHERE niche_slug=?", (niche_slug,)).fetchone()[0]})
        return {"relevant": 4, "irrelevant": 1, "unknown": 2, "source": "fake"}
    fake_rel.classify_niche = classify_niche
    orig_rel = sys.modules.get("relevance")
    sys.modules["relevance"] = fake_rel
    orig_run_json, orig_run_text = ai.run_json, ai.run_text
    orig_cli, orig_spy_niche, orig_forge = machine._run_cli, funnel_spy.spy_niche, offer_forge.forge
    orig_dirs = (machine.ADS_DATA_DIR, machine.RADAR_DATA_DIR)
    try:
        def no_ai(*a, **k):
            raise AssertionError("--provider none no debe invocar IA")
        ai.run_json = ai.run_text = no_ai
        machine._run_cli = lambda cmd, t: (_ for _ in ()).throw(AssertionError(f"subprocess inesperado: {cmd}"))

        (TMP / "cfg.json").write_text(json.dumps({"spy_pause_s": 0, "funnel_allow_private_hosts": True}), encoding="utf-8")
        db, rep, data = str(TMP / "intel.db"), str(TMP / "reportes"), str(TMP / "data")
        common_args = ["--db", db, "--reports-dir", rep, "--data-dir", data, "--config", str(TMP / "cfg.json")]
        slug = "fixture-yoga"

        def to_local(conn, niche, cfg):
            rows = conn.execute("SELECT id FROM landings WHERE niche_slug=? ORDER BY id", (niche,)).fetchall()
            assert rows, "el nicho debe tener landings antes de la etapa funnel"
            for i, r in enumerate(rows):
                u = f"{base}{ROUTES[i % len(ROUTES)]}?k={r['id']}"
                conn.execute("UPDATE landings SET url=?, canonical_url=? WHERE id=?", (u, u, r["id"]))
            conn.commit()

        run1 = ["run", "--niche", "Fixture Yoga", "--ads-json", str(FIX / "ads.json"), "--radar-json", str(FIX / "radar.json"),
                "--objections-json", str(FIX / "objections.json"), "--teardowns-json", str(FIX / "teardowns.json"),
                "--provider", "none", "--product", PRODUCT, "--ltv", "600", "--margin", "0.7",
                "--funnel-delay", "0", "--funnel-render", "httpx"] + common_args

        # ------------------------------------------------ corrida completa offline
        rc = machine.main(run1, hooks={"before:funnel": to_local})
        st = read_state(slug)
        stages = st["stages"]
        assert rc == 0, stages
        assert machine.STAGES == ["pain", "spy", "ingest", "relevance", "funnel", "score", "memo", "forge", "plan"]
        assert list(stages) == machine.STAGES, list(stages)  # orden de ejecucion
        assert len(rel_calls) == 1 and rel_calls[0] == {"slug": slug, "provider": "none", "product": PRODUCT, "queries": [],
                                                        "ads_at_call": 22}, rel_calls  # corre despues de ingest
        assert stages["relevance"]["data"] == {"relevant": 4, "irrelevant": 1, "unknown": 2, "source": "fake"}
        for name in ("ingest", "relevance", "funnel", "score", "memo", "forge", "plan"):
            assert stages[name]["status"] == "ok", (name, stages[name])
            assert stages[name]["duration_s"] >= 0 and stages[name]["summary"]
        for name in ("pain", "spy"):  # sin --subreddits / --queries
            assert stages[name]["status"] == "skipped" and "sin --" in stages[name]["summary"], stages[name]
        assert not list((TMP / "data" / slug).glob("*.tmp"))
        assert (TMP / "data" / slug / "memo.json").exists() and (TMP / "reportes" / f"memo-{slug}.html").exists()
        kit = TMP / "data" / slug / "kit"
        quiz = json.loads((kit / "quiz.config.json").read_text(encoding="utf-8"))
        assert offer_forge.validate_quiz_config(quiz) == [] and quiz["questions"] and quiz["offers"]
        assert (kit / "offers.json").exists() and (kit / "concepts.json").exists()
        idx = (TMP / "reportes" / f"maquina-{slug}.html").read_text(encoding="utf-8")
        for needle in (f'href="memo-{slug}.html"', f'href="funnel-{slug}.html"', f'href="kit-{slug}.html"',
                       'href="ranking-nichos.html"', "Proximas acciones", "validation_scorecard.py evaluate --experiment", "relevance",
                       "sin calibrar"):
            assert needle in idx, needle
        assert (TMP / "reportes" / "ranking-nichos.html").exists()

        conn = intel_db.connect(db)
        try:
            assert conn.execute("SELECT COUNT(*) FROM niche_scores WHERE niche_slug=?", (slug,)).fetchone()[0] >= 1
            assert conn.execute("SELECT COUNT(*) FROM offer_candidates WHERE niche_slug=?", (slug,)).fetchone()[0] >= 1
            assert conn.execute("SELECT COUNT(*) FROM offer_candidates WHERE niche_slug=? AND status='ganadora'", (slug,)).fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM landing_snapshots").fetchone()[0] >= 1
            exp = conn.execute("SELECT * FROM experiments WHERE niche_slug=?", (slug,)).fetchall()
            assert len(exp) == 1 and exp[0]["status"] == "PLANIFICADO" and exp[0]["decision"] is None
            eid = exp[0]["id"]
            assert exp[0]["offer_candidate_id"] == stages["plan"]["data"]["offer_candidate_id"]
        finally:
            conn.close()

        # ------------------------------------------------ status
        assert machine.main(["status", "--niche", slug] + common_args) == 0
        assert machine.main(["status", "--all"] + common_args) == 0

        # ------------------------------------------------ resume: no re-ejecuta etapas ok
        calls = {"funnel": 0, "forge": 0}

        def count_funnel(*a, **k):
            calls["funnel"] += 1
            return orig_spy_niche(*a, **k)

        def count_forge(*a, **k):
            calls["forge"] += 1
            return orig_forge(*a, **k)
        funnel_spy.spy_niche, offer_forge.forge = count_funnel, count_forge
        before = {k: v["finished_at"] for k, v in stages.items() if v["status"] == "ok"}
        assert machine.main(run1 + ["--resume"], hooks={"before:funnel": to_local}) == 0
        assert calls == {"funnel": 0, "forge": 0}, calls
        after = read_state(slug)["stages"]
        assert {k: v["finished_at"] for k, v in after.items() if v["status"] == "ok"} == before  # nada se reescribio
        # --force las re-ejecuta (y plan reutiliza el experimento PLANIFICADO)
        assert machine.main(run1 + ["--resume", "--force", "--stages", "funnel,forge"], hooks={"before:funnel": to_local}) == 0
        assert calls == {"funnel": 1, "forge": 1}, calls
        # forge regenera la ganadora (nuevo offer_candidate): plan reapunta el experimento PLANIFICADO sin metricas (no crea otro)
        assert machine.main(run1 + ["--stages", "plan"]) == 0
        assert machine.main(run1 + ["--stages", "plan"]) == 0
        assert "reutilizado" in read_state(slug)["stages"]["plan"]["summary"]
        funnel_spy.spy_niche, offer_forge.forge = orig_spy_niche, orig_forge

        conn = intel_db.connect(db)
        try:
            eid = conn.execute("SELECT MAX(id) FROM experiments WHERE niche_slug=?", (slug,)).fetchone()[0]
            assert conn.execute("SELECT COUNT(*) FROM experiments WHERE niche_slug=?", (slug,)).fetchone()[0] == 1
            win = conn.execute("SELECT MAX(id) FROM offer_candidates WHERE niche_slug=? AND status='ganadora'", (slug,)).fetchone()[0]
            assert win > 1 and conn.execute("SELECT offer_candidate_id FROM experiments WHERE id=?", (eid,)).fetchone()[0] == win
        finally:
            conn.close()

        # ------------------------------------------------ evaluate: cambia la decision y escribe el scorecard
        good = {"spend_usd": 200, "impressions": 20000, "clicks": 400, "video_3s_plays": 7000, "landing_views": 380,
                "quiz_starts": 200, "quiz_completions": 90, "deposits": 40, "presales": 6, "ltv_usd": 600,
                "margin_pct": 0.8, "interviews": 6}
        (TMP / "metrics.json").write_text(json.dumps(good), encoding="utf-8")
        assert machine.main(["evaluate", "--niche", slug, "--metrics-json", str(TMP / "metrics.json")] + common_args) == 0
        conn = intel_db.connect(db)
        try:
            row = conn.execute("SELECT status, decision FROM experiments WHERE id=?", (eid,)).fetchone()
            assert row["decision"] == "CONSTRUIR" and row["status"] == "CERRADO", dict(row)
        finally:
            conn.close()
        sc = (TMP / "reportes" / f"scorecard-{slug}.html").read_text(encoding="utf-8")
        assert "CONSTRUIR" in sc
        assert f'href="scorecard-{slug}.html"' in (TMP / "reportes" / f"maquina-{slug}.html").read_text(encoding="utf-8")
        # todos los experimentos cerrados: sin --experiment no hay que elegir; con --force se reabre explicitamente
        assert machine.main(["evaluate", "--niche", slug, "--metrics-json", str(TMP / "metrics.json")] + common_args) == 1
        assert machine.main(["evaluate", "--niche", slug, "--experiment", str(eid), "--metrics-json", str(TMP / "metrics.json")] + common_args) == 1
        assert machine.main(["evaluate", "--niche", slug, "--experiment", str(eid), "--force", "--metrics-json", str(TMP / "metrics.json")] + common_args) == 0
        conn = intel_db.connect(db)
        try:
            assert "reopened_at" in conn.execute("SELECT posterior_json FROM experiments WHERE id=?", (eid,)).fetchone()[0]
        finally:
            conn.close()
        assert machine.main(["evaluate", "--niche", "no-existe", "--metrics-json", str(TMP / "metrics.json")] + common_args) == 1

        # ------------------------------------------------ etapa forzada a fallar: no impide score/memo, exit != 0
        def boom(*a, **k):
            raise RuntimeError("fallo simulado de funnel")
        funnel_spy.spy_niche = boom
        rc = machine.main(run1 + ["--force", "--stages", "funnel,score,memo"], hooks={"before:funnel": to_local})
        funnel_spy.spy_niche = orig_spy_niche
        s2 = read_state(slug)["stages"]
        assert rc != 0
        assert s2["funnel"]["status"] == "error" and "fallo simulado" in s2["funnel"]["error"], s2["funnel"]
        assert s2["score"]["status"] == "ok" and s2["memo"]["status"] == "ok"
        assert "fallo simulado" in (TMP / "reportes" / f"maquina-{slug}.html").read_text(encoding="utf-8")
        assert machine.main(["run", "--niche", "x", "--stages", "inexistente"] + common_args) == 2

        # ------------------------------------------------ spy con subprocess simulado devolviendo 2 -> blocked
        seen = []

        def blocked_cli(cmd, timeout_s):
            seen.append(cmd)
            return 2, "BLOCKED"
        machine._run_cli = blocked_cli
        rc = machine.main(["run", "--niche", "Nicho Bloqueado", "--queries", "yoga app", "pilates app", "--provider", "none",
                           "--stages", "spy,ingest,score,memo"] + common_args)
        sb = read_state("nicho-bloqueado")["stages"]
        assert rc == 0 and sb["spy"]["status"] == "blocked" and "bloqueo" in sb["spy"]["summary"], sb["spy"]
        assert len(seen) == 1 and "spy_meta.py" in seen[0][1] and "--no-html" in seen[0]  # no insiste tras el bloqueo
        assert sb["ingest"]["status"] == "skipped" and sb["score"]["status"] == "ok" and sb["memo"]["status"] == "ok"
        assert "Meta bloqueo" in (TMP / "reportes" / "maquina-nicho-bloqueado.html").read_text(encoding="utf-8")

        # ------------------------------------------------ pain + spy simulados (ok) alimentan ingest
        machine.ADS_DATA_DIR, machine.RADAR_DATA_DIR = TMP / "ads-out", TMP / "radar-out"

        def ok_cli(cmd, timeout_s):
            script = Path(cmd[1]).name
            if script == "spy_meta.py":
                out = machine.ADS_DATA_DIR / cmd[cmd.index("--slug") + 1]
                out.mkdir(parents=True, exist_ok=True)
                shutil.copy2(FIX / "ads.json", out / "ads.json")
                shutil.copy2(FIX / "teardowns.json", out / "teardowns.json")  # vecino
            else:
                assert script == "radar.py" and "--subreddits" in cmd
                out = machine.RADAR_DATA_DIR / cmd[cmd.index("--slug") + 1]
                out.mkdir(parents=True, exist_ok=True)
                shutil.copy2(FIX / "radar.json", out / "radar.json")
            return 0, "ok"
        machine._run_cli = ok_cli
        rc = machine.main(["run", "--niche", "Nicho Simulado", "--queries", "yoga app", "--subreddits", "r/yogateachers", "yoga",
                           "--provider", "none", "--stages", "pain,spy,ingest,score"] + common_args)
        ss = read_state("nicho-simulado")["stages"]
        assert rc == 0 and all(ss[k]["status"] == "ok" for k in ("pain", "spy", "ingest", "score")), ss
        counts = ss["ingest"]["data"]["counts"]
        assert counts["ads"] >= 10 and counts["pains"] >= 1 and counts["ad_teardowns"] >= 1, counts
        # resume desde el estado: ingest vuelve a leer las salidas registradas por spy/pain
        assert machine.main(["run", "--niche", "Nicho Simulado", "--provider", "none", "--stages", "ingest", "--force"] + common_args) == 0

        # --fetch-eu-reach / --eu-reach-limit llegan a spy_meta.py; sin ellos no se pasan
        spy_cmds: list[list[str]] = []

        def cap_cli(cmd, timeout_s):
            spy_cmds.append(list(cmd))
            return ok_cli(cmd, timeout_s)
        machine._run_cli = cap_cli
        assert machine.main(["run", "--niche", "Nicho Simulado", "--queries", "yoga app", "--provider", "none", "--stages", "spy",
                             "--force"] + common_args) == 0
        assert "--fetch-eu-reach" not in spy_cmds[-1] and "--eu-reach-limit" not in spy_cmds[-1]
        assert machine.main(["run", "--niche", "Nicho Simulado", "--queries", "yoga app", "--provider", "none", "--stages", "spy",
                             "--force", "--fetch-eu-reach", "--eu-reach-limit", "3"] + common_args) == 0
        assert "--fetch-eu-reach" in spy_cmds[-1] and spy_cmds[-1][spy_cmds[-1].index("--eu-reach-limit") + 1] == "3", spy_cmds[-1]
        machine._run_cli = ok_cli
        # proxima accion: pais UE + data_quality mayormente missing -> sugerir --fetch-eu-reach
        with closing(intel_db.connect(db)) as cv:
            cv.execute("UPDATE ads SET data_quality='missing' WHERE niche_slug='nicho-simulado'")
            cv.execute("UPDATE niches SET country='ES' WHERE slug='nicho-simulado'")
            cv.commit()
        assert machine.main(["run", "--niche", "Nicho Simulado", "--provider", "none", "--stages", "score"] + common_args) == 0
        assert "--fetch-eu-reach" in (TMP / "reportes" / "maquina-nicho-simulado.html").read_text(encoding="utf-8")
        with closing(intel_db.connect(db)) as cv:
            cv.execute("UPDATE niches SET country='US' WHERE slug='nicho-simulado'")
            cv.commit()
        machine.main(["run", "--niche", "Nicho Simulado", "--provider", "none", "--stages", "score"] + common_args)
        assert "re-ejecutar spy con --fetch-eu-reach" not in (TMP / "reportes" / "maquina-nicho-simulado.html").read_text(encoding="utf-8")

        # ------------------------------------------------ spy parcial: se conservan las salidas de las consultas que terminaron
        def partial_cli(cmd, timeout_s):
            q = cmd[cmd.index("--query") + 1]
            if q == "bad":
                return 1, "boom"
            out = machine.ADS_DATA_DIR / cmd[cmd.index("--slug") + 1]
            out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(FIX / "ads.json", out / "ads.json")
            return 0, "ok"
        machine._run_cli = partial_cli
        rc = machine.main(["run", "--niche", "Nicho Parcial", "--queries", "good", "bad", "--provider", "none",
                           "--stages", "spy,ingest"] + common_args)
        sp = read_state("nicho-parcial")["stages"]
        assert rc == 0, sp  # partial no cuenta como error
        assert sp["spy"]["status"] == "partial" and len(sp["spy"]["data"]["outputs"]) == 1 and sp["spy"]["data"]["failed_queries"], sp["spy"]
        assert sp["ingest"]["status"] == "ok" and sp["ingest"]["data"]["counts"]["ads"] >= 10, sp["ingest"]
        assert "Spy parcial" in (TMP / "reportes" / "maquina-nicho-parcial.html").read_text(encoding="utf-8")
        assert "partial" in (TMP / "reportes" / "maquina-nicho-parcial.html").read_text(encoding="utf-8")
        machine._run_cli = lambda cmd, t: (1, "boom")  # todas fallan -> error
        assert machine.main(["run", "--niche", "Nicho Parcial 2", "--queries", "bad", "--provider", "none", "--stages", "spy"] + common_args) == 1
        machine._run_cli = lambda cmd, t: (_ for _ in ()).throw(AssertionError(f"subprocess inesperado: {cmd}"))

        # ------------------------------------------------ forge ok=False -> blocked; plan exige ganadora Y evidence_ok=1
        forge_args: list[dict] = []
        fake_forge_res = {"ok": False, "winner": {"name": "W", "db_id": 99}, "concepts": 1, "kit_dir": "k", "report": "r",
                          "offline": True, "provider": "none", "status_counts": {"ganadora": 1},
                          "notes": ["la ganadora no tiene citas verificables"]}

        def fake_forge(conn, slug_, product, cfg, **kw):
            forge_args.append(kw)
            return dict(fake_forge_res)
        offer_forge.forge = fake_forge
        mrun = ["run", "--niche", "Nicho Forge", "--ads-json", str(FIX / "ads.json"), "--provider", "none", "--product", "p",
                "--margin", "70"] + common_args
        rc = machine.main(mrun + ["--stages", "ingest,forge,plan"])
        sf = read_state("nicho-forge")["stages"]
        assert rc == 0 and sf["forge"]["status"] == "blocked" and "citas verificables" in sf["forge"]["summary"], sf["forge"]
        assert sf["plan"]["status"] == "skipped" and "blocked" in sf["plan"]["summary"], sf["plan"]
        assert abs(forge_args[0]["margin"] - 0.7) < 1e-9, forge_args  # --margin 70 normalizado a fraccion
        assert "Forge bloqueado" in (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        assert read_state("nicho-forge")["margin_warning"] and "70" in read_state("nicho-forge")["margin_warning"]
        assert "Aviso de margen" in (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        assert machine.main(["run", "--niche", "Nicho Forge", "--margin", "150", "--stages", "score"] + common_args) == 2
        # revision v2: --urgency-type/--urgency-basis y --approved-claims llegan a forge; invalidos -> exit 2 sin correr etapas
        assert "urgency" in forge_args[0] and forge_args[0]["urgency"] is None and forge_args[0]["approved_claims"] is None, forge_args[0]
        n_calls = len(forge_args)
        ap_file = TMP / "approved.json"
        ap_file.write_text(json.dumps([{"text": "Más de 200 estudios ya confían en nosotros", "source": "CRM 2026-12"}]), encoding="utf-8")
        assert machine.main(mrun + ["--stages", "forge", "--urgency-type", "capacity", "--urgency-basis", "cupo real de 10 personas",
                                    "--approved-claims", str(ap_file), "--force"]) == 0
        assert forge_args[n_calls]["urgency"] == {"type": "capacity", "real_basis": "cupo real de 10 personas"}, forge_args[n_calls]
        assert forge_args[n_calls]["approved_claims"] == [{"text": "Más de 200 estudios ya confían en nosotros", "source": "CRM 2026-12"}]
        noy = TMP / "approved_nosource.json"
        noy.write_text(json.dumps([{"text": "algo"}]), encoding="utf-8")
        for bad in (["--urgency-type", "capacity"], ["--urgency-basis", "algo"], ["--urgency-type", "inventada", "--urgency-basis", "x"],
                    ["--urgency-type", "deadline", "--urgency-basis", "  "], ["--approved-claims", str(noy)],
                    ["--approved-claims", str(TMP / "no_existe.json")]):
            assert machine.main(mrun + ["--stages", "forge"] + bad) == 2, bad
        assert len(forge_args) == n_calls + 1
        # forge ok pero la ganadora de la DB no tiene evidencia -> plan skipped (con status viejo 'ganadora' y con el nuevo)
        fake_forge_res["ok"] = True
        cn = intel_db.connect(db)
        try:
            for st_ in ("ganadora", "ganadora_sin_evidencia"):
                cn.execute("DELETE FROM offer_candidates WHERE niche_slug='nicho-forge'")
                cn.execute("INSERT INTO offer_candidates(niche_slug, created_at, rank, offer_json, evidence_ok, status) "
                           "VALUES('nicho-forge','t',1,'{}',0,?)", (st_,))
                cn.commit()
                machine.main(mrun + ["--stages", "forge,plan"])
                sf = read_state("nicho-forge")["stages"]
                assert sf["forge"]["status"] == "ok" and sf["plan"]["status"] == "skipped" and "evidence_ok" in sf["plan"]["summary"], sf["plan"]
                assert cn.execute("SELECT COUNT(*) FROM experiments WHERE niche_slug='nicho-forge'").fetchone()[0] == 0
            cn.execute("DELETE FROM offer_candidates WHERE niche_slug='nicho-forge'")
            cn.execute("INSERT INTO offer_candidates(niche_slug, created_at, rank, offer_json, evidence_ok, status) "
                       "VALUES('nicho-forge','t',1,'{}',1,'ganadora')")
            cn.commit()
        finally:
            cn.close()
        machine.main(mrun + ["--stages", "forge,plan"])
        assert read_state("nicho-forge")["stages"]["plan"]["status"] == "ok"

        # ------------------------------------------------ revision 2026-12-14: veredicto, CTA, reapuntado, close-rate
        def set_verdict(verdict, reason, **flags):
            with closing(intel_db.connect(db)) as cv:
                cv.execute("INSERT INTO niche_scores(niche_slug, scored_at, total, verdict, components_json, gates_json, config_json) "
                           "VALUES('nicho-forge','t',22.5,?,'{}','{}',?)",
                           (verdict, json.dumps({"verdict_reason": reason, **flags})))
                cv.commit()

        def n_exp():
            with closing(intel_db.connect(db)) as cv:
                return cv.execute("SELECT COUNT(*) FROM experiments WHERE niche_slug='nicho-forge'").fetchone()[0]
        mrun2 = [x for x in mrun if x != "--stages"]
        # DESCARTAR: forge y plan skipped con motivo, sin llamar a forge ni crear experimento
        set_verdict("DESCARTAR", "score 22.5 < 35 con anuncios ingestados")
        calls_before, exp_before = len(forge_args), n_exp()
        assert machine.main(mrun + ["--stages", "forge,plan", "--force"]) == 0
        sv = read_state("nicho-forge")["stages"]
        assert sv["forge"]["status"] == "skipped" and sv["plan"]["status"] == "skipped", sv
        assert "DESCARTAR" in sv["forge"]["summary"] and "score 22.5" in sv["forge"]["summary"] and "--ignore-verdict" in sv["forge"]["summary"]
        assert "DESCARTAR" in sv["plan"]["summary"] and len(forge_args) == calls_before and n_exp() == exp_before
        assert "omitido por veredicto DESCARTAR" in (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        # --ignore-verdict fuerza, con advertencia
        assert machine.main(mrun + ["--stages", "forge,plan", "--ignore-verdict"]) == 0
        sv = read_state("nicho-forge")["stages"]
        assert sv["forge"]["status"] == "ok" and sv["plan"]["status"] == "ok" and len(forge_args) == calls_before + 1
        assert "ADVERTENCIA" in sv["forge"]["summary"] and "ignorado" in sv["forge"]["summary"], sv["forge"]["summary"]
        # INVESTIGAR (datos insuficientes + bloqueado por confianza): corre con advertencia visible y motivo
        set_verdict("INVESTIGAR", "faltan datos de dolor", insufficient_data=True, blocked_by_confidence=True)
        assert machine.main(mrun + ["--stages", "forge,plan"]) == 0
        sv = read_state("nicho-forge")["stages"]
        assert sv["forge"]["status"] == "ok" and sv["plan"]["status"] == "ok"
        for stg in ("forge", "plan"):
            assert "ADVERTENCIA" in sv[stg]["summary"] and "faltan datos de dolor" in sv[stg]["summary"], sv[stg]["summary"]
            assert "datos insuficientes" in sv[stg]["data"]["verdict_warning"] and "bloqueado por confianza" in sv[stg]["data"]["verdict_warning"]
        idx_w = (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        assert "Advertencia (forge)" in idx_w and "faltan datos de dolor" in idx_w
        with closing(intel_db.connect(db)) as cv:
            hyp = cv.execute("SELECT hypothesis FROM experiments WHERE niche_slug='nicho-forge' ORDER BY id DESC LIMIT 1").fetchone()[0]
        assert "ADVERTENCIA" in hyp and "faltan datos de dolor" in hyp, hyp
        # ATACAR: sin advertencia
        set_verdict("ATACAR", "ok")
        machine.main(mrun + ["--stages", "forge,plan"])
        assert "ADVERTENCIA" not in read_state("nicho-forge")["stages"]["forge"]["summary"]
        # CTA de marcador: kit no publicable pero forge/plan siguen ok; --cta-url se propaga
        fake_forge_res.update({"publishable": False, "publish_blockers": ["ctaUrl es un marcador: definir --cta-url con la URL real"]})
        assert machine.main(mrun + ["--stages", "forge,plan", "--cta-url", "https://pago.miestudio.es/c"]) == 0
        sv = read_state("nicho-forge")["stages"]
        assert forge_args[-1]["cta_url"] == "https://pago.miestudio.es/c"
        assert sv["forge"]["status"] == "ok" and sv["plan"]["status"] == "ok" and "NO publicable" in sv["forge"]["summary"], sv["forge"]
        assert "--cta-url" in sv["forge"]["summary"] and sv["forge"]["data"]["publishable"] is False
        assert "--cta-url" in (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        fake_forge_res.pop("publishable"); fake_forge_res.pop("publish_blockers")
        # (6) reapuntado de un PLANIFICADO: hypothesis/variable/control acompanan a la oferta y queda rastro
        with closing(intel_db.connect(db)) as cv:
            old = cv.execute("SELECT id, offer_candidate_id FROM experiments WHERE niche_slug='nicho-forge' AND status='PLANIFICADO' "
                             "ORDER BY id DESC LIMIT 1").fetchone()
            cv.execute("UPDATE experiments SET hypothesis='hipotesis de la OFERTA_VIEJA', variable='precio OFERTA_VIEJA', control='ctl OFERTA_VIEJA' WHERE id=?", (old["id"],))
            crit_old = cv.execute("SELECT kill_criteria_json FROM experiments WHERE id=?", (old["id"],)).fetchone()[0]
            cv.execute("DELETE FROM offer_candidates WHERE niche_slug='nicho-forge'")
            cv.execute("INSERT INTO offer_candidates(niche_slug, created_at, rank, offer_json, evidence_ok, status) "
                       "VALUES('nicho-forge','t',1,?,1,'ganadora')", (json.dumps({"name": "Oferta Nueva Pro"}),))
            cv.commit()
        n_before = n_exp()
        assert machine.main(mrun + ["--stages", "plan"]) == 0
        with closing(intel_db.connect(db)) as cv:
            ex = cv.execute("SELECT * FROM experiments WHERE id=?", (old["id"],)).fetchone()
        assert n_exp() == n_before and ex["offer_candidate_id"] != old["offer_candidate_id"]
        assert "Oferta Nueva Pro" in ex["hypothesis"] and "OFERTA_VIEJA" not in ex["hypothesis"], ex["hypothesis"]
        assert "OFERTA_VIEJA" not in (ex["variable"] or "") and ex["control"] is None
        assert ex["kill_criteria_json"] == crit_old and not ex["metrics_json"]
        rt = json.loads(ex["posterior_json"])["retargets"]
        assert len(rt) == 1 and rt[0]["from_offer_candidate_id"] == old["offer_candidate_id"] and rt[0]["to_offer_candidate_id"] == ex["offer_candidate_id"] and rt[0]["at"], rt
        # (7) --close-rate=20 -> 0.2 con aviso; fuera de rango -> exit 2
        assert machine.main(mrun + ["--stages", "forge", "--close-rate", "20"]) == 0
        assert abs(forge_args[-1]["close_rate"] - 0.2) < 1e-9 and "close_rate" in read_state("nicho-forge")["close_rate_warning"]
        assert machine.main(mrun + ["--stages", "forge", "--close-rate", "0.3"]) == 0 and abs(forge_args[-1]["close_rate"] - 0.3) < 1e-9
        assert machine.main(mrun + ["--stages", "forge", "--close-rate", "150"]) == 2
        assert machine.main(mrun + ["--stages", "forge", "--close-rate", "0"]) == 2
        del mrun2
        offer_forge.forge = orig_forge

        # ------------------------------------------------ funnel: el estado guarda items saltados/errores/destinos y el indice los muestra
        def fake_spy_niche(conn, slug_, cfg, **kw):
            return {"fetched": 1, "unchanged": 0, "skipped": {"robots": 1}, "errors": 1, "offers": 0, "changes": 0,
                    "skipped_items": [{"url": "http://x.example/robots", "reason": "robots"}],
                    "error_items": [{"url": "http://x.example/err", "error": "HTTP 500"}],
                    "destinations": {"web": 3, "whatsapp": 1}}
        orig_report = funnel_spy.write_funnel_report
        funnel_spy.spy_niche = fake_spy_niche
        funnel_spy.write_funnel_report = lambda conn, slug_, summ, rdir: Path(rdir) / "funnel-fake.html"
        assert machine.main(["run", "--niche", "Nicho Forge", "--stages", "funnel"] + common_args) == 0
        fdata = read_state("nicho-forge")["stages"]["funnel"]["data"]
        funnel_spy.spy_niche, funnel_spy.write_funnel_report = orig_spy_niche, orig_report
        assert fdata["skipped_items"][0]["reason"] == "robots" and fdata["error_items"] and fdata["destinations"]["web"] == 3, fdata
        idx2 = (TMP / "reportes" / "maquina-nicho-forge.html").read_text(encoding="utf-8")
        assert "Landings saltadas" in idx2 and "robots" in idx2 and "Landings con error" in idx2 and "whatsapp: 1" in idx2

        # ------------------------------------------------ relevance: sin el modulo la etapa queda skipped; --from-stage la incluye
        sys.modules["relevance"] = None  # import falla
        assert machine.main(["run", "--niche", "Nicho Forge", "--stages", "relevance"] + common_args) == 0
        assert read_state("nicho-forge")["stages"]["relevance"]["status"] == "skipped"
        assert "relevance" in read_state("nicho-forge")["stages"]["relevance"]["summary"]
        sys.modules["relevance"] = fake_rel
        n_calls = len(rel_calls)
        machine.main(["run", "--niche", "Nicho Forge", "--stages", "relevance", "--provider", "none", "--queries", "q1"] + common_args)
        sel = machine._select_stages(machine.build_parser().parse_args(["run", "--niche", "x", "--from-stage", "relevance"]))
        assert sel == ["relevance", "funnel", "score", "memo", "forge", "plan"], sel
        assert rel_calls[n_calls]["queries"] == ["q1"] and rel_calls[n_calls]["provider"] == "none"

        # ------------------------------------------------ perfil infoproducto (despacho a modulos por import perezoso)
        new_mods = {n: m for n, m in machine.info_stages.STAGE_MODULES.items()}
        saved_mods = {m: sys.modules.get(m, "__absent__") for m in new_mods.values()}

        def set_missing():  # None en sys.modules -> ModuleNotFoundError con name == modulo
            for m in new_mods.values():
                sys.modules[m] = None
        iargs = ["run", "--niche", "Info Nicho", "--profile", "infoproducto", "--provider", "none"] + common_args
        islug = "info-nicho"
        try:
            set_missing()
            assert machine.main(iargs) == 0
            ist = read_state(islug)
            assert list(ist["stages"]) == machine.info_stages.INFO_STAGES and ist["profile"] == "infoproducto", list(ist["stages"])
            for n, m in new_mods.items():
                assert ist["stages"][n]["status"] == "skipped" and f"módulo {m} no disponible" in ist["stages"][n]["summary"], ist["stages"][n]
            with closing(intel_db.connect(db)) as cv:
                assert cv.execute("SELECT business_profile FROM niches WHERE slug=?", (islug,)).fetchone()[0] == "infoproducto"
            iidx = (TMP / "reportes" / f"maquina-{islug}.html").read_text(encoding="utf-8")
            assert "plan_test" in iidx and "board" in iidx and "forge" not in iidx.split("Etapas")[1].split("Reportes del nicho")[0]
            # status usa las etapas del perfil
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                assert machine.main(["status", "--niche", islug] + common_args) == 0
            assert "plan_test" in buf.getvalue() and "memo" not in buf.getvalue().split("{")[0]
            # --stages detect: solo con el perfil infoproducto; --info-config invalido -> 2
            assert machine.main(["run", "--niche", "Info Nicho", "--stages", "detect", "--provider", "none"] + common_args) == 2
            assert machine.main(iargs + ["--stages", "detect", "--force"]) == 0
            assert machine.main(iargs + ["--stages", "score"]) == 2  # score no esta en el perfil
            assert machine.main(iargs + ["--info-config", str(TMP / "no-existe.json")]) == 2
            assert machine.main(iargs + ["--from-stage", "estimate", "--force"]) == 0
            assert [k for k, v in read_state(islug)["stages"].items() if v.get("summary", "").startswith("módulo")][0] == "detect"

            # etapas falsas: ctx con info_cfg y flags; ok deja seguir, blocked detiene las siguientes
            seen_ctx: list = []
            behaviour = {"estimate": "blocked"}

            def fake_module(stage):
                mod = types.ModuleType(new_mods[stage])

                def run_stage(ctx):
                    seen_ctx.append((stage, ctx))
                    st_ = behaviour.get(stage, "ok")
                    return {"status": st_, "summary": f"{stage} {st_}", "data": {"awaiting_approvals": [1]} if st_ == "blocked" else {"k": 1}}
                mod.run_stage = run_stage
                return mod
            sys.modules[new_mods["detect"]] = fake_module("detect")
            sys.modules[new_mods["estimate"]] = fake_module("estimate")
            sys.modules[new_mods["transfer"]] = fake_module("transfer")
            rc = machine.main(iargs + ["--stages", "detect,estimate,transfer,create", "--force", "--dest-country", "MX", "AR",
                                       "--target-industry", "yoga", "--live-meta"])
            ss_ = read_state(islug)["stages"]
            assert rc == 0 and ss_["detect"]["status"] == "ok" and ss_["detect"]["data"] == {"k": 1}
            assert ss_["estimate"]["status"] == "blocked" and ss_["estimate"]["data"]["awaiting_approvals"] == [1]
            assert ss_["transfer"]["status"] == "skipped" and "estimate" in ss_["transfer"]["summary"], ss_["transfer"]
            assert ss_["create"]["status"] == "skipped" and "estimate" in ss_["create"]["summary"]
            assert [s for s, _ in seen_ctx] == ["detect", "estimate"], seen_ctx  # transfer no corrio
            c0 = seen_ctx[0][1]
            assert isinstance(c0, machine.Ctx) and c0.info_cfg.get("audit") and c0.args.dest_country == ["MX", "AR"]
            assert c0.args.target_industry == "yoga" and c0.args.live_meta is True and c0.slug == islug
            # tras "aprobar": --resume vuelve a correr solo lo no ok y las siguientes avanzan
            behaviour["estimate"] = "ok"
            seen_ctx.clear()
            assert machine.main(iargs + ["--stages", "detect,estimate,transfer,create", "--resume"]) == 0
            ss_ = read_state(islug)["stages"]
            assert [s for s, _ in seen_ctx] == ["estimate", "transfer"], seen_ctx  # detect ya ok; create sin modulo
            assert ss_["estimate"]["status"] == "ok" and ss_["transfer"]["status"] == "ok" and ss_["create"]["status"] == "skipped"
            assert "no disponible" in ss_["create"]["summary"]
            # una excepcion de la etapa es error (exit 1) y no detiene las siguientes
            sys.modules[new_mods["detect"]].run_stage = lambda ctx: (_ for _ in ()).throw(RuntimeError("boom"))
            assert machine.main(iargs + ["--stages", "detect,estimate", "--force"]) == 1
            assert read_state(islug)["stages"]["detect"]["status"] == "error" and read_state(islug)["stages"]["estimate"]["status"] == "ok"
        finally:
            for m, v in saved_mods.items():
                if v == "__absent__":
                    sys.modules.pop(m, None)
                else:
                    sys.modules[m] = v
        # b2b sigue igual: sin flags de perfil, mismas etapas, sin 'profile' en el estado y etapas de infoproducto invalidas
        assert machine.STAGES == ["pain", "spy", "ingest", "relevance", "funnel", "score", "memo", "forge", "plan"]
        assert machine.main(["run", "--niche", "Nicho Forge", "--stages", "score", "--provider", "none"] + common_args) == 0
        assert "profile" not in read_state("nicho-forge")
        for bad_stage in ("detect", "board"):
            assert machine.main(["run", "--niche", "Nicho Forge", "--stages", bad_stage] + common_args) == 2
        with closing(intel_db.connect(db)) as cv:
            assert cv.execute("SELECT business_profile FROM niches WHERE slug='nicho-forge'").fetchone()[0] == "b2b"

        # forge: caida a plantilla tras fallo de IA -> etapa partial con el motivo (no aplica a --provider none)
        fb_state = {"used": True}

        def fb_forge(conn, slug_, product, cfg, **kw):
            return {**fake_forge_res, "ok": True, "concepts": 1, "winner": {"name": "W", "db_id": 99}, "offline": True, "provider": "offline-template",
                    "kit_dir": "k", "report": "r", "status_counts": {}, "notes": [], "fallback_used": fb_state["used"],
                    "fallback_reason": "Generacion IA fallida (timeout): se usa la oferta-plantilla offline." if fb_state["used"] else None}
        offer_forge.forge = fb_forge
        set_verdict("ATACAR", "ok")
        assert machine.main(mrun + ["--stages", "forge,plan", "--force"]) == 0
        sfb = read_state("nicho-forge")["stages"]
        assert sfb["forge"]["status"] == "partial" and "timeout" in sfb["forge"]["summary"] and sfb["forge"]["data"]["fallback_used"], sfb["forge"]
        assert sfb["plan"]["status"] == "ok", sfb["plan"]  # la oferta de plantilla sigue siendo valida para planificar
        fb_state["used"] = False
        assert machine.main(mrun + ["--stages", "forge", "--force"]) == 0
        assert read_state("nicho-forge")["stages"]["forge"]["status"] == "ok"
        offer_forge.forge = orig_forge

        # ------------------------------------------------ _save_state: temporal unico y reintento ante PermissionError
        sdir = TMP / "state-test"
        real_replace, fails = os.replace, {"n": 2}

        def flaky_replace(src, dst):
            if fails["n"] > 0:
                fails["n"] -= 1
                raise PermissionError("bloqueado")
            return real_replace(src, dst)
        os.replace = flaky_replace
        try:
            machine._save_state(sdir, {"slug": "x", "stages": {}})
        finally:
            os.replace = real_replace
        assert fails["n"] == 0 and json.loads((sdir / "run_state.json").read_text(encoding="utf-8"))["slug"] == "x"
        assert not list(sdir.glob("*.tmp"))
        os.replace = lambda s_, d_: (_ for _ in ()).throw(PermissionError("siempre"))
        try:
            machine._save_state(sdir, {"slug": "y", "stages": {}})
            raise AssertionError("debio relanzar tras agotar reintentos")
        except PermissionError:
            pass
        finally:
            os.replace = real_replace
        assert not list(sdir.glob("*.tmp")) and json.loads((sdir / "run_state.json").read_text(encoding="utf-8"))["slug"] == "x"

        print("test_machine OK")
    finally:
        ai.run_json, ai.run_text = orig_run_json, orig_run_text
        machine._run_cli, funnel_spy.spy_niche, offer_forge.forge = orig_cli, orig_spy_niche, orig_forge
        machine.ADS_DATA_DIR, machine.RADAR_DATA_DIR = orig_dirs
        if orig_rel is None:
            sys.modules.pop("relevance", None)
        else:
            sys.modules["relevance"] = orig_rel
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(TMP, ignore_errors=True)
    assert not TMP.exists(), "el directorio temporal debe borrarse"


if __name__ == "__main__":
    main()
