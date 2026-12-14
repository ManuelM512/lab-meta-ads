#!/usr/bin/env python3
"""Simulador de ventas (M6-P1): eventos normalizados deterministas para probar el libro sin plataforma real.

API publica:
    product_ids(offer_id, platform) -> {"principal": str, "bump": str}
    register_products(conn, offer_id, platform) -> dict     (mapea los ids sinteticos en platform_products)
    generate(offer_id, n_orders, bump_rate, refunds, chargebacks, duplicates, platform, currency, price, bump_price,
             asset_codes, seed, start, span_days=7) -> list[dict]
    write_inbox(events, inbox_dir) -> Path                  (``sim-*.events.json`` para ``sales_core.ingest_inbox``)

Emails sinteticos ``@example.com`` dentro de ``raw`` (para ejercitar la redaccion); ``raw["_synthetic"]`` es True.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
from pathlib import Path
from typing import Any


def product_ids(offer_id: int, platform: str) -> dict[str, str]:
    return {"principal": f"sim-{platform}-{offer_id}-main", "bump": f"sim-{platform}-{offer_id}-bump"}


def register_products(conn: Any, offer_id: int, platform: str) -> dict[str, str]:
    ids = product_ids(offer_id, platform)
    for role, ext in ids.items():
        conn.execute("INSERT OR REPLACE INTO platform_products(platform, external_product_id, offer_id, role) VALUES(?,?,?,?)",
                     (platform, ext, offer_id, role))
    conn.commit()
    return ids


def _start(start: Any) -> dt.datetime:
    if isinstance(start, dt.datetime):
        d = start
    elif isinstance(start, dt.date):
        d = dt.datetime(start.year, start.month, start.day)
    elif start:
        d = dt.datetime.fromisoformat(str(start).replace("Z", "+00:00"))
    else:
        d = dt.datetime(2026, 1, 1)
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _iso(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat()


def generate(offer_id: int, n_orders: int, bump_rate: float = 0.3, refunds: int = 0, chargebacks: int = 0,
             duplicates: int = 0, platform: str = "hotmart", currency: str = "USD", price: float = 27.0,
             bump_price: float = 9.0, asset_codes: list[str] | None = None, seed: int = 0, start: Any = None,
             span_days: int = 7) -> list[dict]:
    """Eventos normalizados: n_orders compras (con round(bump_rate*n) bumps en la misma transaccion), reembolsos y
    contracargos sobre pedidos distintos (un evento por fila del pedido), y ``duplicates`` repeticiones exactas."""
    rng = random.Random(seed)
    t0 = _start(start)
    ids = product_ids(offer_id, platform)
    n = int(n_orders)
    bump_idx = set(rng.sample(range(n), min(n, round(bump_rate * n)))) if n else set()
    bad = rng.sample(range(n), min(n, int(refunds) + int(chargebacks))) if n else []
    refund_idx, charge_idx = set(bad[:int(refunds)]), set(bad[int(refunds):])
    events: list[dict] = []
    followups: list[dict] = []

    def ev(i: int, role: str, etype: str, when: dt.datetime, tx: str, email: str, utm: str | None) -> dict:
        amount = price if role == "principal" else bump_price
        return {
            "platform": platform, "event_id": f"sim-{platform}-{seed}-{i:04d}-{role}-{etype}", "transaction_id": tx,
            "type": etype, "external_product_id": ids[role], "amount": amount, "currency": currency, "fee": None,
            "buyer_email": email, "occurred_at": _iso(when), "utm_content": utm,
            "raw": {"_synthetic": True, "event": etype, "transaction": tx, "product": ids[role], "buyer": {"email": email,
                    "name": f"Comprador {i}"}, "price": {"value": amount, "currency": currency}},
        }

    for i in range(n):
        when = t0 + dt.timedelta(minutes=rng.randint(0, max(1, int(span_days)) * 24 * 60 - 1))
        tx = f"SIM{seed}-{i:04d}"
        email = f"comprador{i}-{seed}@example.com"
        utm = rng.choice(asset_codes) if asset_codes else None
        roles = ["principal"] + (["bump"] if i in bump_idx else [])
        for role in roles:
            events.append(ev(i, role, "compra_aprobada", when, tx, email, utm))
            etype = "reembolso" if i in refund_idx else "contracargo" if i in charge_idx else None
            if etype:
                followups.append(ev(i, role, etype, when + dt.timedelta(hours=rng.randint(1, 72)), tx, email, utm))
    events.extend(followups)
    pool = [e for e in events if e["type"] == "compra_aprobada"]
    for e in (rng.sample(pool, min(len(pool), int(duplicates))) if pool else []):
        events.append(json.loads(json.dumps(e)))
    return events


def write_inbox(events: list[dict], inbox_dir: str | Path) -> Path:
    """Escribe ``sim-<hash>.events.json`` en la bandeja y devuelve la ruta."""
    d = Path(inbox_dir)
    d.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"events": events}, ensure_ascii=False, indent=1, sort_keys=True)
    path = d / f"sim-{hashlib.sha256(body.encode('utf-8')).hexdigest()[:10]}.events.json"
    path.write_text(body, encoding="utf-8")
    return path
