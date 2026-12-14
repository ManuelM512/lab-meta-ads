#!/usr/bin/env python3
"""Tests de sales_hotmart (script plano con assert, sin red)."""
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_config as ic  # noqa: E402
import intel_db  # noqa: E402
import sales_core as sc  # noqa: E402
import sales_hotmart as hm  # noqa: E402

TMP = HERE / ".tmp_test_sales_hotmart"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
cfg = ic.load_info_config()
assert sc.load_adapter("hotmart") is hm

ev = {"platform": "hotmart", "event_id": "evt-1", "transaction_id": "HP100", "type": "compra_aprobada",
      "external_product_id": "555", "amount": 27.0, "currency": "USD", "fee": None, "buyer_email": "ana@example.com",
      "occurred_at": "2026-12-01T10:00:00+00:00", "utm_content": "ad7"}
payload = hm.sample_payload(ev, cfg)
assert payload["_synthetic"] is True and "sin confirmar" in payload["_unconfirmed"]
assert payload["data"]["purchase"]["approved_date"] == 1796119200000
raw = json.dumps(payload).encode()

# ida y vuelta
out = hm.parse(raw, {}, cfg)
assert len(out) == 1
got = {k: v for k, v in out[0].items() if k != "raw"}
assert got == ev, got
assert "@" not in json.dumps(out[0]["raw"]) and "ana" not in json.dumps(out[0]["raw"])
for t in ("reembolso", "contracargo", "cancelada", "pendiente"):
    e2 = dict(ev, type=t, event_id="e-" + t)
    assert {k: v for k, v in hm.parse(json.dumps(hm.sample_payload(e2, cfg)).encode(), {}, cfg)[0].items() if k != "raw"} == e2

# firma
H = "X-HOTMART-HOTTOK"
assert hm.verify({H: "s3cret"}, raw, "s3cret") is True
assert hm.verify({H.lower(): "s3cret"}, raw, "s3cret") is True
assert hm.verify({H: "otro"}, raw, "s3cret") is False
assert hm.verify({H: ""}, raw, "") is False and hm.verify({}, raw, "") is False
assert hm.verify({}, raw, "s3cret") is False
assert hm.verify({H: "é"}, raw, "s3cret") is False  # no ascii no revienta

# evento desconocido
unk = copy.deepcopy(payload)
unk["event"] = "ALGO_NUEVO"
evs, errs, ign = hm.parse_with_errors(json.dumps(unk).encode(), {}, cfg)
assert evs == [] and errs == [] and ign == ["ALGO_NUEVO"]

# falta transaccion: error registrado, sin excepcion
nt = copy.deepcopy(payload)
del nt["data"]["purchase"]["transaction"]
evs, errs, _ = hm.parse_with_errors(json.dumps(nt).encode(), {}, cfg)
assert len(errs) == 1 and "transaction" in errs[0] and evs[0]["transaction_id"] is None
conn = intel_db.connect(TMP / "t.db")
res = sc.ingest_events(conn, evs, cfg, "webhook:hotmart", True)
assert res["errors"] == 1 and conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0

# payload no reconocido: rechazo explicito
for bad in (b"no es json", b"[1,2]", b'{"foo": 1}'):
    try:
        hm.parse(bad, {}, cfg)
        raise AssertionError("debio fallar")
    except ValueError as exc:
        assert "no reconocido" in str(exc) or "JSON" in str(exc), exc

# campos editables: otro mapa cambia el resultado
alt = copy.deepcopy(cfg)
alt["sales"]["hotmart"]["field_map"]["value"]["transaction"] = "tx"
alt2 = dict(payload, tx="ALT9")
assert hm.parse(json.dumps(alt2).encode(), {}, alt)[0]["transaction_id"] == "ALT9"

# integracion con el libro, idempotente
r1 = sc.ingest_events(conn, hm.parse(raw, {}, cfg), cfg, "webhook:hotmart", True)
r2 = sc.ingest_events(conn, hm.parse(raw, {}, cfg), cfg, "webhook:hotmart", True)
assert r1["new"] == 1 and r2["duplicates"] == 1
row = conn.execute("SELECT buyer_hash, gross, utm_content FROM sales").fetchone()
assert row[0] == hashlib.sha256(b"ana@example.com").hexdigest() and row[1] == 27.0 and row[2] == "ad7"
assert "@" not in "".join(r[0] for r in conn.execute("SELECT raw_redacted_json FROM sales_events"))

# CSV
try:
    hm.parse_csv(TMP / "x.csv", cfg)
    raise AssertionError("debio fallar")
except ValueError as exc:
    assert "sales.hotmart.csv_columns" in str(exc)
ccfg = copy.deepcopy(cfg)
ccfg["sales"]["hotmart"]["csv_columns"]["value"] = {
    "event": "Estado", "transaction": "Transaccion", "product_id": "Producto", "amount": "Precio",
    "currency": "Moneda", "email": "Email", "occurred_at": "Fecha"}
ccfg["sales"]["hotmart"]["csv_event_map"] = {"value": {"Aprobado": "compra_aprobada"}, "source": "t", "confidence": "C"}
p = TMP / "hotmart-ventas.csv"
p.write_text("Estado;Transaccion;Producto;Precio;Moneda;Email;Fecha\n"
             "Aprobado;HP1;555;27,50;usd;b@example.com;2026-12-02T00:00:00Z\n"
             "Raro;HP2;555;1;usd;c@example.com;2026-12-02T00:00:00Z\n", encoding="utf-8")
ccfg["sales"]["hotmart"]["csv_delimiter"] = {"value": ";", "source": "t", "confidence": "C"}
ccfg["sales"]["hotmart"]["csv_decimal"] = {"value": ",", "source": "t", "confidence": "C"}
cev = hm.parse_csv(p, ccfg)
assert len(cev) == 1 and cev[0]["amount"] == 27.5 and cev[0]["currency"] == "USD"
assert cev[0]["event_id"] == "csv:HP1:compra_aprobada" and cev[0]["occurred_at"] == "2026-12-02T00:00:00+00:00"

conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("test_sales_hotmart: OK")
