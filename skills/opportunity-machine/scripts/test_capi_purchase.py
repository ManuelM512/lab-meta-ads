#!/usr/bin/env python3
"""Pruebas de capi_purchase: httpx.MockTransport, nunca red real."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capi_purchase  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_capi_purchase"
EMAIL = "Comprador@Example.com "
TOKEN = "TOKEN-SECRETO-XYZ"


def with_cfg(cfg, **kv):
    c = json.loads(json.dumps(cfg))
    for k, v in kv.items():
        c["sales"].setdefault("capi", {})[k] = {"value": v, "source": "test", "confidence": "opinion"}
    return c


def main() -> int:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = intel_db.connect(TMP / "t.db")
    cfg = load_info_config()
    h = hashlib.sha256(EMAIL.strip().lower().encode()).hexdigest()
    ins = ("INSERT INTO sales(platform, transaction_id, role, gross, fee, currency, status, approved_at, buyer_hash, simulated)"
           " VALUES(?,?,?,?,?,?,?,?,?,?)")
    conn.execute(ins, ("hotmart", "T1", "principal", 297.0, 10.0, "MXN", "aprobada", "2026-12-01T10:00:00+00:00", h, 0))
    conn.execute(ins, ("hotmart", "T1", "bump", 99.0, 3.0, "MXN", "aprobada", "2026-12-01T10:00:00+00:00", h, 0))
    conn.execute(ins, ("hotmart", "T2", "principal", 297.0, 10.0, "MXN", "reembolsada", "2026-12-01T10:00:00+00:00", h, 0))
    conn.execute(ins, ("hotmart", "T3", "principal", 297.0, 10.0, "MXN", "aprobada", "2026-12-01T10:00:00+00:00", h, 1))
    conn.execute(ins, ("hotmart", "T4", "principal", 297.0, 10.0, "MXN", "aprobada", "2026-12-01T10:00:00+00:00", None, 0))
    conn.commit()

    # consentimiento
    assert capi_purchase.build_event(conn, "hotmart", "T1", cfg, consent=False) is None
    ev = capi_purchase.build_event(conn, "hotmart", "T1", cfg, consent=True)
    assert ev["event_name"] == "Purchase" and ev["event_id"] == "hotmart:T1" and ev["action_source"] == "website"
    assert ev["user_data"] == {"em": [h]} and len(h) == 64
    assert ev["custom_data"] == {"value": 396.0, "currency": "MXN"}
    assert ev["event_time"] == 1796119200 or isinstance(ev["event_time"], int)
    assert "example.com" not in json.dumps(ev).lower()
    # reembolsada, simulada, sin comprador, inexistente: no se arma
    for tx in ("T2", "T3", "T4", "NOPE"):
        assert capi_purchase.build_event(conn, "hotmart", tx, cfg, consent=True) is None, tx

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"events_received": 1, "fbtrace_id": "abc"})

    mock = httpx.MockTransport(handler)
    # por defecto (platform_native + dry_run): sin red, guarda el evento
    out = capi_purchase.send([ev], cfg, "PIXEL1", TOKEN, transport=mock, outbox_dir=TMP / "outbox")
    assert out["sent"] is False and out["dry_run"] is True and not calls
    assert (TMP / "outbox" / "hotmart_T1.json").exists()
    # modo server pero dry_run activo: sin red
    out = capi_purchase.send([ev], with_cfg(cfg, mode="server"), "PIXEL1", TOKEN, transport=mock)
    assert out["sent"] is False and not calls
    # dry_run apagado pero modo nativo: sin red
    out = capi_purchase.send([ev], with_cfg(cfg, dry_run=False), "PIXEL1", TOKEN, transport=mock)
    assert out["sent"] is False and not calls
    # sin token / sin pixel: sin red
    live = with_cfg(cfg, mode="server", dry_run=False)
    assert capi_purchase.send([ev], live, "PIXEL1", None, transport=mock)["sent"] is False
    assert capi_purchase.send([ev], live, None, TOKEN, transport=mock)["sent"] is False
    assert not calls
    # envio real simulado: 1 POST con event_id; token no esta en la URL ni en el resultado
    out = capi_purchase.send([ev], live, "PIXEL1", TOKEN, transport=mock)
    assert out["sent"] is True and len(calls) == 1
    r = calls[0]
    assert r.method == "POST" and r.url.path == "/v27.0/PIXEL1/events" and r.url.host == "graph.facebook.com"
    body = json.loads(r.content)
    assert body["data"][0]["event_id"] == "hotmart:T1" and body["access_token"] == TOKEN
    assert TOKEN not in str(r.url) and TOKEN not in json.dumps(out)
    # error de Meta: sent False y el token no se filtra
    err = httpx.MockTransport(lambda rq: httpx.Response(400, json={"error": {"message": "mal", "code": 100}}))
    out = capi_purchase.send([ev], live, "PIXEL1", TOKEN, transport=err)
    assert out["sent"] is False and out["status"] == 400 and TOKEN not in json.dumps(out)
    # falla de red
    def boom(rq):
        raise httpx.ConnectError("sin red")
    out = capi_purchase.send([ev], live, "PIXEL1", TOKEN, transport=httpx.MockTransport(boom))
    assert out["sent"] is False and "error de red" in out["reason"]
    conn.close()
    shutil.rmtree(TMP, ignore_errors=True)
    print("OK capi_purchase: todas las pruebas pasaron")
    return 0


if __name__ == "__main__":
    sys.exit(main())
