# M4 — Crear el producto (guía y plantillas)

**Objetivo.** Por traslado aprobado, generar y exportar guía y plantillas originales; antes de la firma humana se controla originalidad, cifras con fuente y calidad técnica.

**Alcance v1.** P1: esqueleto determinista con HTML, CSV y LEEME, y gate de firma. P2: contenido con IA. P3: PDF y xlsx con su control de calidad. P4: originalidad, también entre idiomas.

**No incluye.** Notion/Canva (manual), video, área de miembros, subida a la plataforma.

## Configuración (sección `create`)
| Clave | Valor | Confianza |
|---|---|---|
| `originality_ngram` | 8 | C, informe 03 |
| `max_shared_runs` | 0 | C |
| `max_title_jaccard` | 0.5 | opinion |
| `paper_by_country` | `{"US":"Letter","MX":"Letter","default":"A4"}` | C, informe 03 |
| `deliverables_by_format` | `{"plantilla":["guia","planilla"],"guia":["guia","checklist"],"checklist":["guia","checklist"],"pack":["guia","planilla","checklist"]}` | dueño |
| `first_result_minutes` | 15 | opinion |
| `support_email` | `""` | dueño |
| `libreoffice_recalc` | false | opinion |
| `bump_deliverable` | `"checklist"` (entregable complementario que se vende como bump; `""` = sin bump) | dueño |
| `ai_timeout_s` | 240 | opinion |

## M4-P1 — Esqueleto y gate de firma (`product_build.py`)
```python
outline_for(transfer_row, detected_row, info_cfg) -> dict
# {"title","locale","language","sections":[{"id","title","kind":"texto|checklist","bullets":[...]}],"sheets":[sheet_spec],
#  "bump": {"kind","title","bullets"} | None}   # según create.bump_deliverable
build_version(conn, product_id, info_cfg, provider, data_dir, edited_from: int | None = None, by: str = "") -> int
mark_fact(conn, version_id, index, by, source: str = "", illustrative: bool = False) -> None
write_control_report(conn, version_id, reports_dir) -> Path
run_stage(ctx) -> dict
```

**Puntos de enchufe.** Se cargan con `_try(mod, fn)` = `getattr(importlib.import_module(mod), fn)`. Si el módulo no existe, se usa el default.

| Enchufe | Firma | Default |
|---|---|---|
| `product_content.generate` | `(outline, source_ctx, info_cfg, provider) -> {"sections":[{"id","markdown"}],"facts":[{"text","source","status"}],"provenance":{}} \| None` | Texto determinista a partir del esquema: frase de apertura y viñetas. `facts=[]`. Sin marcadores "[COMPLETAR]". |
| `product_export.export` | `(version_dir, outline, content, info_cfg) -> {"files":[{"path","kind","sha256","status","reason"}],"qa":{}}` | `guia.html` con CSS de impresión, un CSV por hoja, `LEEME.txt` y, si hay `bump`, `bump/<kind>.html` con `kind: "bump"` |
| `originality.check` | `(texts: dict, source_texts: list[str], info_cfg, provider, source_lang, target_lang) -> {"passed","max_shared_run","spans","cross_language","warnings"}` | n-gramas con `compliance_lint.competitor_ngrams(source_texts)` y tramos compartidos propios; si los idiomas difieren, `cross_language: "no_verificable"` |

Si el generador devuelve `None`, se usa el default y se registra `provenance.fallback_used=true`. La caída a plantilla nunca es silenciosa.

**`LEEME.txt`** explica qué es cada archivo, por dónde empezar, el primer resultado en ≤ `first_result_minutes`, el soporte (`support_email`) y el changelog. Si falta `support_email`, avisa en `qa`.

**Flujo de `run_stage`:**
1. Para cada traslado aprobado (`approvals.is_approved` con su snapshot actual) que no tenga producto, crea un `info_products`: nombre = promesa adaptada, `locale` = `<idioma>-<país>`.
2. Si el producto no tiene versión vigente, llama a `build_version`. Los archivos se escriben en `data_dir/products/<pid>/v<n>/`: la carpeta `content/*.md` con las fuentes editables y la carpeta `export/`.
3. Los textos de origen (`text_excerpt` de la landing más el cuerpo de los anuncios del anunciante) van a `originality.check`.
4. Estado de la versión:
   - `qa_fallida` si la originalidad no pasa o algún archivo tiene `status = "error"`.
   - `pendiente_verificacion` si alguna cifra no tiene fuente y no está marcada como ilustrativa.
   - En otro caso, `listo_para_firma`, y se pide `firmar_producto` con el snapshot `{version_id, files: [[path, sha256]], originality.passed, facts}`.
5. Con la firma aprobada: versión `firmado`, producto `lifecycle='listo'` y `current_version_id` actualizado.
6. Si hay firmas pendientes, la etapa queda `blocked` con `awaiting_approvals`.

**Ediciones humanas.** `--new-version PRODUCT_ID --from-edited VERSION_ID --by NOMBRE` reutiliza los `.md` editados por una persona. En `provenance.human_edits` guarda `[{file, sha_before, sha_after, lines_changed}]` y vuelve a exportar. El hash cambia, así que la firma anterior no aplica.

**CLI:** `product_build.py --product ID [--facts]`, `--mark-fact VID --index N (--source "..." | --illustrative) --by X`, `--new-version ... --by X`, `--report VID`.

**Reporte de control** (`reportes/producto-<pid>-v<n>-control.html`, `common.render_page`): 01 archivos y hashes; 02 originalidad; 03 cifras (fuente o ilustrativa); 04 calidad; 05 procedencia (proveedor, modelo, sha256 de prompts, ediciones humanas); 06 qué firma la persona.

**`test_product_build.py`:**
- Un traslado aprobado lleva la etapa a `blocked`, con la versión 1 `listo_para_firma` y los archivos existentes con sha256 correcto.
- Al aprobar y volver a correr: `firmado`, `listo`, etapa `ok`.
- Un generador simulado con una cifra sin fuente deja `pendiente_verificacion` y no pide aprobación; `mark_fact` sí la pide.
- Una edición de un `.md` crea la versión 2 con `human_edits` y una aprobación nueva.
- Un generador que devuelve `None` registra `fallback_used`.
- Sin traslado aprobado: `skipped`.

## M4-P2 — Contenido con IA (`product_content.py`)
```python
outline(transfer_row, detected_row, info_cfg, provider) -> dict | None
generate(outline, source_ctx, info_cfg, provider) -> dict | None
```
- Una llamada por sección con `ai.run_json(tier="smart")`. `source_ctx` contiene solo datos públicos: formato, títulos del temario y promesa de origen. Va dentro de `offer_forge._wrap`.
- Reglas del prompt:
  - contenido original en el `locale`, con voseo o tuteo según el país;
  - ejemplos resueltos con cifras inventadas y rotuladas "Ejemplo ilustrativo";
  - prohibido traducir o parafrasear la fuente;
  - sin promesas de ingresos ni de salud;
  - devolver `facts` con cada cifra, fecha, ley o precio real.
- Control posterior:
  - todo número del markdown que no esté en `facts` ni dentro de un bloque "Ejemplo ilustrativo" se agrega como `needs_check`;
  - cada sección pasa por `compliance_lint.lint_text(proof_strict=True)`; si bloquea, se regenera una vez y, si sigue bloqueada, la sección queda `bloqueada` en `qa`.
- Procedencia: `provider`, `ai.model_for("smart")`, sha256 de prompts, fecha. Si la IA falla: `None`.
- Tests con `ai.run_json` simulado:
  - un número suelto pasa a `facts` como `needs_check`;
  - una promesa de ingreso deja la sección bloqueada;
  - un fallo de la IA devuelve `None`;
  - `provider="none"` devuelve `None` sin llamar a nada.

## M4-P3 — Exportación y control de calidad (`sheet_spec.py`, `product_export.py`)

**`sheet_spec`** usa gramática restringida: referencias a columnas, `+ - * /`, números, paréntesis, `IF(cond,a,b)` con comparaciones, `ROUND`, `MIN` y `MAX`; totales con `SUM` de columna.
```python
validate(spec) -> list[str]                  # nombres o funciones desconocidas = error
to_excel_formula(expr, row, colmap) -> str   # envuelve: IF(todas las entradas vacías,"",...) y divisiones con IF(den=0,"",...)
evaluate(spec, rows) -> list[dict]           # misma semántica en Python
edge_cases(spec) -> list[dict]               # vacío, 0, negativo, grande, fecha 2028-02-29
```

**`product_export.export`:**
- HTML de impresión con dos tamaños de papel (`paper_by_country` y A4).
- PDF con Playwright `page.pdf(format=..., print_background=True)`. Si no hay Playwright o Chromium, `status: "pendiente"` con el motivo.
- Control del PDF solo con la biblioteca estándar: empieza con `%PDF`, al menos 1 `/Type /Page` y presencia de `/FontFile`.
- xlsx con **openpyxl**: fórmulas de `to_excel_formula`, formato moneda y paneles inmovilizados. Si openpyxl no está, solo CSV y `pendiente`.
- Recálculo con `soffice` solo si `libreoffice_recalc` está activo y hay binario: lista de argumentos y timeout.
- ZIP `producto-v<n>.zip` con `zipfile`.
- Agregar `openpyxl` a `requirements.txt` como opcional, con un comentario.

**Tests:**
- La fórmula de diferencia da exactamente `=IF(AND(B2="",C2=""),"",C2-B2)`.
- `__import__` falla en `validate`.
- Ningún caso límite lanza error ni devuelve `inf`.
- El xlsx (si está openpyxl) tiene la fórmula en D2.
- El PDF se salta con `SKIP` si Chromium no lanza.
- El ZIP contiene LEEME, guía y planilla.

## M4-P4 — Originalidad (`originality.py`)
`check(...)`:
- **Mismo idioma:** tramos de `originality_ngram` palabras compartidas con la fuente (`compliance_lint.fold` y `words`). `passed` exige `max_shared_runs`. Además, Jaccard de los títulos de sección contra el temario de origen: si supera `max_title_jaccard`, solo avisa.
- **Idiomas distintos con IA:** retrotraducir cada sección al idioma de origen (`ai.run_text`, tier fast) y aplicar el mismo control. Resultado `verificado` o `coincidencias`.
- **Idiomas distintos sin IA:** `no_verificable` y `warnings`, con la leyenda "la firma declara que no se tradujo material ajeno".

**Tests:**
- Copiar 9 palabras de la fuente da `passed=False` y muestra el tramo.
- Una paráfrasis da `True`.
- Entre idiomas sin IA da `no_verificable`.
- Una retrotraducción simulada que copia da `False`.

## Dependencias
- P1 depende de M0 y M3-P1, y usa `fixtures/info`.
- P2, P3 y P4 van en paralelo en la Tanda 2. Ninguno edita `product_build.py`.
- M5 consume las versiones `firmado`.

## Aceptación
```powershell
cd skills/opportunity-machine/scripts
python test_product_build.py; python test_product_content.py; python test_sheet_spec.py; python test_product_export.py; python test_originality.py
```
El orquestador abre el reporte de control y comprueba que `SELECT status FROM info_product_versions` llegue a `firmado` solo después de la aprobación.

## Persona
Edita los `.md`, verifica o marca como ilustrativa cada cifra y firma con `approvals.py approve` (`firmar_producto`): única vía para que el producto avance.
