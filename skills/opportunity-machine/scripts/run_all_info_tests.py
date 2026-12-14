#!/usr/bin/env python3
"""Aceptación global (M10-P2): corre, de a uno y sin ``shell``, cada ``test_*.py`` de ``opportunity-machine/scripts`` y de
``meta-judge/scripts``, imprime una tabla y sale con 1 si alguno falla.

    python run_all_info_tests.py [--only SUBCADENA] [--timeout SEGUNDOS]

Estados: OK (exit 0), SKIP (exit 0 y la última línea de la salida empieza con SKIP; pasa, pero se lista), FALLA (exit
distinto de 0) y TIEMPO (superó el límite). De cada test se muestra la última línea no vacía de su salida; de los que
fallan, además, las líneas ``[DEFECTO]`` y las últimas líneas de salida.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIRS = [HERE, HERE.parent.parent / "meta-judge" / "scripts"]
DEFAULT_TIMEOUT_S = 900


def discover(only: str | None = None) -> list[Path]:
    files: list[Path] = []
    for d in DIRS:
        if d.is_dir():
            files += sorted(p for p in d.glob("test_*.py") if only is None or only in p.name)
    return files


def run_one(path: Path, timeout_s: int) -> dict:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    t0 = time.monotonic()
    try:
        r = subprocess.run([sys.executable, str(path)], cwd=str(path.parent), capture_output=True, timeout=timeout_s, env=env)
        code, out = r.returncode, r.stdout.decode("utf-8", "replace")
        err = r.stderr.decode("utf-8", "replace")
        out = out if out.strip() and code == 0 else out + "\n" + err  # con éxito manda la salida estándar; con falla, también el error
        status = "OK" if code == 0 else "FALLA"
    except subprocess.TimeoutExpired as exc:
        code, status = -1, "TIEMPO"
        out = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
    lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
    last = lines[-1] if lines else ""
    if status == "OK" and last.upper().startswith("SKIP"):
        status = "SKIP"
    return {"file": path.name, "dir": path.parent.parent.name, "status": status, "code": code,
            "secs": time.monotonic() - t0, "last": last, "lines": lines}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Corre todos los test_*.py del perfil infoproducto y del Juez")
    ap.add_argument("--only", help="solo los tests cuyo nombre contiene esta cadena")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="segundos por test")
    a = ap.parse_args(argv)
    files = discover(a.only)
    if not files:
        print("no hay tests que correr")
        return 1
    results = []
    for f in files:
        print(f"corriendo {f.parent.parent.name}/{f.name} ...", flush=True)
        results.append(run_one(f, a.timeout))
    width = max(len(r["file"]) for r in results)
    print("\n" + f"{'test':<{width}}  {'estado':<6}  {'exit':>4}  {'seg':>6}  última línea")
    print("-" * (width + 40))
    for r in results:
        print(f"{r['file']:<{width}}  {r['status']:<6}  {r['code']:>4}  {r['secs']:>6.1f}  {r['last'][:90]}")
    bad = [r for r in results if r["status"] in ("FALLA", "TIEMPO")]
    skipped = [r for r in results if r["status"] == "SKIP"]
    print(f"\n{len(results)} tests: {sum(r['status'] == 'OK' for r in results)} OK, {len(skipped)} SKIP, {len(bad)} con falla; "
          f"{sum(r['secs'] for r in results):.0f} s en total")
    for r in skipped:
        print(f"SKIP {r['file']}: {r['last']}")
    for r in bad:
        print(f"\n--- {r['file']} ({r['status']}, exit {r['code']}) ---")
        for ln in [x for x in r["lines"] if x.startswith("[DEFECTO]")] + r["lines"][-12:]:
            print(f"  {ln[:200]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
