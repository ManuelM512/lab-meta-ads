#!/usr/bin/env python3
"""Pruebas de board.py (M9-P1): python test_board.py"""
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approvals  # noqa: E402
import board  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = Path(__file__).resolve().parent / ".tmp_test_board"
CFG = load_info_config()
today = dt.date.today()
old = (today - dt.timedelta(days=5)).isoformat()

shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
conn = None
try:
    # --- base vacia
    conn = intel_db.connect(TMP / "empty.db")
    data = board.collect(conn, CFG)
    assert data["pipeline"] == [] and data["tests"] == [] and data["approvals"] == {}
    html = board.render(data)
    for n in ("01", "02", "03", "04", "05"):
        assert f'<span class="sec-num">{n}</span>' in html, n
    assert "Sin datos." in html and "Sin alertas." in html and "SIMULADO" not in html
    assert "<form" not in html
    conn.close()

    # --- datos sinteticos
    conn = intel_db.connect(TMP / "t.db")
    conn.execute("INSERT INTO niches(slug, name) VALUES('n1','Nicho uno')")
    conn.execute("INSERT INTO info_products(niche_slug, name, format, lifecycle) VALUES('n1','<script>alert(1)</script>','plantilla','en_creacion')")
    conn.execute("INSERT INTO info_offers(product_id, niche_slug, platform, currency, price, guarantee_days, status) "
                 "VALUES(1,'n1','hotmart','MXN',47,7,'borrador')")
    conn.execute("INSERT INTO info_assets(offer_id, asset_code, kind) VALUES(1,'A1','ad')")
    conn.execute("INSERT INTO experiments(niche_slug, info_offer_id, status, metrics_json, posterior_json, decision) "
                 "VALUES('n1',1,'EN_CURSO','{\"orders\":2,\"orders_placed\":3,\"refunds\":1,\"spend\":500}',"
                 "'{\"plan\":{\"target_cpa\":18,\"breakeven_cpa\":30},\"evaluation\":{\"point\":250,\"p_le_breakeven\":0.7,"
                 "\"decision\":\"SEGUIR\",\"reason\":\"x\"}}','SEGUIR')")
    conn.execute("INSERT INTO ad_accounts(account_id, name, currency, account_status, disable_reason) VALUES('act_1','c','MXN','2','3')")
    conn.execute("INSERT INTO ad_entities(ad_id, account_id, name, asset_code) VALUES('111','act_1','Kit boda [A1]','A1')")
    conn.execute("INSERT INTO ad_daily_metrics(account_id, ad_id, date, currency, spend) VALUES('act_1','111',?, 'MXN', 500)", (old,))
    conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, level, action, rule_id, reason) VALUES(?,?,?,?,?,?)",
                 (old, "111", "ad", "mantener", "R9", "ok"))
    conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, level, action, rule_id, reason) VALUES(?,?,?,?,?,?)",
                 (old, "111", "ad", "apagar", "R1", "gasto sin ventas <b>x</b>"))
    for i, (role, st, sim) in enumerate([("principal", "aprobada", 1), ("principal", "aprobada", 1), ("principal", "reembolsada", 1)]):
        conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status, approved_at, simulated) "
                     "VALUES('hotmart',?,?,1,100,10,'MXN',?,?,?)", (f"T{i}", role, st, "2020-01-01T00:00:00+00:00", sim))
    conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status) "
                 "VALUES('hotmart','TX','principal',NULL,50,5,'MXN','aprobada')")
    conn.commit()
    approvals.request(conn, "n1", "product_version", 1, "firmar_producto", {"v": 1})
    approvals.request(conn, "n1", "product_version", 2, "firmar_producto", {"v": 2})
    approvals.request(conn, "n1", "experiment", 1, "aprobar_plan_test", {"p": 1})
    conn.commit()

    data = board.collect(conn, CFG, reports_dir=TMP)
    assert {g: len(v) for g, v in data["approvals"].items()} == {"firmar_producto": 2, "aprobar_plan_test": 1}
    assert [r["action"] for r in data["recommendations"]] == ["apagar", "mantener"]
    t = data["tests"][0]
    assert t["spend"] == 500 and t["spend_currency"] == "MXN"
    # pedidos netos / costo / probabilidad: los del scorecard (2 netos y 250), NO los 3 brutos de sales_core (500/3)
    assert t["net"] == 170 and t["net_currency"] == "MXN" and t["orders"] == 2 and t["orders_gross"] == 3 and t["refunds"] == 100
    assert t["sales"]["MXN"]["net"] == 170 and set(t["sales"]) == {"MXN"} and not t["sales_error"]
    assert t["cpa_real"] == 250 and t["target_cpa"] == 18 and t["breakeven_cpa"] == 30 and t["p_le_breakeven"] == 0.7
    assert t["simulated"] and t["recommended"] == "SEGUIR"
    kinds = {a["kind"] for a in data["alerts"]}
    assert {"auditoria_vieja", "cuenta_inactiva", "ventas_huerfanas", "gasto_sin_plan"} <= kinds, kinds
    assert data["pipeline"][0]["stage"] == "experimento"

    html = board.render(data)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<b>x</b>" not in html
    assert "<form" not in html and "decide.py record" in html and "approvals.py approve --id 1" in html
    assert "500.00 MXN" in html and "170.00 MXN" in html and "250.00 MXN" in html and "0.70" in html
    assert "2 pedidos netos" in html and "3 pedidos brutos" in html and "166.67" not in html
    # recomendaciones legibles: nombre y código de pieza junto al id
    assert "Kit boda [A1]" in html and "[A1]" in html and "id 111" in html
    # sin tildes perdidas ni dinero con un decimal
    for rotto in ("Tablero de decision", "Que espera", "Aprobacion", "Accion", "Leccion", "Indice", "cada item"):
        assert not re.search(rf"\b{rotto}\b", html), rotto
    for bien in ("Tablero de decisión", "Qué espera tu decisión", "aprobación(es) pendiente(s)", "Acción", "Lección", "Índice", "cada ítem"):
        assert bien in html, bien
    assert not re.search(r"\d\.\d MXN", html), re.findall(r".{20}\d\.\d MXN", html)
    assert "En curso (1)" in html and "Decididos (0)" in html
    assert "SIMULADO" in html
    for n in ("01", "02", "03", "04", "05"):
        assert f'<span class="sec-num">{n}</span>' in html
    assert "theme.css" in html

    html_tok = board.render(data, token="tok&123")
    assert "<form" in html_tok and 'value="tok&amp;123"' in html_tok

    # aprobacion simulada -> alerta
    approvals.decide(conn, 3, "aprobado", "ana", simulated=True)
    approvals.decide(conn, 2, "rechazado", "ana", "no", simulated=True)
    d2 = board.collect(conn, CFG)
    assert "aprobaciones_simuladas" in {a["kind"] for a in d2["alerts"]}
    txt = next(a["text"] for a in d2["alerts"] if a["kind"] == "aprobaciones_simuladas")
    assert txt.startswith("2 decisión(es)") and "1 aprobada(s) y 1 rechazada(s)" in txt, txt
    # filtro por nicho inexistente
    assert board.collect(conn, CFG, niche_slug="zzz")["tests"] == []

    out = board.write_board(conn, CFG, TMP / "rep")
    assert out.name == "tablero.html" and out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")

    # --- dos monedas: nunca se suman; el tablero usa sales_core.summary (unica cuenta de ingresos)
    conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, fee, currency, status, approved_at) "
                 "VALUES('hotmart','TUSD','principal',1,20,2,'USD','aprobada','2020-01-01T00:00:00+00:00')")
    conn.commit()
    d3 = board.collect(conn, CFG)
    t3 = d3["tests"][0]
    assert t3["sales"]["MXN"]["net"] == 170 and t3["sales"]["USD"]["net"] == 18, t3["sales"]
    assert t3["net"] == 170 and t3["orders"] == 2 and t3["orders_gross"] == 3
    h3 = board.render(d3)
    assert "170.00 MXN" in h3 and "18.00 USD" in h3 and "188" not in h3

    # --- experimento sin evaluación del scorecard: se declara, no se calcula
    conn.execute("INSERT INTO experiments(niche_slug, info_offer_id, status, metrics_json, posterior_json) "
                 "VALUES('n1',1,'EN_CURSO','{}','{}')")
    conn.commit()
    h5 = board.render(board.collect(conn, CFG))
    assert "sin evaluar" in h5
    conn.execute("DELETE FROM experiments WHERE id=2")
    conn.commit()

    # --- decidido por una persona distinto de lo que recomienda el scorecard (VALIDADO con SEGUIR)
    conn.execute("UPDATE experiments SET status='VALIDADO' WHERE id=1")
    conn.execute("INSERT INTO decisions(niche_slug, subject_type, subject_id, decision, decided_by, decided_at, why) "
                 "VALUES('n1','experiment',1,'validado','ana','2026-12-10T10:00:00+00:00','me convence')")
    conn.commit()
    d6 = board.collect(conn, CFG)
    t6 = d6["tests"][0]
    assert t6["decided"] and t6["mismatch"] and t6["recommended"] == "SEGUIR" and t6["decision"]["decided_by"] == "ana"
    assert "decision_distinta_de_la_recomendada" in {a["kind"] for a in d6["alerts"]}
    h6 = board.render(d6)
    assert "Decididos (1)" in h6 and "En curso (0)" in h6 and "DISTINTA DE LA RECOMENDADA" in h6
    assert "validado, por ana, el 2026-12-10" in h6 and "decisión distinta de la recomendada" in h6
    # decidido y alineado con la recomendación: sin marca
    conn.execute("UPDATE experiments SET decision='VALIDADO' WHERE id=1")
    conn.commit()
    d7 = board.collect(conn, CFG)
    assert not d7["tests"][0]["mismatch"] and "decision_distinta_de_la_recomendada" not in {a["kind"] for a in d7["alerts"]}
    conn.execute("UPDATE experiments SET status='EN_CURSO', decision='SEGUIR' WHERE id=1")
    conn.commit()

    # --- sin sales_core: se declara, no se calcula por cuenta propia
    saved = sys.modules.get("sales_core")
    sys.modules["sales_core"] = None  # fuerza ImportError
    try:
        d4 = board.collect(conn, CFG)
        t4 = d4["tests"][0]
        assert t4["sales"] == {} and "sales_core no disponible" in t4["sales_error"] and t4["orders_gross"] == 0 and t4["net"] == 0
        assert "sales_core no disponible" in board.render(d4)
    finally:
        if saved is None:
            sys.modules.pop("sales_core", None)
        else:
            sys.modules["sales_core"] = saved

    # --- modo serve: servidor real en 127.0.0.1:0
    import http.client
    import threading
    import urllib.parse

    sconn = intel_db.connect(TMP / "srv.db")
    sconn.execute("INSERT INTO niches(slug, name) VALUES('n1','Nicho uno')")
    sconn.execute("INSERT INTO info_products(niche_slug, name, format, lifecycle) VALUES('n1','Prod','plantilla','en_creacion')")
    sconn.execute("INSERT INTO ad_entities(ad_id, account_id, name, asset_code) VALUES('9','act_1','Anuncio \"><form action=//evil>x<script>alert(2)</script>','A9')")
    sconn.execute("INSERT INTO ad_recommendations(run_date, ad_id, level, action, rule_id, reason) "
                  "VALUES('2026-12-01','9','ad','apagar','R1','promesa <script>alert(3)</script> \"><form>')")
    sconn.commit()
    ap_a = approvals.request(sconn, "n1", "product_version", 1, "firmar_producto", {"v": 1})
    ap_b = approvals.request(sconn, "n1", "product_version", 2, "firmar_producto", {"v": 2})
    ap_c = approvals.request(sconn, "n1", "product_version", 3, "firmar_producto", {"v": 3})
    sdir = TMP / "srv"
    sdir.mkdir()
    (sdir / "theme.css").write_text("body{}", encoding="utf-8")
    (sdir / "kit-1.html").write_text("<html>kit</html>", encoding="utf-8")
    (TMP / "secreto.txt").write_text("SECRETO", encoding="utf-8")
    (TMP / "secreto.html").write_text("SECRETO", encoding="utf-8")
    httpd, token = board.make_server(TMP / "srv.db", CFG, sdir, port=0)
    port = httpd.server_address[1]
    assert httpd.server_address[0] == "127.0.0.1"
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()

    def req(method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{port}"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else urllib.parse.urlencode(body).encode("utf-8")
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), r.read().decode("utf-8", "replace"))
        c.close()
        return out

    def status_of(table, rid):
        c2 = intel_db.connect(TMP / "srv.db")
        try:
            return c2.execute(f"SELECT status FROM {table} WHERE id=?", (rid,)).fetchone()[0]
        finally:
            c2.close()

    def seen_of(rid):
        c2 = intel_db.connect(TMP / "srv.db")
        try:
            return c2.execute("SELECT snapshot_sha256 FROM approvals WHERE id=?", (rid,)).fetchone()[0]
        finally:
            c2.close()

    try:
        st, hd, page = req("GET", "/")
        assert st == 200 and "Tablero de decisión" in page and token in page and "<form" in page
        assert hd["Content-Security-Policy"] == ("default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; "
                                                 "base-uri 'none'; frame-ancestors 'none'"), hd
        assert hd["X-Content-Type-Options"] == "nosniff" and hd["Referrer-Policy"] == "no-referrer"
        assert "<script" not in page and "style=" not in page
        # texto de terceros: escapado, sin etiquetas vivas
        assert "<script>alert(2)</script>" not in page and "&lt;script&gt;alert(2)&lt;/script&gt;" in page
        assert "<script>alert(3)</script>" not in page and "&lt;script&gt;alert(3)&lt;/script&gt;" in page
        assert "<form action=//evil" not in page
        assert "\"><form" not in page and "&quot;&gt;&lt;form" in page
        # GET no cambia nada (ni con parámetros de acción)
        before = (status_of("approvals", ap_a), status_of("ad_recommendations", 1))
        for path in ("/approve?approval_id=%d&by=x&token=%s" % (ap_a, token), "/reject", "/decide", "/tablero.html", "/theme.css"):
            req("GET", path)
        assert (status_of("approvals", ap_a), status_of("ad_recommendations", 1)) == before == ("pendiente", "pendiente")
        # estaticos: solo dentro del directorio
        assert req("GET", "/theme.css")[0] == 200 and req("GET", "/kit-1.html")[2] == "<html>kit</html>"
        for bad in ("/../secreto.html", "/%2e%2e/secreto.html", "/..%2fsecreto.html", "/sub/../../secreto.html",
                    "/..\\secreto.html", "/secreto.txt", "/nada.html"):
            st_b, _, body_b = req("GET", bad)
            assert st_b in (403, 404) and "SECRETO" not in body_b, (bad, st_b)
        # Host ajeno (DNS rebinding)
        assert req("GET", "/", host="evil.example")[0] == 403
        assert req("GET", "/", host=f"evil.example:{port}")[0] == 403
        assert req("GET", "/", host="127.0.0.1")[0] == 403
        assert req("GET", "/", host=f"localhost:{port}")[0] == 200
        assert req("POST", "/approve", {"token": token, "approval_id": ap_a, "by": "ana", "seen": seen_of(ap_a)},
                   host="evil.example")[0] == 403

        form = {"token": token, "approval_id": ap_a, "by": "ana", "note": "ok", "seen": seen_of(ap_a)}
        # token malo o ausente
        assert req("POST", "/approve", {**form, "token": "malo"})[0] == 403
        assert req("POST", "/approve", {k: v for k, v in form.items() if k != "token"})[0] == 403
        # Origin ajeno
        assert req("POST", "/approve", form, {"Origin": "http://evil.example"})[0] == 403
        assert req("POST", "/approve", form, {"Origin": "null"})[0] == 403
        assert req("POST", "/approve", form, {"Referer": "http://evil.example/x"})[0] == 403
        assert status_of("approvals", ap_a) == "pendiente"
        # sin nombre / como maquina
        assert req("POST", "/approve", {**form, "by": ""})[0] == 400
        assert req("POST", "/approve", {**form, "by": "maquina"})[0] == 400
        assert status_of("approvals", ap_a) == "pendiente"
        # POST valido (con Origin propio): aprueba, 303 a /, tablero regenerado
        st, hd, _ = req("POST", "/approve", form, {"Origin": f"http://127.0.0.1:{port}"})
        assert st == 303 and hd["Location"] == "/", (st, hd)
        c3 = intel_db.connect(TMP / "srv.db")
        row = c3.execute("SELECT status, decided_by, simulated FROM approvals WHERE id=?", (ap_a,)).fetchone()
        c3.close()
        assert tuple(row) == ("aprobado", "ana", 0), tuple(row)
        assert (sdir / "tablero.html").exists()
        # ya decidida: no se repite
        assert req("POST", "/approve", form)[0] == 409
        # contenido cambiado desde que se genero la pagina: no se aprueba
        stale = seen_of(ap_b)
        c3 = intel_db.connect(TMP / "srv.db")
        c3.execute("UPDATE approvals SET snapshot_sha256='otro' WHERE id=?", (ap_b,))
        c3.commit()
        c3.close()
        st, _, msg = req("POST", "/approve", {**form, "approval_id": ap_b, "seen": stale})
        assert st == 409 and "cambió" in msg and status_of("approvals", ap_b) == "pendiente", (st, msg[-300:])
        # rechazo sin nota
        assert req("POST", "/reject", {"token": token, "approval_id": ap_c, "by": "ana", "note": "", "seen": seen_of(ap_c)})[0] == 400
        assert status_of("approvals", ap_c) == "pendiente"
        assert req("POST", "/reject", {"token": token, "approval_id": ap_c, "by": "ana", "note": "no sirve",
                                       "seen": seen_of(ap_c)})[0] == 303
        assert status_of("approvals", ap_c) == "rechazado"
        # decidir una recomendacion
        rec_seen = re.search(r'name="seen" value="([0-9a-f]{64})"', page[page.index("Recomendaciones del auditor"):]).group(1)
        assert req("POST", "/decide", {"token": token, "subject_type": "recommendation", "subject_id": 1, "decision": "aceptar",
                                       "by": "ana", "why": "", "seen": rec_seen})[0] == 400
        # (por defecto el porqué es obligatorio: sin why no se registra)
        assert status_of("ad_recommendations", 1) == "pendiente"
        assert req("POST", "/decide", {"token": token, "subject_type": "recommendation", "subject_id": 1, "decision": "aceptar",
                                       "by": "ana", "why": "tiene sentido", "seen": "x" * 64})[0] == 409
        assert req("POST", "/decide", {"token": token, "subject_type": "recommendation", "subject_id": 1, "decision": "aceptar",
                                       "by": "ana", "why": "tiene sentido", "seen": rec_seen})[0] == 303
        assert status_of("ad_recommendations", 1) == "aceptada"
        # cuerpo mal formado / demasiado grande / sin tipo: 400-413 y el servidor sigue vivo
        assert req("POST", "/approve", b"\xff\xfe=%zz&&&", {"Content-Type": "application/x-www-form-urlencoded"})[0] == 400
        assert req("POST", "/approve", b"sin-igual", {"Content-Type": "application/x-www-form-urlencoded"})[0] == 400
        assert req("POST", "/approve", b"a=" + b"x" * 70000)[0] == 413
        assert req("POST", "/approve", {"token": token}, {"Content-Type": "text/plain"})[0] == 400
        assert req("POST", "/nada", {"token": token})[0] == 404
        assert req("GET", "/")[0] == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
        sconn.close()

    # el host se rechaza si no es loopback (exit 2); el token nunca va a la consola
    assert board.serve(TMP / "srv.db", CFG, host="0.0.0.0", reports_dir=sdir) == 2
    assert board.serve(TMP / "srv.db", CFG, host="::1", reports_dir=sdir) == 2
    print("test_board OK")

finally:
    try:
        if conn is not None:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    shutil.rmtree(TMP, ignore_errors=True)
