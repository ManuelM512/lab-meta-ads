#!/usr/bin/env python3
"""Tests de info_stats (script plano con assert)."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import info_stats as st  # noqa: E402

# gamma_cdf: casos con forma cerrada
assert abs(st.gamma_cdf(2.0, 1.0, 1.0) - (1 - math.exp(-2))) < 1e-9          # exponencial
assert abs(st.gamma_cdf(3.0, 2.0, 1.0) - (1 - math.exp(-3) * 4)) < 1e-9      # Erlang k=2
assert abs(st.gamma_cdf(30.0, 10.0, 2.0) - st.gamma_cdf(15.0, 10.0, 1.0)) < 1e-12  # escala
assert st.gamma_cdf(0, 2, 1) == 0.0 and st.gamma_cdf(1e6, 2, 1) > 0.999999
assert abs(st.gamma_cdf(0.5, 0.5, 1.0) - math.erf(math.sqrt(0.5))) < 1e-9    # chi2 con 1 gl

# 40 compras con gasto 300 (CPA puntual 7,5): el ci90 lo contiene
post = st.cpa_posterior(40, 300)
lo, hi = post["ci90"]
assert lo < 7.5 < hi and lo < hi, post["ci90"]
assert post["point"] == 7.5
assert post["p_le"](7.5) > 0.3 and post["p_le"](20) > 0.99 and post["p_le"](3) < 0.01
assert post["p_le"](5) < post["p_le"](7.5) < post["p_le"](12)  # monotona

# 0 compras: P(CPA <= 10) baja
z = st.cpa_posterior(0, 100)
assert z["p_le"](10) < 0.5, z["p_le"](10)
assert z["point"] is None

# Sin gasto: sin informacion
n = st.cpa_posterior(0, 0)
assert n["p_le"](10) == 0.0 and n["ci90"][1] == math.inf

print("test_info_stats OK")
