#!/usr/bin/env python3
"""Evento de compra para la API de Conversiones de Meta (M6-P4).

Es solo una senal de optimizacion: la fuente de verdad de los ingresos es el libro ``sales``. Enviar un evento
de conversion no crea ni modifica campañas, conjuntos ni anuncios.

API publica:
    build_event(conn, platform, transaction_id, info_cfg, consent) -> dict | None
    send(events, info_cfg, pixel_id, token, transport=None, outbox_dir=None) -> dict

Garantias:
  * Sin consentimiento de marketing no se arma ningun evento (misma regla que ``templates/quiz-capi-starter``).
  * El comprador viaja solo como ``sha256(email normalizado)``; nunca un email en claro.
  * Apagado por defecto: el envio real exige ``sales.capi.mode == "server"`` y ``sales.capi.dry_run`` en false, mas
    ``pixel_id`` y token (que el llamador toma del entorno). En cualquier otro caso no hay red.
  * El token va en el cuerpo de la peticion (no en la URL) y nunca se devuelve ni se registra.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from info_config import val  # noqa: E402


def _epoch(approved_at: Any) -> int:
    try:
        d = dt.datetime.fromisoformat(str(approved_at).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return int(d.timestamp())
    except (TypeError, ValueError):
        return int(dt.datetime.now(dt.timezone.utc).timestamp())


def build_event(conn: Any, platform: str, transaction_id: str, info_cfg: dict, consent: bool) -> dict | None:
    """Arma el evento ``Purchase`` de una transaccion del libro. ``None`` si: no hay consentimiento, la venta no
    existe o no esta aprobada, es una venta simulada, o no hay comprador (sin identificador Meta no puede emparejar)."""
    if consent is not True:
        return None
    rows = conn.execute(
        "SELECT role, gross, currency, approved_at, buyer_hash, simulated FROM sales"
        " WHERE platform=? AND transaction_id=? AND status='aprobada'", (platform, str(transaction_id))).fetchall()
    if not rows or any(r[5] for r in rows):
        return None
    buyer = next((r[4] for r in rows if r[4]), None)
    currencies = {str(r[2]).upper() for r in rows if r[2]}
    if buyer is None or len(currencies) != 1:  # nunca se suman monedas distintas
        return None
    total = sum(float(r[1] or 0.0) for r in rows)
    approved = min((r[3] for r in rows if r[3]), default=None)
    return {
        "event_name": "Purchase",
        "event_time": _epoch(approved),
        "event_id": f"{platform}:{transaction_id}",
        "action_source": "website",
        "user_data": {"em": [buyer]},
        "custom_data": {"value": round(total, 2), "currency": currencies.pop()},
    }


def _outbox(events: list[dict], outbox_dir: Path) -> list[str]:
    outbox_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for ev in events:
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(ev.get("event_id", "evento"))) + ".json"
        path = outbox_dir / name
        path.write_text(json.dumps(ev, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        written.append(str(path))
    return written


def send(events: list[dict], info_cfg: dict, pixel_id: str | None, token: str | None, transport: Any = None,
         outbox_dir: Path | str | None = None) -> dict:
    """Envia (o simula) los eventos. Sin red salvo ``sales.capi.mode == "server"`` y ``sales.capi.dry_run`` false con
    ``pixel_id`` y ``token``. ``transport`` (httpx) permite probar sin red. ``outbox_dir`` guarda cada evento armado."""
    payload = {"data": list(events)}
    test_code = val(info_cfg, "sales.capi.test_event_code", None)
    if test_code:
        payload["test_event_code"] = str(test_code)
    mode, dry_run = val(info_cfg, "sales.capi.mode", "platform_native"), val(info_cfg, "sales.capi.dry_run", True)
    reason = None
    if not events:
        reason = "sin eventos"
    elif mode != "server":
        reason = f"sales.capi.mode es {mode!r}: el envio real requiere 'server'"
    elif dry_run is not False:
        reason = "sales.capi.dry_run activo (simulacion)"
    elif not pixel_id or not token:
        reason = "faltan pixel_id o token en el entorno"
    if reason is not None:
        out = {"sent": False, "dry_run": True, "reason": reason, "payload": payload}
        if outbox_dir is not None and events:
            out["saved"] = _outbox(events, Path(outbox_dir))
        return out

    import httpx
    version = val(info_cfg, "audit.graph_api_version", "v27.0")
    url = f"https://graph.facebook.com/{version}/{pixel_id}/events"
    timeout = float(val(info_cfg, "sales.capi.timeout_s", 10))
    body = dict(payload, access_token=token)
    try:
        with httpx.Client(transport=transport, timeout=timeout) as client:
            resp = client.post(url, json=body)
    except httpx.HTTPError as exc:
        return {"sent": False, "dry_run": False, "reason": f"error de red: {type(exc).__name__}", "payload": payload}
    try:
        data = resp.json()
    except ValueError:
        data = {}
    safe = {k: data[k] for k in ("events_received", "fbtrace_id", "messages") if isinstance(data, dict) and k in data}
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        err = data["error"]
        safe["error"] = {k: err[k] for k in ("message", "type", "code") if k in err}
    return {"sent": resp.is_success, "dry_run": False, "status": resp.status_code, "response": safe, "payload": payload}
