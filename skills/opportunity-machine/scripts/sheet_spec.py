#!/usr/bin/env python3
"""Especificacion de planillas (M4-P3): gramatica restringida de formulas con la misma semantica en Excel y en Python.

Spec de hoja (la que genera ``product_build.outline_for``):
    {"id", "title", "rows": N, "columns": [{"id", "label", "type", "formula"?, "total"?, "currency"?}]}
    type: text | number | money | percent | date. ``formula`` solo en number | money | percent.
    ``total``: "sum" agrega una fila de totales con SUM de la columna.

Gramatica (nada mas): referencias a columnas por id, numeros, ``+ - * /``, parentesis, menos unario,
``IF(cond,a,b)`` con comparaciones (``< > <= >= = <>``), ``ROUND(x,n)``, ``MIN(...)`` y ``MAX(...)``.
Nunca se evalua con ``eval``: se tokeniza y se interpreta un arbol propio.

Semantica comun (Excel y Python):
    * Si todas las entradas que usa la formula estan vacias, el resultado es vacio.
    * Una entrada vacia vale 0 en la aritmetica y en las comparaciones.
    * Si algun denominador de la formula vale 0 el resultado es vacio (no error, no inf).
    * ROUND redondea la mitad alejandose de cero, como Excel.

API publica:
    validate(spec) -> list[str]
    to_excel_formula(expr, row, colmap) -> str
    resolve(spec, col_id) -> str                  # expresion con las columnas calculadas ya sustituidas
    evaluate(spec, rows) -> list[dict]
    totals(spec, rows_out) -> dict
    edge_cases(spec) -> list[dict]
"""

from __future__ import annotations

import datetime as dt
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

TYPES = ("text", "number", "money", "percent", "date")
NUMERIC_TYPES = ("number", "money", "percent")
FUNCTIONS = {"IF": (3, 3), "ROUND": (2, 2), "MIN": (1, None), "MAX": (1, None)}
_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TOKEN_RE = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(<=|>=|<>|[-+*/(),<>=]))")
_EXCEL_EPOCH = dt.date(1899, 12, 30)


class SpecError(ValueError):
    """Formula o spec fuera de la gramatica."""


# --------------------------------------------------------------------------- analisis sintactico

def _tokenize(expr: str) -> list[tuple[str, str]]:
    if not isinstance(expr, str) or not expr.strip():
        raise SpecError("formula vacia")
    out: list[tuple[str, str]] = []
    pos = 0
    s = expr.rstrip()
    while pos < len(s):
        m = _TOKEN_RE.match(s, pos)
        if not m:
            raise SpecError(f"caracter no permitido en la formula: {s[pos:].strip()[:1]!r}")
        if m.group(1) is not None:
            out.append(("num", m.group(1)))
        elif m.group(2) is not None:
            out.append(("id", m.group(2)))
        else:
            out.append(("op", m.group(3)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, toks: list[tuple[str, str]]):
        self.t, self.i = toks, 0

    def peek(self) -> tuple[str, str] | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, op: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (op is not None and tok != ("op", op)):
            raise SpecError(f"se esperaba {op!r}" if op else "la formula termina antes de tiempo")
        self.i += 1
        return tok

    def parse(self) -> tuple:
        node = self.arith()
        if self.peek() is not None:
            raise SpecError(f"sobra {self.peek()[1]!r} en la formula")
        return node

    def cond(self) -> tuple:
        left = self.arith()
        tok = self.peek()
        if tok and tok[0] == "op" and tok[1] in ("<", ">", "<=", ">=", "=", "<>"):
            self.i += 1
            return ("cmp", tok[1], left, self.arith())
        raise SpecError("la condicion de IF necesita una comparacion (< > <= >= = <>)")

    def arith(self) -> tuple:
        node = self.term()
        while (tok := self.peek()) and tok[0] == "op" and tok[1] in ("+", "-"):
            self.i += 1
            node = ("bin", tok[1], node, self.term())
        return node

    def term(self) -> tuple:
        node = self.unary()
        while (tok := self.peek()) and tok[0] == "op" and tok[1] in ("*", "/"):
            self.i += 1
            node = ("bin", tok[1], node, self.unary())
        return node

    def unary(self) -> tuple:
        tok = self.peek()
        if tok == ("op", "-"):
            self.i += 1
            return ("neg", self.unary())
        if tok == ("op", "+"):
            self.i += 1
            return self.unary()
        return self.atom()

    def atom(self) -> tuple:
        kind, text = self.take()
        if kind == "num":
            return ("num", float(text), text)
        if kind == "id":
            if self.peek() == ("op", "("):
                name = text.upper()
                if name not in FUNCTIONS:
                    raise SpecError(f"funcion no permitida: {text}")
                self.take("(")
                args = [self.cond() if name == "IF" else self.arith()]
                while self.peek() == ("op", ","):
                    self.i += 1
                    args.append(self.arith())
                self.take(")")
                lo, hi = FUNCTIONS[name]
                if len(args) < lo or (hi is not None and len(args) > hi):
                    raise SpecError(f"{name} recibe {lo if hi == lo else f'{lo} o mas'} argumento(s), no {len(args)}")
                return ("call", name, args)
            return ("ref", text)
        if (kind, text) == ("op", "("):
            node = self.arith()
            self.take(")")
            return node
        raise SpecError(f"token inesperado: {text!r}")


def parse(expr: str) -> tuple:
    """Arbol de la formula; ``SpecError`` si sale de la gramatica."""
    try:
        return _Parser(_tokenize(expr)).parse()
    except RecursionError as exc:
        raise SpecError("formula demasiado anidada") from exc


def _walk(node: tuple):
    yield node
    if node[0] == "neg":
        yield from _walk(node[1])
    elif node[0] in ("bin", "cmp"):
        yield from _walk(node[2])
        yield from _walk(node[3])
    elif node[0] == "call":
        for a in node[2]:
            yield from _walk(a)


def refs(expr: str) -> list[str]:
    """Ids de columna que usa la formula, sin repetir y en orden de aparicion."""
    seen: list[str] = []
    for n in _walk(parse(expr)):
        if n[0] == "ref" and n[1] not in seen:
            seen.append(n[1])
    return seen


# --------------------------------------------------------------------------- spec

def _cols(spec: dict) -> dict[str, dict]:
    return {c["id"]: c for c in spec.get("columns", []) if isinstance(c, dict) and isinstance(c.get("id"), str)}


def validate(spec: Any) -> list[str]:
    """Lista de errores (vacia = spec valida). Nombres o funciones desconocidos son error."""
    errs: list[str] = []
    if not isinstance(spec, dict):
        return ["la hoja debe ser un objeto"]
    if not isinstance(spec.get("id"), str) or not _ID_RE.match(spec.get("id") or ""):
        errs.append("la hoja necesita un id alfanumerico")
    rows = spec.get("rows", 0)
    if isinstance(rows, bool) or not isinstance(rows, int) or rows < 0:
        errs.append("rows debe ser un entero mayor o igual a 0")
    columns = spec.get("columns")
    if not isinstance(columns, list) or not columns:
        return errs + ["la hoja necesita al menos una columna"]
    ids: list[str] = []
    for i, c in enumerate(columns):
        if not isinstance(c, dict):
            errs.append(f"columna {i}: debe ser un objeto")
            continue
        cid = c.get("id")
        if not isinstance(cid, str) or not _ID_RE.match(cid):
            errs.append(f"columna {i}: id invalido {cid!r}")
            continue
        if cid.upper() in FUNCTIONS:
            errs.append(f"columna {cid}: el id coincide con una funcion")
        if cid in ids:
            errs.append(f"columna {cid}: id repetido")
        ids.append(cid)
        if c.get("type") not in TYPES:
            errs.append(f"columna {cid}: tipo desconocido {c.get('type')!r}")
        if c.get("total") not in (None, "", "sum", "SUM"):
            errs.append(f"columna {cid}: total solo admite 'sum'")
    by_id = _cols(spec)
    graph: dict[str, list[str]] = {}
    for cid, c in by_id.items():
        f = c.get("formula")
        if f in (None, ""):
            continue
        if c.get("type") not in NUMERIC_TYPES:
            errs.append(f"columna {cid}: solo number, money o percent pueden tener formula")
        try:
            used = refs(f)
        except SpecError as exc:
            errs.append(f"columna {cid}: {exc}")
            continue
        graph[cid] = used
        for u in used:
            if u not in by_id:
                errs.append(f"columna {cid}: referencia desconocida {u!r}")
            elif by_id[u].get("type") not in NUMERIC_TYPES + ("date",):
                errs.append(f"columna {cid}: {u!r} es de tipo {by_id[u].get('type')} y no admite calculos")
    for start in graph:  # ciclos
        stack, seen = [start], set()
        while stack:
            cur = stack.pop()
            for nxt in graph.get(cur, []):
                if nxt == start:
                    errs.append(f"columna {start}: la formula se refiere a si misma")
                    stack = []
                    break
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
    return errs


def _check(spec: dict) -> None:
    errs = validate(spec)
    if errs:
        raise SpecError("; ".join(errs))


def _substitute(node: tuple, by_id: dict[str, dict], trail: tuple = ()) -> tuple:
    """Sustituye las referencias a columnas calculadas por su arbol: las entradas reales quedan a la vista."""
    k = node[0]
    if k == "ref":
        c = by_id.get(node[1])
        if c and c.get("formula") and node[1] not in trail:
            return _substitute(parse(c["formula"]), by_id, trail + (node[1],))
        return node
    if k == "neg":
        return ("neg", _substitute(node[1], by_id, trail))
    if k in ("bin", "cmp"):
        return (k, node[1], _substitute(node[2], by_id, trail), _substitute(node[3], by_id, trail))
    if k == "call":
        return ("call", node[1], [_substitute(a, by_id, trail) for a in node[2]])
    return node


# --------------------------------------------------------------------------- emision

_PREC = {"+": 1, "-": 1, "*": 2, "/": 2}


def _emit(node: tuple, ref) -> str:
    k = node[0]
    if k == "num":
        return node[2]
    if k == "ref":
        return ref(node[1])
    if k == "neg":
        inner = _emit(node[1], ref)
        return f"-({inner})" if node[1][0] == "bin" else f"-{inner}"
    if k == "cmp":
        return f"{_emit(node[2], ref)}{node[1]}{_emit(node[3], ref)}"
    if k == "call":
        return f"{node[1]}({','.join(_emit(a, ref) for a in node[2])})"
    op, left, right = node[1], node[2], node[3]
    ls, rs = _emit(left, ref), _emit(right, ref)
    if left[0] == "bin" and _PREC[left[1]] < _PREC[op]:
        ls = f"({ls})"
    if right[0] == "bin" and (_PREC[right[1]] < _PREC[op] or (_PREC[right[1]] == _PREC[op] and op in "-/")):
        rs = f"({rs})"
    return f"{ls}{op}{rs}"


def _denominators(node: tuple) -> list[tuple]:
    """Denominadores sin repetir, los internos antes que los que los contienen."""
    out: list[tuple] = []

    def go(n: tuple) -> None:
        if n[0] == "neg":
            go(n[1])
        elif n[0] in ("bin", "cmp"):
            go(n[2])
            go(n[3])
            if n[0] == "bin" and n[1] == "/":
                go_den(n[3])
        elif n[0] == "call":
            for a in n[2]:
                go(a)

    def go_den(d: tuple) -> None:
        if d not in out:
            out.append(d)

    go(node)
    return out


def to_excel_formula(expr: str, row: int, colmap: dict[str, str]) -> str:
    """Formula de Excel para la fila ``row`` (1-based). ``colmap``: id de columna -> letra.

    Envuelve con ``IF(todas las entradas vacias,"",...)`` y protege cada denominador con ``IF(den=0,"",...)``.
    Las referencias a columnas calculadas deben venir ya sustituidas (ver ``resolve``).
    """
    tree = parse(expr)
    used = [c for c in colmap if c in {n[1] for n in _walk(tree) if n[0] == "ref"}]
    unknown = [n[1] for n in _walk(tree) if n[0] == "ref" and n[1] not in colmap]
    if unknown:
        raise SpecError(f"referencia desconocida: {unknown[0]!r}")

    def cell(cid: str) -> str:
        return f"{colmap[cid]}{row}"

    body = _emit(tree, cell)
    for den in reversed(_denominators(tree)):
        body = f'IF({_emit(den, cell)}=0,"",{body})'
    if used:
        empties = ",".join(f'{cell(c)}=""' for c in used)
        cond = empties if len(used) == 1 else f"AND({empties})"
        body = f'IF({cond},"",{body})'
    return "=" + body


def resolve(spec: dict, col_id: str) -> str:
    """Expresion de la columna con las columnas calculadas sustituidas: solo quedan referencias a entradas."""
    _check(spec)
    by_id = _cols(spec)
    c = by_id.get(col_id)
    if c is None or not c.get("formula"):
        raise SpecError(f"{col_id!r} no es una columna calculada")
    return _emit(_substitute(parse(c["formula"]), by_id, (col_id,)), lambda x: x)


# --------------------------------------------------------------------------- evaluacion en Python

def _num(v: Any) -> float | None:
    """Valor de entrada a numero; None = vacio. Fechas a serial de Excel."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dt.datetime):
        v = v.date()
    if isinstance(v, dt.date):
        return float((v - _EXCEL_EPOCH).days)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            return float(s.replace(",", "."))
        except ValueError:
            pass
        try:
            return float((dt.date.fromisoformat(s[:10]) - _EXCEL_EPOCH).days)
        except ValueError:
            raise SpecError(f"valor no numerico: {v!r}")
    raise SpecError(f"valor no numerico: {v!r}")


def _round_half_away(x: float, n: int) -> float:
    q = Decimal(1).scaleb(-n)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP)) if x >= 0 else -float(Decimal(repr(-x)).quantize(q, rounding=ROUND_HALF_UP))


class _Zero(Exception):
    """Un denominador vale 0."""


def _eval(node: tuple, env: dict[str, float | None]) -> float:
    k = node[0]
    if k == "num":
        return node[1]
    if k == "ref":
        return env.get(node[1]) or 0.0
    if k == "neg":
        return -_eval(node[1], env)
    if k == "cmp":
        a, b, op = _eval(node[2], env), _eval(node[3], env), node[1]
        return float({"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b, "=": a == b, "<>": a != b}[op])
    if k == "bin":
        a, b, op = _eval(node[2], env), _eval(node[3], env), node[1]
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0:
            raise _Zero
        return a / b
    name, args = node[1], node[2]
    if name == "IF":
        return _eval(args[1] if _eval(args[0], env) else args[2], env)
    if name == "ROUND":
        return _round_half_away(_eval(args[0], env), int(_eval(args[1], env)))
    vals = [_eval(a, env) for a in args]
    return min(vals) if name == "MIN" else max(vals)


def _eval_formula(tree: tuple, env: dict[str, float | None]) -> float | None:
    used = [n[1] for n in _walk(tree) if n[0] == "ref"]
    if used and all(env.get(u) is None for u in used):
        return None
    try:
        for den in _denominators(tree):  # misma regla que el Excel: cualquier denominador en 0 deja la celda vacia
            if _eval(den, env) == 0:
                return None
        res = _eval(tree, env)
    except (_Zero, ArithmeticError, ValueError, RecursionError):
        return None
    return res if math.isfinite(res) else None


def evaluate(spec: dict, rows: list[dict]) -> list[dict]:
    """Copia de cada fila con las columnas calculadas. Una celda vacia es ``None``; nunca lanza ni devuelve inf/nan."""
    _check(spec)
    by_id = _cols(spec)
    trees = {cid: _substitute(parse(c["formula"]), by_id, (cid,)) for cid, c in by_id.items() if c.get("formula")}
    out = []
    for row in rows:
        env: dict[str, float | None] = {}
        for cid, c in by_id.items():
            if cid in trees:
                continue
            try:
                env[cid] = _num(row.get(cid)) if c.get("type") != "text" else None
            except SpecError:
                env[cid] = None
        res = dict(row)
        for cid, tree in trees.items():
            res[cid] = _eval_formula(tree, env)
        out.append(res)
    return out


def totals(spec: dict, rows_out: list[dict]) -> dict:
    """``SUM`` por columna con ``total``; las celdas vacias no suman."""
    res: dict[str, float] = {}
    for c in spec.get("columns", []):
        if str(c.get("total") or "").lower() == "sum":
            s = 0.0
            for r in rows_out:
                try:
                    v = _num(r.get(c["id"]))
                except SpecError:
                    v = None
                s += v or 0.0
            res[c["id"]] = s if math.isfinite(s) else 0.0
    return res


# --------------------------------------------------------------------------- casos limite

def edge_cases(spec: dict) -> list[dict]:
    """Filas de entrada para probar la hoja: vacio, 0, negativo, grande, fecha bisiesta, mixtos."""
    _check(spec)
    by_id = _cols(spec)
    inputs = [cid for cid, c in by_id.items() if not c.get("formula")]

    def fill(num: Any, date: Any, text: Any = "texto") -> dict:
        return {cid: (text if by_id[cid]["type"] == "text" else date if by_id[cid]["type"] == "date" else num)
                for cid in inputs}

    cases = [("vacio", fill(None, None, "")), ("cero", fill(0, "2026-01-01")), ("negativo", fill(-1, "2026-01-01")),
             ("grande", fill(1e15, "2026-01-01")), ("desbordamiento", fill(1e308, "2026-01-01")),
             ("fecha_bisiesta", fill(1, "2028-02-29")), ("uno", fill(1, "2026-01-01"))]
    nums = [cid for cid in inputs if by_id[cid]["type"] in NUMERIC_TYPES]
    for cid in nums:
        zero = fill(1, "2026-01-01")
        zero[cid] = 0
        cases.append((f"{cid}_en_cero", zero))
        part = fill(1, "2026-01-01")
        part[cid] = None
        cases.append((f"{cid}_vacio", part))
    return [{"name": n, "row": r} for n, r in cases]
