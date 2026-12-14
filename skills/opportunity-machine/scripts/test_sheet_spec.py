#!/usr/bin/env python3
"""Tests de sheet_spec (script plano con assert). Sin red ni archivos."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sheet_spec as ss  # noqa: E402

SPEC = {"id": "p", "title": "Presupuesto", "rows": 3, "columns": [
    {"id": "previsto", "label": "Previsto", "type": "money", "total": "sum"},
    {"id": "real", "label": "Real", "type": "money", "total": "sum"},
    {"id": "dif", "label": "Diferencia", "type": "money", "formula": "real-previsto", "total": "sum"},
    {"id": "pct", "label": "Desvio", "type": "percent", "formula": "ROUND(dif/previsto*100,1)"},
    {"id": "tope", "label": "Tope", "type": "number", "formula": "IF(real>previsto,MIN(real,100),MAX(previsto,0))"},
    {"id": "dia", "label": "Fecha", "type": "date"},
    {"id": "nota", "label": "Nota", "type": "text"}]}

# 1) validacion
assert ss.validate(SPEC) == [], ss.validate(SPEC)
for bad in ("__import__('os')", "__import__(real)", "open(real)", "real; 1", "real.x", "desconocida+1", "eval(real)",
            "IF(real,1,2)", "ROUND(real)", "real +", "(real", "nota+1"):
    errs = ss.validate({**SPEC, "columns": SPEC["columns"] + [{"id": "z", "label": "Z", "type": "number", "formula": bad}]})
    assert errs, f"deberia fallar: {bad}"
errs = ss.validate({**SPEC, "columns": SPEC["columns"] + [{"id": "z", "label": "Z", "type": "number", "formula": "__import__(real)"}]})
assert any("__import__" in e for e in errs), errs
assert ss.validate({**SPEC, "columns": [{"id": "a", "type": "number", "formula": "b"}, {"id": "b", "type": "number", "formula": "a"}]})
assert ss.validate({"id": "x", "rows": 1, "columns": [{"id": "a", "type": "color"}]})
assert ss.validate("no es dict") and ss.validate({"id": "x", "rows": 1, "columns": []})
assert ss.validate({**SPEC, "columns": SPEC["columns"] + [{"id": "previsto", "type": "number"}]})  # id repetido

# 2) formulas de Excel
cm = {"previsto": "B", "real": "C", "dif": "D"}
assert ss.to_excel_formula("real-previsto", 2, {"previsto": "B", "real": "C"}) == '=IF(AND(B2="",C2=""),"",C2-B2)'
assert ss.to_excel_formula("real", 5, {"real": "C"}) == '=IF(C5="","",C5)'
assert ss.to_excel_formula("2*3", 2, {}) == "=2*3"
assert ss.to_excel_formula("real/previsto", 2, {"previsto": "B", "real": "C"}) == '=IF(AND(B2="",C2=""),"",IF(B2=0,"",C2/B2))'
assert ss.to_excel_formula("(real-previsto)*2-(previsto-real)", 3, {"previsto": "B", "real": "C"}) == \
    '=IF(AND(B3="",C3=""),"",(C3-B3)*2-(B3-C3))'
assert ss.to_excel_formula("real-(previsto+1)", 2, {"previsto": "B", "real": "C"}).endswith("C2-(B2+1))")
assert ss.to_excel_formula("-real", 2, {"real": "C"}).endswith("-C2)")
assert ss.resolve(SPEC, "pct") == "ROUND((real-previsto)/previsto*100,1)"
f = ss.to_excel_formula(ss.resolve(SPEC, "pct"), 2, {"previsto": "B", "real": "C"})
assert f == '=IF(AND(B2="",C2=""),"",IF(B2=0,"",ROUND((C2-B2)/B2*100,1)))', f
assert "IF(C2>B2,MIN(C2,100),MAX(B2,0))" in ss.to_excel_formula(ss.resolve(SPEC, "tope"), 2, {"previsto": "B", "real": "C"})
try:
    ss.to_excel_formula("__import__(1)", 2, cm)
    raise SystemExit("debia fallar")
except ss.SpecError:
    pass
try:
    ss.to_excel_formula("zzz+1", 2, cm)
    raise SystemExit("debia fallar")
except ss.SpecError:
    pass

# 3) evaluacion
out = ss.evaluate(SPEC, [{"previsto": 10, "real": 12}, {}, {"previsto": 0, "real": 5}, {"previsto": 200, "real": 150}])
assert out[0]["dif"] == 2 and out[0]["pct"] == 20.0 and out[0]["tope"] == 12
assert out[1]["dif"] is None and out[1]["pct"] is None and out[1]["tope"] is None   # todo vacio -> vacio
assert out[2]["dif"] == 5 and out[2]["pct"] is None                                 # denominador 0 -> vacio
assert out[3]["dif"] == -50 and out[3]["pct"] == -25.0 and out[3]["tope"] == 200
assert ss.evaluate({"id": "r", "rows": 1, "columns": [{"id": "a", "type": "number"}, {"id": "b", "type": "number", "formula": "ROUND(a,0)"}]},
                   [{"a": 2.5}, {"a": -2.5}, {"a": 0.5}])[0]["b"] == 3.0
r = ss.evaluate({"id": "r", "rows": 1, "columns": [{"id": "a", "type": "number"}, {"id": "b", "type": "number", "formula": "ROUND(a,0)"}]},
                [{"a": -2.5}, {"a": 0.5}, {"a": 1.005}])
assert [x["b"] for x in r] == [-3.0, 1.0, 1.0]
d = ss.evaluate({"id": "r", "rows": 1, "columns": [{"id": "ini", "type": "date"}, {"id": "fin", "type": "date"},
                                                    {"id": "dias", "type": "number", "formula": "fin-ini"}]},
                [{"ini": "2028-02-28", "fin": "2028-03-01"}])
assert d[0]["dias"] == 2.0   # 2028 es bisiesto: 28 feb -> 29 feb -> 1 mar
tot = ss.totals(SPEC, ss.evaluate(SPEC, [{"previsto": 10, "real": 12}, {"previsto": 5, "real": 4}, {}]))
assert tot == {"previsto": 15.0, "real": 16.0, "dif": 1.0}, tot

# 4) casos limite: ni excepciones ni inf/nan
cases = ss.edge_cases(SPEC)
names = {c["name"] for c in cases}
assert {"vacio", "cero", "negativo", "grande", "fecha_bisiesta", "desbordamiento"} <= names, names
for c in cases:
    for row in ss.evaluate(SPEC, [c["row"]]):
        for k, v in row.items():
            assert not (isinstance(v, float) and not math.isfinite(v)), (c["name"], k, v)
assert ss.evaluate(SPEC, [next(c["row"] for c in cases if c["name"] == "desbordamiento")])[0]["dif"] == 0.0
assert next(r for r in ss.evaluate(SPEC, [c["row"] for c in cases if c["name"] == "vacio"]))["dif"] is None
# un texto en un campo numerico no rompe
assert ss.evaluate(SPEC, [{"previsto": "abc", "real": 3}])[0]["dif"] == 3
# sin formulas
assert ss.evaluate({"id": "q", "rows": 1, "columns": [{"id": "a", "type": "text"}]}, [{"a": "x"}]) == [{"a": "x"}]
print("OK test_sheet_spec")
