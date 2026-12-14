#!/usr/bin/env python3
"""Tests de info_config (script plano con assert)."""
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import info_config as ic  # noqa: E402

cfg = ic.load_info_config()

# Toda hoja tiene source y confidence valida
leaves = list(ic.iter_leaves(cfg))
assert len(leaves) > 100, len(leaves)
for path, leaf in leaves:
    assert isinstance(leaf["source"], str) and leaf["source"].strip(), f"{path}: sin source"
    assert leaf["confidence"] in ic.CONFIDENCES, f"{path}: confidence {leaf['confidence']!r}"

# Valores propios de M0-P2
assert ic.val(cfg, "profile.billing") == "one_time"
assert ic.val(cfg, "profile.funnel_type") == "checkout_directo"
assert ic.val(cfg, "economics.bump_take_rate") == 0.20 and ic.meta(cfg, "economics.bump_take_rate")["confidence"] == "B"
assert ic.val(cfg, "economics.upsell_take_rate") == 0.0
assert ic.val(cfg, "economics.refund_rate_assumed") == 0.08
assert ic.val(cfg, "economics.target_cpa_factor") == 0.8
assert ic.val(cfg, "fx.rates") == {}

# Lectura puntual, defaults y subsecciones
assert ic.val(cfg, "audit.fatigue_frequency") == 3
assert ic.val(cfg, "audit.no_existe", 42) == 42
assert ic.val(cfg, "audit.fatigue_frequency.x", "d") == "d"
assert ic.meta(cfg, "audit.no_existe") is None
assert ic.meta(cfg, "audit") is None
assert "hotmart" in ic.val(cfg, "platforms")
assert ic.val(cfg, "transfer.target_markets.AR.voseo") is True
assert ic.val(cfg, "transfer.target_markets.AR.cpm_usd") is None
assert ic.val(cfg, "detect.checkout_domains")[0]["pattern"] == "pay.hotmart.com"

# Roundtrip desde otra ruta, con tilde y ñ
tmp = Path(__file__).resolve().parent / ".tmp_test_info_config"
shutil.rmtree(tmp, ignore_errors=True)
tmp.mkdir()
try:
    p = tmp / "c.json"
    p.write_text(json.dumps({"a": {"b": {"value": "dueño", "source": "x", "confidence": "dueño"}}}, ensure_ascii=False), encoding="utf-8")
    c2 = ic.load_info_config(p)
    assert ic.val(c2, "a.b") == "dueño"
    try:
        ic.load_info_config(tmp / "nope.json")
        raise AssertionError("debia fallar")
    except FileNotFoundError:
        pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# Toda clave literal leída con val(...) existe en el JSON (si no, el código usa un default que nadie puede editar).
# Las claves con f-string (país, plataforma, moneda, tipo de acción) son dinámicas: de ellas se exige que exista la
# sección fija que las precede, no la hoja concreta.
_VAL = re.compile(r"\bval\(\s*(?:[^,()]|\([^()]*\))+?,\s*(f?)([\"'])([A-Za-z_][\w.{}\[\]\"']*)\2")
missing, dynamic, NONE = [], [], object()
for f in sorted(Path(__file__).resolve().parent.glob("*.py")):
    if f.name.startswith("test_") or f.name == "info_config.py":
        continue
    for m in _VAL.finditer(f.read_text(encoding="utf-8")):
        key = m.group(3)
        if m.group(1) or "{" in key:
            prefix = key.split("{")[0].rstrip(".")
            if prefix and ic.val(cfg, prefix, NONE) is NONE:
                dynamic.append(f"{f.name}: {key}")
        elif ic.val(cfg, key, NONE) is NONE:
            missing.append(f"{f.name}: {key}")
assert not missing, f"claves leídas con val que no existen en infoproduct.config.json: {sorted(set(missing))}"
assert not dynamic, f"claves dinámicas sin su sección en el JSON: {sorted(set(dynamic))}"

print("test_info_config OK")
