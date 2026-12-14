#!/usr/bin/env python3
"""Libro de ventas del infoproducto (M6-P1): ingesta idempotente de eventos normalizados, resumen y bandeja.

API publica:
    redact(raw, info_cfg) -> Any
    ingest_events(conn, events, info_cfg, source, signature_ok, simulated=False) -> {"new","duplicates","ignored","orphans","errors", ...}
    summary(conn, info_cfg, offer_id=None, niche_slug=None, since=None, until=None) -> {moneda: {...}}
    load_adapter(platform) -> module            (import perezoso de sales_hotmart / sales_gumroad)
    ingest_inbox(conn, inbox_dir, info_cfg) -> dict
    run_stage(ctx) -> {"status", "summary", "data"}

Evento normalizado: platform, event_id, transaction_id, type, external_product_id, amount, currency, fee|None,
buyer_email|None, occurred_at, utm_content, raw. Tipos: compra_aprobada, reembolso, contracargo, cancelada, pendiente.

Garantias:
  * Idempotencia: (platform, event_id) es unico en ``sales_events`` y (platform, transaction_id, role) en ``sales``;
    el mismo evento dos veces no duplica la venta.
  * Privacidad: el email nunca se guarda; el comprador es ``sha256(email.strip().lower())`` y el crudo se guarda
    sin claves personales (``sales.pii_keys``) ni cadenas con arroba.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import now_iso  # noqa: E402
from info_config import val  # noqa: E402

ADAPTERS = {"hotmart": "sales_hotmart", "gumroad": "sales_gumroad"}
SECRET_ENV = {"hotmart": "HOTMART_HOTTOK", "gumroad": "GUMROAD_PING_SECRET"}
TYPES = ("compra_aprobada", "reembolso", "contracargo", "cancelada", "pendiente")
DEFAULT_PII_KEYS = ["email", "name", "first_name", "last_name", "phone", "document", "doc", "cpf", "address", "ip"]
_TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")
_AT_TOKEN = re.compile(r"\S*@\S*")
PROCESSED_DIR, ERRORS_DIR = "procesados", "errores"


# --------------------------------------------------------------------------- privacidad

def _pii_keys(info_cfg: dict) -> set[str]:
    keys = val(info_cfg, "sales.pii_keys", None) or DEFAULT_PII_KEYS
    return {str(k).lower() for k in keys}


def _is_pii_key(key: Any, pii: set[str]) -> bool:
    k = str(key).lower()
    return k in pii or any(tok in pii for tok in _TOKEN_SPLIT.split(k) if tok)


def _redact(node: Any, pii: set[str]) -> Any:
    if isinstance(node, dict):
        return {k: _redact(v, pii) for k, v in node.items() if not _is_pii_key(k, pii)}
    if isinstance(node, (list, tuple)):
        return [_redact(v, pii) for v in node]
    if isinstance(node, str):
        return _AT_TOKEN.sub("[email]", node)
    return node


def redact(raw: Any, info_cfg: dict) -> Any:
    """Copia de ``raw`` sin claves personales (a cualquier profundidad) y sin cadenas con arroba."""
    return _redact(raw, _pii_keys(info_cfg))


def buyer_hash(email: str | None) -> str | None:
    if not email or not str(email).strip():
        return None
    return hashlib.sha256(str(email).strip().lower().encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- libro

def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x)


def _fee_for(event: dict, gross: float, currency: str, platform: str, info_cfg: dict, warnings: list[str]) -> float | None:
    fee = _num(event.get("fee"))
    if fee is not None:
        return fee
    try:
        import info_economics
        return info_economics.platform_fee(gross, currency, platform, info_cfg)
    except Exception as exc:  # sin tasa fx o tarifas: la comision queda desconocida, declarada
        warnings.append(f"comision no calculable ({platform}/{currency}): {exc}")
        return None


def _resolve_product(conn: Any, platform: str, product_id: Any, seen: set, warnings: list[str]) -> tuple[int | None, str]:
    row = None
    if product_id is not None:
        row = conn.execute("SELECT offer_id, role FROM platform_products WHERE platform=? AND external_product_id=?",
                           (platform, str(product_id))).fetchone()
    if row is None:
        if (platform, product_id) not in seen:
            seen.add((platform, product_id))
            warnings.append(f"producto sin mapear en platform_products: {platform}/{product_id} (rol principal, sin oferta)")
        return None, "principal"
    return row[0], (row[1] or "principal")


def _upsert_purchase(conn: Any, ev: dict, info_cfg: dict, simulated: bool, seen: set, warnings: list[str]) -> bool:
    platform, tx = ev["platform"], str(ev["transaction_id"])
    offer_id, role = _resolve_product(conn, platform, ev.get("external_product_id"), seen, warnings)
    gross, currency = float(ev["amount"]), str(ev["currency"]).upper()
    fee = _fee_for(ev, gross, currency, platform, info_cfg, warnings)
    cur = conn.execute("SELECT id, status FROM sales WHERE platform=? AND transaction_id=? AND role=?", (platform, tx, role)).fetchone()
    if cur is None:
        conn.execute(
            "INSERT INTO sales(platform, transaction_id, role, offer_id, external_product_id, gross, fee, currency, status,"
            " approved_at, buyer_hash, utm_content, simulated) VALUES(?,?,?,?,?,?,?,?,'aprobada',?,?,?,?)",
            (platform, tx, role, offer_id, ev.get("external_product_id"), gross, fee, currency, ev.get("occurred_at"),
             buyer_hash(ev.get("buyer_email")), ev.get("utm_content"), 1 if simulated else 0))
        return True
    if cur[1] == "aprobada":  # reproceso con otro event_id: refresca; una fila reembolsada/contracargo no se reabre
        conn.execute("UPDATE sales SET offer_id=?, gross=?, fee=?, currency=?, buyer_hash=COALESCE(?, buyer_hash),"
                     " utm_content=COALESCE(?, utm_content) WHERE id=?",
                     (offer_id, gross, fee, currency, buyer_hash(ev.get("buyer_email")), ev.get("utm_content"), cur[0]))
    return False


def _target_rows(conn: Any, platform: str, tx: str, product_id: Any) -> list[Any]:
    rows = conn.execute("SELECT id, status, external_product_id, fee FROM sales WHERE platform=? AND transaction_id=?",
                        (platform, tx)).fetchall()
    if product_id is not None:
        exact = [r for r in rows if r[2] is not None and str(r[2]) == str(product_id)]
        if exact:
            return exact
    return rows


def _apply_status(conn: Any, ev_type: str, platform: str, tx: str, product_id: Any, occurred_at: Any, info_cfg: dict) -> int:
    """Aplica reembolso/contracargo/cancelada a filas aprobadas. Devuelve cuantas filas cambio."""
    changed = 0
    refunded = val(info_cfg, f"platforms.{platform}.fee_refunded_on_refund", None)
    for rid, status, _prod, fee in _target_rows(conn, platform, tx, product_id):
        if status != "aprobada":
            continue
        if ev_type == "reembolso":
            # la comision se conserva salvo que la plataforma la devuelva (True); sin dato (None) se asume que no
            conn.execute("UPDATE sales SET status='reembolsada', refunded_at=?, fee=? WHERE id=?",
                         (occurred_at, 0.0 if refunded is True else fee, rid))
        elif ev_type == "contracargo":
            conn.execute("UPDATE sales SET status='contracargo', refunded_at=? WHERE id=?", (occurred_at, rid))
        elif ev_type == "cancelada":
            conn.execute("UPDATE sales SET status='cancelada' WHERE id=?", (rid,))
        else:
            continue
        changed += 1
    return changed


def _store_event(conn: Any, ev: dict, info_cfg: dict, source: str, signature_ok: bool) -> str:
    """Guarda el evento en sales_events. Devuelve 'new', 'upgraded' (firma invalida -> valida) o 'duplicate'."""
    raw = redact(ev.get("raw") if ev.get("raw") is not None else {}, info_cfg)
    payload = json.dumps(raw, ensure_ascii=False, sort_keys=True)
    vals = (None if ev.get("transaction_id") is None else str(ev["transaction_id"]), ev.get("type"),
            None if ev.get("external_product_id") is None else str(ev["external_product_id"]), _num(ev.get("amount")),
            ev.get("currency"), ev.get("occurred_at"), now_iso(), 1 if signature_ok else 0, source, payload)
    cur = conn.execute(
        "INSERT OR IGNORE INTO sales_events(transaction_id, event_type, external_product_id, amount, currency, occurred_at,"
        " received_at, signature_ok, source, raw_redacted_json, platform, event_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        vals + (ev["platform"], str(ev["event_id"])))
    if cur.rowcount:
        return "new"
    prev = conn.execute("SELECT id, signature_ok FROM sales_events WHERE platform=? AND event_id=?",
                        (ev["platform"], str(ev["event_id"]))).fetchone()
    if prev is not None and not prev[1] and signature_ok:
        conn.execute("UPDATE sales_events SET transaction_id=?, event_type=?, external_product_id=?, amount=?, currency=?,"
                     " occurred_at=?, received_at=?, signature_ok=?, source=?, raw_redacted_json=? WHERE id=?", vals + (prev[0],))
        return "upgraded"
    return "duplicate"


def _validate(ev: Any) -> str | None:
    if not isinstance(ev, dict):
        return "evento no es un objeto"
    for k in ("platform", "event_id", "type"):
        if not ev.get(k):
            return f"falta {k}"
    if ev["type"] in TYPES and ev["type"] != "pendiente" and not ev.get("transaction_id"):
        return f"falta transaction_id ({ev.get('platform')}/{ev.get('event_id')})"
    if ev["type"] == "compra_aprobada":
        if _num(ev.get("amount")) is None or not ev.get("currency"):
            return f"compra sin amount numerico o currency ({ev.get('platform')}/{ev.get('event_id')})"
    return None


def ingest_events(conn: Any, events: list[dict], info_cfg: dict, source: str, signature_ok: bool,
                  simulated: bool = False) -> dict:
    """Aplica eventos normalizados al libro. Idempotente. Un evento con firma invalida se registra y no toca el libro.

    Devuelve contadores enteros mas ``messages`` (avisos y errores legibles)."""
    out: dict[str, Any] = {"new": 0, "duplicates": 0, "ignored": 0, "orphans": 0, "errors": 0, "messages": []}
    warnings: list[str] = []
    seen_products: set = set()
    new_purchase_tx: set[tuple[str, str]] = set()
    pending_status: list[dict] = []
    try:
        for ev in events or []:
            problem = _validate(ev)
            if problem:
                out["errors"] += 1
                out["messages"].append(problem)
                continue
            state = _store_event(conn, ev, info_cfg, source, signature_ok)
            if state == "duplicate":
                out["duplicates"] += 1
                continue
            out["new"] += 1
            if not signature_ok:
                out["ignored"] += 1
                continue
            etype = ev["type"]
            if etype == "compra_aprobada":
                _upsert_purchase(conn, ev, info_cfg, simulated, seen_products, warnings)
                new_purchase_tx.add((ev["platform"], str(ev["transaction_id"])))
            elif etype in ("reembolso", "contracargo"):
                changed = _apply_status(conn, etype, ev["platform"], str(ev["transaction_id"]),
                                        ev.get("external_product_id"), ev.get("occurred_at"), info_cfg)
                if not changed:
                    pending_status.append(ev)
            elif etype == "cancelada":
                if not _apply_status(conn, etype, ev["platform"], str(ev["transaction_id"]),
                                     ev.get("external_product_id"), ev.get("occurred_at"), info_cfg):
                    out["ignored"] += 1  # no habia venta aprobada que cancelar
            elif etype != "pendiente":
                out["ignored"] += 1
        # huerfanos: reembolsos/contracargos guardados (de esta corrida o de corridas anteriores) cuya compra llego ahora
        for platform, tx in sorted(new_purchase_tx):
            for et, prod, occ in conn.execute(
                    "SELECT event_type, external_product_id, occurred_at FROM sales_events WHERE platform=? AND transaction_id=?"
                    " AND signature_ok=1 AND event_type IN ('reembolso','contracargo') ORDER BY occurred_at, id",
                    (platform, tx)).fetchall():
                _apply_status(conn, et, platform, tx, prod, occ, info_cfg)
        for ev in pending_status:
            exists = conn.execute("SELECT 1 FROM sales WHERE platform=? AND transaction_id=?",
                                  (ev["platform"], str(ev["transaction_id"]))).fetchone()
            if not exists:
                out["orphans"] += 1
                out["messages"].append(f"{ev['type']} huerfano: {ev['platform']}/{ev['transaction_id']} sin compra todavia")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    out["messages"].extend(warnings)
    return out


# --------------------------------------------------------------------------- resumen

def _parse_dt(s: Any) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def summary(conn: Any, info_cfg: dict, offer_id: int | None = None, niche_slug: str | None = None,
            since: str | None = None, until: str | None = None, include_simulated: bool = True,
            now: dt.datetime | None = None) -> dict:
    """Resumen por moneda. Las canceladas no cuentan. ``gross`` incluye principales y bumps ya cobrados;
    ``net = gross - fees - refunds - chargebacks``. ``orders`` = filas principales no canceladas."""
    where, params = ["s.status != 'cancelada'"], []
    if offer_id is not None:
        where.append("s.offer_id = ?")
        params.append(offer_id)
    if niche_slug is not None:
        where.append("o.niche_slug = ?")
        params.append(niche_slug)
    if since:
        where.append("s.approved_at >= ?")
        params.append(since)
    if until:
        where.append("s.approved_at <= ?")
        params.append(until)
    if not include_simulated:
        where.append("COALESCE(s.simulated,0) = 0")
    rows = conn.execute(
        "SELECT s.currency, s.role, s.status, s.gross, s.fee, s.offer_id, s.approved_at, o.guarantee_days "
        "FROM sales s LEFT JOIN info_offers o ON o.id = s.offer_id WHERE " + " AND ".join(where), params).fetchall()
    now_dt = now or dt.datetime.now(dt.timezone.utc)
    acc: dict[str, dict] = {}
    for cur, role, status, gross, fee, off, approved_at, guar in rows:
        a = acc.setdefault(cur or "?", {"orders": 0, "bumps": 0, "gross": 0.0, "fees": 0.0, "refunds": 0.0, "chargebacks": 0.0,
                                        "refunded_orders": 0, "chargeback_orders": 0, "provisional_orders": 0,
                                        "unmapped": 0, "fee_unknown": 0})
        gross = gross or 0.0
        a["gross"] += gross
        a["fees"] += fee or 0.0
        if fee is None:
            a["fee_unknown"] += 1
        if off is None:
            a["unmapped"] += 1
        if role == "principal":
            a["orders"] += 1
        else:
            a["bumps"] += 1
        if status == "reembolsada":
            a["refunds"] += gross
            a["refunded_orders"] += role == "principal"
        elif status == "contracargo":
            a["chargebacks"] += gross
            a["chargeback_orders"] += role == "principal"
        elif status == "aprobada" and role == "principal" and guar:
            start = _parse_dt(approved_at)
            if start is not None and start + dt.timedelta(days=int(guar)) > now_dt:
                a["provisional_orders"] += 1
    result = {}
    for cur, a in sorted(acc.items()):
        n = a["orders"]
        result[cur] = {
            "orders": n, "gross": a["gross"], "fees": a["fees"], "refunds": a["refunds"], "chargebacks": a["chargebacks"],
            "net": a["gross"] - a["fees"] - a["refunds"] - a["chargebacks"],
            "aov": (a["gross"] / n) if n else 0.0,
            "bump_take_rate": (a["bumps"] / n) if n else 0.0,
            "refund_rate": (a["refunded_orders"] / n) if n else 0.0,
            "chargeback_rate": (a["chargeback_orders"] / n) if n else 0.0,
            "provisional_orders": a["provisional_orders"], "unmapped": a["unmapped"], "fee_unknown": a["fee_unknown"],
        }
    return result


# --------------------------------------------------------------------------- bandeja

def load_adapter(platform: str) -> Any:
    mod = ADAPTERS.get(str(platform).lower())
    if mod is None:
        raise ValueError(f"plataforma sin adaptador: {platform!r}")
    importlib.invalidate_caches()
    try:
        return importlib.import_module(mod)
    except ModuleNotFoundError as exc:
        if exc.name == mod:
            raise ModuleNotFoundError(f"adaptador {mod} todavia no disponible", name=mod) from exc
        raise


def _move(path: Path, folder: str, note: str | None = None) -> None:
    dest_dir = path.parent / folder
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / path.name
    n = 1
    while dest.exists():
        dest = dest_dir / f"{path.stem}.{n}{path.suffix}"
        n += 1
    shutil.move(str(path), str(dest))
    if note is not None:
        dest.with_name(dest.name + ".err.txt").write_text(note + "\n", encoding="utf-8")


def _events_from_file(path: Path, info_cfg: dict) -> tuple[list[dict], str, bool, bool]:
    """-> (eventos, source, signature_ok, simulated). Lanza ValueError con causa legible si el archivo es invalido."""
    name = path.name.lower()
    if name.endswith(".events.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        events = data.get("events") if isinstance(data, dict) else data
        if not isinstance(events, list):
            raise ValueError("se esperaba una lista de eventos")
        return events, "sim", True, True
    if name.endswith(".json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"platform", "headers", "body"} <= set(data):
            raise ValueError("forma esperada: {platform, headers, body}")
        platform = str(data["platform"]).lower()
        adapter = load_adapter(platform)
        body = data["body"]
        raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = data["headers"] if isinstance(data["headers"], dict) else {}
        if not adapter.verify(headers, raw, os.environ.get(SECRET_ENV.get(platform, ""), "")):
            raise ValueError("firma invalida o secreto no configurado")
        return adapter.parse(raw, headers, info_cfg), f"inbox:{platform}", True, False
    if name.endswith(".csv"):
        platform = name.split("-", 1)[0] if "-" in name else ""
        if platform not in ADAPTERS:
            raise ValueError("el CSV debe llamarse <plataforma>-*.csv")
        adapter = load_adapter(platform)
        return adapter.parse_csv(path, info_cfg), f"csv:{platform}", True, False
    raise ValueError("tipo de archivo no soportado")


def _ingest_files(conn: Any, files: list[Path], info_cfg: dict) -> dict:
    res: dict[str, Any] = {"files": 0, "processed": 0, "failed": 0, "pending_adapter": [], "new": 0, "duplicates": 0,
                           "ignored": 0, "orphans": 0, "errors": 0, "messages": []}
    for path in files:
        if path.suffix.lower() not in (".json", ".csv"):
            continue
        res["files"] += 1
        try:
            events, source, sig, sim = _events_from_file(path, info_cfg)
            r = ingest_events(conn, events, info_cfg, source, sig, simulated=sim)
        except ModuleNotFoundError as exc:  # adaptador pendiente: el archivo se queda para la proxima corrida
            res["pending_adapter"].append(path.name)
            res["messages"].append(f"{path.name}: {exc}")
            continue
        except Exception as exc:
            res["failed"] += 1
            res["messages"].append(f"{path.name}: {type(exc).__name__}: {exc}")
            _move(path, ERRORS_DIR, f"{type(exc).__name__}: {exc}")
            continue
        for k in ("new", "duplicates", "ignored", "orphans", "errors"):
            res[k] += r[k]
        res["messages"].extend(r["messages"])
        res["processed"] += 1
        _move(path, PROCESSED_DIR)
    return res


def ingest_inbox(conn: Any, inbox_dir: Path, info_cfg: dict) -> dict:
    """Procesa la bandeja: ``*.json`` {platform,headers,body}, ``<plataforma>-*.csv`` y ``*.events.json`` (simulador).
    Lo procesado va a ``procesados/``; lo invalido a ``errores/`` con un ``.err.txt``."""
    inbox = Path(inbox_dir)
    files = sorted(p for p in inbox.iterdir() if p.is_file()) if inbox.is_dir() else []
    return _ingest_files(conn, files, info_cfg)


# --------------------------------------------------------------------------- etapa

def run_stage(ctx: Any) -> dict:
    arg = getattr(ctx.args, "sales_inbox", None)
    target = Path(arg) if arg else Path(ctx.ddir) / "sales-inbox"
    if not target.exists():
        return {"status": "skipped", "summary": f"sin bandeja de ventas ({target}); usar --sales-inbox o dejar archivos ahi",
                "data": {}}
    info_cfg = getattr(ctx, "info_cfg", None) or {}
    res = ingest_inbox(ctx.conn, target, info_cfg) if target.is_dir() else _ingest_files(ctx.conn, [target], info_cfg)
    snap = summary(ctx.conn, info_cfg)
    degraded = res["failed"] or res["pending_adapter"] or res["errors"] or res["orphans"]
    text = (f"{res['processed']}/{res['files']} archivos; {res['new']} eventos nuevos, {res['duplicates']} duplicados, "
            f"{res['orphans']} huerfanos, {res['failed']} invalidos")
    if res["pending_adapter"]:
        text += f"; adaptador pendiente para {len(res['pending_adapter'])} archivo(s)"
    return {"status": "partial" if degraded else "ok", "summary": text, "data": {"ingest": res, "summary": snap}}
