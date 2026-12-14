#!/usr/bin/env python3
"""Adaptador Gumroad para sales_core (M6-P3). Sin red.

Interfaz (la misma que el adaptador de Hotmart; sales_core la carga con ``load_adapter("gumroad")``):
    verify(headers, raw, secret) -> bool
    parse(raw, headers, info_cfg) -> list[dict]            # eventos normalizados
    parse_csv(path, info_cfg) -> list[dict]
    sample_payload(event, info_cfg) -> dict                 # payload sintetico (campos del ping)
    encode_payload(payload) -> bytes                        # lo codifica como x-www-form-urlencoded

Los nombres de campo del ping y del CSV NO estan confirmados contra una cuenta real: salen de
``sales.gumroad.field_map`` y ``sales.gumroad.csv_columns`` en la configuracion. Lo que no se reconoce se rechaza
con ValueError (nunca se adivina). El secreto (GUMROAD_PING_SECRET) se compara en tiempo constante y no se registra.

Como llega el secreto: Gumroad no firma el ping; el secreto va como parametro de query ``k`` de la URL del webhook.
``verify`` no recibe la URL, asi que busca ``k`` (en este orden) en: la cabecera ``k`` o ``x-query-k``, la cabecera
``x-query-string`` / ``x-original-uri`` / ``x-request-uri`` (query string o URI completa) y, por ultimo, un campo ``k``
del propio cuerpo. El servidor de webhook debe reenviar la query en una de esas cabeceras.

Privacidad: el correo del comprador va solo en ``buyer_email`` (sales_core lo convierte en hash y no lo guarda);
``raw`` se entrega ya sin claves personales ni el secreto.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import hmac
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from info_config import val  # noqa: E402

PLATFORM = "gumroad"
SECRET_KEY = "k"
SECRET_HEADERS = ("k", "x-query-k")
QUERY_HEADERS = ("x-query-string", "x-original-uri", "x-request-uri")
FIELDS = ("sale_id", "product_id", "price", "currency", "email", "refunded", "disputed", "sale_timestamp", "utm_content")
REQUIRED = ("sale_id", "product_id", "price", "currency", "sale_timestamp")
TRUE_VALUES = {"true", "1", "yes", "si"}
FALSE_VALUES = {"false", "0", "no", "", "none", "null"}
_BRACKET = re.compile(r"^([^\[\]]+)\[([^\[\]]+)\]$")


# --------------------------------------------------------------------------- utilidades

def _lower_headers(headers: Any) -> dict[str, str]:
    if not isinstance(headers, dict):
        return {}
    return {str(k).lower(): ("" if v is None else str(v)) for k, v in headers.items()}


def _query_pairs(text: str) -> list[tuple[str, str]]:
    text = text.strip()
    if "?" in text:
        text = urlsplit(text).query
    return parse_qsl(text, keep_blank_values=True)


def _find_secret(headers: dict, raw: bytes) -> str:
    h = _lower_headers(headers)
    for name in SECRET_HEADERS:
        if h.get(name):
            return h[name]
    for name in QUERY_HEADERS:
        for key, value in _query_pairs(h.get(name, "")):
            if key == SECRET_KEY and value:
                return value
    try:
        for key, value in parse_qsl(raw.decode("utf-8"), keep_blank_values=True):
            if key == SECRET_KEY and value:
                return value
    except (UnicodeDecodeError, ValueError):
        pass
    return ""


def verify(headers: dict, raw: bytes, secret: str) -> bool:
    """Compara en tiempo constante el parametro ``k`` con el secreto. Secreto vacio -> False siempre."""
    if not secret:
        return False
    given = _find_secret(headers, raw if isinstance(raw, (bytes, bytearray)) else b"")
    if not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), str(secret).encode("utf-8"))


def _field_map(info_cfg: dict) -> dict[str, str]:
    fmap = val(info_cfg, "sales.gumroad.field_map", None)
    if not isinstance(fmap, dict) or not fmap:
        raise ValueError("falta sales.gumroad.field_map en la configuracion")
    return {str(k): str(v) for k, v in fmap.items()}


def _lookup(fields: dict[str, str], key: str) -> str | None:
    """Busca por clave plana exacta (``url_params[utm_content]``) o anidada con punto (``url_params.utm_content``)."""
    if key in fields:
        return fields[key]
    parts = key.split(".")
    if len(parts) > 1:
        flat = parts[0] + "".join(f"[{p}]" for p in parts[1:])
        if flat in fields:
            return fields[flat]
    m = _BRACKET.match(key)
    if m and f"{m.group(1)}.{m.group(2)}" in fields:
        return fields[f"{m.group(1)}.{m.group(2)}"]
    return None


def _flag(value: str | None, name: str) -> bool:
    text = "" if value is None else str(value).strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    raise ValueError(f"valor no reconocido para {name}: {text!r}")


def _iso(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    try:
        d = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"fecha no reconocida: {text!r}") from None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _amount(value: str | None, cents: bool) -> float | None:
    if value is None or not str(value).strip():
        return None
    try:
        n = float(str(value).strip().replace(",", ""))
    except ValueError:
        return None
    return round(n / 100.0, 2) if cents else round(n, 2)


def _scrub(fields: dict[str, str]) -> dict[str, Any]:
    """Copia sin el secreto y sin claves personales (a traves de sales_core.redact si esta; si no, de forma minima)."""
    clean = {k: v for k, v in fields.items() if k != SECRET_KEY}
    try:
        import sales_core
        return sales_core.redact(clean, {})
    except Exception:  # sales_core no disponible: se quita al menos el correo
        return {k: v for k, v in clean.items() if "email" not in k.lower() and "@" not in str(v)}


def _event(fields: dict[str, str], values: dict[str, str | None], cents: bool) -> dict:
    """Arma el evento normalizado a partir de los valores ya resueltos por nombre logico."""
    disputed = _flag(values.get("disputed"), "disputed")
    refunded = _flag(values.get("refunded"), "refunded")
    etype = "contracargo" if disputed else "reembolso" if refunded else "compra_aprobada"
    sale_id = (values.get("sale_id") or "").strip()
    raw = _scrub(fields)
    if not sale_id:
        # sin identificador: el evento sale sin transaction_id para que sales_core lo registre como error (sin excepcion)
        digest = hashlib.sha256(repr(sorted(fields.items())).encode("utf-8")).hexdigest()[:16]
        event_id, tx = f"sin-id:{digest}", None
    else:
        event_id, tx = f"{sale_id}:{etype}", sale_id
    currency = (values.get("currency") or "").strip().upper() or None
    email = (values.get("email") or "").strip() or None
    utm = (values.get("utm_content") or "").strip() or None
    product = (values.get("product_id") or "").strip() or None
    return {"platform": PLATFORM, "event_id": event_id, "transaction_id": tx, "type": etype,
            "external_product_id": product, "amount": _amount(values.get("price"), cents), "currency": currency,
            "fee": None, "buyer_email": email, "occurred_at": _iso(values.get("sale_timestamp")),
            "utm_content": utm, "raw": raw}


# --------------------------------------------------------------------------- ping

def parse(raw: bytes, headers: dict, info_cfg: dict) -> list[dict]:
    """Ping ``x-www-form-urlencoded`` -> [evento normalizado]. ValueError si el cuerpo no es un formulario reconocible."""
    if not isinstance(raw, (bytes, bytearray)) or not raw.strip():
        raise ValueError("cuerpo vacio")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("el cuerpo no es UTF-8") from None
    if text.lstrip()[:1] in ("{", "["):
        raise ValueError("se esperaba x-www-form-urlencoded, llego JSON")
    pairs = parse_qsl(text, keep_blank_values=True)
    if not pairs:
        raise ValueError("el cuerpo no tiene campos de formulario")
    fields = {k: v for k, v in pairs if k != "_synthetic"}
    fmap = _field_map(info_cfg)
    values = {name: _lookup(fields, fmap[name]) if name in fmap else None for name in FIELDS}
    if not any(values.get(n) is not None for n in ("sale_id", "price", "product_id")):
        raise ValueError("el cuerpo no tiene ningun campo de venta de Gumroad (revisar sales.gumroad.field_map)")
    return [_event(fields, values, cents=True)]


# --------------------------------------------------------------------------- CSV

def parse_csv(path: Any, info_cfg: dict) -> list[dict]:
    """CSV exportado de Gumroad -> eventos. ``sales.gumroad.csv_columns`` mapea nombre logico -> encabezado del CSV."""
    cols = val(info_cfg, "sales.gumroad.csv_columns", None)
    if not isinstance(cols, dict) or not cols:
        raise ValueError("configurar sales.gumroad.csv_columns")
    cols = {str(k): str(v) for k, v in cols.items()}
    unknown = sorted(set(cols) - set(FIELDS))
    if unknown:
        raise ValueError(f"csv_columns con campos no reconocidos: {', '.join(unknown)}")
    missing_cfg = [n for n in REQUIRED if n not in cols]
    if missing_cfg:
        raise ValueError(f"csv_columns debe mapear: {', '.join(missing_cfg)}")
    cents = bool(val(info_cfg, "sales.gumroad.csv_price_in_cents", False))
    events: list[dict] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        absent = [h for n, h in cols.items() if h not in headers]
        if absent:
            raise ValueError(f"el CSV no tiene las columnas configuradas: {', '.join(absent)}")
        for row in reader:
            row = {k: ("" if v is None else str(v)) for k, v in row.items() if k is not None}
            values = {n: (row.get(cols[n]) if n in cols else None) for n in FIELDS}
            events.append(_event(row, values, cents=cents))
    return events


# --------------------------------------------------------------------------- sintetico

def sample_payload(event: dict, info_cfg: dict) -> dict:
    """Campos de un ping sintetico (``_synthetic``) que ``parse`` convierte de vuelta en ``event`` (salvo ``raw``)."""
    if event.get("type") not in ("compra_aprobada", "reembolso", "contracargo"):
        raise ValueError(f"Gumroad no emite un ping para el tipo {event.get('type')!r}")
    fmap = _field_map(info_cfg)
    amount = event.get("amount")
    fields: dict[str, str] = {
        "sale_id": str(event["transaction_id"]),
        "product_id": "" if event.get("external_product_id") is None else str(event["external_product_id"]),
        "price": "" if amount is None else str(int(round(float(amount) * 100))),
        "currency": str(event.get("currency") or "").lower(),
        "email": event.get("buyer_email") or "",
        "refunded": "true" if event["type"] == "reembolso" else "false",
        "disputed": "true" if event["type"] == "contracargo" else "false",
        "sale_timestamp": event.get("occurred_at") or "",
        "utm_content": event.get("utm_content") or "",
    }
    payload: dict[str, Any] = {fmap[n]: v for n, v in fields.items() if n in fmap}
    payload["_synthetic"] = True
    return payload


def encode_payload(payload: dict) -> bytes:
    """Payload (de ``sample_payload``) -> cuerpo x-www-form-urlencoded."""
    return urlencode([(k, str(v).lower() if isinstance(v, bool) else str(v)) for k, v in payload.items()]).encode("utf-8")
