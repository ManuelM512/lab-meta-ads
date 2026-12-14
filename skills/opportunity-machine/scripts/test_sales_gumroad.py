#!/usr/bin/env python3
"""Tests de sales_gumroad (script plano con assert, sin red)."""
import copy
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_config as ic  # noqa: E402
import intel_db  # noqa: E402
import sales_core as sc  # noqa: E402
import sales_gumroad as sg  # noqa: E402

TMP = HERE / ".tmp_test_sales_gumroad"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
cfg = ic.load_info_config()


def raises(fn, *a):
    try:
        fn(*a)
    except ValueError as exc:
        return str(exc)
    raise AssertionError("se esperaba ValueError")


def strip_raw(ev):
    return {k: v for k, v in ev.items() if k != "raw"}


base = {"platform": "gumroad", "event_id": "AbC123==:compra_aprobada", "transaction_id": "AbC123==", "type": "compra_aprobada",
        "external_product_id": "prod_9", "amount": 27.0, "currency": "USD", "fee": None, "buyer_email": "Ana@Example.com",
        "occurred_at": "2026-12-01T10:00:00Z", "utm_content": "ad_77"}

# --- verify
assert sg.verify({"x-query-string": "k=s3cret"}, b"", "s3cret") is True
assert sg.verify({"X-Original-URI": "/webhook/gumroad?foo=1&k=s3cret"}, b"", "s3cret") is True
assert sg.verify({"k": "s3cret"}, b"", "s3cret") is True
assert sg.verify({}, b"sale_id=1&k=s3cret", "s3cret") is True
assert sg.verify({"x-query-string": "k=otro"}, b"", "s3cret") is False
assert sg.verify({}, b"sale_id=1", "s3cret") is False
assert sg.verify({"x-query-string": "k="}, b"", "") is False  # secreto vacio, ambos vacios: False
assert sg.verify({"x-query-string": "k=s3cret"}, b"", "") is False

# --- ida y vuelta del payload sintetico (compra, reembolso, contracargo)
for t in ("compra_aprobada", "reembolso", "contracargo"):
    ev = dict(base, type=t, event_id=f"AbC123==:{t}")
    payload = sg.sample_payload(ev, cfg)
    assert payload["_synthetic"] is True
    out = sg.parse(sg.encode_payload(payload), {}, cfg)
    assert len(out) == 1 and strip_raw(out[0]) == ev, (t, strip_raw(out[0]))

# --- centavos y tipo derivado de los flags
form = b"sale_id=S1&product_id=p&price=2750&currency=usd&email=a%40b.co&refunded=false&disputed=false&sale_timestamp=2026-12-02T08:30:00Z"
ev = sg.parse(form, {}, cfg)[0]
assert ev["amount"] == 27.5 and ev["currency"] == "USD" and ev["type"] == "compra_aprobada" and ev["event_id"] == "S1:compra_aprobada"
ev = sg.parse(form.replace(b"refunded=false", b"refunded=true"), {}, cfg)[0]
assert ev["type"] == "reembolso" and ev["event_id"] == "S1:reembolso" and ev["amount"] == 27.5
ev = sg.parse(form.replace(b"refunded=false", b"refunded=true").replace(b"disputed=false", b"disputed=true"), {}, cfg)[0]
assert ev["type"] == "contracargo"
ev = sg.parse(form.replace(b"price=2750", b"price=1999"), {}, cfg)[0]
assert ev["amount"] == 19.99

# utm por clave con corchetes
ev = sg.parse(form + b"&url_params%5Butm_content%5D=ad_5", {}, cfg)[0]
assert ev["utm_content"] == "ad_5"

# --- privacidad: sin correo ni secreto en raw
ev = sg.parse(form + b"&k=s3cret&full_name=Ana+Perez", {}, cfg)[0]
dump = json.dumps(ev["raw"])
assert "@" not in dump and "s3cret" not in dump and "Perez" not in dump and "a%40b" not in dump
assert ev["buyer_email"] == "a@b.co"

# --- rechazos explicitos
assert "JSON" in raises(sg.parse, b'{"sale_id": 1}', {}, cfg)
raises(sg.parse, b"", {}, cfg)
raises(sg.parse, b"nada=1&otro=2", {}, cfg)
raises(sg.parse, form.replace(b"refunded=false", b"refunded=quizas"), {}, cfg)
raises(sg.parse, form.replace(b"2026-12-02T08:30:00Z", b"ayer"), {}, cfg)
bad = copy.deepcopy(cfg)
del bad["sales"]["gumroad"]["field_map"]
raises(sg.parse, form, {}, bad)
raises(sg.sample_payload, dict(base, type="pendiente"), cfg)

# --- campo obligatorio ausente: no hay excepcion, el error queda en sales_core
conn = intel_db.connect(TMP / "t.db")
no_id = sg.parse(b"product_id=p&price=1000&currency=usd&refunded=false&disputed=false&sale_timestamp=2026-12-02T08:30:00Z", {}, cfg)
assert no_id[0]["transaction_id"] is None
res = sc.ingest_events(conn, no_id, cfg, "test", True)
assert res["errors"] == 1 and res["new"] == 0 and "transaction_id" in res["messages"][0], res
no_price = sg.parse(b"sale_id=Z&product_id=p&currency=usd&refunded=false&disputed=false&sale_timestamp=2026-12-02T08:30:00Z", {}, cfg)
res = sc.ingest_events(conn, no_price, cfg, "test", True)
assert res["errors"] == 1, res

# --- integracion: load_adapter, ping valido -> libro; reembolso derivado del flag; duplicado
assert sc.load_adapter("gumroad") is sg
res = sc.ingest_events(conn, sg.parse(form, {}, cfg), cfg, "webhook", True)
assert res["new"] == 1 and res["errors"] == 0, res
res = sc.ingest_events(conn, sg.parse(form, {}, cfg), cfg, "webhook", True)
assert res["duplicates"] == 1, res
res = sc.ingest_events(conn, sg.parse(form.replace(b"refunded=false", b"refunded=true"), {}, cfg), cfg, "webhook", True)
assert res["new"] == 1
assert conn.execute("SELECT status FROM sales WHERE transaction_id='S1'").fetchone()[0] == "reembolsada"
dump = " ".join(r[0] or "" for r in conn.execute("SELECT raw_redacted_json FROM sales_events"))
assert "@" not in dump

# --- CSV
raises(sg.parse_csv, TMP / "x.csv", cfg)  # sin csv_columns
assert "configurar sales.gumroad.csv_columns" in raises(sg.parse_csv, TMP / "x.csv", cfg)
cfg2 = copy.deepcopy(cfg)
cfg2["sales"]["gumroad"]["csv_columns"]["value"] = {
    "sale_id": "ID", "product_id": "Product ID", "price": "Price", "currency": "Currency", "email": "Email",
    "refunded": "Refunded", "disputed": "Disputed", "sale_timestamp": "Date"}
csv_path = TMP / "gumroad-ventas.csv"
csv_path.write_text(
    "ID,Product ID,Price,Currency,Email,Refunded,Disputed,Date\n"
    "C1,p1,27.00,usd,x@y.com,false,false,2026-12-03T00:00:00Z\n"
    "C2,p1,27.00,usd,z@y.com,true,false,2026-12-04T00:00:00Z\n", encoding="utf-8")
evs = sg.parse_csv(csv_path, cfg2)
assert [e["type"] for e in evs] == ["compra_aprobada", "reembolso"] and evs[0]["amount"] == 27.0
assert evs[0]["event_id"] == "C1:compra_aprobada" and evs[1]["buyer_email"] == "z@y.com"
assert "@" not in json.dumps([e["raw"] for e in evs])
cfg2["sales"]["gumroad"]["csv_price_in_cents"] = {"value": False, "source": "t", "confidence": "opinion"}
assert sg.parse_csv(csv_path, cfg2)[0]["amount"] == 27.0
cfg2["sales"]["gumroad"]["csv_price_in_cents"]["value"] = True
assert sg.parse_csv(csv_path, cfg2)[0]["amount"] == 0.27
cfg2["sales"]["gumroad"]["csv_price_in_cents"]["value"] = False
raises(sg.parse_csv, csv_path, dict(cfg2, sales=dict(cfg2["sales"], gumroad=dict(
    cfg2["sales"]["gumroad"], csv_columns={"value": {"sale_id": "NoExiste", "product_id": "Product ID", "price": "Price",
                                                   "currency": "Currency", "sale_timestamp": "Date"},
                                            "source": "t", "confidence": "opinion"}))))

conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("OK test_sales_gumroad")
