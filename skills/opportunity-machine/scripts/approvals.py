#!/usr/bin/env python3
"""Aprobaciones humanas atadas al hash del contenido (M0-P1).

    request(conn, niche_slug, subject_type, subject_id, gate, snapshot, requested_by="maquina", note="") -> int
    decide(conn, approval_id, status, decided_by, note="", simulated=False) -> dict
    is_approved(conn, subject_type, subject_id, gate, snapshot, allow_simulated=True) -> bool
    pending(conn, niche_slug=None) -> list[dict]

CLI: pending | approve --id --by [--note] | reject --id --by --note ; todos con --db.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import now_iso  # noqa: E402

GATES = {"elegir_traslado": "transfer", "firmar_producto": "product_version", "aprobar_promesa": "claim",
         "aprobar_pieza": "asset", "aprobar_plan_test": "experiment"}


def content_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def request(conn: sqlite3.Connection, niche_slug: str, subject_type: str, subject_id: int, gate: str, snapshot: Any,
            requested_by: str = "maquina", note: str = "") -> int:
    """Pide una aprobacion. Idempotente por (sujeto, gate, hash). Un hash nuevo caduca las pendientes previas."""
    if gate not in GATES:
        raise ValueError(f"gate desconocido: {gate}")
    if GATES[gate] != subject_type:
        raise ValueError(f"el gate {gate} corresponde a {GATES[gate]}, no a {subject_type}")
    h = content_hash(snapshot)
    row = conn.execute("SELECT id FROM approvals WHERE subject_type=? AND subject_id=? AND gate=? AND snapshot_sha256=?",
                       (subject_type, subject_id, gate, h)).fetchone()
    if row:
        # El contenido volvio a una version ya vista: las pendientes de OTRO contenido dejan de valer, y si esta
        # habia caducado sin decidirse se reabre (si no, nadie la volveria a ver). Aprobada o rechazada queda igual.
        rid = int(row[0])
        conn.execute("UPDATE approvals SET status='caducado' WHERE subject_type=? AND subject_id=? AND gate=? "
                     "AND status='pendiente' AND id<>?", (subject_type, subject_id, gate, rid))
        conn.execute("UPDATE approvals SET status='pendiente', requested_at=?, requested_by=? "
                     "WHERE id=? AND status='caducado'", (now_iso(), requested_by, rid))
        conn.commit()
        return rid
    conn.execute("UPDATE approvals SET status='caducado' WHERE subject_type=? AND subject_id=? AND gate=? "
                 "AND status='pendiente'", (subject_type, subject_id, gate))
    cur = conn.execute(
        """INSERT INTO approvals(niche_slug, subject_type, subject_id, gate, snapshot_sha256, status, requested_by,
             requested_at, note, simulated) VALUES(?,?,?,?,?,'pendiente',?,?,?,0)""",
        (niche_slug, subject_type, subject_id, gate, h, requested_by, now_iso(), note))
    conn.commit()
    return int(cur.lastrowid)


def decide(conn: sqlite3.Connection, approval_id: int, status: str, decided_by: str, note: str = "",
           simulated: bool = False) -> dict:
    if status not in ("aprobado", "rechazado"):
        raise ValueError("status debe ser 'aprobado' o 'rechazado'")
    who = (decided_by or "").strip()
    if not who or who.lower() == "maquina":
        raise ValueError("decided_by no puede estar vacio ni ser 'maquina'")
    if status == "rechazado" and not (note or "").strip():
        raise ValueError("un rechazo exige nota")
    row = conn.execute("SELECT status FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if row is None:
        raise ValueError(f"aprobacion inexistente: {approval_id}")
    if row[0] != "pendiente":
        raise ValueError(f"la aprobacion {approval_id} ya no esta pendiente (estado: {row[0]})")
    conn.execute("UPDATE approvals SET status=?, decided_by=?, decided_at=?, note=?, simulated=? WHERE id=?",
                 (status, who, now_iso(), note or "", 1 if simulated else 0, approval_id))
    conn.commit()
    return dict(conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone())


def is_approved(conn: sqlite3.Connection, subject_type: str, subject_id: int, gate: str, snapshot: Any,
                allow_simulated: bool = True) -> bool:
    sql = ("SELECT 1 FROM approvals WHERE subject_type=? AND subject_id=? AND gate=? AND snapshot_sha256=? "
           "AND status='aprobado'")
    if not allow_simulated:
        sql += " AND COALESCE(simulated,0)=0"
    return conn.execute(sql, (subject_type, subject_id, gate, content_hash(snapshot))).fetchone() is not None


def pending(conn: sqlite3.Connection, niche_slug: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM approvals WHERE status='pendiente'", []
    if niche_slug:
        sql += " AND niche_slug=?"
        args.append(niche_slug)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Aprobaciones humanas")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pending")
    p.add_argument("--niche")
    p.add_argument("--db")
    for name in ("approve", "reject"):
        s = sub.add_parser(name)
        s.add_argument("--id", type=int, required=True)
        s.add_argument("--by", required=True)
        s.add_argument("--note", default="")
        s.add_argument("--db")
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    try:
        if a.cmd == "pending":
            print(json.dumps(pending(conn, a.niche), ensure_ascii=False, indent=2))
            return 0
        try:
            out = decide(conn, a.id, "aprobado" if a.cmd == "approve" else "rechazado", a.by, a.note)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
