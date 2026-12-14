#!/usr/bin/env python3
"""Estadistica del bucle de infoproductos (solo ``math``; sin scipy ni numpy).

API publica:
    gamma_cdf(x, k, theta) -> float          CDF Gamma(forma k, escala theta) = gamma incompleta regularizada P(k, x/theta)
    cpa_posterior(purchases, spend, a0=1.0, b0=0.0) -> {"p_le": fn(t), "ci90": [lo, hi], "point"}

Modelo Gamma-Poisson: compras ~ Poisson(lambda * gasto); lambda (compras por unidad de gasto) ~ Gamma(a0, tasa b0).
Posterior: Gamma(a0 + compras, tasa b0 + gasto). CPA = 1/lambda, asi que P(CPA <= t) = P(lambda >= 1/t).
``point`` = gasto/compras (None sin compras). ci90 = [1/q95(lambda), 1/q05(lambda)]; sin informacion de gasto -> [0, inf].
"""
from __future__ import annotations

import math


def _p_series(a: float, x: float) -> float:
    ap, s = a, 1.0 / a
    d = s
    for _ in range(10000):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * 1e-15:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _q_cf(a: float, x: float) -> float:
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 10000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_cdf(x: float, k: float, theta: float) -> float:
    if k <= 0 or theta <= 0:
        raise ValueError("k y theta deben ser > 0")
    if x <= 0:
        return 0.0
    z = x / theta
    if z < k + 1.0:
        return min(1.0, _p_series(k, z))
    return max(0.0, 1.0 - _q_cf(k, z))


def _gamma_ppf(q: float, k: float, theta: float) -> float:
    lo, hi = 0.0, max(k * theta, theta)
    while gamma_cdf(hi, k, theta) < q:
        hi *= 2.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if gamma_cdf(mid, k, theta) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def cpa_posterior(purchases: float, spend: float, a0: float = 1.0, b0: float = 0.0) -> dict:
    if purchases < 0 or spend < 0:
        raise ValueError("purchases y spend deben ser >= 0")
    k = a0 + purchases
    rate = b0 + spend
    point = (spend / purchases) if purchases > 0 else None
    if rate <= 0 or k <= 0:
        return {"p_le": lambda t: 0.0, "ci90": [0.0, math.inf], "point": point}
    theta = 1.0 / rate

    def p_le(t: float) -> float:
        if t <= 0:
            return 0.0
        return max(0.0, 1.0 - gamma_cdf(1.0 / t, k, theta))

    lam_lo = _gamma_ppf(0.05, k, theta)
    lam_hi = _gamma_ppf(0.95, k, theta)
    ci90 = [1.0 / lam_hi, (1.0 / lam_lo) if lam_lo > 0 else math.inf]
    return {"p_le": p_le, "ci90": ci90, "point": point}
