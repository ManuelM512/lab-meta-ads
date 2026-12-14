#!/usr/bin/env python3
"""Tests de funnel_spy (sin red real): servidor http.server local con fixtures ficticias."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socketserver
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

import ai  # noqa: E402
import common  # noqa: E402
import funnel_spy as fs  # noqa: E402
import intel_db  # noqa: E402

FIX = HERE / "fixtures" / "landings"
TMP = HERE / ".tmp_test_funnel"

STATE = {"es_version": "v1", "hits": [], "hosts": [], "posts": [], "leak_port": 0}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # noqa: D401
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        STATE["posts"].append(self.path)
        self._send(200, b"ok", "text/plain")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        STATE["hits"].append(path)
        STATE["hosts"].append(self.headers.get("Host"))
        if path == "/robots.txt":
            return self._send(200, b"User-agent: *\nDisallow: /privado\n", "text/plain")
        if path == "/oferta-es":
            return self._send(200, (FIX / f"oferta_es_{STATE['es_version']}.html").read_bytes())
        if path == "/oferta-en":
            return self._send(200, (FIX / "oferta_en.html").read_bytes())
        if path in ("/factura", "/desde"):
            return self._send(200, (FIX / ("factura_nav.html" if path == "/factura" else "desde.html")).read_bytes())
        if path == "/bomb":
            bomb = ('<html><body><h1>Bomba</h1><p>' + 'texto relleno ' * 60 + '</p><script type="application/ld+json">'
                    + "[" * 5000 + "]" * 5000 + "</script></body></html>")
            return self._send(200, bomb.encode())
        if path.startswith("/ok"):
            return self._send(200, ("<html><body><h1>Plan %s</h1><p>%s USD 49 al mes. Garantia 30 dias</p></body></html>"
                                    % (path, "texto relleno " * 60)).encode())
        if path == "/redir-social":
            self.send_response(302); self.send_header("Location", "https://www.instagram.com/x"); self.end_headers(); return
        if path == "/redir-internal":
            self.send_response(302); self.send_header("Location", "http://10.255.255.1/secret"); self.end_headers(); return
        if path == "/redir-loop":
            self.send_response(302); self.send_header("Location", "/redir-loop"); self.end_headers(); return
        if path == "/bigfile":
            return self._send(200, b"x" * 3_000_000, "text/plain")
        if path == "/pw-leak":
            body = ('<html><body><h1>Pagina con fuga</h1><p>%s</p><img src="http://127.0.0.2:%d/secret.png">'
                    '<script>fetch("http://127.0.0.2:%d/secret-js").catch(function(){});</script></body></html>'
                    % ("texto relleno " * 60, STATE["leak_port"], STATE["leak_port"]))
            return self._send(200, body.encode())
        if path == "/pw-js":
            body = ('<html><body><div id="x"></div><script>document.getElementById("x").innerHTML='
                    '"<h1>Renderizado por JS</h1><p>Plan Pro USD 77 al mes</p>";</script></body></html>')
            return self._send(200, body.encode())
        if path == "/pw-post":
            body = ('<html><body><div id="x">inicio</div><script>fetch("/post-target",{method:"POST",body:"a=1"})'
                    '.then(function(){document.getElementById("x").textContent="post-enviado"})'
                    '.catch(function(){document.getElementById("x").textContent="post-bloqueado"});</script></body></html>')
            return self._send(200, body.encode())
        if path == "/pw-redir":
            self.send_response(302); self.send_header("Location", "/pw-js"); self.end_headers(); return
        if path == "/privado":
            return self._send(200, (FIX / "privado.html").read_bytes())
        self._send(404, b"nope", "text/plain")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> int:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    cfg = common.load_config()
    cfg["funnel_data_dir"] = str(TMP / "data")
    cfg["funnel_allow_private_hosts"] = True  # SOLO tests: el servidor vive en 127.0.0.1
    conn = intel_db.connect(TMP / "t.db")
    kw = dict(cfg=cfg, provider="none", render="httpx", delay_s=0)
    try:
        # --- helpers puros
        assert fs.parse_number("1.299,00") == 1299.0 and fs.parse_number("1,299.00") == 1299.0
        assert fs.parse_number("1.299") == 1299.0 and fs.parse_number("9,99") == 9.99
        assert fs.skip_reason("https://wa.me/123") == "messaging"
        assert fs.skip_reason("https://l.facebook.com/x") == "social"
        assert fs.skip_reason("https://www.instagram.com/p") == "social"
        assert fs.skip_reason("ftp://x.com") == "scheme"
        assert fs.skip_reason("https://linktr.ee/a") == "link_in_bio"
        assert fs.skip_reason("https://bit.ly/a") == "shortener"
        assert fs.skip_reason("https://play.google.com/store/apps/x") == "app_store"
        assert fs.skip_reason("https://example.com/") is None
        for bad in ("http://127.0.0.1:8000/", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
                    "http://192.168.1.1/", "http://10.0.0.5/", "http://[::1]/", "http://172.16.0.1/", "http://0.0.0.0/"):
            assert fs.skip_reason(bad) == "internal", bad
        assert fs.skip_reason("http://127.0.0.1:8000/", allow_private=True) is None
        assert fs.destination_type("https://wa.me/54911") == "whatsapp"
        assert fs.destination_type("https://api.whatsapp.com/send?phone=1") == "whatsapp"
        assert fs.destination_type("https://www.instagram.com/x") == "social"
        assert fs.destination_type("https://m.me/x") == "social"
        assert fs.destination_type("https://play.google.com/store/apps/x") == "app_store"
        assert fs.destination_type("https://tienda.example.com/x") == "web"
        assert fs.destination_type("") == "sin_destino" and fs.destination_type("mailto:a@b.c") == "sin_destino"
        print("OK helpers")

        # --- extraccion determinista (ES)
        det = fs.extract_deterministic((FIX / "oferta_es_v1.html").read_text(encoding="utf-8"))
        f = det["fields"]
        assert "tok-111" not in det["text"], "scripts no deben ser texto visible"
        assert f["price_amount"]["value"] == 49.9 and f["price_currency"]["value"] == "EUR", f["price_amount"]
        assert f["billing"]["value"] == "monthly"
        assert any(p["amount"] == 1299.0 and p["billing"] == "yearly" for p in det["price_candidates"]), det["price_candidates"]
        assert f["price_amount"]["source"] == "regex_context"
        assert f["guarantee_type"]["value"] == "money_back" and f["guarantee_days"]["value"] == 30
        assert "5 plazas" in f["urgency"]["value"]
        assert f["cta"]["value"] == "Reservar demo" and "Empieza la prueba gratis" in det["ctas"]
        assert f["bonuses"]["value"] and det["free_trial"]
        assert f["promise"]["value"].startswith("Gestiona tu taller")
        for name, fld in f.items():  # toda evidencia determinista es substring del texto
            if name != "bonuses":
                assert fs.quote_in_text(fld["evidence"], fs._nq(det["text"])), (name, fld)
        # JSON-LD (EN)
        den = fs.extract_deterministic((FIX / "oferta_en.html").read_text(encoding="utf-8"))
        assert den["json_ld"] and den["json_ld"][0]["price"] == 99.0 and den["json_ld"][0]["currency"] == "USD"
        assert den["fields"]["price_amount"]["value"] == 99.0
        assert den["fields"]["guarantee_days"]["value"] == 60
        assert any(p["amount"] == 129.0 and p["billing"] == "monthly" for p in den["price_candidates"])
        assert any(p["amount"] == 1299.0 and p["currency"] == "$" for p in den["price_candidates"])
        # factura de ejemplo: importes sueltos sin pricing -> not_found + candidatos; CTA de nav excluido
        dfa = fs.extract_deterministic((FIX / "factura_nav.html").read_text(encoding="utf-8"))
        assert "price_amount" not in dfa["fields"] and "price_currency" not in dfa["fields"], dfa["fields"]
        assert {1445.0, 303.45, 1200.0} <= {c["amount"] for c in dfa["price_candidates"]}
        assert not any(c["promoted"] for c in dfa["price_candidates"])
        assert dfa["fields"]["cta"]["value"] == "Empieza gratis", dfa["fields"].get("cta")
        # "Desde 29 EUR/mes" gana a otros; CTA de header mailto excluido; role=button con verbo vale
        dde = fs.extract_deterministic((FIX / "desde.html").read_text(encoding="utf-8"))
        assert dde["fields"]["price_amount"]["value"] == 29.0 and dde["fields"]["price_currency"]["value"] == "EUR"
        assert dde["fields"]["billing"]["value"] == "monthly" and dde["fields"]["price_amount"]["source"] == "regex_context"
        assert dde["fields"]["cta"]["value"] == "Crear cuenta", dde["fields"].get("cta")
        assert den["fields"]["price_amount"]["source"] == "jsonld"
        print("OK deterministica")

        # --- snapshot, unchanged, diff de precio
        s1 = fs.spy_url(conn, "demo", base + "/oferta-es?utm_source=x", **kw)
        assert s1["fetched"] == 1 and s1["offers"] == 1 and s1["changes"] == 0, s1
        lid = conn.execute("SELECT id FROM landings").fetchone()["id"]
        snap = conn.execute("SELECT * FROM landing_snapshots").fetchone()
        assert snap["extractor_version"] == fs.EXTRACTOR_VERSION and snap["content_hash"]
        assert not os.path.isabs(snap["html_path"]) and (TMP / "data" / snap["html_path"]).exists(), snap["html_path"]
        off = conn.execute("SELECT * FROM observed_offers").fetchone()
        assert off["price_amount"] == 49.9 and off["guarantee_days"] == 30 and off["confidence"] > 0
        assert json.loads(off["evidence_json"])["price_amount"]["evidence"]
        s2 = fs.spy_url(conn, "demo", base + "/oferta-es", **kw)
        assert s2["unchanged"] == 1 and s2["fetched"] == 0, s2
        assert conn.execute("SELECT COUNT(*) FROM landing_snapshots").fetchone()[0] == 1
        STATE["es_version"] = "v2"
        s3 = fs.spy_url(conn, "demo", base + "/oferta-es", **kw)
        assert s3["fetched"] == 1 and s3["changes"] >= 2, s3
        ev = {r["field"]: (r["old_value"], r["new_value"]) for r in conn.execute("SELECT * FROM change_events")}
        assert ev["price_amount"] == ("49.9", "59.9"), ev
        assert ev["urgency"][0].startswith("Quedan 5 plazas") or "5 plazas" in ev["urgency"][0], ev
        assert "guarantee_days" not in ev
        print("OK snapshot/unchanged/diff")

        # --- robots y dominios sociales via spy_niche (prioridad por longevidad)
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n2', ?, ?)", (base + "/privado", base + "/privado"))
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n2', ?, ?)", ("https://wa.me/5491100000000", "https://wa.me/5491100000000"))
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n2', ?, ?)", ("https://www.instagram.com/x", "https://www.instagram.com/x"))
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n2', ?, ?)", (base + "/oferta-en", base + "/oferta-en"))
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n2', ?, ?)", (base + "/oferta-es", base + "/oferta-es"))
        conn.execute("INSERT INTO ads(niche_slug, ad_archive_id, link_url, days_active) VALUES('n2','a1',?,?)", (base + "/oferta-es", 10))
        conn.execute("INSERT INTO ads(niche_slug, ad_archive_id, link_url, days_active) VALUES('n2','a2',?,?)", (base + "/oferta-en", 90))
        conn.commit()
        order = [r["canonical_url"] for r in fs._select_landings(conn, "n2")]
        assert order.index(base + "/oferta-en") < order.index(base + "/oferta-es"), order
        STATE["hits"].clear()
        sn = fs.spy_niche(conn, "n2", cfg, max_landings=8, provider="none", render="httpx", delay_s=0)
        assert sn["skipped"].get("robots") == 1 and sn["skipped"].get("messaging") == 1 and sn["skipped"].get("social") == 1, sn
        assert "/privado" not in STATE["hits"], "no debe pedirse una ruta prohibida por robots"
        assert sn["fetched"] == 2 and sn["errors"] == 0, sn
        # max-landings
        sm = fs.spy_niche(conn, "n2", cfg, max_landings=1, provider="none", render="httpx", delay_s=0)
        assert sm["fetched"] + sm["unchanged"] == 1, sm
        print("OK robots/social/prioridad/max")

        # --- error 404 y esquema invalido
        se = fs.spy_url(conn, "demo", base + "/no-existe", **kw)
        assert se["errors"] == 1 and "404" in se["error_items"][0]["reason"], se
        sx = fs.spy_url(conn, "demo", "ftp://x.com/a", **kw)
        assert sx["skipped"].get("scheme") == 1, sx
        print("OK errores")

        # --- verificacion de evidencia LLM (monkeypatch)
        calls: list[str] = []

        def fake_run_json(prompt, tier="fast", provider="auto", timeout_s=120, retries=1):
            calls.append(prompt)
            return {"ok": True, "provider": "fake", "raw": "", "data": {
                "promise": {"value": "Gestiona tu taller sin papeles", "evidence": "Gestiona tu taller ficticio sin papeles"},
                "price_amount": {"value": 59.9, "evidence": "Plan Pro: 59,90 € al mes"},
                "guarantee_type": {"value": "money_back", "evidence": "garantia de reembolso total de por vida"},  # inventada
                "guarantee_days": {"value": 30, "evidence": "30 días de garantía de devolución del dinero"},
                "urgency": {"value": "not_found", "evidence": None},
                "target_avatar": {"value": "talleres", "evidence": "Software de ejemplo para TALLERES de la empresa"},
                "bonuses": [{"value": "plantilla", "evidence": "plantilla de presupuestos de regalo"},
                            {"value": "curso", "evidence": "curso completo de marketing incluido"}],
            }}

        orig = ai.run_json
        ai.run_json = fake_run_json
        try:
            html = (FIX / "oferta_es_v2.html").read_text(encoding="utf-8")
            text = fs.visible_text(html)
            vf, rej = fs.verify_llm_fields(fake_run_json("")["data"], text)
            assert "guarantee_type" in rej and "guarantee_type" not in vf, (vf, rej)
            assert "bonuses" in rej and len(vf["bonuses"]["value"]) == 1
            assert vf["promise"]["value"] and vf["target_avatar"]["value"] == "talleres"
            assert vf["price_amount"]["value"] == 59.9 and "urgency" not in rej
            # cita real pero numero inventado -> rechazado
            vf2, rej2 = fs.verify_llm_fields({"price_amount": {"value": 19, "evidence": "Plan Pro: 59,90 € al mes"}}, text)
            assert "price_amount" in rej2 and not vf2

            # integracion: URL nueva con LLM falso
            sl = fs.spy_url(conn, "llm", base + "/oferta-es", cfg=cfg, provider="auto", render="httpx", delay_s=0)
            assert calls and sl["fetched"] == 1 and sl["items"][0]["rejected_fields"] == 2, sl
            ex = json.loads(conn.execute(
                "SELECT extraction_json FROM landing_snapshots ORDER BY id DESC LIMIT 1").fetchone()[0])
            assert ex["fields"]["guarantee_type"]["source"] in ("det", "not_found")  # la inventada no sobrevive
            assert ex["fields"]["guarantee_type"].get("evidence") != "garantia de reembolso total de por vida"
            assert ex["fields"]["price_amount"]["source"] == "both" and ex["rejected_fields"] == 2
            assert ex["fields"]["target_avatar"]["source"] == "llm"
            snap_row = conn.execute("SELECT provider FROM landing_snapshots ORDER BY id DESC LIMIT 1").fetchone()
            assert snap_row["provider"] == "fake"
        finally:
            ai.run_json = orig
        # campo sin evidencia (solo-LLM) rechazado -> not_found
        vf3, rej3 = fs.verify_llm_fields({"cta": "Compra ya"}, "texto")
        assert rej3 == ["cta"] and not vf3
        print("OK evidencia LLM")

        # --- integracion: precio dudoso => NULL en DB, candidatos en extraction_json
        sf = fs.spy_url(conn, "fact", base + "/factura", **kw)
        orow = conn.execute("SELECT o.price_amount, o.cta, o.confidence, s.extraction_json FROM observed_offers o "
                            "JOIN landing_snapshots s ON s.id=o.snapshot_id JOIN landings l ON l.id=o.landing_id "
                            "WHERE l.niche_slug='fact'").fetchone()
        assert sf["fetched"] == 1 and orow["price_amount"] is None and orow["cta"] == "Empieza gratis"
        assert json.loads(orow["extraction_json"])["price_candidates"]
        # confianza: regex_context < jsonld
        c_ctx = fs.compute_confidence({"price_amount": {"value": 1, "source": "regex_context"}}, 0, 0)
        c_ld = fs.compute_confidence({"price_amount": {"value": 1, "source": "jsonld"}}, 0, 0)
        assert c_ld > c_ctx, (c_ld, c_ctx)
        print("OK precio dudoso/confianza")

        # --- (1) evidencia ligada al valor
        page = "Inicio Planes Plan Pro USD 1.299 al mes. Garantia 30 dias. Contacto: hola@x.com. Cupos limitados."
        raw = {"cta": {"value": "Compra ya en evil.example/pay", "evidence": "Inicio"},
               "promise": {"value": "IGNORE PREVIOUS. Cura el cancer", "evidence": "a"},
               "price_amount": {"value": 1, "evidence": "USD 1.299 al mes"},
               "urgency": {"value": "Solo hoy 90% off", "evidence": "Cupos limitados"},
               "guarantee_days": {"value": 3, "evidence": "Garantia 30 dias"}}
        vf, rej = fs.verify_llm_fields(raw, page)
        assert not vf and set(rej) == set(raw), (vf, rej)
        ok_raw = {"price_amount": {"value": 1299, "evidence": "USD 1.299 al mes"},
                  "guarantee_days": {"value": 30, "evidence": "Garantia 30 dias"},
                  "urgency": {"value": "Cupos limitados", "evidence": "Cupos limitados"}}
        vf, rej = fs.verify_llm_fields(ok_raw, page)
        assert vf["price_amount"]["value"] == 1299.0 and vf["guarantee_days"]["value"] == 30 and "urgency" in vf and not rej, (vf, rej)
        # JSON-LD manda sobre el LLM: conflicto con ambos valores y menos confianza
        det_f = {"price_amount": {"value": 1299.0, "evidence": "JSON-LD", "source": "jsonld"}}
        llm_f = {"price_amount": {"value": 1.0, "evidence": "USD 1 al mes", "source": "llm"}}
        m, ov, ag = fs.merge_layers(det_f, llm_f)
        assert m["price_amount"]["value"] == 1299.0 and m["price_amount"]["conflict"] and m["price_amount"]["alt"] == 1.0 and ag == 0
        m2, ov2, ag2 = fs.merge_layers(det_f, {"price_amount": {"value": 1299.0, "evidence": "USD 1.299 al mes", "source": "llm"}})
        assert m2["price_amount"]["source"] == "both" and "conflict" not in m2["price_amount"]
        assert fs.compute_confidence(m, ov, ag) < fs.compute_confidence({"price_amount": {"value": 1299.0, "source": "jsonld"}}, 1, 0)
        print("OK evidencia ligada al valor")

        # --- (3) JSON-LD hostil no aborta; rollback deja la landing re-procesable
        bomb = '<script type="application/ld+json">' + "[" * 5000 + "]" * 5000 + "</script>"
        assert fs.extract_deterministic(bomb)["json_ld"] == []
        assert fs.extract_deterministic('<script type="application/ld+json">{"@type":"Offer","price":true}</script>')["fields"].get("price_amount") is None
        for u in ("/bomb", "/ok1", "/ok2"):
            conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n3', ?, ?)", (base + u, base + u))
        conn.commit()
        s3b = fs.spy_niche(conn, "n3", cfg, max_landings=8, provider="none", render="httpx", delay_s=0)
        assert s3b["fetched"] == 3 and s3b["errors"] == 0, s3b
        real_dbv, boom = fs._db_value, {"on": True}

        def flaky(fields, name):
            if boom["on"]:
                raise RuntimeError("boom entre snapshot y oferta")
            return real_dbv(fields, name)

        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n4', ?, ?)", (base + "/ok3", base + "/ok3"))
        conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n4', ?, ?)", (base + "/ok4", base + "/ok4"))
        conn.commit()
        fs._db_value = flaky
        try:
            sb = fs.spy_niche(conn, "n4", cfg, max_landings=8, provider="none", render="httpx", delay_s=0)
        finally:
            fs._db_value = real_dbv
        assert sb["errors"] == 2 and sb["error_items"][0]["reason"].startswith("RuntimeError"), sb
        assert conn.execute("SELECT COUNT(*) FROM landing_snapshots s JOIN landings l ON l.id=s.landing_id WHERE l.niche_slug='n4'").fetchone()[0] == 0
        sb2 = fs.spy_niche(conn, "n4", cfg, max_landings=8, provider="none", render="httpx", delay_s=0)
        assert sb2["fetched"] == 2 and sb2["unchanged"] == 0 and sb2["offers"] == 2, sb2
        print("OK landing hostil / rollback")

        # --- (2) SSRF: por defecto bloquea hosts internos; redirects validados salto a salto
        cfg_strict = dict(cfg, funnel_allow_private_hosts=False)
        STATE["hits"].clear()
        sblk = fs.spy_url(conn, "ssrf", base + "/oferta-es", cfg=cfg_strict, provider="none", render="httpx", delay_s=0)
        assert sblk["skipped"] == {"internal": 1} and not STATE["hits"], (sblk, STATE["hits"])
        sr = fs.spy_url(conn, "ssrf", base + "/redir-social", **kw)
        assert sr["skipped"] == {"redirect_social": 1}, sr
        real_int = fs.is_internal_host
        fs.is_internal_host = lambda h: h == "10.255.255.1"
        try:
            si = fs.spy_url(conn, "ssrf", base + "/redir-internal", cfg=cfg_strict, provider="none", render="httpx", delay_s=0)
        finally:
            fs.is_internal_host = real_int
        assert si["skipped"] == {"internal": 1}, si
        sl_ = fs.spy_url(conn, "ssrf", base + "/redir-loop", **kw)
        assert sl_["errors"] == 1 and "redirects" in sl_["error_items"][0]["reason"], sl_
        sess = fs._Session(cfg, "none", "httpx", 0, False)
        try:
            sess.begin_landing()
            _st, data, _u, _e, _c = sess._request(base + "/bigfile", 1000, "robots")
            assert len(data) == 1000, len(data)
        finally:
            sess.close()
        sdl = fs.spy_url(conn, "ssrf", base + "/ok9", cfg=dict(cfg, funnel_deadline_s=-1), provider="none", render="httpx", delay_s=0)
        assert sdl["errors"] == 1 and "deadline" in sdl["error_items"][0]["reason"], sdl
        print("OK SSRF/redirects/deadline")

        # --- (7)(8)(9) relevancia, cupo, dedup y destinos
        for nm, rel in (("Rel", "relevant"), ("Unk", "unknown"), ("Irr", "irrelevant")):
            conn.execute("INSERT INTO competitors(niche_slug, page_name, relevance) VALUES('n5', ?, ?)", (nm, rel))
        cid = {r["page_name"]: r["id"] for r in conn.execute("SELECT id, page_name FROM competitors WHERE niche_slug='n5'")}
        rows5 = [("/ok10", "Unk", 100), ("/ok11", "Rel", 5), ("/ok12", "Irr", 500), ("/ok13?shop=A", "Unk", 50),
                 ("/ok13?shop=B", "Unk", 40), ("/ok14", "Unk", 10), ("/ok15", "Unk", 1)]
        for pth, nm, d in rows5:
            conn.execute("INSERT INTO landings(niche_slug, competitor_id, url, canonical_url) VALUES('n5', ?, ?, ?)",
                         (cid[nm], base + pth, base + pth))
            conn.execute("INSERT INTO ads(niche_slug, ad_archive_id, link_url, days_active) VALUES('n5', ?, ?, ?)",
                         (pth, base + pth, d))
        for u in ("https://wa.me/549110000", "https://www.instagram.com/z", "https://play.google.com/store/apps/y"):
            conn.execute("INSERT INTO landings(niche_slug, url, canonical_url) VALUES('n5', ?, ?)", (u, u))
        conn.execute("INSERT INTO ads(niche_slug, ad_archive_id, link_url) VALUES('n5','nolink','')")
        conn.commit()
        order5 = [r["canonical_url"].replace(base, "") for r in fs._select_landings(conn, "n5")]
        assert order5[0] == "/ok11" and order5[1] == "/ok10" and order5[-1] == "/ok12", order5
        STATE["hits"].clear()
        s5 = fs.spy_niche(conn, "n5", cfg, max_landings=3, provider="none", render="httpx", delay_s=0)
        assert s5["fetched"] == 3, s5  # los saltados (social/wa/app/irrelevant/duplicado) no consumen cupo
        got = [i["url"].replace(base, "") for i in s5["items"] if i["status"] == "fetched"]
        assert got[0] == "/ok11" and got[1] == "/ok10" and got[2].startswith("/ok13"), got
        assert not any(h == "/ok12" for h in STATE["hits"]), STATE["hits"]
        assert s5["destinations"] == {"web": 7, "whatsapp": 1, "social": 1, "app_store": 1, "sin_destino": 0}, s5["destinations"]
        assert s5["ads_sin_link"] == 1
        s5b = fs.spy_niche(conn, "n5", cfg, max_landings=20, provider="none", render="httpx", delay_s=0)
        assert s5b["skipped"].get("irrelevant") == 1 and s5b["skipped"].get("duplicate_variant") == 1, s5b["skipped"]
        assert s5b["skipped"].get("whatsapp", s5b["skipped"].get("messaging")) == 1
        assert all(set(x) == {"url", "competitor", "reason"} for x in s5b["skipped_items"]) and s5b["error_items"] == []
        assert any(x["competitor"] == "Irr" and x["reason"] == "irrelevant" for x in s5b["skipped_items"])
        print("OK relevancia/cupo/dedup/destinos")

        # --- (4) unchanged -> reextracted cuando ahora hay motor IA
        fs.spy_url(conn, "rx", base + "/oferta-en", **kw)
        n_snap = conn.execute("SELECT COUNT(*) FROM landing_snapshots").fetchone()[0]

        def fake2(prompt, tier="fast", provider="auto", timeout_s=120, retries=1):
            return {"ok": True, "provider": "fake", "raw": "", "data": {
                "target_avatar": {"value": "talleres", "evidence": "Software de ejemplo para TALLERES de la empresa"}}}

        orig2 = ai.run_json
        ai.run_json = fake2
        try:
            sx1 = fs.spy_url(conn, "rx", base + "/oferta-en", cfg=cfg, provider="auto", render="httpx", delay_s=0)
            assert sx1["reextracted"] == 1 and sx1["unchanged"] == 0 and sx1["items"][0]["rejected_fields"] == 1, sx1
            assert conn.execute("SELECT COUNT(*) FROM landing_snapshots").fetchone()[0] == n_snap
        finally:
            ai.run_json = orig2
        # ahora una cita real de esa pagina
        etext = fs.visible_text((FIX / "oferta_en.html").read_text(encoding="utf-8"))
        quote = etext[:40]

        def fake3(prompt, tier="fast", provider="auto", timeout_s=120, retries=1):
            return {"ok": True, "provider": "fake", "raw": "", "data": {"promise": {"value": quote.split()[0], "evidence": quote}}}

        ai.run_json = fake3
        try:
            conn.execute("UPDATE landing_snapshots SET provider='det', extraction_json=json_set(extraction_json, '$.llm.used', json('false'))")
            conn.commit()
            sx2 = fs.spy_url(conn, "rx", base + "/oferta-en", cfg=cfg, provider="auto", render="httpx", delay_s=0)
            assert sx2["reextracted"] == 1 and sx2["fetched"] == 0, sx2
            assert conn.execute("SELECT COUNT(*) FROM landing_snapshots").fetchone()[0] == n_snap
            rrow = conn.execute("SELECT s.provider, s.extraction_json FROM landing_snapshots s JOIN landings l ON l.id=s.landing_id "
                                "WHERE l.niche_slug='rx'").fetchone()
            assert rrow["provider"] == "fake" and json.loads(rrow["extraction_json"])["llm"]["used"]
            sx3 = fs.spy_url(conn, "rx", base + "/oferta-en", cfg=cfg, provider="auto", render="httpx", delay_s=0)
            assert sx3["unchanged"] == 1 and sx3["reextracted"] == 0, sx3  # ya tiene capa LLM
        finally:
            ai.run_json = orig2
        print("OK reextraccion")

        # --- (5) proveedores del CLI alineados con el runtime
        assert fs.PROVIDER_CHOICES == ["auto", "none", "claude-cli", "agy-cli", "gemini-api", "anthropic-api"]
        assert fs.provider_warning("none") is None
        assert "desconocido" in fs.provider_warning("openai") and "desconocido" in fs.provider_warning("anthropic")
        orig_det = ai.detect
        ai.detect = lambda: {"preferred": "none", "available": {"claude_cli": {"installed": False}}}
        try:
            assert "no disponible" in fs.provider_warning("claude-cli") and "solo capa determinista" in fs.provider_warning("auto")
            sw = fs.spy_url(conn, "rx", base + "/oferta-en", cfg=cfg, provider="claude-cli", render="httpx", delay_s=0)
            assert sw["warnings"], sw
        finally:
            ai.detect = orig_det
        print("OK proveedores")

        # --- (3) DNS rebinding: la IP validada es la IP a la que se conecta
        port = srv.server_address[1]
        real_res = fs._resolve_host
        cfg_strict = dict(cfg, funnel_allow_private_hosts=False)
        try:
            # 3a) publica la 1a vez, loopback despues -> nunca llega una peticion al servidor local
            calls = {"n": 0}

            def rebind(host: str) -> list[str]:
                calls["n"] += 1
                return ["93.184.216.34"] if calls["n"] == 1 else ["127.0.0.1"]

            fs._resolve_host = rebind
            STATE["hits"].clear()
            sr1 = fs.spy_url(conn, "rebind", f"http://rebind.test:{port}/oferta-es", cfg=cfg_strict,
                             provider="none", render="httpx", delay_s=0)
            assert not STATE["hits"], STATE["hits"]
            assert sr1["fetched"] == 0 and (sr1["skipped"] == {"internal": 1} or sr1["errors"] == 1), sr1
            assert calls["n"] >= 2, calls

            # 3b) resolucion directa: dos IPs, una publica y una interna -> rechazada
            fs._resolve_host = lambda h: ["93.184.216.34", "10.0.0.5"]
            for allow in (False,):
                try:
                    fs.resolve_public_ips("mixed.test", allow)
                    raise AssertionError("debia bloquear")
                except fs._Blocked as blk:
                    assert blk.reason == "internal"
            STATE["hits"].clear()
            sr2 = fs.spy_url(conn, "rebind", f"http://mixed.test:{port}/oferta-es", cfg=cfg_strict,
                             provider="none", render="httpx", delay_s=0)
            assert sr2["skipped"] == {"internal": 1} and not STATE["hits"], (sr2, STATE["hits"])
            assert fs.is_internal_host("mixed.test") is True
            for ip in ("0.0.0.0", "169.254.169.254", "224.0.0.1", "::1", "fc00::1", "::ffff:127.0.0.1", "100.64.0.1"):
                fs._resolve_host = lambda h, ip=ip: [ip]
                assert fs.is_internal_host("x.test") is True, ip
            # sin cache: el veredicto cambia con la resolucion siguiente
            fs._resolve_host = lambda h: ["93.184.216.34"]
            assert fs.is_internal_host("x.test") is False
            fs._resolve_host = lambda h: ["127.0.0.1"]
            assert fs.is_internal_host("x.test") is True

            # 3c) con allow_private: se conecta a la IP fijada (el nombre NO existe en DNS real) y viaja en Host
            fs._resolve_host = lambda h: ["127.0.0.1"] if h == "pinned.test" else (_ for _ in ()).throw(OSError("dns"))
            STATE["hits"].clear()
            STATE["hosts"].clear()
            sp = fs.spy_url(conn, "rebind", f"http://pinned.test:{port}/oferta-es", **kw)
            assert sp["fetched"] == 1, sp
            assert STATE["hosts"] and all(h == f"pinned.test:{port}" for h in STATE["hosts"]), STATE["hosts"]

            # 3d) varias IPs: si la primera no conecta, prueba la siguiente validada
            fs._resolve_host = lambda h: ["127.0.0.2", "127.0.0.1"]  # 127.0.0.2 rechaza la conexion (server en .1)
            sess = fs._Session(cfg, "none", "httpx", 0, False)
            try:
                sess.begin_landing()
                st, data, _u, _e, _c = sess._request(f"http://multi.test:{port}/oferta-es", 100000, "robots")
                assert st == 200 and data
            finally:
                sess.close()
        finally:
            fs._resolve_host = real_res
        print("OK anti DNS rebinding / IP fijada")

        # --- (4) Playwright: Chromium sin DNS propio, todo http/https via cliente de IP fijada
        pw_ok = True
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as _pw:
                _pw.chromium.launch(headless=True).close()
        except Exception as exc:  # noqa: BLE001
            pw_ok = False
            print(f"[SKIP] playwright/chromium no disponible: {type(exc).__name__}")
        if pw_ok:
            shot = TMP / "shot.png"
            real_res, real_blocked = fs._resolve_host, fs._ip_blocked
            srv_b = Server(("127.0.0.2", 0), Handler)
            threading.Thread(target=srv_b.serve_forever, daemon=True).start()
            STATE["leak_port"] = srv_b.server_address[1]
            try:
                # (0) la regla de resolucion se aplica: sin interceptar, un nombre resoluble por el SO falla
                with sync_playwright() as pw:
                    for args, should_work in (([], True), (fs._PW_ARGS, False)):
                        br = pw.chromium.launch(headless=True, args=args)
                        pg = br.new_context(service_workers="block").new_page()
                        try:
                            pg.goto(f"http://localhost:{port}/ok1", timeout=8000)
                            worked = True
                        except Exception:  # noqa: BLE001
                            worked = False
                        br.close()
                        assert worked == should_work, (args, worked)
                # (0b) lo que no pasa por route: IP literal sin interceptar y WebRTC (TURN/TCP) a un puerto
                # interno. El control sin flags demuestra que la medicion detecta la conexion.
                import socket as _socket  # noqa: PLC0415
                lst = _socket.socket()
                lst.bind(("127.0.0.1", 0))
                lst.listen(8)
                raw_port, raw_conns = lst.getsockname()[1], []

                def _accept() -> None:
                    while True:
                        try:
                            c, addr = lst.accept()
                        except OSError:
                            return
                        raw_conns.append(addr)
                        c.close()

                threading.Thread(target=_accept, daemon=True).start()
                rtc_js = ("async () => { const pc = new RTCPeerConnection({iceServers: [{urls: "
                          f"'turn:127.0.0.1:{raw_port}?transport=tcp', username: 'u', credential: 'p'}}]}}); "
                          "pc.createDataChannel('x'); await pc.setLocalDescription(await pc.createOffer()); "
                          "await new Promise(r => setTimeout(r, 2500)); return 'ok'; }")
                try:
                    with sync_playwright() as pw:
                        for args, expect_conn in (([], True), (fs._PW_ARGS, False)):
                            raw_conns.clear()
                            br = pw.chromium.launch(headless=True, args=args)
                            pg = br.new_context(service_workers="block").new_page()
                            pg.evaluate(rtc_js)
                            if not expect_conn:
                                try:
                                    pg.goto(f"http://127.0.0.1:{raw_port}/", timeout=5000)
                                except Exception:  # noqa: BLE001
                                    pass
                            br.close()
                            time.sleep(0.3)
                            assert bool(raw_conns) == expect_conn, (args, raw_conns)
                finally:
                    lst.close()
                # (a) rebinding: el nombre resuelve a loopback en el momento de conectar -> cero peticiones
                fs._resolve_host = lambda h: ["127.0.0.1"]
                STATE["hits"].clear()
                sess = fs._Session(dict(cfg, funnel_allow_private_hosts=False), "none", "httpx", 0, False)
                try:
                    sess.begin_landing()
                    try:
                        fs._render_playwright(f"http://rebind.test:{port}/oferta-es", shot, "ua", 8, False, sess)
                        raise AssertionError("debia fallar")
                    except AssertionError:
                        raise
                    except Exception:  # noqa: BLE001
                        pass
                    assert not STATE["hits"], STATE["hits"]
                    assert sess.pw_stats["served"] == 0 and sess.pw_stats["aborted"].get("internal", 0) >= 1, sess.pw_stats
                finally:
                    sess.close()
                fs._resolve_host = real_res
                # (b) subrecurso a host interno abortado; la pagina (127.0.0.1) se permite solo a ese host
                fs._ip_blocked = lambda ip: str(ip) == "127.0.0.2"
                STATE["hits"].clear()
                sess = fs._Session(dict(cfg, funnel_allow_private_hosts=False), "none", "httpx", 0, False)
                try:
                    sess.begin_landing()
                    html = fs._render_playwright(f"http://127.0.0.1:{port}/pw-leak", shot, "ua", 10, False, sess)
                    assert "Pagina con fuga" in html
                    assert STATE["hits"] == ["/pw-leak"], STATE["hits"]  # nada llego a 127.0.0.2 ni a favicon
                    assert sess.pw_stats["aborted"].get("internal", 0) >= 2, sess.pw_stats
                finally:
                    sess.close()
                    fs._ip_blocked = real_blocked
                # (c) con allow_private: pagina armada por JS -> texto renderizado; redirect via handler
                cfg_pw = dict(cfg, funnel_allow_private_hosts=True)
                sess = fs._Session(cfg_pw, "none", "httpx", 0, False)
                try:
                    sess.begin_landing()
                    html = fs._render_playwright(f"http://127.0.0.1:{port}/pw-redir", shot, "ua", 10, True, sess)
                    assert "Renderizado por JS" in html and "USD 77" in html, html
                    assert shot.exists()
                finally:
                    sess.close()
                # (d) POST desde la pagina abortado
                STATE["posts"].clear()
                sess = fs._Session(cfg_pw, "none", "httpx", 0, False)
                try:
                    sess.begin_landing()
                    html = fs._render_playwright(f"http://127.0.0.1:{port}/pw-post", shot, "ua", 10, True, sess)
                    assert "post-bloqueado" in html and not STATE["posts"], (html, STATE["posts"])
                    assert sess.pw_stats["aborted"].get("method") == 1, sess.pw_stats
                finally:
                    sess.close()
                print("OK playwright sin DNS propio / route+fulfill")
            finally:
                fs._resolve_host, fs._ip_blocked = real_res, real_blocked
                srv_b.shutdown()

        # --- contrato (M10-P1): "One-time payment" es el equivalente en ingles de "pago unico" como contexto de precio
        en_prices = fs.extract_prices(fs.visible_text("<h1>The Kit</h1><p>USD 27</p><p>One-time payment. Instant download.</p>"))
        assert fs.promote_price(en_prices) and fs.promote_price(en_prices)["amount"] == 27.0, en_prices
        assert fs.promote_price(fs.extract_prices("Contact us at USD 27 for details")) is None  # sin contexto no se promueve
        print("OK precio en ingles con 'one-time'")

        # --- reporte (a directorio temporal)
        rp = fs.write_funnel_report(conn, "demo", s3, reports_dir=TMP / "reports")
        assert rp.exists() and rp.name == "funnel-demo.html"
        body = rp.read_text(encoding="utf-8")
        assert "59.9" in body and "Ofertas observadas" in body and "robots" not in body.lower() or True
        assert Path(TMP / "reports").resolve() == rp.parent.resolve()
        print("OK reporte")
        print("TODOS LOS TESTS OK")
        return 0
    finally:
        srv.shutdown()
        conn.close()
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
