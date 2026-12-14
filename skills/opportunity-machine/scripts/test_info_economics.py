#!/usr/bin/env python3
"""Tests de info_economics (script plano con assert)."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import info_config as ic  # noqa: E402
import info_economics as ie  # noqa: E402

cfg = ic.load_info_config()
approx = lambda a, b, tol=0.01: abs(a - b) <= tol

# 27 + bump de 9 -> AOV 28,80 (27 + 0,20 * 9)
r = ie.unit_economics(27, 9, "USD", "hotmart", cfg)
assert approx(r["aov"], 28.80), r
fees = 0.099 * 28.80 + 0.50
refunds = 0.08 * 28.80
net = 28.80 - fees - refunds
assert approx(r["fees"], fees) and approx(r["refunds"], refunds) and r["taxes"] == 0.0
assert approx(r["net_per_order"], net) and approx(r["breakeven_cpa"], net), r
assert approx(r["target_cpa"], net * 0.8)
assert approx(r["breakeven_roas"], 28.80 / net, 0.001)

# Ticket de 7 USD: la tarifa fija pesa
r7 = ie.unit_economics(7, 0, "USD", "hotmart", cfg)
assert r7["fixed_fee_share"] > 0.05, r7
assert approx(ie.platform_fee(7, "USD", "hotmart", cfg), 0.099 * 7 + 0.50)

# Upsell con tasa configurada
c2 = copy.deepcopy(cfg)
c2["economics"]["upsell_take_rate"]["value"] = 0.1
assert approx(ie.unit_economics(27, 9, "USD", "gumroad", c2, upsell_price=50)["aov"], 27 + 1.8 + 5.0)

# Moneda sin tasa -> ValueError; con tasa, el fijo se convierte
try:
    ie.platform_fee(500, "MXN", "hotmart", cfg)
    raise AssertionError("debia fallar sin tasa")
except ValueError:
    pass
c3 = copy.deepcopy(cfg)
c3["fx"]["rates"]["MXN"] = {"value": 18, "source": "simulado", "confidence": "dueño"}
assert approx(ie.platform_fee(500, "MXN", "hotmart", c3), 0.099 * 500 + 0.50 * 18)
# Direccion de la tasa: fx.rates.MXN = 18 son MXN por 1 USD
assert ie.fx_rate("USD", cfg) == 1.0 and ie.fx_rate("MXN", cfg) is None and ie.fx_rate("mxn", c3) == 18.0
assert ie.to_usd(180, "MXN", c3) == 10.0 and ie.from_usd(10, "MXN", c3) == 180.0
assert ie.to_usd(5, "USD", c3) == 5.0 and ie.to_usd(180, "MXN", cfg) is None and ie.from_usd(10, "EUR", c3) is None
c4 = copy.deepcopy(cfg)  # fx.rates como una sola hoja
c4["fx"]["rates"] = {"value": {"MXN": 20}, "source": "t", "confidence": "C"}
assert ie.to_usd(100, "MXN", c4) == 5.0
# Plataforma desconocida -> ValueError
try:
    ie.platform_fee(10, "USD", "nada", cfg)
    raise AssertionError("debia fallar")
except ValueError:
    pass

print("test_info_economics OK")
