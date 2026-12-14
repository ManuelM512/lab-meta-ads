#!/usr/bin/env python3
"""Tests de product_export (script plano con assert). Sin red. Archivos en .tmp_test_product_export.
Prueba las dos ramas de las dependencias opcionales (con y sin Playwright / openpyxl) simulando su ausencia."""
import copy
import contextlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import product_export as pe  # noqa: E402
import sheet_spec  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_product_export"
CFG = load_info_config()

SHEET = {"id": "presupuesto", "title": "Presupuesto", "rows": 4, "columns": [
    {"id": "previsto", "label": "Previsto", "type": "money", "currency": "MXN", "total": "sum"},
    {"id": "real", "label": "Real", "type": "money", "currency": "MXN", "total": "sum"},
    {"id": "dif", "label": "Diferencia", "type": "money", "currency": "MXN", "formula": "real-previsto", "total": "sum"},
    {"id": "pct", "label": "Desvío", "type": "percent", "formula": "ROUND(dif/previsto*100,1)"}]}


def outline(country="MX", bump=True, sheets=True):
    return {"title": "Planilla para tu negocio", "locale": f"es-{country}", "language": "es", "country": country, "format": "pack",
            "sections": [{"id": "s01", "title": "Punto de partida", "kind": "texto"},
                         {"id": "s02", "title": "Checklist", "kind": "checklist"}],
            "sheets": [copy.deepcopy(SHEET)] if sheets else [],
            "bump": {"kind": "checklist", "title": "Checklist: Planilla", "bullets": ["Revisado uno", "Revisado dos"]} if bump else None}


def content(extra=""):
    return {"sections": [
        {"id": "s01", "markdown": "# Punto de partida\n\nEn esta sección vas a **empezar** con la [guía de apoyo](https://example.com/apoyo)."
                                  " Volvé al [checklist](#s02).\n\n- Primer paso concreto\n- Segundo paso\n\n1. Uno\n2. Dos\n" + extra},
        {"id": "s02", "markdown": "# Checklist\n\n- [ ] Completé el primer paso\n- [ ] Completé el segundo paso\n"}], "facts": []}


def fresh(name):
    d = TMP / name / "v1"
    shutil.rmtree(d.parent, ignore_errors=True)
    d.mkdir(parents=True)
    return d


@contextlib.contextmanager
def absent(*mods):
    """Simula que una libreria opcional no esta instalada (import -> ImportError)."""
    saved = {m: sys.modules.get(m, "ausente") for m in mods}
    for m in mods:
        sys.modules[m] = None
    try:
        yield
    finally:
        for m, v in saved.items():
            if v == "ausente":
                sys.modules.pop(m, None)
            else:
                sys.modules[m] = v


def by_kind(res):
    out = {}
    for f in res["files"]:
        out.setdefault(f["kind"], []).append(f)
    return out


def pend_items(res):
    return [p["item"] for p in res["qa"]["pendientes"]]


def has_openpyxl():
    try:
        import openpyxl  # noqa: F401
        return True
    except ImportError:
        return False


def chromium_ok():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


def check_files_consistent(vdir, res):
    for f in res["files"]:
        p = vdir / f["path"]
        assert p.exists() and p.stat().st_size >= 0, f
        assert f["sha256"] == pe._sha(p.read_bytes()), f
        assert f["status"] in ("ok", "error") and "pendiente" != f["status"], f   # lo pendiente va en qa, no en files


try:
    # ---- ausencia de ambas librerias: HTML + CSV + zip, pendientes declarados, ningun error
    with absent("playwright", "playwright.sync_api", "openpyxl"):
        v = fresh("sin_libs")
        r = pe.export(v, outline(), content(), CFG)
        k = by_kind(r)
        assert "pdf" not in k and "planilla_xlsx" not in k
        assert any("PDF" in i for i in pend_items(r)) and any("xlsx" in i for i in pend_items(r)), r["qa"]["pendientes"]
        assert all(p["motivo"] for p in r["qa"]["pendientes"])
        assert all(f["status"] == "ok" for f in r["files"]), [f for f in r["files"] if f["status"] != "ok"]
        assert {"guia", "planilla", "bump", "leeme", "zip"} <= set(k), set(k)
        check_files_consistent(v, r)
        leeme = (v / "export" / "LEEME.txt").read_text(encoding="utf-8")
        assert "NO INCLUIDO EN ESTA VERSIÓN" in leeme and "QUÉ ES CADA ARCHIVO" in leeme and "PRIMER RESULTADO EN 15 MINUTOS" in leeme
        assert any("support_email" in w for w in r["qa"]["warnings"])

    # ---- voseo: el LEEME (texto al comprador) respeta transfer.target_markets.<pais>.voseo
    VOS = ("escribí", "usá", "tenés", "podés", "querés", "hacé", "mirá", "completá", "descargá", "abrí", "seguí", "escribinos")
    with absent("playwright", "playwright.sync_api", "openpyxl"):
        vm = fresh("leeme_mx")
        pe.export(vm, outline("MX"), content(), CFG)
        lm = (vm / "export" / "LEEME.txt").read_text(encoding="utf-8").lower()
        assert not [w for w in VOS if w in lm] and "abre guia.html" in lm, lm
        vu = fresh("leeme_uy")
        pe.export(vu, outline("UY"), content(), CFG)
        lu = (vu / "export" / "LEEME.txt").read_text(encoding="utf-8").lower()
        assert "abrí guia.html" in lu and "completá" in lu, lu

    # ---- papel: Letter para MX (+ variante A4); A4 solo para UY; el CSS lleva el tamaño
    v = fresh("papel")
    with absent("playwright", "playwright.sync_api"):
        r = pe.export(v, outline("MX"), content(), CFG)
        assert r["qa"]["papel"] == {"principal": "Letter", "variantes": ["Letter", "A4"]}
        assert "size:Letter" in (v / "export" / "guia.html").read_text(encoding="utf-8")
        assert "size:A4" in (v / "export" / "guia-A4.html").read_text(encoding="utf-8")
        v2 = fresh("papel_uy")
        r2 = pe.export(v2, outline("UY"), content(), CFG)
        assert r2["qa"]["papel"]["variantes"] == ["A4"] and not (v2 / "export" / "guia-A4.html").exists()

    # ---- zip: LEEME, guia y planilla, determinista
    names = set(zipfile.ZipFile(v / "export" / "producto-v1.zip").namelist())
    assert {"LEEME.txt", "guia.html", "planilla-presupuesto.csv"} <= names and "bump/checklist.html" in names, names
    assert "producto-v1.zip" not in names
    def zip_members(path):  # el xlsx lleva la fecha de creacion en su metadato: no es reproducible byte a byte
        with zipfile.ZipFile(path) as zf:
            return {n: zf.read(n) for n in zf.namelist() if not n.endswith(".xlsx")}
    z1 = zip_members(v / "export" / "producto-v1.zip")
    with absent("playwright", "playwright.sync_api"):
        pe.export(v, outline("MX"), content(), CFG)
    assert zip_members(v / "export" / "producto-v1.zip") == z1, "el contenido del zip debe ser reproducible"

    # ---- CSV: encabezados, formulas por fila, totales
    rows = (v / "export" / "planilla-presupuesto.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "Previsto,Real,Diferencia,Desvío"
    assert rows[1].split(",")[2] == "=IF(AND(B2=\"\",A2=\"\"),\"\",B2-A2)" or "B2-A2" in rows[1], rows[1]
    assert len(rows) == 1 + 4 + 1 and rows[-1].startswith("=SUM(A2:A5)"), rows[-1]

    # ---- HTML: titulos, indice con anclas, enlaces seguros
    h = (v / "export" / "guia.html").read_text(encoding="utf-8")
    assert '<nav>' in h and 'href="#s01"' in h and 'id="s01"' in h and '<a href="https://example.com/apoyo">' in h
    assert "<strong>empezar</strong>" in h and '&#9744;' in h and "<ol>" in h
    xss = pe._md_to_html("[clic](javascript:alert(1)) y <script>x</script>")
    assert "javascript" not in xss.split("clic")[0] and "<script>" not in xss and "&lt;script&gt;" in xss

    # ---- control de calidad HTML: enlaces rotos y marcadores
    with absent("playwright", "playwright.sync_api"):
        for bad, frag in (("\n\nVer [aquí](#no-existe).", "ancla inexistente"), ("\n\nVer [aquí](anexo.html).", "archivo enlazado inexistente"),
                          ("\n\nVer [aquí](https://).", None), ("\n\nCompletar [COMPLETAR] antes.", "marcador sin completar"),
                          ("\n\nTODO revisar", "marcador sin completar"), ("\n\nVer [aquí](../../etc/passwd).", "fuera del paquete")):
            vb = fresh("roto")
            rb = pe.export(vb, outline(), content(bad), CFG)
            g = next(f for f in rb["files"] if f["path"] == "export/guia.html")
            if frag is None:  # "https://" sin dominio: el enlace se degrada a texto, no queda roto
                assert g["status"] == "ok", g
                continue
            assert g["status"] == "error" and frag in g["reason"], (bad, g)
            assert rb["qa"]["control"]["errores"], rb["qa"]
        vb = fresh("vacio")
        rb = pe.export(vb, outline(), {"sections": [{"id": "s01", "markdown": ""}], "facts": []}, CFG)
        assert next(f for f in rb["files"] if f["path"] == "export/guia.html")["status"] in ("ok", "error")
    chk = pe.check_html(v / "export" / "guia.html", v / "export", CFG)
    assert chk["problems"] == [] and chk["external"] == ["https://example.com/apoyo"], chk
    assert any(u == "https://example.com/apoyo" for u in r["qa"]["enlaces_externos"])

    # ---- control del PDF (biblioteca estandar)
    good = b"%PDF-1.4\n1 0 obj\n<< /Type /Page >>\nendobj\n/FontFile2 5 0 R\n%%EOF\n"
    assert pe.check_pdf(good) == []
    assert pe.check_pdf(b"<html>no es pdf</html>") == ["el PDF no empieza con %PDF"]
    assert pe.check_pdf(good.replace(b"/Type /Page", b"/Type /Pages"))                    # sin paginas
    assert pe.check_pdf(good.replace(b"/FontFile2", b"/Nada"))                            # sin fuentes
    assert pe.check_pdf(good.replace(b"%%EOF\n", b""))                                    # truncado
    assert pe.check_pdf(b"%PDF-1.4\n%%EOF\n")                                             # vacio

    # ---- spec invalida: archivo en error con motivo; el resto se exporta
    with absent("playwright", "playwright.sync_api"):
        o = outline()
        o["sheets"][0]["columns"][2]["formula"] = "__import__(real)"
        vi = fresh("spec_mala")
        ri = pe.export(vi, o, content(), CFG)
        bad = next(f for f in ri["files"] if f["kind"] == "planilla")
        assert bad["status"] == "error" and "especificación inválida" in bad["reason"], bad
        assert "planilla_xlsx" not in by_kind(ri)
        vn = fresh("sin_planilla")
        rn = pe.export(vn, outline(bump=False, sheets=False), content(), CFG)
        assert "planilla" not in by_kind(rn) and "bump" not in by_kind(rn) and not any("xlsx" in i for i in pend_items(rn))

    # ---- xlsx (si hay openpyxl)
    if has_openpyxl():
        import openpyxl
        with absent("playwright", "playwright.sync_api"):
            vx = fresh("xlsx")
            rx = pe.export(vx, outline(), content(), CFG)
        x = by_kind(rx)["planilla_xlsx"][0]
        assert x["status"] == "ok", x
        wb = openpyxl.load_workbook(vx / "export" / "planilla.xlsx")
        ws = wb["Presupuesto"]
        assert ws["C2"].value == '=IF(AND(A2="",B2=""),"",B2-A2)', ws["C2"].value
        assert ws["D2"].value == '=IF(AND(A2="",B2=""),"",IF(A2=0,"",ROUND((B2-A2)/A2*100,1)))', ws["D2"].value
        assert ws["A6"].value == "=SUM(A2:A5)" and ws["A1"].font.bold and ws.freeze_panes == "A2"
        assert "MXN" in ws["A2"].number_format and ws["A2"].number_format != ws["D2"].number_format
        assert pe.check_xlsx(vx / "export" / "planilla.xlsx", [outline()["sheets"][0]]) == []
        # una formula alterada se detecta y deja el xlsx en error
        ws["C3"] = "=B3+A3"
        wb.save(vx / "export" / "planilla.xlsx")
        probs = pe.check_xlsx(vx / "export" / "planilla.xlsx", [outline()["sheets"][0]])
        assert probs and "C3" in probs[0], probs
        # con el recalculo activo y sin soffice: pendiente declarado, no error
        cfg = copy.deepcopy(CFG)
        cfg["create"]["libreoffice_recalc"]["value"] = True
        real_which = pe.shutil.which
        pe.shutil.which = lambda *_a, **_k: None
        try:
            with absent("playwright", "playwright.sync_api"):
                rl = pe.export(fresh("recalc_sin_soffice"), outline(), content(), cfg)
        finally:
            pe.shutil.which = real_which
        assert any("Recálculo" in i for i in pend_items(rl)) and all(f["status"] == "ok" for f in rl["files"])
        assert rl["qa"]["formulas"]["recalculo"].startswith("pendiente")

        # recalculo simulado: soffice que calcula bien -> verificado; soffice que no calcula -> error
        def fake_soffice(compute):
            def run(cmd, timeout):
                assert isinstance(cmd, list) and "--headless" in cmd and "--convert-to" in cmd and timeout == 60.0, cmd
                src = Path(cmd[-1])
                out = Path(cmd[cmd.index("--outdir") + 1]) / src.name
                wb2 = openpyxl.load_workbook(src)
                if compute:
                    spec = outline()["sheets"][0]
                    ws2 = wb2.worksheets[0]
                    rows_in = [{c["id"]: ws2.cell(row=r, column=i).value for i, c in enumerate(spec["columns"], 1) if not c.get("formula")}
                               for r in range(2, ws2.max_row + 1)]
                    for ri_, rr in enumerate(sheet_spec.evaluate(spec, rows_in)):
                        for ci_, c in enumerate(spec["columns"], 1):
                            if c.get("formula"):
                                ws2.cell(row=ri_ + 2, column=ci_).value = rr[c["id"]]
                wb2.save(out)
                return True
            return run
        real_run, real_bin = pe._run_soffice, pe._soffice_bin
        pe._soffice_bin = lambda: "soffice"
        try:
            with absent("playwright", "playwright.sync_api"):
                pe._run_soffice = fake_soffice(True)
                ok = pe.export(fresh("recalc_ok"), outline(), content(), cfg)
                assert ok["qa"]["formulas"]["recalculo"] == "verificado" and ok["qa"]["formulas"]["problemas"] == [], ok["qa"]["formulas"]
                pe._run_soffice = fake_soffice(False)
                ko = pe.export(fresh("recalc_ko"), outline(), content(), cfg)
                xk = by_kind(ko)["planilla_xlsx"][0]
                assert ko["qa"]["formulas"]["recalculo"] == "con diferencias" and xk["status"] == "error", ko["qa"]["formulas"]
        finally:
            pe._run_soffice, pe._soffice_bin = real_run, real_bin
        print("xlsx: probado con openpyxl")
    else:
        print("SKIP xlsx: openpyxl no instalado")

    # ---- PDF real (si Chromium lanza)
    if chromium_ok():
        vp = fresh("pdf")
        rp = pe.export(vp, outline("MX"), content(), CFG)
        pdfs = by_kind(rp)["pdf"]
        assert len(pdfs) == 2 and all(p["status"] == "ok" for p in pdfs), pdfs
        data = (vp / "export" / "guia.pdf").read_bytes()
        assert pe.check_pdf(data) == [] and b"/MediaBox [0 0 612 792]" in data.replace(b".0", b""), data[:200]
        assert b"/MediaBox [0 0 595" in (vp / "export" / "guia-A4.pdf").read_bytes().replace(b".0", b"")
        assert "guia.pdf" in set(zipfile.ZipFile(vp / "export" / "producto-v1.zip").namelist())
        assert not any("PDF" in i for i in pend_items(rp))
        check_files_consistent(vp, rp)
        # un fallo al lanzar Chromium se declara pendiente, nunca error
        real = pe._render_pdfs
        pe._render_pdfs = lambda jobs: "Chromium no se pudo lanzar (simulado)"
        try:
            rq = pe.export(fresh("pdf_falla"), outline(), content(), CFG)
        finally:
            pe._render_pdfs = real
        assert "pdf" not in by_kind(rq) and all(f["status"] == "ok" for f in rq["files"])
    else:
        print("SKIP PDF: Chromium no lanza en este entorno")

    # ---- integracion con product_build (si esta el gancho)
    try:
        import product_build as pb
        o = pb.outline_for({"detected_id": 1, "target_country": "MX", "target_language": "es", "promise_adapted": "Planilla para tu negocio"},
                           {"format": "pack", "syllabus_json": json.dumps(["Modulo uno", "Modulo dos"])}, CFG)
        with absent("playwright", "playwright.sync_api"):
            ro = pe.export(fresh("integracion"), o, pb._default_content(o), CFG)
        assert all(f["status"] == "ok" for f in ro["files"]), [f for f in ro["files"] if f["status"] != "ok"]
        assert {"guia", "planilla", "bump", "zip"} <= set(by_kind(ro))
    except ImportError:
        print("SKIP integracion: product_build no disponible")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("OK test_product_export")
