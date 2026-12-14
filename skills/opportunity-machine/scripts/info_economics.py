#!/usr/bin/env python3
"""Economia unitaria del infoproducto (stdlib).

API publica:
    fx_rate(currency, cfg) -> float | None
    to_usd(amount, currency, cfg) / from_usd(amount_usd, currency, cfg) -> float | None
    platform_fee(price, currency, platform, cfg) -> float
    unit_economics(price, bump_price, currency, platform, cfg, upsell_price=0.0) -> dict

``fx.rates.<MONEDA>`` = unidades de moneda local por 1 USD (se carga a mano con fecha). La tarifa fija de la plataforma
esta en USD y se convierte; sin tasa para una moneda distinta de USD -> ValueError.
"""
from __future__ import annotations

from info_config import val


def fx_rate(currency: str | None, cfg: dict) -> float | None:
    """Unidades de moneda local por 1 USD (``fx.rates.<MONEDA>``). USD -> 1.0; sin tasa valida -> None.

    Acepta ``fx.rates.MXN`` como hoja ``{"value", ...}`` o ``fx.rates`` como una sola hoja ``{"value": {"MXN": 18}}``.
    """
    cur = (currency or "USD").strip().upper()
    if cur == "USD":
        return 1.0
    rate = val(cfg, f"fx.rates.{cur}")
    if rate is None:
        rates = val(cfg, "fx.rates")
        if isinstance(rates, dict):
            rate = rates.get(cur)
    if isinstance(rate, dict) and "value" in rate:
        rate = rate["value"]
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate <= 0:
        return None
    return float(rate)


def to_usd(amount: float, currency: str | None, cfg: dict) -> float | None:
    """Monto en ``currency`` -> USD (divide por la tasa); None si falta la tasa."""
    r = fx_rate(currency, cfg)
    return None if r is None else float(amount) / r


def from_usd(amount_usd: float, currency: str | None, cfg: dict) -> float | None:
    """Monto en USD -> ``currency`` (multiplica por la tasa); None si falta la tasa."""
    r = fx_rate(currency, cfg)
    return None if r is None else float(amount_usd) * r


def _rate(currency: str, cfg: dict) -> float:
    r = fx_rate(currency, cfg)
    if r is None:
        raise ValueError(f"sin tasa fx.rates.{(currency or 'USD').upper()}: cargar a mano (unidades locales por USD)")
    return r


def _fee_parts(price: float, currency: str, platform: str, cfg: dict) -> tuple[float, float]:
    pct = val(cfg, f"platforms.{platform}.fee_pct")
    fixed_usd = val(cfg, f"platforms.{platform}.fee_fixed_usd")
    if pct is None or fixed_usd is None:
        raise ValueError(f"plataforma sin tarifas configuradas: {platform!r}")
    return float(pct) * float(price), float(fixed_usd) * _rate(currency, cfg)


def platform_fee(price: float, currency: str, platform: str, cfg: dict) -> float:
    pct_part, fixed = _fee_parts(price, currency, platform, cfg)
    return pct_part + fixed


def unit_economics(price: float, bump_price: float, currency: str, platform: str, cfg: dict,
                   upsell_price: float = 0.0) -> dict:
    bump_rate = float(val(cfg, "economics.bump_take_rate", 0.0))
    upsell_rate = float(val(cfg, "economics.upsell_take_rate", 0.0))
    refund_rate = float(val(cfg, "economics.refund_rate_assumed", 0.0))
    tax_rate = float(val(cfg, "economics.tax_rate", 0.0))
    factor = float(val(cfg, "economics.target_cpa_factor", 1.0))
    aov = price + bump_rate * bump_price + upsell_rate * upsell_price
    _, fixed = _fee_parts(aov, currency, platform, cfg)
    fees = platform_fee(aov, currency, platform, cfg)
    refunds = refund_rate * aov
    taxes = tax_rate * aov
    net = aov - fees - refunds - taxes
    return {
        "aov": aov, "fees": fees, "refunds": refunds, "taxes": taxes, "net_per_order": net,
        "breakeven_cpa": net, "target_cpa": net * factor,
        "breakeven_roas": (aov / net) if net > 0 else float("inf"),
        "fixed_fee_share": (fixed / aov) if aov > 0 else 0.0,
    }
