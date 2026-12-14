#!/usr/bin/env python3
"""Exportacion y control de calidad del producto (M4-P3). Se enchufa en ``product_build`` via ``product_export.export``.

API publica:
    export(version_dir, outline, content, info_cfg) -> {"files": [{"path","kind","sha256","status","reason"}], "qa": {...}}
    check_pdf(data: bytes) -> list[str]            # problemas del PDF (solo biblioteca estandar)
    check_html(path, root=None, cfg=None) -> dict  # {"problems": [...], "external": [...]}
    check_xlsx(path, sheets) -> list[str]          # problemas de las formulas guardadas en el xlsx

Se escribe todo bajo ``version_dir/export/``: ``guia.html`` (papel segun pais), ``guia-A4.html`` si el papel del pais no es A4,
``guia.pdf`` (+ ``guia-A4.pdf``), ``planilla-<id>.csv``, ``planilla.xlsx``, ``bump/<kind>.html``, ``LEEME.txt`` y
``producto-v<n>.zip``.

Dependencias opcionales (Playwright para el PDF, openpyxl para el xlsx): si faltan, se exporta HTML/CSV y la pieza
queda declarada en ``qa["pendientes"]`` con su motivo (nunca como ``status: "error"``: ``product_build`` convierte un
archivo declarado y ausente en error, por eso lo pendiente no figura en ``files``).
Un control que falla (enlace roto, marcador sin completar, PDF ilegible, formula que no calcula) deja el archivo con
``status: "error"`` y el motivo, y ``product_build`` lleva la version a ``qa_fallida``.
"""

from __future__ import annotations

import csv
import hashlib
import html as html_lib
import math
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sheet_spec  # noqa: E402
from info_config import val  # noqa: E402

_PLACEHOLDER_RE = re.compile(r"\[\s*(?:completar|pendiente|todo|insertar)[^\]]*\]|\bTODO\b|\bXXX+\b|lorem ipsum|\{\{|\}\}",
                             re.IGNORECASE)
_PAPERS = ("A4", "Letter")
_ZIP_DATE = (2026, 1, 1, 0, 0, 0)  # fecha fija: el zip es reproducible


# --------------------------------------------------------------------------- utilidades

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry(root: Path, path: Path, kind: str, status: str = "ok", reason: str = "") -> dict:
    return {"path": path.relative_to(root).as_posix(), "kind": kind, "sha256": _sha(path.read_bytes()) if path.exists() else "",
            "status": status, "reason": reason}


def _fail(entry: dict, problems: list[str]) -> None:
    if problems:
        entry["status"], entry["reason"] = "error", "; ".join(problems)


def _letter(n: int) -> str:
    """Indice 1-based de columna a letras de planilla (1 -> A, 27 -> AA)."""
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _version_number(version_dir: Path) -> int:
    m = re.fullmatch(r"v(\d+)", version_dir.name)
    return int(m.group(1)) if m else 1


def _paper(outline: dict, cfg: dict, qa: dict) -> str:
    country = (outline.get("country") or "").strip().upper()
    if not country and "-" in (outline.get("locale") or ""):
        country = outline["locale"].rsplit("-", 1)[1].upper()
    table = val(cfg, "create.paper_by_country", {}) or {}
    paper = table.get(country) or table.get("default") or "A4"
    if paper not in _PAPERS:
        qa["warnings"].append(f"papel desconocido {paper!r} en create.paper_by_country: se usa A4")
        paper = "A4"
    return paper


def _slug(text: str, default: str = "x") -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", (text or "").lower()).strip("-")
    return s or default


# --------------------------------------------------------------------------- markdown -> html

_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def _safe_href(url: str) -> bool:
    u = html_lib.unescape(url).strip()
    p = urlparse(u)
    if p.scheme in ("http", "https"):
        return bool(p.netloc)
    if p.scheme == "mailto":
        return bool(p.path)
    return not p.scheme and bool(u)


def _inline(text: str) -> str:
    s = html_lib.escape(text)
    s = _LINK_RE.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>' if _safe_href(m.group(2)) else m.group(1), s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?![*\w])", r"<em>\1</em>", s)


def _md_to_html(md: str) -> str:
    out: list[str] = []
    mode = ""  # "", ul, ol, table

    def close() -> None:
        nonlocal mode
        if mode in ("ul", "ol"):
            out.append(f"</{mode}>")
        elif mode == "table":
            out.append("</tbody></table>")
        mode = ""

    for line in md.splitlines():
        if not line.strip():
            close()
            continue
        m = re.match(r"^\s*[-*]\s+(\[[ xX]\]\s+)?(.*)$", line)
        o = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if m or o:
            want = "ul" if m else "ol"
            if mode != want:
                close()
                out.append(f"<{want}>")
                mode = want
            box = '<span class="box">&#9744;</span> ' if m and m.group(1) else ""
            out.append(f"<li>{box}{_inline(m.group(2) if m else o.group(1))}</li>")
            continue
        if line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            if mode != "table":
                close()
                out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                mode = "table"
            else:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells) + "</tr>")
            continue
        close()
        h = re.match(r"^(#{1,6})\s+(.*)$", line)
        if h:
            lvl = min(len(h.group(1)) + 1, 4)  # el h1 del documento es el titulo del producto
            out.append(f"<h{lvl}>{_inline(h.group(2))}</h{lvl}>")
        elif line.lstrip().startswith(">"):
            out.append(f"<blockquote>{_inline(line.lstrip()[1:].strip())}</blockquote>")
        elif re.fullmatch(r"\s*(-{3,}|\*{3,})\s*", line):
            out.append("<hr>")
        else:
            out.append(f"<p>{_inline(line.strip())}</p>")
    close()
    return "\n".join(out)


def _css(paper: str) -> str:
    return (f"@page{{size:{paper};margin:18mm}}"
            "body{font-family:Georgia,'Times New Roman',serif;color:#1A1816;background:#FFFBF5;line-height:1.55;"
            "max-width:760px;margin:0 auto;padding:16px}"
            "h1{border-top:3px solid #990F3D;padding-top:10px}h2,h3,h4{border-top:1px solid #1A1816;padding-top:6px}"
            "a{color:#0D7680}nav ol{padding-left:20px}li{margin:4px 0}.box{font-family:monospace}"
            "table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}"
            "th,td{border:1px solid #1A1816;padding:4px 8px;text-align:left}th{background:#F3EFE8}"
            "blockquote{border-left:3px solid #0D7680;margin:8px 0;padding-left:12px}"
            "@media print{body{background:#FFFFFF;max-width:none;padding:0}section{page-break-inside:avoid}"
            "a{color:#1A1816;text-decoration:none}}")


def _page(title: str, lang: str, paper: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html lang="{html_lib.escape(lang or "es")}"><head><meta charset="UTF-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html_lib.escape(title)}</title><style>{_css(paper)}</style></head><body>\n{body}\n</body></html>\n")


def _guia_html(outline: dict, content: dict, paper: str) -> str:
    titles = {s.get("id"): s.get("title") for s in outline.get("sections", [])}
    secs, used = [], set()
    for s in content.get("sections", []):
        sid = _slug(str(s.get("id") or ""), f"s{len(secs) + 1:02d}")
        while sid in used:
            sid += "-b"
        used.add(sid)
        m = re.search(r"^#{1,6}\s+(.*)$", s.get("markdown") or "", re.M)
        secs.append((sid, titles.get(s.get("id")) or (m.group(1) if m else sid), s.get("markdown") or ""))
    toc = ""
    if len(secs) > 1:
        toc = "<nav><h2>Contenido</h2><ol>" + "".join(
            f'<li><a href="#{html_lib.escape(sid)}">{html_lib.escape(t)}</a></li>' for sid, t, _ in secs) + "</ol></nav>\n"
    body = "\n".join(f'<section id="{html_lib.escape(sid)}">\n{_md_to_html(md)}\n</section>' for sid, _, md in secs)
    title = outline.get("title") or "Producto"
    return _page(title, outline.get("language", "es"), paper, f"<h1>{html_lib.escape(title)}</h1>\n{toc}{body}")


def _bump_html(outline: dict, bump: dict, paper: str) -> str:
    box = "- [ ] " if bump.get("kind") == "checklist" else "- "
    md = "\n".join(box + b for b in bump.get("bullets", []))
    return _page(bump.get("title") or "Complemento", outline.get("language", "es"), paper,
                 f"<h1>{html_lib.escape(bump.get('title') or 'Complemento')}</h1>\n{_md_to_html(md)}")


# --------------------------------------------------------------------------- planillas

def _sheet_rows(spec: dict) -> tuple[list[dict], dict[str, str]]:
    cols = spec["columns"]
    return cols, {c["id"]: _letter(i) for i, c in enumerate(cols, 1)}


def _formula_for(spec: dict, cid: str, row: int, colmap: dict[str, str]) -> str:
    return sheet_spec.to_excel_formula(sheet_spec.resolve(spec, cid), row, colmap)


def _write_csv(path: Path, spec: dict) -> None:
    cols, colmap = _sheet_rows(spec)
    n = int(spec.get("rows") or 0)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([c.get("label") or c["id"] for c in cols])
        for r in range(2, n + 2):
            w.writerow([_formula_for(spec, c["id"], r, colmap) if c.get("formula") else "" for c in cols])
        if any(str(c.get("total") or "").lower() == "sum" for c in cols) and n:
            w.writerow([f"=SUM({colmap[c['id']]}2:{colmap[c['id']]}{n + 1})" if str(c.get("total") or "").lower() == "sum" else ""
                        for c in cols])


def _number_format(col: dict) -> str:
    t = col.get("type")
    if t == "money":
        cur = (col.get("currency") or "").strip().upper()
        return f'#,##0.00 "{cur}"' if cur else "#,##0.00"
    if t == "percent":
        return '0.00"%"'
    if t == "date":
        return "yyyy-mm-dd"
    return "General"


def _write_xlsx(path: Path, specs: list[dict], openpyxl: Any, probe_rows: dict[str, list[dict]] | None = None) -> None:
    """Un libro con una hoja por spec. ``probe_rows``: valores de entrada por id de hoja (para el control de recalculo)."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used: set[str] = set()
    for spec in specs:
        name = re.sub(r"[\[\]:*?/\\]", " ", spec.get("title") or spec["id"]).strip()[:31] or spec["id"]
        while name.lower() in used:
            name = name[:28] + "_" + str(len(used))
        used.add(name.lower())
        ws = wb.create_sheet(name)
        cols, colmap = _sheet_rows(spec)
        n = int(spec.get("rows") or 0)
        probe = (probe_rows or {}).get(spec["id"])
        if probe is not None:
            n = len(probe)
        head_fill = PatternFill("solid", fgColor="F3EFE8")
        calc_fill = PatternFill("solid", fgColor="FFF4E5")
        bottom = Border(bottom=Side(style="medium", color="1A1816"))
        for ci, c in enumerate(cols, 1):
            cell = ws.cell(row=1, column=ci, value=c.get("label") or c["id"])
            cell.font, cell.fill, cell.border = Font(bold=True), head_fill, bottom
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.column_dimensions[_letter(ci)].width = max(14, min(40, len(str(c.get("label") or c["id"])) + 4))
        for r in range(2, n + 2):
            for ci, c in enumerate(cols, 1):
                cell = ws.cell(row=r, column=ci)
                cell.number_format = _number_format(c)
                if c.get("formula"):
                    cell.value = _formula_for(spec, c["id"], r, colmap)
                    cell.fill = calc_fill
                elif probe is not None:
                    v = probe[r - 2].get(c["id"])
                    cell.value = None if v in (None, "") else v
        trow = n + 2
        if n and any(str(c.get("total") or "").lower() == "sum" for c in cols):
            for ci, c in enumerate(cols, 1):
                if str(c.get("total") or "").lower() == "sum":
                    cell = ws.cell(row=trow, column=ci, value=f"=SUM({_letter(ci)}2:{_letter(ci)}{n + 1})")
                    cell.number_format, cell.font = _number_format(c), Font(bold=True)
                elif ci == 1:
                    ws.cell(row=trow, column=ci, value="Total").font = Font(bold=True)
        ws.freeze_panes = "A2"
    wb.save(path)


def _run_soffice(cmd: list[str], timeout: float) -> bool:
    subprocess.run(cmd, check=True, timeout=timeout, capture_output=True)  # lista de argumentos, sin shell
    return True


def _soffice_bin() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _equal(py: Any, xl: Any) -> bool:
    if py is None:
        return xl in (None, "") or (isinstance(xl, str) and xl.startswith("#NUM"))
    if not isinstance(xl, (int, float)) or isinstance(xl, bool):
        return False
    return math.isclose(float(py), float(xl), rel_tol=1e-9, abs_tol=1e-9)


def _recalc_probe(specs: list[dict], work: Path, cfg: dict, openpyxl: Any, binary: str) -> list[str]:
    """Carga los casos limite en una copia, la recalcula con LibreOffice y compara con ``sheet_spec.evaluate``."""
    cases = {s["id"]: [c["row"] for c in sheet_spec.edge_cases(s)] for s in specs}
    src_dir, out_dir = work / "probe_in", work / "probe_out"
    src_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    src = src_dir / "probe.xlsx"
    _write_xlsx(src, specs, openpyxl, probe_rows=cases)
    cmd = [binary, "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out_dir), str(src)]
    try:
        _run_soffice(cmd, float(val(cfg, "create.recalc_timeout_s", 60)))
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"no se pudo recalcular con LibreOffice ({type(exc).__name__})"]
    done = out_dir / "probe.xlsx"
    if not done.exists():
        return ["LibreOffice no produjo el archivo recalculado"]
    wb = openpyxl.load_workbook(done, data_only=True)
    problems: list[str] = []
    for spec, ws in zip(specs, wb.worksheets):
        expected = sheet_spec.evaluate(spec, cases[spec["id"]])
        for ci, c in enumerate(spec["columns"], 1):
            if not c.get("formula"):
                continue
            for ri, exp in enumerate(expected):
                got = ws.cell(row=ri + 2, column=ci).value
                if not _equal(exp.get(c["id"]), got):
                    problems.append(f"hoja {spec['id']}, columna {c['id']}, caso {sheet_spec.edge_cases(spec)[ri]['name']}: "
                                    f"Excel da {got!r} y la especificacion da {exp.get(c['id'])!r}")
    return problems


def check_xlsx(path: Path | str, sheets: list[dict]) -> list[str]:
    """Abre el xlsx y verifica que cada celda calculada tenga exactamente la formula esperada, y que los casos limite
    no lancen error ni devuelvan infinitos."""
    try:
        import openpyxl
    except ImportError:
        return ["openpyxl no esta disponible para verificar el xlsx"]
    problems: list[str] = []
    try:
        wb = openpyxl.load_workbook(path)
    except Exception as exc:  # noqa: BLE001 - un xlsx ilegible es justo lo que se busca
        return [f"el xlsx no se puede abrir ({type(exc).__name__})"]
    if len(wb.worksheets) != len(sheets):
        problems.append(f"el xlsx tiene {len(wb.worksheets)} hoja(s) y la especificacion {len(sheets)}")
    for spec, ws in zip(sheets, wb.worksheets):
        cols, colmap = _sheet_rows(spec)
        for ci, c in enumerate(cols, 1):
            if not c.get("formula"):
                continue
            for r in range(2, int(spec.get("rows") or 0) + 2):
                got, want = ws.cell(row=r, column=ci).value, _formula_for(spec, c["id"], r, colmap)
                if got != want:
                    problems.append(f"hoja {spec['id']}: {_letter(ci)}{r} deberia ser {want} y es {got!r}")
                    break
        if ws.freeze_panes != "A2":
            problems.append(f"hoja {spec['id']}: falta inmovilizar la fila de encabezados")
        try:
            for case in sheet_spec.evaluate(spec, [c["row"] for c in sheet_spec.edge_cases(spec)]):
                for k, v in case.items():
                    if isinstance(v, float) and not math.isfinite(v):
                        problems.append(f"hoja {spec['id']}: el caso limite da un valor no finito en {k}")
        except Exception as exc:  # noqa: BLE001
            problems.append(f"hoja {spec['id']}: un caso limite lanza {type(exc).__name__}")
    return problems


# --------------------------------------------------------------------------- PDF

def check_pdf(data: bytes) -> list[str]:
    """Control con la biblioteca estandar: empieza con ``%PDF``, tiene paginas, fuentes incrustadas y cierra con ``%%EOF``."""
    problems: list[str] = []
    if not data.startswith(b"%PDF"):
        return ["el PDF no empieza con %PDF"]
    if not re.search(rb"/Type\s*/Page(?![A-Za-z])", data):
        problems.append("el PDF no tiene paginas (/Type /Page)")
    if b"/FontFile" not in data:
        problems.append("el PDF no tiene fuentes incrustadas (/FontFile): el texto puede salir vacio o ilegible")
    if b"%%EOF" not in data[-2048:]:
        problems.append("el PDF esta truncado (sin %%EOF)")
    return problems


def _render_pdfs(jobs: list[tuple[Path, Path, str]]) -> str:
    """Genera los PDF con Playwright. Devuelve "" si salio bien o el motivo por el que queda pendiente."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "Playwright no esta instalado (pip install playwright; playwright install chromium)"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                for html_path, pdf_path, paper in jobs:
                    page = browser.new_page()
                    page.goto(html_path.resolve().as_uri(), wait_until="load")
                    page.pdf(path=str(pdf_path), format=paper, print_background=True)
                    page.close()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - sin Chromium, sin permisos o dentro de un bucle de eventos
        return f"Chromium no se pudo lanzar ({type(exc).__name__}: {str(exc).splitlines()[0][:120] if str(exc) else ''})"
    return ""


# --------------------------------------------------------------------------- control de HTML

class _Scan(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: list[tuple[str, str]] = []
        self.text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag in ("style", "script", "title"):
            self._skip += 1
        for key in ("href", "src"):
            if key in a and tag in ("a", "link", "img", "script", "source", "iframe"):
                self.links.append((tag, a[key] or ""))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "title") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.text.append(data)


def check_html(path: Path | str, root: Path | str | None = None, cfg: dict | None = None) -> dict:
    """Enlaces rotos, marcadores sin completar y documento vacio. Los enlaces externos no se visitan (sin red):
    se valida su forma y se devuelven en ``external`` para revision humana."""
    p = Path(path)
    root = Path(root) if root else p.parent
    scan = _Scan()
    scan.feed(p.read_text(encoding="utf-8"))
    problems: list[str] = []
    external: list[str] = []
    for tag, href in scan.links:
        h = html_lib.unescape(href).strip()
        u = urlparse(h)
        if not h or h == "#":
            problems.append(f"enlace vacio en <{tag}>")
        elif u.scheme in ("http", "https"):
            (external if u.netloc else problems).append(h if u.netloc else f"URL sin dominio: {h}")
        elif u.scheme == "mailto":
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", u.path):
                problems.append(f"correo invalido: {h}")
        elif u.scheme:
            problems.append(f"enlace con esquema no permitido: {h.split(':')[0]}:")
        elif h.startswith("#"):
            if h[1:] not in scan.ids:
                problems.append(f"ancla inexistente: {h}")
        else:
            target = (p.parent / u.path).resolve()
            try:
                target.relative_to(root.resolve())
            except ValueError:
                problems.append(f"enlace fuera del paquete: {h}")
                continue
            if not target.exists():
                problems.append(f"archivo enlazado inexistente: {h}")
            elif u.fragment and target.suffix == ".html" and target != p.resolve():
                if u.fragment not in {i for i in _ids_of(target)}:
                    problems.append(f"ancla inexistente en {u.path}: #{u.fragment}")
    text = " ".join(" ".join(scan.text).split())
    m = _PLACEHOLDER_RE.search(text)
    if m:
        problems.append(f"marcador sin completar: {m.group(0)!r}")
    minimum = int(val(cfg or {}, "create.min_html_text_chars", 40))
    if len(text) < minimum:
        problems.append(f"el documento casi no tiene texto ({len(text)} caracteres)")
    return {"problems": problems, "external": external}


def _ids_of(path: Path) -> set[str]:
    s = _Scan()
    s.feed(path.read_text(encoding="utf-8"))
    return s.ids


# --------------------------------------------------------------------------- LEEME y zip

def _leeme(outline: dict, files: list[dict], pendientes: list[dict], version: int, cfg: dict, qa: dict) -> str:
    minutes = val(cfg, "create.first_result_minutes", 15)
    email = (val(cfg, "create.support_email", "") or "").strip()
    if not email:
        qa["warnings"].append("support_email vacío: el LEEME no tiene contacto de soporte")
    labels = {"guia": "la guía completa; se lee en pantalla o se imprime", "pdf": "la guía en PDF, lista para imprimir",
              "planilla": "la planilla en CSV; se abre con cualquier hoja de cálculo",
              "planilla_xlsx": "la planilla en Excel, con las fórmulas ya cargadas", "bump": "material complementario",
              "leeme": "este archivo"}
    country = str(outline.get("country") or "").upper()
    voseo = bool(country and str(outline.get("language") or "es") == "es"
                 and val(cfg, f"transfer.target_markets.{country}.voseo", False))
    abre, completa, escribe = (("Abrí", "Completá", "Escribinos") if voseo else ("Abre", "Completa", "Escríbenos"))
    title = outline.get("title") or "Producto"
    lines = [title, "=" * max(len(title), 8), "", "QUÉ ES CADA ARCHIVO"]
    for f in files:
        lines.append(f"- {f['path'].removeprefix('export/')}: {labels.get(f['kind'], 'archivo del producto')}")
    lines.append("- LEEME.txt: este archivo")
    if pendientes:
        lines += ["", "NO INCLUIDO EN ESTA VERSIÓN"] + [f"- {p['item']}: {p['motivo']}" for p in pendientes]
    lines += ["", "POR DÓNDE EMPEZAR", f"{abre} guia.html (o guia.pdf, si viene incluido) y {'seguí' if voseo else 'sigue'} las secciones en orden.", "",
              f"PRIMER RESULTADO EN {minutes} MINUTOS",
              f"{completa} la primera sección de la guía: deberías tener tu primer avance en {minutes} minutos o menos.", "",
              "SOPORTE", f"{escribe} a {email}" if email else "Contacto de soporte: pendiente de definir.", "",
              "CHANGELOG", f"- v{version}: versión inicial" if version == 1 else f"- v{version}: versión revisada", ""]
    return "\n".join(lines)


def _make_zip(export_dir: Path, name: str) -> Path:
    zpath = export_dir / name
    members = sorted(p for p in export_dir.rglob("*") if p.is_file() and p != zpath and p.suffix != ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in members:
            info = zipfile.ZipInfo(p.relative_to(export_dir).as_posix(), date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    return zpath


# --------------------------------------------------------------------------- exportacion

def export(version_dir: Any, outline: dict, content: dict, info_cfg: dict) -> dict:
    vdir = Path(version_dir)
    exp = vdir / "export"
    exp.mkdir(parents=True, exist_ok=True)
    qa: dict[str, Any] = {"warnings": [], "pendientes": [], "enlaces_externos": []}
    files: list[dict] = []
    version = _version_number(vdir)
    paper = _paper(outline, info_cfg, qa)
    lang = outline.get("language", "es")

    def pend(item: str, motivo: str) -> None:
        qa["pendientes"].append({"item": item, "motivo": motivo})
        qa["warnings"].append(f"{item} pendiente: {motivo}")

    def write_html(rel: str, text: str, kind: str) -> dict:
        p = exp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        e = _entry(vdir, p, kind)
        res = check_html(p, exp, info_cfg)
        _fail(e, res["problems"])
        qa["enlaces_externos"] += [u for u in res["external"] if u not in qa["enlaces_externos"]]
        files.append(e)
        return e

    # 1) guia (papel del pais y, si difiere, A4)
    papers = [paper] + (["A4"] if paper != "A4" else [])
    pdf_jobs: list[tuple[Path, Path, str]] = []
    for i, pp in enumerate(papers):
        suffix = "" if i == 0 else f"-{pp}"
        write_html(f"guia{suffix}.html", _guia_html(outline, content, pp), "guia")
        pdf_jobs.append((exp / f"guia{suffix}.html", exp / f"guia{suffix}.pdf", pp))
    qa["papel"] = {"principal": paper, "variantes": papers}

    # 2) bump
    bump = outline.get("bump")
    if bump and bump.get("kind"):
        write_html(f"bump/{_slug(bump['kind'])}.html", _bump_html(outline, bump, paper), "bump")

    # 3) PDF
    reason = _render_pdfs(pdf_jobs)
    if reason:
        pend("PDF de la guía", reason)
    else:
        for _, pdf_path, _pp in pdf_jobs:
            e = _entry(vdir, pdf_path, "pdf")
            _fail(e, check_pdf(pdf_path.read_bytes()) if pdf_path.exists() else ["el PDF no se generó"])
            files.append(e)

    # 4) planillas: CSV siempre, xlsx si hay openpyxl
    specs = [s for s in outline.get("sheets", []) if isinstance(s, dict)]
    valid: list[dict] = []
    for spec in specs:
        errs = sheet_spec.validate(spec)
        sid = _slug(str(spec.get("id") or f"hoja{len(valid) + 1}"))
        p = exp / f"planilla-{sid}.csv"
        if errs:
            p.write_text("", encoding="utf-8")
            e = _entry(vdir, p, "planilla")
            _fail(e, [f"especificación inválida: {m}" for m in errs])
            files.append(e)
            continue
        _write_csv(p, spec)
        files.append(_entry(vdir, p, "planilla"))
        valid.append(spec)
    if valid:
        try:
            import openpyxl
        except ImportError:
            openpyxl = None
        if openpyxl is None:
            pend("Planilla en Excel (.xlsx)", "openpyxl no está instalado (pip install openpyxl); se entrega solo el CSV")
        else:
            xp = exp / "planilla.xlsx"
            _write_xlsx(xp, valid, openpyxl)
            e = _entry(vdir, xp, "planilla_xlsx")
            problems = check_xlsx(xp, valid)
            qa["formulas"] = {"hojas": [s["id"] for s in valid], "problemas": list(problems), "recalculo": "no solicitado"}
            if val(info_cfg, "create.libreoffice_recalc", False):
                binary = _soffice_bin()
                if binary is None:
                    qa["formulas"]["recalculo"] = "pendiente: no hay soffice en el PATH"
                    pend("Recálculo de fórmulas con LibreOffice", "no se encontró soffice ni libreoffice en el PATH")
                else:
                    with tempfile.TemporaryDirectory(prefix="probe_") as tmp:
                        extra = _recalc_probe(valid, Path(tmp), info_cfg, openpyxl, binary)
                    problems += extra
                    qa["formulas"]["problemas"] = list(problems)
                    qa["formulas"]["recalculo"] = "con diferencias" if extra else "verificado"
            _fail(e, problems)
            files.append(e)

    # 5) LEEME y zip
    lp = exp / "LEEME.txt"
    lp.write_text(_leeme(outline, files, qa["pendientes"], version, info_cfg, qa), encoding="utf-8", newline="\n")
    files.append(_entry(vdir, lp, "leeme"))
    zp = _make_zip(exp, f"producto-v{version}.zip")
    files.append(_entry(vdir, zp, "zip"))

    errors = [f"{f['path']}: {f['reason']}" for f in files if f["status"] == "error"]
    qa["control"] = {"archivos": len(files), "errores": errors, "pendientes": [p["item"] for p in qa["pendientes"]]}
    return {"files": files, "qa": qa}


if __name__ == "__main__":
    print(__doc__)
