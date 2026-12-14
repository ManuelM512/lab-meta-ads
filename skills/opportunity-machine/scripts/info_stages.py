#!/usr/bin/env python3
"""Etapas del perfil ``infoproducto`` del runner (solo despacho, sin logica de negocio).

INFO_STAGES        orden fijo de las etapas del perfil.
REUSED_STAGES      etapas que reutilizan las funciones de machine.py (spy, ingest, relevance, funnel).
STAGE_MODULES      etapa nueva -> nombre del modulo que expone ``run_stage(ctx) -> {status, summary, data}``.
resolve(name)      modulo de la etapa, o None SOLO si falta ese modulo; cualquier otro error de import se propaga.
"""
from __future__ import annotations

import importlib
from types import ModuleType

INFO_STAGES = ["spy", "ingest", "relevance", "funnel", "detect", "estimate", "transfer", "create", "offer",
               "plan_test", "sales", "audit", "board"]
REUSED_STAGES = ("spy", "ingest", "relevance", "funnel")
STAGE_MODULES = {
    "detect": "product_detect",
    "estimate": "perf_estimate",
    "transfer": "transfer",
    "create": "product_build",
    "offer": "info_offer",
    "plan_test": "info_test_plan",
    "sales": "sales_core",
    "audit": "ad_audit",
    "board": "board",
}


def resolve(name: str) -> ModuleType | None:
    modname = STAGE_MODULES[name]
    importlib.invalidate_caches()  # un modulo creado despues de un intento fallido no se ve sin esto
    try:
        return importlib.import_module(modname)
    except ModuleNotFoundError as exc:
        if exc.name == modname:
            return None
        raise
