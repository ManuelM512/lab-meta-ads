#!/usr/bin/env python3
"""Envoltorio IA de Build 08 sobre templates/operator-command-center/ai_runtime.py.

No lanza excepciones hacia el llamador. API estable:
    detect() -> dict                                   (detect_ai_runtime del runtime)
    run_text(prompt, tier="fast", provider="auto", timeout_s=120, model=None) -> {"ok","provider","text"|"error"}
    run_json(prompt, tier="fast", provider="auto", timeout_s=120, retries=1, model=None)
        -> {"ok","provider","data"|"error","raw"}
    extract_json(text) -> obj | None

tier: "fast" -> env MACHINE_MODEL_FAST (default haiku); "smart" -> MACHINE_MODEL_SMART (default sonnet).
``model`` (opcional) reemplaza al modelo del tier. El modelo solo se pasa si el proveedor resuelto es claude-cli. MACHINE_AI_PROVIDER=none o
provider="none" -> ok=False, provider="none" sin invocar nada. Si provider="auto" y
MACHINE_AI_PROVIDER esta definido (y no vacio), ese valor manda.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_PATH = REPO_ROOT / "templates" / "operator-command-center" / "ai_runtime.py"

_runtime_mod: Any = None


def _runtime() -> Any:
    global _runtime_mod
    if _runtime_mod is None:
        spec = importlib.util.spec_from_file_location("_machine_ai_runtime", RUNTIME_PATH)
        if spec is None or spec.loader is None:
            raise ImportError(f"No se pudo cargar {RUNTIME_PATH}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _runtime_mod = mod
    return _runtime_mod


def _none(error: str = "IA desactivada (provider=none).") -> dict[str, Any]:
    return {"ok": False, "provider": "none", "error": error}


def _effective_provider(provider: str) -> str:
    env = (os.getenv("MACHINE_AI_PROVIDER") or "").strip().lower()
    prov = (provider or "auto").strip().lower()
    if prov == "auto" and env:
        return env
    return prov


def model_for(tier: str) -> str:
    if str(tier).lower() == "smart":
        return (os.getenv("MACHINE_MODEL_SMART") or "sonnet").strip()
    return (os.getenv("MACHINE_MODEL_FAST") or "haiku").strip()


def detect() -> dict[str, Any]:
    try:
        return _runtime().detect_ai_runtime()
    except Exception as exc:  # noqa: BLE001
        return {"preferred": "none", "mode_label": f"error: {exc}", "uses_subscription": False, "available": {}}


def run_text(
    prompt: str,
    tier: str = "fast",
    provider: str = "auto",
    timeout_s: int = 120,
    model: str | None = None,
) -> dict[str, Any]:
    try:
        prov = _effective_provider(provider)
        if prov == "none":
            return _none()
        rt = _runtime()
        chosen = rt.detect_ai_runtime()["preferred"] if prov == "auto" else prov
        if chosen == "none":
            return _none("Sin motor IA configurado (instala claude/agy CLI o configura API key).")
        model_name = ((model or "").strip() or model_for(tier)) if chosen == "claude-cli" else ""
        # Todos los prompts de Build 08 llevan texto scrapeado: untrusted=True hace que el
        # runtime no use agy-cli (no puede desactivar herramientas). En "auto" se le deja
        # elegir el siguiente motor seguro; pedido explícito de agy-cli se rechaza.
        res = rt.run_ai_prompt(
            prompt,
            provider="auto" if (prov == "auto" and chosen == "agy-cli") else chosen,
            timeout_s=timeout_s,
            model=model_name,
            untrusted=True,
        )
        out: dict[str, Any] = {"ok": bool(res.get("ok")), "provider": res.get("provider", chosen)}
        if out["ok"]:
            out["text"] = str(res.get("text") or "")
        else:
            out["error"] = str(res.get("error") or "error desconocido")
        return out
    except Exception as exc:  # noqa: BLE001  (TimeoutExpired, URLError, OSError, ...)
        return {"ok": False, "provider": _effective_provider(provider), "error": f"{type(exc).__name__}: {exc}"[:400]}


def _balanced_spans(text: str) -> list[tuple[int, int]]:
    """Spans [i, j) de objetos/arrays balanceados, uno por cada apertura posible (respeta strings JSON).
    Los spans pueden anidarse: quien los consume decide cuales saltar."""
    spans: list[tuple[int, int]] = []
    i, n = 0, len(text)
    while i < n:
        if text[i] not in "{[":
            i += 1
            continue
        stack: list[str] = []
        in_str = esc = False
        j = i
        end = -1
        while j < n:
            c = text[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            else:
                if c == '"':
                    in_str = True
                elif c in "{[":
                    stack.append("}" if c == "{" else "]")
                elif c in "}]":
                    if not stack or stack.pop() != c:
                        break
                    if not stack:
                        end = j + 1
                        break
            j += 1
        if end > 0:
            spans.append((i, end))
        i += 1
    return spans


def _try_load(s: str) -> tuple[bool, Any]:
    s = s.strip()
    for cand in (s, re.sub(r",\s*([}\]])", r"\1", s)):
        try:
            return True, json.loads(cand)
        except (ValueError, TypeError):
            continue
    return False, None


def extract_json(text: Any) -> Any:
    """Extrae el primer JSON util de ``text``: texto puro, bloque ```json, o primer objeto/array
    balanceado rodeado de prosa. Tolera comas finales. Prefiere dict o lista con dicts sobre
    escalares/listas triviales como ``[1]``. Devuelve None si no hay nada parseable."""
    if not isinstance(text, str) or not text.strip():
        return None
    ok, val = _try_load(text)
    if ok and isinstance(val, (dict, list)):
        return val
    candidates: list[Any] = []
    for m in re.finditer(r"```[a-zA-Z0-9_-]*\s*\n?(.*?)```", text, re.DOTALL):
        ok, val = _try_load(m.group(1))
        if ok and isinstance(val, (dict, list)):
            return val
        inner, cov = m.group(1), 0
        for a, b in _balanced_spans(inner):
            if a < cov:
                continue
            ok, val = _try_load(inner[a:b])
            if ok:
                candidates.append(val)
                cov = b
    covered = 0
    for a, b in _balanced_spans(text):
        if a < covered:
            continue
        ok, val = _try_load(text[a:b])
        if ok:
            candidates.append(val)
            covered = b
    for v in candidates:
        if isinstance(v, dict) or (isinstance(v, list) and any(isinstance(x, dict) for x in v)):
            return v
    return candidates[0] if candidates else None


def run_json(
    prompt: str,
    tier: str = "fast",
    provider: str = "auto",
    timeout_s: int = 120,
    retries: int = 1,
    model: str | None = None,
) -> dict[str, Any]:
    """Como run_text pero parsea JSON. Reintenta ``retries`` veces (si la respuesta no parsea o la
    llamada falla de forma no-'none') con una instruccion extra de solo-JSON."""
    last: dict[str, Any] = {"ok": False, "provider": "none", "error": "sin intentos", "raw": ""}
    try:
        suffix = ""
        for _ in range(max(0, int(retries)) + 1):
            res = run_text(prompt + suffix, tier=tier, provider=provider, timeout_s=timeout_s, model=model)
            if res.get("provider") == "none" and not res.get("ok"):
                return {"ok": False, "provider": "none", "error": res.get("error", ""), "raw": ""}
            if not res.get("ok"):
                last = {"ok": False, "provider": res.get("provider", "none"), "error": res.get("error", ""), "raw": ""}
                continue
            raw = res.get("text", "")
            data = extract_json(raw)
            if data is not None:
                return {"ok": True, "provider": res["provider"], "data": data, "raw": raw}
            last = {"ok": False, "provider": res["provider"], "error": "respuesta sin JSON valido", "raw": raw}
            suffix = "\n\nIMPORTANTE: responde UNICAMENTE con JSON valido, sin texto adicional ni markdown."
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "provider": "none", "error": f"{type(exc).__name__}: {exc}"[:400], "raw": ""}
    return last


if __name__ == "__main__":
    print(json.dumps(detect(), ensure_ascii=False, indent=2))
