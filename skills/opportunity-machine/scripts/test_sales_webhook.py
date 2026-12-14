#!/usr/bin/env python3
"""Pruebas de sales_webhook: servidor real en 127.0.0.1:0, adaptador de prueba propio, sin red externa."""
from __future__ import annotations

import hmac
import http.client
import json
import os
import shutil
import sqlite3
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intel_db  # noqa: E402
import sales_webhook  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_sales_webhook"
SECRET = "secreto-de-prueba-123"
EMAIL = "comprador.real@example.com"


class FakeAdapter:
    """Adaptador de prueba: firma en x-test-token, cuerpo JSON {id, tx, email, amount}."""
    @staticmethod
    def verify(headers, raw, secret):
        return bool(secret) and hmac.compare_digest(str(headers.get("x-test-token", "")), secret)

    @staticmethod
    def parse(raw, headers, info_cfg):
        d = json.loads(raw.decode("utf-8"))
        return [{"platform": "hotmart", "event_id": d["id"], "transaction_id": d["tx"], "type": "compra_aprobada",
                 "external_product_id": "P1", "amount": d["amount"], "currency": "MXN", "fee": 1.0,
                 "buyer_email": d.get("email"), "occurred_at": "2026-12-01T10:00:00+00:00", "utm_content": None,
                 "raw": d}]


def req(port, method="POST", path="/webhook/hotmart", body=b"", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        h = dict(headers or {})
        c.request(method, path, body=body if method == "POST" else None, headers=h)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")
    finally:
        c.close()


def count(db, sql):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql).fetchone()[0]
    finally:
        c.close()


def main() -> int:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    db = TMP / "t.db"
    cfg = load_info_config()
    good = {"x-test-token": SECRET}
    payload = json.dumps({"id": "e1", "tx": "T1", "email": EMAIL, "amount": 297.0}).encode()

    # sin secreto no arranca
    try:
        sales_webhook.make_server(db, cfg, port=0, secrets={})
        raise AssertionError("debio negarse a arrancar sin secreto")
    except RuntimeError as e:
        assert SECRET not in str(e)
    # la configuracion no expone: host no local solo por parametro
    cfg_pub = json.loads(json.dumps(cfg))
    cfg_pub["sales"]["webhook"]["host"]["value"] = "0.0.0.0"
    try:
        sales_webhook.make_server(db, cfg_pub, port=0, secrets={"hotmart": SECRET})
        raise AssertionError("no debia aceptar host no local desde la config")
    except ValueError:
        pass

    srv = sales_webhook.make_server(db, cfg, port=0, secrets={"hotmart": SECRET}, adapter_loader=lambda p: FakeAdapter)
    assert srv.server_address[0] == "127.0.0.1"
    port = srv.server_address[1]
    srv.max_body = 5000
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    import io
    err = io.StringIO()
    old_err, sys.stderr = sys.stderr, err
    try:
        # valido
        st, body = req(port, body=payload, headers=good)
        assert st == 200, (st, body)
        assert count(db, "SELECT COUNT(*) FROM sales") == 1
        assert count(db, "SELECT COUNT(*) FROM sales_events WHERE signature_ok=1") == 1
        assert EMAIL not in body and SECRET not in body
        # duplicado: 200 sin filas nuevas
        st, body = req(port, body=payload, headers=good)
        assert st == 200 and json.loads(body)["duplicates"] == 1
        assert count(db, "SELECT COUNT(*) FROM sales") == 1
        assert count(db, "SELECT COUNT(*) FROM sales_events") == 1
        # token malo: 401, no toca el libro, el evento queda con signature_ok=0
        bad = json.dumps({"id": "e2", "tx": "T2", "email": EMAIL, "amount": 99.0}).encode()
        st, body = req(port, body=bad, headers={"x-test-token": "otro"})
        assert st == 401, st
        assert count(db, "SELECT COUNT(*) FROM sales") == 1
        assert count(db, "SELECT COUNT(*) FROM sales WHERE transaction_id='T2'") == 0
        # por defecto (sales.webhook.log_invalid = false) un evento rechazado no deja nada en la base
        assert count(db, "SELECT COUNT(*) FROM sales_events WHERE signature_ok=0") == 0
        assert srv.log_invalid is False
        # activado, solo guarda plataforma, hora y tamaño: nunca el cuerpo (ni el correo ni el id del emisor)
        srv.log_invalid = True
        st, _ = req(port, body=bad, headers={"x-test-token": "otro"})
        assert st == 401
        assert count(db, "SELECT COUNT(*) FROM sales_events WHERE signature_ok=0") == 1
        c0 = sqlite3.connect(db)
        rej = c0.execute("SELECT platform, event_type, received_at, transaction_id, amount, raw_redacted_json "
                         "FROM sales_events WHERE signature_ok=0").fetchone()
        c0.close()
        assert rej[0] == "hotmart" and rej[1] == "rechazado" and rej[2] and rej[3] is None and rej[4] is None, rej
        assert json.loads(rej[5]) == {"size_bytes": len(bad)}, rej[5]
        assert EMAIL not in rej[5] and "e2" not in rej[5] and "T2" not in rej[5]
        srv.log_invalid = False
        st, _ = req(port, body=bad, headers={})
        assert st == 401
        assert count(db, "SELECT COUNT(*) FROM sales_events WHERE signature_ok=0") == 1
        # cuerpo mal formado: 400 y el servidor sigue vivo
        st, _ = req(port, body=b"{no es json", headers=good)
        assert st == 400, st
        st, _ = req(port, body=json.dumps({"id": "e3", "tx": "T3", "amount": 10.0}).encode(), headers=good)
        assert st == 200
        assert count(db, "SELECT COUNT(*) FROM sales") == 2
        # JSON valido pero sin campos esperados: 400 (KeyError del adaptador), sigue vivo
        st, _ = req(port, body=b"[]", headers=good)
        assert st == 400
        # sin Content-Length: 400
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.putrequest("POST", "/webhook/hotmart")
        c.endheaders()
        assert c.getresponse().status == 400
        c.close()
        # demasiado grande: 413
        st, _ = req(port, body=b"x" * 6000, headers=good)
        assert st == 413
        # metodos y rutas
        assert req(port, "GET", "/webhook/hotmart")[0] == 405
        assert req(port, "PUT", "/webhook/hotmart")[0] == 405
        assert req(port, "POST", "/otra", b"{}", good)[0] == 404
        assert req(port, "POST", "/webhook/gumroad", b"{}", good)[0] == 404  # sin secreto configurado
        assert req(port, "POST", "/webhook/inventada", b"{}", good)[0] == 404
        # sigue respondiendo
        st, _ = req(port, body=json.dumps({"id": "e4", "tx": "T4", "amount": 5.0}).encode(), headers=good)
        assert st == 200
        # query con secreto no aparece en logs
        req(port, "POST", "/webhook/hotmart?k=" + SECRET, b"{x", good)
    finally:
        sys.stderr = old_err
        srv.shutdown()
        srv.server_close()
        t.join(timeout=5)
    logs = err.getvalue()
    assert SECRET not in logs and EMAIL not in logs and "k=" not in logs, logs
    # nada de emails en la base
    assert count(db, "SELECT COUNT(*) FROM sales_events WHERE raw_redacted_json LIKE '%@%'") == 0
    shutil.rmtree(TMP, ignore_errors=True)
    print("OK sales_webhook: todas las pruebas pasaron")
    return 0


if __name__ == "__main__":
    sys.exit(main())
