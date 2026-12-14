#!/usr/bin/env python3
"""Adaptador Hotmart (M6-P2): webhook y CSV -> eventos normalizados para ``sales_core.ingest_events``.

API publica:
    verify(headers, raw, secret) -> bool
    parse(raw, headers, info_cfg) -> list[dict]
    parse_with_errors(raw, headers, info_cfg) -> (eventos, errores, ignorados)
    parse_csv(path, info_cfg) -> list[dict]
    sample_payload(event, info_cfg) -> dict

SIN CONFIRMAR: los nombres de campo del webhook y del CSV de Hotmart no se verificaron contra una cuenta real.
Todo nombre sale de ``sales.hotmart.*`` (field_map, event_map, token_header, tracking_param, csv_columns), editable
en infoproduct.config.json. Un payload que no tiene la forma configurada se rechaza con ValueError; no se adivina.
El secreto (HOTMART_HOTTOK) lo recibe ``verify`` por argumento: no se escribe ni se registra nunca.
Ningun dato personal sale del adaptador salvo ``buyer_email`` (sales_core lo convierte en hash); el crudo va redactado.
"""
from __future__ import annotations

import csv
import datetime as dt
import hmac
import json
import logging
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from info_config import val  # noqa: E402

PLATFORM = "hotmart"
log = logging.getLogger("sales_hotmart")
REQUIRED = ("event", "event_id", "transaction")
NOTE_UNCONFIRMED = "ejemplo sintetico; nombres de campo de Hotmart sin confirmar contra una cuenta real"


def _cfg(info_cfg: dict, key: str, default: Any = None) -> Any:
    return val(info_cfg or {}, f"sales.hotmart.{key}", default)


# --------------------------------------------------------------------------- firma

def _header(headers: Any, name: str) -> str:
    if not isinstance(headers, dict) or not name:
        return ""
    low = name.lower()
    for k, v in headers.items():
        if str(k).lower() == low:
            return str(v) if v is not None else ""
    return ""


def _token_header_name(info_cfg: dict | None) -> str:
    return str(_cfg(info_cfg or {}, "token_header", "X-HOTMART-HOTTOK"))


def verify(headers: dict, raw: bytes, secret: str, info_cfg: dict | None = None) -> bool:
    """Compara en tiempo constante el token del encabezado con ``secret``. Secreto vacio -> False siempre."""
    if not secret:
        return False
    got = _header(headers, _token_header_name(info_cfg))
    if not got:
        return False
    return hmac.compare_digest(got.encode("utf-8"), str(secret).encode("utf-8"))


# --------------------------------------------------------------------------- utilidades

def _get(node: Any, path: str) -> Any:
    for part in str(path).split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node


def _set(node: dict, path: str, value: Any) -> None:
    parts = str(path).split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def _to_iso(value: Any, unit: str = "ms") -> str | None:
    """Epoch (ms por defecto) o cadena ISO -> ISO UTC. None si no se entiende."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).strip().lstrip("-").isdigit():
            secs = float(value) / (1000.0 if unit == "ms" else 1.0)
            d = dt.datetime.fromtimestamp(secs, dt.timezone.utc)
        else:
            d = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
            d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
            d = d.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return d.isoformat(timespec="seconds" if d.microsecond == 0 else "milliseconds")


def _to_ms(iso: str) -> int:
    d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    return int(round(d.timestamp() * 1000))


def _amount(x: Any, decimal: str = ".") -> float | None:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str) and x.strip():
        s = x.strip()
        if decimal == ",":
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _s(x: Any) -> str | None:
    return None if x is None or (isinstance(x, str) and not x.strip()) else str(x).strip()


def _redacted(payload: Any, info_cfg: dict) -> Any:
    try:
        import sales_core
        return sales_core.redact(payload, info_cfg)
    except Exception as exc:  # sin sales_core el crudo no se entrega: nunca se devuelve sin redactar
        log.warning("no se pudo redactar el crudo (%s); se omite", type(exc).__name__)
        return {}


def _field_map(info_cfg: dict) -> dict:
    fm = _cfg(info_cfg, "field_map", None)
    if not isinstance(fm, dict) or not fm:
        raise ValueError("configurar sales.hotmart.field_map")
    return fm


def _event_map(info_cfg: dict) -> dict:
    em = _cfg(info_cfg, "event_map", None)
    if not isinstance(em, dict) or not em:
        raise ValueError("configurar sales.hotmart.event_map")
    return {str(k).upper(): v for k, v in em.items()}


# --------------------------------------------------------------------------- webhook

def parse_with_errors(raw: bytes, headers: dict, info_cfg: dict) -> tuple[list[dict], list[str], list[str]]:
    """-> (eventos, errores, ignorados). Lanza ValueError si el cuerpo no es JSON de objeto o no trae el campo de evento
    configurado (payload no reconocido). Un campo obligatorio ausente se informa en ``errores`` y no se inventa."""
    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"cuerpo no es JSON valido: {type(exc).__name__}") from exc
    if not isinstance(payload, dict):
        raise ValueError("payload no reconocido: se esperaba un objeto JSON")
    fm, em = _field_map(info_cfg), _event_map(info_cfg)
    unit = str(_cfg(info_cfg, "occurred_at_unit", "ms"))
    name = _s(_get(payload, fm.get("event", "")))
    if name is None:
        raise ValueError(f"payload no reconocido: falta el campo de evento '{fm.get('event')}' (sales.hotmart.field_map.event)")
    etype = em.get(name.upper())
    if etype is None:
        log.info("evento de Hotmart desconocido, se ignora: %s", name)
        return [], [], [name]
    got = {k: _get(payload, p) for k, p in fm.items()}
    errors = [f"falta {k} ({fm.get(k)})" for k in REQUIRED if k != "event" and _s(got.get(k)) is None]
    amount = _amount(got.get("amount"))
    if etype == "compra_aprobada" and (amount is None or _s(got.get("currency")) is None):
        errors.append(f"compra sin amount numerico o currency ({fm.get('amount')}, {fm.get('currency')})")
    event = {
        "platform": PLATFORM, "event_id": _s(got.get("event_id")), "transaction_id": _s(got.get("transaction")),
        "type": etype, "external_product_id": _s(got.get("product_id")), "amount": amount,
        "currency": (_s(got.get("currency")) or "").upper() or None, "fee": None,
        "buyer_email": _s(got.get("email")), "occurred_at": _to_iso(got.get("occurred_at"), unit),
        "utm_content": _s(got.get("tracking")), "raw": _redacted(payload, info_cfg),
    }
    # el evento incompleto se entrega igual: sales_core lo cuenta en errors con su causa; aqui queda ademas la lista
    return [event], errors, []


def parse(raw: bytes, headers: dict, info_cfg: dict) -> list[dict]:
    events, _errors, _ignored = parse_with_errors(raw, headers, info_cfg)
    return events


# --------------------------------------------------------------------------- CSV

def parse_csv(path: Any, info_cfg: dict) -> list[dict]:
    cols = _cfg(info_cfg, "csv_columns", None)
    if not isinstance(cols, dict) or not cols:
        raise ValueError("configurar sales.hotmart.csv_columns")
    for need in ("event", "transaction"):
        if need not in cols:
            raise ValueError(f"configurar sales.hotmart.csv_columns.{need}")
    em = _event_map(info_cfg)
    em.update({str(k).upper(): v for k, v in (_cfg(info_cfg, "csv_event_map", {}) or {}).items()})
    decimal = str(_cfg(info_cfg, "csv_decimal", "."))
    delim = str(_cfg(info_cfg, "csv_delimiter", ","))
    unit = str(_cfg(info_cfg, "occurred_at_unit", "ms"))
    events: list[dict] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh, delimiter=delim)
        missing = [c for c in cols.values() if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"columnas configuradas ausentes en el CSV: {', '.join(map(str, missing))}")
        for line, row in enumerate(reader, start=2):
            g = {k: row.get(c) for k, c in cols.items()}
            etype = em.get(str(g.get("event") or "").strip().upper())
            tx = _s(g.get("transaction"))
            if etype is None:
                log.info("CSV Hotmart linea %d: estado desconocido, se ignora", line)
                continue
            eid = _s(g.get("event_id")) or (f"csv:{tx}:{etype}" if tx else None)
            events.append({
                "platform": PLATFORM, "event_id": eid, "transaction_id": tx, "type": etype,
                "external_product_id": _s(g.get("product_id")), "amount": _amount(g.get("amount"), decimal),
                "currency": (_s(g.get("currency")) or "").upper() or None, "fee": None,
                "buyer_email": _s(g.get("email")), "occurred_at": _to_iso(g.get("occurred_at"), unit),
                "utm_content": _s(g.get("tracking")),
                "raw": _redacted({k: v for k, v in row.items() if k in cols.values()}, info_cfg),
            })
    return events


# --------------------------------------------------------------------------- ejemplo sintetico

def sample_payload(event: dict, info_cfg: dict) -> dict:
    """Payload sintetico (SIN CONFIRMAR) con la forma de ``field_map``; ``parse`` lo devuelve al evento original."""
    fm, em = _field_map(info_cfg), _event_map(info_cfg)
    name = next((k for k, v in em.items() if v == event.get("type")), None)
    if name is None:
        raise ValueError(f"event_map sin evento para el tipo {event.get('type')!r}")
    values = {"event": name, "event_id": event.get("event_id"), "transaction": event.get("transaction_id"),
              "product_id": event.get("external_product_id"), "amount": event.get("amount"),
              "currency": event.get("currency"), "email": event.get("buyer_email"), "tracking": event.get("utm_content")}
    if event.get("occurred_at"):
        values["occurred_at"] = _to_ms(event["occurred_at"]) if str(_cfg(info_cfg, "occurred_at_unit", "ms")) == "ms" \
            else event["occurred_at"]
    payload: dict[str, Any] = {"_synthetic": True, "_unconfirmed": NOTE_UNCONFIRMED}
    for key, path in fm.items():
        if values.get(key) is not None:
            _set(payload, path, values[key])
    return payload
