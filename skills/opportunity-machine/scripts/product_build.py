#!/usr/bin/env python3
"""Etapa ``create`` del perfil infoproducto (M4-P1): esqueleto determinista del producto y gate de firma.

API publica:
    outline_for(transfer_row, detected_row, info_cfg) -> dict
    build_version(conn, product_id, info_cfg, provider, data_dir, edited_from=None, by="") -> int
    mark_fact(conn, version_id, index, by, source="", illustrative=False) -> None
    write_control_report(conn, version_id, reports_dir) -> Path
    run_stage(ctx) -> {"status", "summary", "data"}

Puntos de enchufe (se cargan con ``_try``; si el modulo no existe se usa el default y se declara en la procedencia/qa):
    product_content.generate(outline, source_ctx, info_cfg, provider) -> dict | None
    product_export.export(version_dir, outline, content, info_cfg) -> {"files": [...], "qa": {...}}
    originality.check(texts, source_texts, info_cfg, provider, source_lang, target_lang) -> dict
    product_content.outline(transfer_row, detected_row, info_cfg, provider) -> dict | None   (opcional)

Estados de version: listo_para_firma | pendiente_verificacion | qa_fallida | firmado.
CLI: --product ID [--facts] | --mark-fact VID --index N (--source S | --illustrative) --by X |
     --new-version PID --from-edited VID --by X | --report VID   (todos con --db, --data-dir, --reports-dir)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import hashlib
import html as html_lib
import importlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approvals  # noqa: E402
from common import note_box, now_iso, render_page, table, write_report  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

DEFAULT_SECTION_TITLES = ["Punto de partida", "Pasos principales", "Errores frecuentes", "Revisión final"]


# --------------------------------------------------------------------------- utilidades

def _try(mod: str, fn: str) -> Callable | None:
    """Funcion ``fn`` de ``mod`` o None si el modulo no existe (otros errores de import se propagan)."""
    try:
        m = importlib.import_module(mod)
    except ModuleNotFoundError as exc:
        if exc.name == mod:
            return None
        raise
    return getattr(m, fn, None)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _jl(raw: Any, default: Any) -> Any:
    try:
        v = json.loads(raw) if isinstance(raw, str) and raw else default
    except (TypeError, ValueError):
        return default
    return v if v is not None else default


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


UNLOCALIZED_MARK = "sin localizar"  # marcador que deja transfer cuando no hay tema en el idioma del destino


def _row(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict | None:
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r is not None else None


def _transfer_snapshot(t: dict) -> dict:
    return {k: t.get(k) for k in ("detected_id", "kind", "target_country", "target_industry", "price_amount",
                                  "price_currency", "promise_adapted", "gap_class")}


# --------------------------------------------------------------------------- esquema

# Plantillas propias de modulo, por idioma del destino. Del competidor solo se toma la cantidad de modulos y el formato:
# ninguna de sus frases (ni traducida) entra al esquema. ``{t}`` = tema del traslado, ``{obj}`` = objeto segun el formato.
_OBJ = {
    "es": {"plantilla": "la plantilla", "pack": "el paquete", "checklist": "la lista de verificación", "guia": "la guía"},
    "en": {"plantilla": "the template", "pack": "the pack", "checklist": "the checklist", "guia": "the guide"},
}
_MODULES = {
    "es": [
        ("Punto de partida: {t}", ["Qué necesitas tener a mano antes de empezar", "Cómo poner tu objetivo en una frase",
                                   "Cómo leer {obj} y en qué orden usarla"]),
        ("Cómo usar {obj} paso a paso", ["Los datos que vas a cargar primero", "El primer paso concreto, con un ejemplo",
                                         "Cómo comprobar que quedó bien"]),
        ("Orden y prioridades: {t}", ["Qué va primero y qué puede esperar", "Cómo repartir el trabajo en el tiempo",
                                        "Cómo marcar lo que ya está resuelto"]),
        ("Seguimiento y registro", ["Qué anotar cada semana", "Cómo detectar a tiempo lo que se desvía",
                                    "Cómo guardar el historial para consultarlo después"]),
        ("Errores frecuentes y cómo evitarlos", ["Los tropiezos más comunes al empezar", "Señales de que algo no está funcionando",
                                                 "Cómo corregir el rumbo sin empezar de cero"]),
        ("Revisión final y próximos pasos", ["Lista de comprobación antes de dar el trabajo por terminado",
                                             "Qué ajustar según tu caso", "Cómo mantener {obj} al día"]),
        ("Ajustes a tu medida", ["Qué adaptar según tu situación", "Cómo dejar notas para ti mismo",
                                 "Cuándo conviene rehacer una parte"]),
        ("Hoja de ruta de las próximas semanas", ["Qué revisar la semana que viene", "Cómo planificar el mes siguiente",
                                                  "Cómo decidir cuándo cerrar el proyecto"]),
    ],
    "en": [
        ("Where to start: {t}", ["What to have at hand before you begin", "How to state your goal in one sentence",
                                 "How to read {obj} and in which order to use it"]),
        ("Using {obj} step by step", ["The data to enter first", "The first concrete step, with an example",
                                      "How to check that it worked"]),
        ("Order and priorities: {t}", ["What goes first and what can wait", "How to spread the work over time",
                                          "How to mark what is already done"]),
        ("Follow-up and records", ["What to write down each week", "How to spot early what drifts off track",
                                   "How to keep a history to look back on"]),
        ("Common mistakes and how to avoid them", ["The most frequent stumbles at the start",
                                                    "Signs that something is not working", "How to correct course without starting over"]),
        ("Final review and next steps", ["A checklist before calling the work finished", "What to adjust for your case",
                                         "How to keep {obj} up to date"]),
        ("Adjusting it to your case", ["What to adapt to your situation", "How to leave notes for yourself",
                                       "When it is worth redoing a part"]),
        ("Roadmap for the coming weeks", ["What to review next week", "How to plan the following month",
                                          "How to decide when to close the project"]),
    ],
}
_L10N = {
    "es": {"checklist": "Lista de seguimiento", "done": "Completado", "sheet": "Planilla de trabajo", "concept": "Concepto",
           "value": "Valor", "reviewed": "Revisado"},
    "en": {"checklist": "Follow-up checklist", "done": "Done", "sheet": "Worksheet", "concept": "Item",
           "value": "Value", "reviewed": "Reviewed"},
}
_TOPIC_RE = re.compile(r"^\S+(?:\s\S+)?\s+(?:para|del|de|for|of)\s+(.+)$", re.I)


def topic_of(promise: str) -> str:
    """Tema de una promesa adaptada: 'Plantilla para organizar tu boda' -> 'organizar tu boda'."""
    p = re.sub(r"\s+", " ", str(promise or "")).strip().rstrip(".")
    m = _TOPIC_RE.match(p)
    return (m.group(1).strip() if m else p) or p


def outline_for(transfer_row: Any, detected_row: Any, info_cfg: dict) -> dict:
    t, d = dict(transfer_row or {}), dict(detected_row or {})
    title = (t.get("promise_adapted") or d.get("promise") or "Producto").strip()
    language = (t.get("target_language") or d.get("language") or "es").strip().lower()
    country = (t.get("target_country") or "").strip().upper()
    locale = f"{language}-{country}" if country else language
    fmt = d.get("format") or ""
    by_format = val(info_cfg, "create.deliverables_by_format", {}) or {}
    deliverables = list(by_format.get(fmt) or by_format.get("guia") or ["guia"])
    lg = language if language in _MODULES else "es"
    obj = _OBJ[lg].get(fmt) or _OBJ[lg]["guia"]
    topic = topic_of(title)
    ll = _L10N[lg]

    # del competidor solo cuenta cuantos modulos tiene; los titulos y puntos salen de las plantillas propias
    n_src = len([x for x in _jl(d.get("syllabus_json"), []) if (x.get("title") if isinstance(x, dict) else x)])
    n = max(1, min(n_src or len(DEFAULT_SECTION_TITLES), len(_MODULES[lg])))
    mods = [(tt.format(t=topic, obj=obj), [b.format(t=topic, obj=obj) for b in bb]) for tt, bb in _MODULES[lg][:n]]
    titles = [m[0] for m in mods]

    sections: list[dict] = []
    if "guia" in deliverables:
        for i, (st, bullets) in enumerate(mods, 1):
            sections.append({"id": f"s{i:02d}", "title": st, "kind": "texto", "bullets": list(bullets)})
    if "checklist" in deliverables:
        sections.append({"id": f"s{len(sections) + 1:02d}", "title": ll["checklist"], "kind": "checklist",
                         "bullets": [f"{ll['done']}: {st}" for st in titles]})
    sheets: list[dict] = []
    if "planilla" in deliverables:
        sheets.append({"id": "planilla", "title": ll["sheet"], "rows": 20,
                       "columns": [{"id": "concepto", "label": ll["concept"], "type": "text"},
                                   {"id": "valor", "label": ll["value"], "type": "number"}]})
    bump_kind = (val(info_cfg, "create.bump_deliverable", "") or "").strip()
    bump = {"kind": bump_kind, "title": f"{bump_kind.capitalize()}: {title}",
            "bullets": [f"{ll['reviewed']}: {st}" for st in titles]} if bump_kind else None
    return {"title": title, "locale": locale, "language": language, "country": country, "format": fmt,
            "sections": sections, "sheets": sheets, "bump": bump}


# --------------------------------------------------------------------------- defaults (puntos de enchufe)

def _default_content(outline: dict) -> dict:
    secs = []
    for s in outline.get("sections", []):
        lines = [f"# {s['title']}", ""]
        if s.get("kind") == "checklist":
            lines += [f"- [ ] {b}" for b in s.get("bullets", [])]
        else:
            lines += [f"En esta sección vas a trabajar: {s['title']}.", ""]
            lines += [f"- {b}" for b in s.get("bullets", [])]
        secs.append({"id": s["id"], "markdown": "\n".join(lines).rstrip() + "\n"})
    return {"sections": secs, "facts": [], "provenance": {}}


def _md_to_html(md: str) -> str:
    out, in_list = [], False
    for line in md.splitlines():
        m = re.match(r"^\s*-\s+(\[[ xX]\]\s+)?(.*)$", line)
        if m:
            if not in_list:
                out.append("<ul>")
                in_list = True
            box = "&#9744; " if m.group(1) else ""
            out.append(f"<li>{box}{html_lib.escape(m.group(2))}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        h = re.match(r"^(#{1,3})\s+(.*)$", line)
        if h:
            out.append(f"<h{len(h.group(1))}>{html_lib.escape(h.group(2))}</h{len(h.group(1))}>")
        elif line.strip():
            out.append(f"<p>{html_lib.escape(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


_PRINT_CSS = ("@page{size:A4;margin:18mm}body{font-family:Georgia,serif;color:#1A1816;line-height:1.5;max-width:760px;"
              "margin:0 auto;padding:16px}h1,h2{border-top:3px solid #1A1816;padding-top:8px}li{margin:4px 0}"
              "@media print{section{page-break-inside:avoid}}")


def _html_doc(title: str, lang: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html lang="{html_lib.escape(lang)}"><head><meta charset="UTF-8">'
            f'<title>{html_lib.escape(title)}</title><style>{_PRINT_CSS}</style></head><body>\n{body}\n</body></html>\n')


def _leeme(outline: dict, files: list[str], info_cfg: dict, qa: dict) -> str:
    minutes = val(info_cfg, "create.first_result_minutes", 15)
    email = (val(info_cfg, "create.support_email", "") or "").strip()
    if not email:
        qa.setdefault("warnings", []).append("support_email vacío: el LEEME no tiene contacto de soporte")
    country = str(outline.get("country") or "").upper()
    voseo = bool(country and str(outline.get("language") or "es") == "es"
                 and val(info_cfg, f"transfer.target_markets.{country}.voseo", False))
    abre, completa, escribe = (("Abrí", "Completá", "Escribinos") if voseo else ("Abre", "Completa", "Escríbenos"))
    lines = [f"{outline['title']}", "=" * max(len(outline["title"]), 8), "", "QUÉ ES CADA ARCHIVO"]
    names = {"guia.html": "la guía completa (se imprime o se guarda como PDF desde el navegador)",
             "LEEME.txt": "este archivo"}
    for f in files:
        label = names.get(Path(f).name) or ("hoja de cálculo en CSV, se abre con cualquier planilla"
                                           if f.endswith(".csv") else "material complementario")
        lines.append(f"- {f}: {label}")
    lines += ["", "POR DÓNDE EMPEZAR", f"{abre} guia.html y {'seguí' if voseo else 'sigue'} las secciones en orden.", "",
              f"PRIMER RESULTADO EN {minutes} MINUTOS",
              f"{completa} la primera sección de la guía: deberías tener tu primer avance en {minutes} minutos o menos.", "",
              "SOPORTE", f"{escribe} a {email}" if email else "Contacto de soporte: pendiente de definir.", "",
              "CHANGELOG", "- v1: primera versión", ""]
    return "\n".join(lines)


def _default_export(version_dir: Path, outline: dict, content: dict, info_cfg: dict) -> dict:
    exp = version_dir / "export"
    exp.mkdir(parents=True, exist_ok=True)
    qa: dict[str, Any] = {}
    files: list[dict] = []

    def add(rel: str, text: str, kind: str) -> None:
        p = exp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        files.append({"path": f"export/{rel}", "kind": kind, "sha256": _sha(p.read_bytes()), "status": "ok", "reason": ""})

    body = "\n".join(f"<section>\n{_md_to_html(s['markdown'])}\n</section>" for s in content.get("sections", []))
    add("guia.html", _html_doc(outline["title"], outline.get("language", "es"), f"<h1>{html_lib.escape(outline['title'])}</h1>\n{body}"), "guia")
    for sh in outline.get("sheets", []):
        p = exp / f"planilla-{sh['id']}.csv"
        with p.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([c.get("label") or c["id"] for c in sh.get("columns", [])])
            for _ in range(int(sh.get("rows") or 0)):
                w.writerow([""] * len(sh.get("columns", [])))
        files.append({"path": f"export/{p.name}", "kind": "planilla", "sha256": _sha(p.read_bytes()), "status": "ok", "reason": ""})
    bump = outline.get("bump")
    if bump:
        bsec = "\n".join(f"- [ ] {b}" if bump["kind"] == "checklist" else f"- {b}" for b in bump.get("bullets", []))
        add(f"bump/{bump['kind']}.html", _html_doc(bump["title"], outline.get("language", "es"),
                                                 f"<h1>{html_lib.escape(bump['title'])}</h1>\n{_md_to_html(bsec)}"), "bump")
    add("LEEME.txt", _leeme(outline, [f["path"].removeprefix("export/") for f in files] + ["LEEME.txt"], info_cfg, qa), "leeme")
    return {"files": files, "qa": qa}


def _originality_unavailable(reason: str) -> dict:
    """Un control de copia no se degrada en silencio a uno mas debil: sin ``originality.check`` la versión no pasa."""
    return {"passed": False, "max_shared_run": 0, "spans": [], "cross_language": "no_verificable",
            "warnings": [f"control de originalidad no disponible: {reason}"],
            "reason": "control de originalidad no disponible", "engine": "no_disponible"}


# --------------------------------------------------------------------------- construccion de versiones

def _source_texts(conn: sqlite3.Connection, detected: dict) -> list[str]:
    out: list[str] = []
    if detected.get("landing_id"):
        r = conn.execute("SELECT text_excerpt FROM landing_snapshots WHERE landing_id=? ORDER BY captured_at DESC, id DESC LIMIT 1",
                         (detected["landing_id"],)).fetchone()
        if r and r[0]:
            out.append(r[0])
    if detected.get("competitor_id"):
        for r in conn.execute("SELECT body FROM ads WHERE niche_slug=? AND competitor_id=?",
                              (detected.get("niche_slug"), detected["competitor_id"])):
            if r[0]:
                out.append(r[0])
    # el temario y la promesa del competidor tambien son material de origen (una linea por elemento)
    for it in _jl(detected.get("syllabus_json"), []):
        line = it.get("title") if isinstance(it, dict) else it
        if isinstance(line, str) and line.strip():
            out.append(line.strip())
    if str(detected.get("promise") or "").strip():
        out.append(str(detected["promise"]).strip())
    return out


def _provider_model(provider: str) -> str:
    if not provider or provider == "none":
        return ""
    try:
        import ai
        return str(ai.model_for("smart"))
    except Exception:  # noqa: BLE001 - procedencia informativa, nunca bloquea
        return ""


def _line_changes(before: str, after: str) -> int:
    return sum(1 for ln in difflib.ndiff(before.splitlines(), after.splitlines()) if ln[:2] in ("+ ", "- "))


def _snapshot(version_id: int, files: list[dict], originality: dict, facts: list[dict]) -> dict:
    return {"version_id": version_id,
            "files": sorted([f["path"], f.get("sha256") or ""] for f in files),
            "originality": {"passed": bool(originality.get("passed"))},
            "facts": facts}


def _pending_facts(facts: list[dict]) -> list[int]:
    return [i for i, f in enumerate(facts) if not (f.get("source") or "").strip() and f.get("status") != "ilustrativa"]


def _finalize(conn: sqlite3.Connection, version_id: int) -> str:
    """Recalcula el estado de una version no firmada y pide la firma si corresponde."""
    v = _row(conn, "SELECT * FROM info_product_versions WHERE id=?", (version_id,))
    p = _row(conn, "SELECT * FROM info_products WHERE id=?", (v["product_id"],))
    files, orig, facts = _jl(v["files_json"], []), _jl(v["originality_json"], {}), _jl(v["facts_json"], [])
    qa = _jl(v["qa_json"], {})
    errors = [f"{f['path']}: {f.get('reason') or 'error'}" for f in files if f.get("status") == "error"]
    if not orig.get("passed"):
        errors.append(orig.get("reason") or "originalidad no superada")
    qa["errors"] = errors
    if errors:
        status = "qa_fallida"
    elif _pending_facts(facts):
        status = "pendiente_verificacion"
    else:
        status = "listo_para_firma"
    conn.execute("UPDATE info_product_versions SET status=?, qa_json=? WHERE id=?", (status, _dump(qa), version_id))
    conn.commit()
    if status == "listo_para_firma":
        approvals.request(conn, p.get("niche_slug") or "", "product_version", version_id, "firmar_producto",
                          _snapshot(version_id, files, orig, facts), note=f"producto {p['id']} v{v['version']}")
    return status


def build_version(conn: sqlite3.Connection, product_id: int, info_cfg: dict, provider: str, data_dir: Any,
                  edited_from: int | None = None, by: str = "") -> int:
    p = _row(conn, "SELECT * FROM info_products WHERE id=?", (product_id,))
    if p is None:
        raise ValueError(f"producto inexistente: {product_id}")
    t = _row(conn, "SELECT * FROM info_transfers WHERE id=?", (p["transfer_id"],)) or {}
    d = _row(conn, "SELECT * FROM info_detected WHERE id=?", (t.get("detected_id"),)) or {}
    if edited_from is not None and not (by or "").strip():
        raise ValueError("--by es obligatorio al partir de una edicion humana")
    n = int(conn.execute("SELECT COALESCE(MAX(version),0)+1 FROM info_product_versions WHERE product_id=?", (product_id,)).fetchone()[0])
    vdir = Path(data_dir) / "products" / str(product_id) / f"v{n}"
    cdir = vdir / "content"
    cdir.mkdir(parents=True, exist_ok=True)
    prov: dict[str, Any] = {"provider": provider, "model": _provider_model(provider), "created_at": now_iso(),
                            "fallback_used": False, "fallback_reason": "", "prompt_sha256": [], "human_edits": []}

    # 1) esquema y contenido
    if edited_from is not None:
        old = _row(conn, "SELECT * FROM info_product_versions WHERE id=? AND product_id=?", (edited_from, product_id))
        if old is None:
            raise ValueError(f"version {edited_from} no pertenece al producto {product_id}")
        outline = _jl(old["outline_json"], {})
        old_prov = _jl(old["provenance_json"], {})
        old_dir = Path(old["content_dir"])
        old_sha = old_prov.get("content_sha256") or {}
        sections, edits = [], list(old_prov.get("human_edits") or [])
        ids = [s["id"] for s in outline.get("sections", [])]
        ids += sorted(f.stem for f in old_dir.glob("*.md") if f.stem not in ids)
        for sid in ids:
            f = old_dir / f"{sid}.md"
            if not f.exists():
                continue
            text = f.read_text(encoding="utf-8")
            sections.append({"id": sid, "markdown": text})
            after = _sha(text.encode("utf-8"))
            if after != old_sha.get(f"{sid}.md", ""):
                orig_f = old_dir.parent / ".orig" / f"{sid}.md"
                before_text = orig_f.read_text(encoding="utf-8") if orig_f.exists() else ""
                edits.append({"file": f"content/{sid}.md", "sha_before": old_sha.get(f"{sid}.md", ""), "sha_after": after,
                              "lines_changed": _line_changes(before_text, text), "by": by})
        if len(edits) == len(old_prov.get("human_edits") or []):
            raise ValueError("no hay ediciones en los .md de la version de origen")
        content = {"sections": sections, "facts": _jl(old["facts_json"], []), "provenance": {}}
        prov.update(human_edits=edits, edited_from=edited_from, edited_by=by, fallback_used=bool(old_prov.get("fallback_used")),
                    fallback_reason=old_prov.get("fallback_reason", ""), generator=old_prov.get("generator", "default"))
    else:
        outline = None
        mk_outline = _try("product_content", "outline")
        if mk_outline is not None:
            try:
                outline = mk_outline(t, d, info_cfg, provider)
            except Exception as exc:  # noqa: BLE001
                prov["fallback_reason"] = f"product_content.outline fallo: {type(exc).__name__}"
        outline = outline or outline_for(t, d, info_cfg)
        source_ctx = {"format": d.get("format"), "syllabus": _jl(d.get("syllabus_json"), []), "promise": d.get("promise"),
                      "locale": outline.get("locale")}
        gen, content = _try("product_content", "generate"), None
        if gen is None:
            prov["fallback_reason"] = "product_content no disponible"
        else:
            try:
                content = gen(outline, source_ctx, info_cfg, provider)
            except Exception as exc:  # noqa: BLE001
                prov["fallback_reason"] = f"product_content.generate fallo: {type(exc).__name__}"
            if content is None and not prov["fallback_reason"]:
                prov["fallback_reason"] = "generate devolvio None"
        if content is None:
            prov["fallback_used"] = True
            prov["generator"] = "default"
            content = _default_content(outline)
        else:
            prov["generator"] = "product_content"
            for k, v in (content.get("provenance") or {}).items():
                prov[k] = v if k != "prompt_sha256" else list(v or [])
    content["facts"] = [dict(f) for f in (content.get("facts") or [])]

    # 2) escribir fuentes editables (y copia original para medir ediciones futuras)
    (vdir / ".orig").mkdir(exist_ok=True)
    sha_map, files = {}, []
    for s in content.get("sections", []):
        data = s["markdown"].encode("utf-8")
        (cdir / f"{s['id']}.md").write_bytes(data)
        (vdir / ".orig" / f"{s['id']}.md").write_bytes(data)
        sha_map[f"{s['id']}.md"] = _sha(data)
        files.append({"path": f"content/{s['id']}.md", "kind": "fuente", "sha256": _sha(data), "status": "ok", "reason": ""})
    prov["content_sha256"] = sha_map

    # 3) exportar
    qa: dict[str, Any] = {"warnings": []}
    exporter = _try("product_export", "export")
    res = None
    if exporter is not None:
        try:
            res = exporter(vdir, outline, content, info_cfg)
        except Exception as exc:  # noqa: BLE001
            qa["warnings"].append(f"product_export.export fallo ({type(exc).__name__}); se uso el export por defecto")
    if res is None:
        res = _default_export(vdir, outline, content, info_cfg)
    for f in res.get("files", []):
        f = dict(f)
        fp = vdir / f["path"]
        if f.get("status") != "error":
            if fp.exists():
                f["sha256"] = _sha(fp.read_bytes())
            else:
                f.update(status="error", reason="archivo declarado y ausente", sha256="")
        files.append(f)
    for k, v in (res.get("qa") or {}).items():
        if k == "warnings":
            qa["warnings"].extend(v or [])
        else:
            qa[k] = v

    # 4) originalidad
    texts = {s["id"]: s["markdown"] for s in content.get("sections", [])}
    sources = _source_texts(conn, d)
    s_lang, t_lang = (d.get("language") or ""), (outline.get("language") or "")
    checker, orig = _try("originality", "check"), None
    if checker is None:
        orig = _originality_unavailable("módulo originality ausente")
        qa["warnings"].append("control de originalidad no disponible: la versión no se puede firmar")
    else:
        try:
            orig = checker(texts, sources, info_cfg, provider, s_lang, t_lang)
        except Exception as exc:  # noqa: BLE001
            orig = _originality_unavailable(f"originality.check falló ({type(exc).__name__})")
            qa["warnings"].append(f"originality.check falló ({type(exc).__name__}): la versión no se puede firmar")

    cur = conn.execute(
        """INSERT INTO info_product_versions(product_id, version, outline_json, content_dir, files_json, originality_json,
             facts_json, qa_json, provenance_json, status, created_at) VALUES(?,?,?,?,?,?,?,?,?,'generado',?)""",
        (product_id, n, _dump(outline), str(cdir), _dump(files), _dump(orig), _dump(content["facts"]), _dump(qa),
         _dump(prov), now_iso()))
    conn.commit()
    vid = int(cur.lastrowid)
    _finalize(conn, vid)
    return vid


def mark_fact(conn: sqlite3.Connection, version_id: int, index: int, by: str, source: str = "",
              illustrative: bool = False) -> None:
    if not (by or "").strip() or by.strip().lower() == "maquina":
        raise ValueError("by no puede estar vacio ni ser 'maquina'")
    if not (source or "").strip() and not illustrative:
        raise ValueError("hace falta una fuente o marcar la cifra como ilustrativa")
    v = _row(conn, "SELECT * FROM info_product_versions WHERE id=?", (version_id,))
    if v is None:
        raise ValueError(f"version inexistente: {version_id}")
    if v["status"] == "firmado":
        raise ValueError("la version ya esta firmada: crea una version nueva")
    facts = _jl(v["facts_json"], [])
    if not 0 <= index < len(facts):
        raise ValueError(f"indice de cifra fuera de rango: {index}")
    f = facts[index]
    if (source or "").strip():
        f.update(source=source.strip(), status="con_fuente")
    else:
        f.update(status="ilustrativa")
    f["marked_by"] = by.strip()
    conn.execute("UPDATE info_product_versions SET facts_json=? WHERE id=?", (_dump(facts), version_id))
    conn.commit()
    _finalize(conn, version_id)


# --------------------------------------------------------------------------- reporte de control

def write_control_report(conn: sqlite3.Connection, version_id: int, reports_dir: Any) -> Path:
    v = _row(conn, "SELECT * FROM info_product_versions WHERE id=?", (version_id,))
    if v is None:
        raise ValueError(f"version inexistente: {version_id}")
    files, orig, facts = _jl(v["files_json"], []), _jl(v["originality_json"], {}), _jl(v["facts_json"], [])
    qa, prov = _jl(v["qa_json"], {}), _jl(v["provenance_json"], {})
    f_tab = table(["Archivo", "Tipo", "Estado", "sha256"], [[f["path"], f.get("kind"), f.get("status") + (f" ({f['reason']})" if f.get("reason") else ""),
                                                           (f.get("sha256") or "")[:16]] for f in files])
    o_html = note_box(f"Superada: {'sí' if orig.get('passed') else 'no'}. Tramo compartido máximo: {orig.get('max_shared_run', 0)} palabras. "
                      f"Entre idiomas: {orig.get('cross_language', '-')}.", "" if orig.get("passed") else "warn") + \
        table(["Sección", "Palabras", "Tramo"], [[s.get("section"), s.get("words"), s.get("text")] for s in orig.get("spans", [])]) + \
        "".join(note_box(w, "warn") for w in orig.get("warnings", []))
    fa_tab = table(["#", "Cifra", "Fuente", "Estado"], [[i, f.get("text"), f.get("source") or "-", f.get("status")] for i, f in enumerate(facts)])
    qa_html = "".join(note_box(w, "warn") for w in qa.get("warnings", [])) + "".join(note_box(e, "warn", "Error") for e in qa.get("errors", [])) \
        or note_box("Sin avisos.", "teal")
    p = _row(conn, "SELECT * FROM info_products WHERE id=?", (v["product_id"],)) or {}
    if UNLOCALIZED_MARK in f"{p.get('name') or ''} {v.get('outline_json') or ''}".lower():
        qa_html = note_box("El nombre o la promesa del producto tienen un marcador \"sin localizar\": falta el tema en el idioma del "
                           "destino (pasar --target-industry o --dest-queries). El kit de venta no será publicable hasta corregirlo.",
                           "warn", "Sin localizar") + qa_html
    pr_rows = [["Generador", prov.get("generator", "")], ["Proveedor", prov.get("provider") or "-"], ["Modelo", prov.get("model") or "-"],
               ["Prompts sha256", ", ".join(prov.get("prompt_sha256") or []) or "-"],
               ["Caída a plantilla", f"{'sí' if prov.get('fallback_used') else 'no'} {prov.get('fallback_reason', '')}".strip()]]
    pr_rows += [["Edición humana", f"{e['file']}: {e['lines_changed']} líneas, {e['sha_before'][:10]} -> {e['sha_after'][:10]} ({e.get('by', '')})"]
                for e in prov.get("human_edits", [])]
    sign = (f"Quien firma declara que revisó los archivos y hashes de la sección 01, que la originalidad de la sección 02 es correcta, "
            f"que cada cifra de la sección 03 tiene fuente o es ilustrativa y que no se tradujo material ajeno. Estado actual: {v['status']}. "
            f"Firmar con: approvals.py approve --id <id> --by <nombre> (gate firmar_producto).")
    html = render_page(f"Control de producto {v['product_id']} v{v['version']}", "CONTROL DE PRODUCTO", p.get("name") or "",
                       [{"num": "01", "title": "Archivos y hashes", "html": f_tab},
                        {"num": "02", "title": "Originalidad", "html": o_html},
                        {"num": "03", "title": "Cifras: fuente o ilustrativa", "html": fa_tab},
                        {"num": "04", "title": "Calidad", "html": qa_html},
                        {"num": "05", "title": "Procedencia", "html": table(["Dato", "Valor"], pr_rows)},
                        {"num": "06", "title": "Qué firma la persona", "html": note_box(sign)}],
                       nav=[("Índice", "index.html")])
    return write_report(f"producto-{v['product_id']}-v{v['version']}-control", html, reports_dir)


# --------------------------------------------------------------------------- etapa

def run_stage(ctx: Any) -> dict:
    conn, cfg = ctx.conn, ctx.info_cfg
    provider = ctx.provider()
    awaiting: list[int] = []
    unsigned: list[str] = []
    signed = 0
    seen = 0
    for t in [dict(r) for r in conn.execute("SELECT * FROM info_transfers ORDER BY id")]:
        d = _row(conn, "SELECT * FROM info_detected WHERE id=?", (t["detected_id"],)) or {}
        if ctx.slug not in (d.get("niche_slug"), t.get("dest_niche_slug")):
            continue
        if not approvals.is_approved(conn, "transfer", t["id"], "elegir_traslado", _transfer_snapshot(t)):
            continue
        seen += 1
        prod = _row(conn, "SELECT * FROM info_products WHERE transfer_id=?", (t["id"],))
        if prod is None:
            lang = (t.get("target_language") or d.get("language") or "es").lower()
            cc = (t.get("target_country") or "").upper()
            cur = conn.execute("INSERT INTO info_products(transfer_id, niche_slug, name, format, language, locale, lifecycle, created_at) "
                               "VALUES(?,?,?,?,?,?, 'en_creacion', ?)",
                               (t["id"], d.get("niche_slug") or t.get("dest_niche_slug"), t.get("promise_adapted") or d.get("promise") or "Producto",
                                d.get("format"), lang, f"{lang}-{cc}" if cc else lang, now_iso()))
            conn.commit()
            prod = _row(conn, "SELECT * FROM info_products WHERE id=?", (cur.lastrowid,))
        pid = prod["id"]
        if conn.execute("SELECT 1 FROM info_product_versions WHERE product_id=?", (pid,)).fetchone() is None:
            build_version(conn, pid, cfg, provider, ctx.ddir)
        for v in [dict(r) for r in conn.execute("SELECT * FROM info_product_versions WHERE product_id=? ORDER BY version", (pid,))]:
            if v["status"] == "listo_para_firma":
                snap = _snapshot(v["id"], _jl(v["files_json"], []), _jl(v["originality_json"], {}), _jl(v["facts_json"], []))
                if approvals.is_approved(conn, "product_version", v["id"], "firmar_producto", snap):
                    conn.execute("UPDATE info_product_versions SET status='firmado' WHERE id=?", (v["id"],))
                    conn.execute("UPDATE info_products SET current_version_id=?, lifecycle=CASE WHEN lifecycle='en_creacion' "
                                 "THEN 'listo' ELSE lifecycle END WHERE id=?", (v["id"], pid))
                    conn.commit()
                    v["status"] = "firmado"
                else:
                    aid = approvals.request(conn, prod.get("niche_slug") or "", "product_version", v["id"], "firmar_producto", snap)
                    awaiting.append(aid)
            if v["status"] in ("pendiente_verificacion", "qa_fallida"):
                unsigned.append(f"producto {pid} v{v['version']}: {v['status']}")
            try:
                write_control_report(conn, v["id"], ctx.reports_dir)
            except Exception:  # noqa: BLE001 - el reporte nunca tumba la etapa
                pass
        prod = _row(conn, "SELECT * FROM info_products WHERE id=?", (pid,)) or prod  # la firma de esta pasada cambio current_version_id
        cur_v = _row(conn, "SELECT status FROM info_product_versions WHERE id=?", (prod.get("current_version_id") or -1,))
        if cur_v and cur_v["status"] == "firmado":
            signed += 1
    data = {"awaiting_approvals": awaiting, "unsigned": unsigned, "signed_products": signed}
    if seen == 0:
        return {"status": "skipped", "summary": "sin traslados aprobados", "data": data}
    if awaiting:
        return {"status": "blocked", "summary": f"{len(awaiting)} firma(s) de producto pendiente(s)", "data": data}
    if unsigned:
        return {"status": "partial", "summary": "; ".join(unsigned), "data": data}
    return {"status": "ok", "summary": f"{signed} producto(s) firmado(s)", "data": data}


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import intel_db
    from common import data_dir as _data_dir

    ap = argparse.ArgumentParser(description="Productos: versiones, cifras y control")
    ap.add_argument("--db")
    ap.add_argument("--data-dir")
    ap.add_argument("--reports-dir")
    ap.add_argument("--provider", default="none")
    ap.add_argument("--product", type=int)
    ap.add_argument("--facts", action="store_true")
    ap.add_argument("--mark-fact", type=int, metavar="VID")
    ap.add_argument("--index", type=int)
    ap.add_argument("--source", default="")
    ap.add_argument("--illustrative", action="store_true")
    ap.add_argument("--new-version", type=int, metavar="PRODUCT_ID")
    ap.add_argument("--from-edited", type=int, metavar="VERSION_ID")
    ap.add_argument("--by", default="")
    ap.add_argument("--report", type=int, metavar="VID")
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    cfg = load_info_config()
    try:
        try:
            if a.mark_fact is not None:
                if a.index is None:
                    ap.error("--mark-fact requiere --index")
                mark_fact(conn, a.mark_fact, a.index, a.by, a.source, a.illustrative)
                print(json.dumps({"version_id": a.mark_fact, "status": conn.execute("SELECT status FROM info_product_versions WHERE id=?", (a.mark_fact,)).fetchone()[0]}, ensure_ascii=False))
            elif a.new_version is not None:
                if a.from_edited is None:
                    ap.error("--new-version requiere --from-edited")
                p = _row(conn, "SELECT * FROM info_products WHERE id=?", (a.new_version,))
                if p is None:
                    raise ValueError(f"producto inexistente: {a.new_version}")
                ddir = Path(a.data_dir) if a.data_dir else _data_dir(p.get("niche_slug") or "producto")
                vid = build_version(conn, a.new_version, cfg, a.provider, ddir, edited_from=a.from_edited, by=a.by)
                write_control_report(conn, vid, a.reports_dir)
                print(json.dumps({"version_id": vid, "status": conn.execute("SELECT status FROM info_product_versions WHERE id=?", (vid,)).fetchone()[0]}, ensure_ascii=False))
            elif a.report is not None:
                print(write_control_report(conn, a.report, a.reports_dir))
            elif a.product is not None:
                vs = [dict(r) for r in conn.execute("SELECT id, version, status, facts_json FROM info_product_versions WHERE product_id=? ORDER BY version", (a.product,))]
                out = [{"version_id": v["id"], "version": v["version"], "status": v["status"],
                        **({"facts": [{"index": i, **f} for i, f in enumerate(_jl(v["facts_json"], []))]} if a.facts else {})} for v in vs]
                print(json.dumps(out, ensure_ascii=False, indent=2))
            else:
                ap.error("indica --product, --mark-fact, --new-version o --report")
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
