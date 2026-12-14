#!/usr/bin/env python3
"""Decisiones humanas con su porqué (M9-P1).

    record(conn, subject_type, subject_id, decision, by, why, lesson="", lesson_scope="", evidence=None,
           recommendation_id=None, simulated=False) -> int

Solo una persona decide: ``by`` no puede ser ``maquina``. Una decision sobre un ``ad`` es solo registro: nunca toca Meta.

CLI:
    decide.py list [--db] [--niche]
    decide.py record --subject product --id 3 --decision abandonar --by X --why "..." [--lesson "..." --scope formato]
                     [--recommendation 12] [--db]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import now_iso  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

DECISIONS = {"product": ["abandonar", "seguir", "validar", "escalar"],
             "ad": ["apagar", "iterar_creativo", "mantener", "escalar"],
             "experiment": ["matar", "iterar", "seguir", "validado"],
             "recommendation": ["aceptar", "descartar"]}
LESSON_SCOPES = ("nicho", "formato", "pais", "plataforma", "angulo")

_PRODUCT_LIFECYCLE = {"abandonar": "abandonado", "validar": "validado", "escalar": "escalando"}
_EXPERIMENT_STATUS = {"matar": "MATADO", "validado": "VALIDADO", "iterar": "ITERANDO"}
SCALE_NOTE = "escalar a mano +20-30 %"


def _offer_ids(conn: sqlite3.Connection, subject_type: str, subject_id: int) -> list[int]:
    if subject_type == "product":
        return [int(r[0]) for r in conn.execute("SELECT id FROM info_offers WHERE product_id=?", (subject_id,))]
    if subject_type == "experiment":
        r = conn.execute("SELECT info_offer_id FROM experiments WHERE id=?", (subject_id,)).fetchone()
        return [int(r[0])] if r and r[0] is not None else []
    return []


def _real_orders(conn: sqlite3.Connection, subject_type: str, subject_id: int) -> int:
    ids = _offer_ids(conn, subject_type, subject_id)
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    row = conn.execute(f"SELECT COUNT(*) FROM sales WHERE offer_id IN ({marks}) AND role='principal' "
                       "AND status='aprobada' AND COALESCE(simulated,0)=0", ids).fetchone()
    return int(row[0])


def _niche_of(conn: sqlite3.Connection, subject_type: str, subject_id: int) -> str | None:
    table = {"product": "info_products", "experiment": "experiments"}.get(subject_type)
    if not table:
        return None
    r = conn.execute(f"SELECT niche_slug FROM {table} WHERE id=?", (subject_id,)).fetchone()
    return r[0] if r else None


def record(conn: sqlite3.Connection, subject_type: str, subject_id: int, decision: str, by: str, why: str,
           lesson: str = "", lesson_scope: str = "", evidence: Any = None, recommendation_id: int | None = None,
           simulated: bool = False, info_cfg: dict | None = None) -> int:
    """Registra la decision, aplica su efecto y devuelve el id en ``decisions``. ``ValueError`` si no es valida."""
    if subject_type not in DECISIONS:
        raise ValueError(f"tipo de sujeto desconocido: {subject_type}")
    if decision not in DECISIONS[subject_type]:
        raise ValueError(f"decisión inválida para {subject_type}: {decision} (opciones: {', '.join(DECISIONS[subject_type])})")
    who = (by or "").strip()
    if not who or who.lower() == "maquina":
        raise ValueError("by no puede estar vacío ni ser 'maquina'")
    cfg = info_cfg if info_cfg is not None else _safe_cfg()
    if val(cfg, "board.decisions_require_why", True) and not (why or "").strip():
        raise ValueError("la decisión exige un porqué (why)")
    if lesson and lesson_scope not in LESSON_SCOPES:
        raise ValueError(f"lesson_scope debe ser uno de: {', '.join(LESSON_SCOPES)}")
    subject_id = int(subject_id)
    if subject_type == "recommendation":
        recommendation_id = subject_id
    if recommendation_id is not None:
        if conn.execute("SELECT 1 FROM ad_recommendations WHERE id=?", (int(recommendation_id),)).fetchone() is None:
            raise ValueError(f"recomendación inexistente: {recommendation_id}")
    table = {"product": "info_products", "experiment": "experiments"}.get(subject_type)
    if table and conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (subject_id,)).fetchone() is None:
        raise ValueError(f"{subject_type} inexistente: {subject_id}")

    evidence_json = json.dumps(evidence, ensure_ascii=False) if evidence is not None else None
    niche = _niche_of(conn, subject_type, subject_id)
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO decisions(niche_slug, subject_type, subject_id, decision, decided_by, decided_at, why, lesson,
             lesson_scope, evidence_json, recommendation_id, simulated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (niche, subject_type, subject_id, decision, who, ts, (why or "").strip(), lesson or "", lesson_scope or "",
         evidence_json, recommendation_id, 1 if simulated else 0))
    did = int(cur.lastrowid)

    if subject_type == "product":
        if decision in _PRODUCT_LIFECYCLE:
            conn.execute("UPDATE info_products SET lifecycle=? WHERE id=?", (_PRODUCT_LIFECYCLE[decision], subject_id))
        if decision == "escalar":
            conn.execute("UPDATE decisions SET evidence_json=? WHERE id=?",
                         (json.dumps({"nota": SCALE_NOTE, "evidence": evidence}, ensure_ascii=False), did))
    elif subject_type == "experiment" and decision in _EXPERIMENT_STATUS:
        if decision == "iterar":
            conn.execute("UPDATE experiments SET status='ITERANDO' WHERE id=?", (subject_id,))
        else:
            conn.execute("UPDATE experiments SET status=?, ended_at=? WHERE id=?",
                         (_EXPERIMENT_STATUS[decision], ts, subject_id))
    if recommendation_id is not None:
        status = "descartada" if (subject_type == "recommendation" and decision == "descartar") else "aceptada"
        conn.execute("UPDATE ad_recommendations SET status=?, decision_id=? WHERE id=?",
                     (status, did, int(recommendation_id)))

    if lesson:
        src = subject_id if subject_type == "experiment" else None
        conn.execute(
            "INSERT INTO learnings(niche_slug, created_at, scope, rule, evidence_level, n, source_experiment_id) "
            "VALUES(?,?,?,?,?,?,?)",
            (niche or "", ts, lesson_scope, lesson, f"decision:{did}", _real_orders(conn, subject_type, subject_id), src))
    conn.commit()
    return did


def _safe_cfg() -> dict:
    try:
        return load_info_config()
    except (OSError, ValueError):
        return {}


def list_decisions(conn: sqlite3.Connection, niche: str | None = None, limit: int = 20) -> list[dict]:
    sql, args = "SELECT * FROM decisions", []
    if niche:
        sql += " WHERE niche_slug=?"
        args.append(niche)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in conn.execute(sql, args)]


def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Decisiones humanas con su porqué")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--db")
    p.add_argument("--niche")
    r = sub.add_parser("record")
    r.add_argument("--subject", required=True, choices=sorted(DECISIONS))
    r.add_argument("--id", type=int, required=True)
    r.add_argument("--decision", required=True)
    r.add_argument("--by", required=True)
    r.add_argument("--why", default="")
    r.add_argument("--lesson", default="")
    r.add_argument("--scope", default="")
    r.add_argument("--recommendation", type=int)
    r.add_argument("--simulated", action="store_true")
    r.add_argument("--db")
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    try:
        if a.cmd == "list":
            print(json.dumps(list_decisions(conn, a.niche), ensure_ascii=False, indent=2))
            return 0
        try:
            did = record(conn, a.subject, a.id, a.decision, a.by, a.why, a.lesson, a.scope,
                         recommendation_id=a.recommendation, simulated=a.simulated)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        print(json.dumps({"decision_id": did}, ensure_ascii=False))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
