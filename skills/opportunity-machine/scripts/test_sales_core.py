#!/usr/bin/env python3
"""Tests de sales_core y sales_sim (script plano con assert, sin red)."""
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_config as ic  # noqa: E402
import intel_db  # noqa: E402
import sales_core as sc  # noqa: E402
import sales_sim as sim  # noqa: E402

TMP = HERE / ".tmp_test_sales_core"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
cfg = ic.load_info_config()
approx = lambda a, b, tol=1e-6: abs(a - b) <= tol


def fresh(name):
    conn = intel_db.connect(TMP / f"{name}.db")
    conn.execute("INSERT INTO info_offers(id, niche_slug, platform, currency, price, guarantee_days) VALUES(1,'n1','hotmart','USD',27,7)")
    conn.commit()
    sim.register_products(conn, 1, "hotmart")
    return conn


def counts(conn):
    return dict(conn.execute("SELECT status, COUNT(*) FROM sales GROUP BY status").fetchall())


fee = lambda p: 0.099 * p + 0.50

# --- escenario principal: 20 pedidos, bump 30 %, 2 reembolsos, 1 contracargo, 3 duplicados
conn = fresh("main")
evs = sim.generate(1, 20, 0.3, 2, 1, 3, "hotmart", "USD", 27.0, 9.0, ["A1", "A2"], 7, "2026-12-01")
purchases = [e for e in evs if e["type"] == "compra_aprobada"]
assert len(purchases) == 26 + 3, len(purchases)
r = sc.ingest_events(conn, evs, cfg, "sim", True, simulated=True)
assert r["duplicates"] == 3 and r["errors"] == 0 and r["orphans"] == 0, r
rows = conn.execute("SELECT role, COUNT(*) FROM sales GROUP BY role").fetchall()
assert dict(rows) == {"principal": 20, "bump": 6}, rows
assert conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 26
st = counts(conn)
refunded_events = [e for e in evs if e["type"] == "reembolso"]
charged_events = [e for e in evs if e["type"] == "contracargo"]
assert len({e["transaction_id"] for e in refunded_events}) == 2 and len({e["transaction_id"] for e in charged_events}) == 1
assert st.get("reembolsada") == len(refunded_events) and st.get("contracargo") == len(charged_events), st
assert sum(st.values()) == 26  # el reembolso no crea filas
assert conn.execute("SELECT COUNT(*) FROM sales WHERE offer_id IS NULL").fetchone()[0] == 0
assert conn.execute("SELECT COUNT(*) FROM sales WHERE simulated=1").fetchone()[0] == 26
assert conn.execute("SELECT COUNT(DISTINCT utm_content) FROM sales").fetchone()[0] <= 2

# idempotencia: el mismo lote otra vez no cambia nada
before = conn.execute("SELECT * FROM sales ORDER BY id").fetchall()
n_events = conn.execute("SELECT COUNT(*) FROM sales_events").fetchone()[0]
r2 = sc.ingest_events(conn, evs, cfg, "sim", True, simulated=True)
assert r2["new"] == 0 and r2["duplicates"] == len(evs), r2
assert [tuple(x) for x in conn.execute("SELECT * FROM sales ORDER BY id").fetchall()] == [tuple(x) for x in before]
assert conn.execute("SELECT COUNT(*) FROM sales_events").fetchone()[0] == n_events

# net manual desde los eventos (sin pasar por el libro): comision conservada en reembolsos y contracargos
uniq = {e["event_id"]: e for e in purchases}.values()
gross = sum(e["amount"] for e in uniq)
fees = sum(fee(e["amount"]) for e in uniq)
refunds = sum(e["amount"] for e in refunded_events)
charges = sum(e["amount"] for e in charged_events)
s = sc.summary(conn, cfg)["USD"]
assert s["orders"] == 20 and approx(s["gross"], gross) and approx(s["fees"], fees), (s, gross, fees)
assert approx(s["refunds"], refunds) and approx(s["chargebacks"], charges)
assert approx(s["net"], gross - fees - refunds - charges), s
assert approx(s["aov"], gross / 20) and approx(s["bump_take_rate"], 0.3)
assert approx(s["refund_rate"], 2 / 20) and approx(s["chargeback_rate"], 1 / 20) and s["unmapped"] == 0
assert s["provisional_orders"] == 0  # las ventas de diciembre ya pasaron su garantia respecto de "ahora"
import datetime as dt  # noqa: E402
early = sc.summary(conn, cfg, now=dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc))["USD"]
assert 0 < early["provisional_orders"] <= 17, early
assert sc.summary(conn, cfg, offer_id=99) == {} and sc.summary(conn, cfg, niche_slug="n1")["USD"]["orders"] == 20
assert sc.summary(conn, cfg, since="2027-01-01") == {}
assert sc.summary(conn, cfg, include_simulated=False) == {}

# comision devuelta en reembolso (config True): solo cambia la comision de las filas reembolsadas
cfg_true = copy.deepcopy(cfg)
cfg_true["platforms"]["hotmart"]["fee_refunded_on_refund"]["value"] = True
conn_t = fresh("fee_true")
sc.ingest_events(conn_t, evs, cfg_true, "sim", True, simulated=True)
st_t = sc.summary(conn_t, cfg_true)["USD"]
assert approx(st_t["fees"], fees - sum(fee(e["amount"]) for e in refunded_events)), st_t
conn_t.close()

# privacidad: ningun email en la base, comprador solo como hash
assert conn.execute("SELECT COUNT(*) FROM sales_events WHERE raw_redacted_json LIKE '%@%'").fetchone()[0] == 0
dump = "\n".join(conn.iterdump())
assert "@example.com" not in dump and "Comprador" not in dump, "dato personal en la base"
h = conn.execute("SELECT buyer_hash FROM sales WHERE transaction_id=?", (purchases[0]["transaction_id"],)).fetchone()[0]
assert h == hashlib.sha256(purchases[0]["buyer_email"].encode()).hexdigest()
assert sc.buyer_hash("  Ana@Example.COM ") == hashlib.sha256(b"ana@example.com").hexdigest() and sc.buyer_hash("") is None
red = sc.redact({"buyer": {"Email": "a@b.co", "first_name": "A", "city": "X"}, "buyer_phone": "1", "note": "mail a@b.co ya",
                 "items": [{"cpf": "1", "ok": 2}], "tip": "t"}, cfg)
assert red == {"buyer": {"city": "X"}, "note": "mail [email] ya", "items": [{"ok": 2}], "tip": "t"}, red
conn.close()

# --- pendiente solo en sales_events; cancelada solo si estaba aprobada
conn = fresh("tipos")
base = dict(platform="hotmart", external_product_id="sim-hotmart-1-main", amount=27.0, currency="USD", fee=None,
            buyer_email="x@example.com", occurred_at="2026-12-01T10:00:00+00:00", utm_content=None, raw={"a": 1})
pend = dict(base, event_id="e1", transaction_id="T1", type="pendiente")
r = sc.ingest_events(conn, [pend], cfg, "t", True)
assert r["new"] == 1 and conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0
assert conn.execute("SELECT COUNT(*) FROM sales_events WHERE event_type='pendiente'").fetchone()[0] == 1
r = sc.ingest_events(conn, [dict(base, event_id="e2", transaction_id="T1", type="cancelada")], cfg, "t", True)
assert r["ignored"] == 1 and conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0
sc.ingest_events(conn, [dict(base, event_id="e3", transaction_id="T2", type="compra_aprobada")], cfg, "t", True)
sc.ingest_events(conn, [dict(base, event_id="e4", transaction_id="T2", type="cancelada")], cfg, "t", True)
assert counts(conn) == {"cancelada": 1}
assert sc.summary(conn, cfg) == {}  # las canceladas no cuentan
# una compra con otro event_id sobre una fila ya reembolsada no la reabre
sc.ingest_events(conn, [dict(base, event_id="e5", transaction_id="T3", type="compra_aprobada")], cfg, "t", True)
sc.ingest_events(conn, [dict(base, event_id="e6", transaction_id="T3", type="reembolso", occurred_at="2026-12-02T00:00:00+00:00")],
                 cfg, "t", True)
sc.ingest_events(conn, [dict(base, event_id="e7", transaction_id="T3", type="compra_aprobada")], cfg, "t", True)
assert counts(conn)["reembolsada"] == 1 and conn.execute("SELECT refunded_at FROM sales WHERE transaction_id='T3'").fetchone()[0]
# errores: sin transaccion o sin monto no entran, sin excepcion
r = sc.ingest_events(conn, [dict(base, event_id="e8", transaction_id=None, type="reembolso"),
                            dict(base, event_id="e9", transaction_id="T9", type="compra_aprobada", amount=None), "x",
                            dict(base, event_id="e10", transaction_id="T10", type="rareza")], cfg, "t", True)
assert r["errors"] == 3 and r["ignored"] == 1, r
# producto sin mapear: rol principal, oferta NULL, aviso
r = sc.ingest_events(conn, [dict(base, event_id="e11", transaction_id="T11", type="compra_aprobada",
                                 external_product_id="ajeno")], cfg, "t", True)
assert any("sin mapear" in m for m in r["messages"]) and sc.summary(conn, cfg)["USD"]["unmapped"] == 1
# firma invalida: se registra y no toca el libro; luego llega valido y se aplica
bad = dict(base, event_id="e12", transaction_id="T12", type="compra_aprobada")
r = sc.ingest_events(conn, [bad], cfg, "t", False)
assert r["ignored"] == 1 and conn.execute("SELECT COUNT(*) FROM sales WHERE transaction_id='T12'").fetchone()[0] == 0
assert conn.execute("SELECT signature_ok FROM sales_events WHERE event_id='e12'").fetchone()[0] == 0
sc.ingest_events(conn, [bad], cfg, "t", True)
assert conn.execute("SELECT COUNT(*) FROM sales WHERE transaction_id='T12'").fetchone()[0] == 1
sc.ingest_events(conn, [bad], cfg, "t", True)
assert conn.execute("SELECT COUNT(*) FROM sales WHERE transaction_id='T12'").fetchone()[0] == 1
conn.close()

# --- un reembolso que llega antes que su compra se resuelve en la misma corrida; entre corridas tambien
conn = fresh("huerfano")
one = sim.generate(1, 3, 0.0, 1, 0, 0, "hotmart", "USD", 27.0, 9.0, None, 3, "2026-12-01")
reordered = [e for e in one if e["type"] != "compra_aprobada"] + [e for e in one if e["type"] == "compra_aprobada"]
assert reordered[0]["type"] == "reembolso"
r = sc.ingest_events(conn, reordered, cfg, "sim", True, simulated=True)
assert r["orphans"] == 0 and counts(conn) == {"aprobada": 2, "reembolsada": 1}, (r, counts(conn))
conn2 = fresh("huerfano2")
ref = [e for e in one if e["type"] == "reembolso"]
r = sc.ingest_events(conn2, ref, cfg, "sim", True, simulated=True)
assert r["orphans"] == 1 and conn2.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0
sc.ingest_events(conn2, [e for e in one if e["type"] == "compra_aprobada"], cfg, "sim", True, simulated=True)
assert counts(conn2) == {"aprobada": 2, "reembolsada": 1}, counts(conn2)
conn.close()
conn2.close()

# --- bandeja: simulador, json firmado ausente de adaptador, csv invalido, archivos invalidos
conn = fresh("bandeja")
inbox = TMP / "inbox"
path = sim.write_inbox(evs, inbox)
assert path.name.endswith(".events.json")
(inbox / "roto.events.json").write_text("{no es json", encoding="utf-8")
(inbox / "desconocida-1.csv").write_text("a,b\n", encoding="utf-8")
(inbox / "nota.txt").write_text("ignorado", encoding="utf-8")
(inbox / "hotmart-ventas.csv").write_text("a,b\n", encoding="utf-8")
(inbox / "evento.json").write_text(json.dumps({"platform": "hotmart", "headers": {}, "body": {"event": "X"}}), encoding="utf-8")
res = sc.ingest_inbox(conn, inbox, cfg)
assert res["new"] == len(evs) - 3 and res["duplicates"] == 3 and res["processed"] == 1, res
assert (inbox / "procesados" / path.name).exists() and not path.exists()
assert (inbox / "errores" / "roto.events.json").exists() and (inbox / "errores" / "roto.events.json.err.txt").exists()
assert (inbox / "errores" / "desconocida-1.csv.err.txt").exists()
assert (inbox / "nota.txt").exists()
assert res["failed"] >= 2 and res["failed"] + len(res["pending_adapter"]) == 4, res  # sin adaptador de Hotmart: pendientes
if res["pending_adapter"]:  # adaptador de Hotmart aun no creado: los archivos se conservan, el estado lo declara
    assert (inbox / "evento.json").exists() and (inbox / "hotmart-ventas.csv").exists()
assert counts(conn)["aprobada"] + counts(conn)["reembolsada"] + counts(conn)["contracargo"] == 26

# --- etapa: sin bandeja -> skipped; con bandeja -> ok/partial y resumen
def ctx_for(conn, ddir, inbox_arg=None):
    return SimpleNamespace(args=SimpleNamespace(sales_inbox=inbox_arg), conn=conn, ddir=ddir, info_cfg=cfg)

empty_dir = TMP / "ddir_vacio"
empty_dir.mkdir()
out = sc.run_stage(ctx_for(conn, empty_dir))
assert out["status"] == "skipped", out
(empty_dir / "sales-inbox").mkdir()
sim.write_inbox(sim.generate(1, 2, 0.0, 0, 0, 0, "hotmart", "USD", 27.0, 9.0, None, 99, "2026-12-03"), empty_dir / "sales-inbox")
out = sc.run_stage(ctx_for(conn, empty_dir))
assert out["status"] == "ok" and out["data"]["ingest"]["new"] == 2 and out["data"]["summary"]["USD"]["orders"] == 22, out
out = sc.run_stage(ctx_for(conn, empty_dir, str(TMP / "no-existe")))
assert out["status"] == "skipped"
try:
    sc.load_adapter("paypal")
    raise AssertionError("debia fallar")
except ValueError:
    pass
conn.close()

shutil.rmtree(TMP, ignore_errors=True)
print("test_sales_core: OK")
