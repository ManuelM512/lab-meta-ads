#!/usr/bin/env python3
"""Pruebas de decide.py (M9-P1): python test_decide.py"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decide  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = Path(__file__).resolve().parent / ".tmp_test_decide"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
CFG = load_info_config()
conn = intel_db.connect(TMP / "t.db")
conn.execute("INSERT INTO niches(slug, name) VALUES('n1','N')")
for _ in range(3):
    conn.execute("INSERT INTO info_products(niche_slug, name, lifecycle) VALUES('n1','P','en_creacion')")
conn.execute("INSERT INTO info_offers(product_id, niche_slug, currency, price) VALUES(1,'n1','MXN',47)")
conn.execute("INSERT INTO experiments(niche_slug, info_offer_id, status) VALUES('n1',1,'EN_CURSO')")
conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, action, rule_id) VALUES('2026-12-01','111','apagar','R1')")
conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, action, rule_id) VALUES('2026-12-01','222','mantener','R2')")
for i, sim in enumerate([0, 0, 1]):
    conn.execute("INSERT INTO sales(platform, transaction_id, role, offer_id, gross, currency, status, simulated) "
                 "VALUES('h',?,'principal',1,10,'MXN','aprobada',?)", (f"T{i}", sim))
conn.commit()


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


def lc(i):
    return conn.execute("SELECT lifecycle FROM info_products WHERE id=?", (i,)).fetchone()[0]


assert raises(decide.record, conn, "product", 1, "abandonar", "ana", "", info_cfg=CFG)
assert raises(decide.record, conn, "product", 1, "abandonar", "maquina", "motivo", info_cfg=CFG)
assert raises(decide.record, conn, "product", 1, "apagar", "ana", "motivo", info_cfg=CFG)
assert raises(decide.record, conn, "cosa", 1, "x", "ana", "motivo", info_cfg=CFG)
assert raises(decide.record, conn, "product", 1, "abandonar", "ana", "m", lesson="x", lesson_scope="otro", info_cfg=CFG)
assert conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0 and lc(1) == "en_creacion"

did = decide.record(conn, "product", 1, "abandonar", "ana", "no vende", info_cfg=CFG)
assert lc(1) == "abandonado"
assert conn.execute("SELECT niche_slug, decided_by FROM decisions WHERE id=?", (did,)).fetchone()[:] == ("n1", "ana")
decide.record(conn, "product", 2, "validar", "ana", "ok", info_cfg=CFG)
assert lc(2) == "validado"
decide.record(conn, "product", 3, "escalar", "ana", "sube", info_cfg=CFG)
assert lc(3) == "escalando"
assert "+20-30 %" in conn.execute("SELECT evidence_json FROM decisions WHERE subject_id=3").fetchone()[0]

# aprendizaje: una fila, con pedidos reales (excluye el simulado)
d = decide.record(conn, "experiment", 1, "matar", "ana", "cpa alto", lesson="plantillas MX: CPA alto",
                  lesson_scope="formato", info_cfg=CFG)
row = conn.execute("SELECT * FROM learnings").fetchall()
assert len(row) == 1 and row[0]["rule"] == "plantillas MX: CPA alto" and row[0]["scope"] == "formato"
assert row[0]["evidence_level"] == f"decision:{d}" and row[0]["n"] == 2 and row[0]["source_experiment_id"] == 1
st = conn.execute("SELECT status, ended_at FROM experiments WHERE id=1").fetchone()
assert st[0] == "MATADO" and st[1]
decide.record(conn, "experiment", 1, "iterar", "ana", "otro angulo", info_cfg=CFG)
assert conn.execute("SELECT status FROM experiments WHERE id=1").fetchone()[0] == "ITERANDO"
assert len(conn.execute("SELECT * FROM learnings").fetchall()) == 1

# una persona valida el experimento: estado VALIDADO, cierre con fecha y aprendizaje con pedidos reales
dv = decide.record(conn, "experiment", 1, "validado", "ana", "cumple el equilibrio", lesson="kit MX valida",
                   lesson_scope="formato", info_cfg=CFG)
sv = conn.execute("SELECT status, ended_at FROM experiments WHERE id=1").fetchone()
assert sv[0] == "VALIDADO" and sv[1]
assert conn.execute("SELECT decision, decided_by, simulated FROM decisions WHERE id=?", (dv,)).fetchone()[:] == ("validado", "ana", 0)
lv = conn.execute("SELECT rule, n, evidence_level FROM learnings ORDER BY id DESC LIMIT 1").fetchone()
assert tuple(lv) == ("kit MX valida", 2, f"decision:{dv}")
# mensajes con ortografía completa (los lee una persona)
try:
    decide.record(conn, "experiment", 1, "apagar", "ana", "x", info_cfg=CFG)
except ValueError as exc:
    assert "decisión inválida" in str(exc), exc
else:
    raise AssertionError("debía fallar")

# recomendacion enlazada
d = decide.record(conn, "recommendation", 1, "aceptar", "ana", "de acuerdo", info_cfg=CFG)
r = conn.execute("SELECT status, decision_id FROM ad_recommendations WHERE id=1").fetchone()
assert tuple(r) == ("aceptada", d)
d = decide.record(conn, "recommendation", 2, "descartar", "ana", "no", info_cfg=CFG)
assert tuple(conn.execute("SELECT status, decision_id FROM ad_recommendations WHERE id=2").fetchone()) == ("descartada", d)
assert conn.execute("SELECT recommendation_id FROM decisions WHERE id=?", (d,)).fetchone()[0] == 2

# ad escalar: solo registro, sin red
import httpx  # noqa: E402


class Boom:
    def __init__(self, *a, **k):
        raise AssertionError("no debe tocar la red")


orig = httpx.Client
httpx.Client = Boom
try:
    conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, action, rule_id) VALUES('2026-12-02','333','escalar','R3')")
    conn.commit()
    d = decide.record(conn, "ad", 333, "escalar", "ana", "va bien", recommendation_id=3, info_cfg=CFG)
finally:
    httpx.Client = orig
assert tuple(conn.execute("SELECT status, decision_id FROM ad_recommendations WHERE id=3").fetchone()) == ("aceptada", d)
assert len(decide.list_decisions(conn)) == 9
assert decide.main(["list", "--db", str(TMP / "t.db")]) == 0
assert decide.main(["record", "--subject", "product", "--id", "1", "--decision", "seguir", "--by", "maquina",
                    "--why", "x", "--db", str(TMP / "t.db")]) == 2
conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("test_decide OK")
