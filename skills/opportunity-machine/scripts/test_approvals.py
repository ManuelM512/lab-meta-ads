#!/usr/bin/env python3
"""Tests de approvals (script plano con assert). Sin red. DB temporal en .tmp_test_approvals."""
import contextlib
import io
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approvals as ap  # noqa: E402
import intel_db  # noqa: E402

TMP = HERE / ".tmp_test_approvals"


def raises(exc, fn, *a, **k) -> None:
    try:
        fn(*a, **k)
    except exc:
        return
    raise AssertionError(f"no lanzo {exc.__name__}")


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        dbp = TMP / "intel.db"
        conn = intel_db.connect(dbp)
        try:
            snap = {"b": 2, "a": "ñ"}
            assert ap.content_hash({"a": "ñ", "b": 2}) == ap.content_hash(snap)  # orden de claves irrelevante
            i1 = ap.request(conn, "n", "transfer", 1, "elegir_traslado", snap)
            assert ap.request(conn, "n", "transfer", 1, "elegir_traslado", snap) == i1  # idempotente
            assert len(ap.pending(conn)) == 1 and len(ap.pending(conn, "otro")) == 0

            # contenido nuevo caduca la pendiente previa
            i2 = ap.request(conn, "n", "transfer", 1, "elegir_traslado", {"a": 2})
            assert i2 != i1
            assert conn.execute("SELECT status FROM approvals WHERE id=?", (i1,)).fetchone()[0] == "caducado"
            assert [p["id"] for p in ap.pending(conn)] == [i2]

            # gate que no corresponde al sujeto
            raises(ValueError, ap.request, conn, "n", "asset", 1, "elegir_traslado", snap)
            raises(ValueError, ap.request, conn, "n", "asset", 1, "no_existe", snap)

            # decide: validaciones
            raises(ValueError, ap.decide, conn, i2, "aprobado", "maquina")
            raises(ValueError, ap.decide, conn, i2, "aprobado", "  ")
            raises(ValueError, ap.decide, conn, i2, "rechazado", "ana")  # sin nota
            raises(ValueError, ap.decide, conn, i2, "pendiente", "ana")
            assert not ap.is_approved(conn, "transfer", 1, "elegir_traslado", {"a": 2})

            out = ap.decide(conn, i2, "aprobado", "ana", note="ok")
            assert out["status"] == "aprobado" and out["decided_by"] == "ana" and out["simulated"] == 0
            assert ap.is_approved(conn, "transfer", 1, "elegir_traslado", {"a": 2})
            assert not ap.is_approved(conn, "transfer", 1, "elegir_traslado", {"a": 3})  # otro hash
            assert not ap.is_approved(conn, "transfer", 2, "elegir_traslado", {"a": 2})
            assert ap.pending(conn) == []
            raises(ValueError, ap.decide, conn, i2, "rechazado", "ana", "tarde")  # ya decidida

            # simulada
            s = ap.request(conn, "n", "asset", 5, "aprobar_pieza", {"x": 1})
            ap.decide(conn, s, "aprobado", "sim", simulated=True)
            assert ap.is_approved(conn, "asset", 5, "aprobar_pieza", {"x": 1})
            assert not ap.is_approved(conn, "asset", 5, "aprobar_pieza", {"x": 1}, allow_simulated=False)

            # rechazo con nota
            r = ap.request(conn, "n", "claim", 9, "aprobar_promesa", {"t": "x"})
            assert ap.decide(conn, r, "rechazado", "ana", "no probado")["status"] == "rechazado"
            assert not ap.is_approved(conn, "claim", 9, "aprobar_promesa", {"t": "x"})

            # contenido A -> B -> A: la pendiente de B caduca y la de A (caducada sin decidir) se reabre
            ra = ap.request(conn, "n", "transfer", 901, "elegir_traslado", {"v": "A"})
            rb = ap.request(conn, "n", "transfer", 901, "elegir_traslado", {"v": "B"})
            assert ap.request(conn, "n", "transfer", 901, "elegir_traslado", {"v": "A"}) == ra
            st = {r[0]: r[1] for r in conn.execute("SELECT id, status FROM approvals WHERE subject_id=901")}
            assert st == {ra: "pendiente", rb: "caducado"}, st
            # una ya aprobada no se reabre; la pendiente del otro contenido caduca
            ap.decide(conn, ra, "aprobado", "ana")
            rc = ap.request(conn, "n", "transfer", 901, "elegir_traslado", {"v": "C"})
            assert ap.request(conn, "n", "transfer", 901, "elegir_traslado", {"v": "A"}) == ra
            st = {r[0]: r[1] for r in conn.execute("SELECT id, status FROM approvals WHERE subject_id=901")}
            assert st[ra] == "aprobado" and st[rc] == "caducado", st
            assert ap.is_approved(conn, "transfer", 901, "elegir_traslado", {"v": "A"})

            # CLI
            p = ap.request(conn, "n", "experiment", 3, "aprobar_plan_test", {"k": 1})
        finally:
            conn.close()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert ap.main(["pending", "--db", str(dbp)]) == 0
        assert '"aprobar_plan_test"' in buf.getvalue()
        with contextlib.redirect_stderr(io.StringIO()):
            assert ap.main(["reject", "--id", str(p), "--by", "ana", "--note", "", "--db", str(dbp)]) == 2
            assert ap.main(["approve", "--id", str(p), "--by", "maquina", "--db", str(dbp)]) == 2
        with contextlib.redirect_stdout(io.StringIO()):
            assert ap.main(["approve", "--id", str(p), "--by", "ana", "--note", "ok", "--db", str(dbp)]) == 0
        print("test_approvals OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
