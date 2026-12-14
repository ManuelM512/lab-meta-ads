#!/usr/bin/env python3
"""Configuracion del bucle de infoproductos (``infoproduct.config.json``).

Cada hoja es ``{"value", "source", "confidence"}`` con confidence en A, B, C, opinion o dueño.

API publica:
    load_info_config(path=None) -> dict      (archivo junto al script si path es None; inexistente -> FileNotFoundError)
    val(cfg, dotted, default=None)           valor de la hoja (o la subseccion si la ruta no llega a una hoja)
    meta(cfg, dotted) -> dict | None         {"source", "confidence"} de la hoja, None si no existe
    is_leaf(node) -> bool
    iter_leaves(cfg) -> iterator de (ruta, hoja)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

CONFIG_PATH = Path(__file__).with_name("infoproduct.config.json")
CONFIDENCES = ("A", "B", "C", "opinion", "dueño")


def load_info_config(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else CONFIG_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{p}: la raiz debe ser un objeto")
    return data


def is_leaf(node: Any) -> bool:
    return isinstance(node, dict) and "value" in node and "source" in node and "confidence" in node


def _walk(cfg: Any, dotted: str) -> Any:
    node = cfg
    for part in dotted.split("."):
        if is_leaf(node) or not isinstance(node, dict) or part not in node:
            raise KeyError(dotted)
        node = node[part]
    return node


def val(cfg: dict, dotted: str, default: Any = None) -> Any:
    try:
        node = _walk(cfg, dotted)
    except KeyError:
        return default
    return node["value"] if is_leaf(node) else node


def meta(cfg: dict, dotted: str) -> dict | None:
    try:
        node = _walk(cfg, dotted)
    except KeyError:
        return None
    if not is_leaf(node):
        return None
    return {"source": node["source"], "confidence": node["confidence"]}


def iter_leaves(cfg: Any, prefix: str = "") -> Iterator[tuple[str, dict]]:
    if is_leaf(cfg):
        yield prefix, cfg
    elif isinstance(cfg, dict):
        for k, v in cfg.items():
            yield from iter_leaves(v, f"{prefix}.{k}" if prefix else k)
