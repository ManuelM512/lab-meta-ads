# M1 — Detectar infoproductos que se venden con pauta

**Objetivo.** Partir de los anunciantes y landings que ya están en `intel.db` (etapas `spy`, `ingest`, `relevance` y `funnel`) y armar una ficha por cada producto digital de compra directa. La ficha lleva plataforma de checkout, formato, promesa, precio, garantía, bump, temario público, señales de permanencia y evidencia citada. **v1:** clasificador determinista y extracción por reglas (P1); extracción con IA verificada, huellas de plataforma en dominio propio y reporte (P2). **No incluye:** estimar ventas (M2), consultar rankings con login, nuevas capturas de la Biblioteca (lo hace `spy`) ni procesar texto o imágenes de pago ajenas.

Común: `skills/opportunity-machine/scripts/`, tests como script plano con `assert`, sin red, base de datos temporal. Todo texto de terceros entra a un prompt solo dentro de `offer_forge._wrap()` y con `offer_forge.UNTRUSTED_RULE`.

## Configuración (sección `detect` de `infoproduct.config.json`; cada hoja `{"value","source","confidence"}`)
- `checkout_domains`: lista de `{"pattern","platform","confidence"}`. Valores:
  - Confianza B: `pay.hotmart.com` (hotmart, por BuiltWith) y `digistore24.com` (ayuda oficial).
  - Confianza C (informe 01, conocimiento previo): `go.hotmart.com`, `hotm.art` (hotmart), `gumroad.com/l/`, `.gumroad.com` (gumroad), `pay.kiwify.com.br`, `kiwify.app` (kiwify), `sun.eduzz.com` (eduzz), `checkout.perfectpay.com.br`, `pay.cakto.com.br`, `payment.ticto.app`, `pay.hubla.com.br`, `checkout.braip.com`, `hop.clickbank.net`, `.pay.clickbank.net` (clickbank), `stan.store`, `whop.com`, `payhip.com/b/`, `thrivecart.com`, `samcart.com`, `sell.teachable.com`, `systeme.io`.
- `format_keywords`, opinion, de oficio:
  - `plantilla`: template, plantilla, planilha, spreadsheet, planner
  - `guia`: guide, guía, guia, ebook, e-book
  - `curso`: course, curso, masterclass
  - `checklist`: checklist
  - `pack`: bundle, pack, kit
- Umbrales:
  - `low_ticket_max_usd`: 47 (B, informe 04).
  - `candidate_min_days`: 30 y `candidate_min_copies`: 3 (C, Adligator).
  - `persistent_days`: 60 (C, AdMapix).
  - `min_confidence`: 0.5 (opinion).
- `syllabus_headers` (opinion): "what's inside", "what you get", "módulos", "lo que incluye", "contenido", "o que você vai receber". `syllabus_max_items`: 15.
- `html_fingerprints` (P2, C): `{"pattern":"hotmart","platform":"hotmart"}`, `kiwify`, `gumroad.com/js`, `digistore24`, `clickbank`.

## M1-P1 — Detección determinista (`product_detect.py`)
Interfaz:
```python
checkout_platform(url: str, cfg) -> tuple[str | None, str]          # (plataforma, confianza) o (None, "")
extract_syllabus(text: str, cfg) -> list[str]                        # renglones cortos (3-120 car.) tras un header
classify(evidence: dict, cfg) -> {"is_infoproduct": bool, "confidence": float, "reasons": [str]}
detect_niche(conn, niche_slug, info_cfg, data_dir: Path, provider="none") -> {"detected","infoproducts","ids"}
run_stage(ctx) -> dict                                               # usa ctx.ddir como data_dir
```

Algoritmo:
1. Tomar los competidores con `relevance != 'irrelevant'`, sus anuncios y sus landings.
2. Leer el último `landing_snapshots` de cada landing. `html_path` se resuelve contra `data_dir` y, si no existe, contra `common.REPO_ROOT`.
3. Con el HTML, `funnel_spy.parse_page(html)` da `ctas` con `href` y `text`. Sin HTML, usar `text_excerpt` y no hay CTA.
4. Buscar la plataforma en `ads.link_url` y en el `href` de cada CTA. El patrón coincide si el host es igual, si termina en `"." + patrón`, o si `host+path` empieza con el patrón.
5. Precio, moneda, garantía y bump salen del último `observed_offers` de la landing; su `evidence_json` se copia a `info_detected.evidence_json`.
6. Formato: la clave de `format_keywords` con más coincidencias en el título y el cuerpo del anuncio más el texto de la landing.
7. `classify` suma puntos, cada uno con su motivo legible:

   | Señal | Puntos |
   |---|---|
   | Checkout de la lista | 0,5 |
   | Palabra de formato | 0,15 |
   | Pago único con precio ≤ `low_ticket_max_usd` (otra moneda: solo si hay tasa en `fx.rates`) | 0,15 |
   | Garantía en días | 0,1 |
   | Temario con 3 ítems o más | 0,1 |

   `billing` mensual o anual resta 0,5. Es infoproducto si la confianza ≥ `min_confidence`.
8. `signals_json`: `max_days_active`, `max_copy_variants`, `max_duplicates`, `active_ads` del anunciante y `label`. `label` es `persistente` (≥ `persistent_days`), `candidato` (≥ `candidate_min_days` con ≥ `candidate_min_copies`) o `debil`.
9. `product_key` es la URL de checkout sin query, o en su defecto `canonical_url` de la landing. Se hace upsert en `info_detected` y se conserva `status`. Un producto `descartado` no vuelve a `detectado`.
10. `run_stage`: si no hay landings capturadas, devuelve `skipped`. Si no, devuelve `ok` con el resumen "N fichas, K infoproductos (P persistentes)".

CLI:
- `python product_detect.py --niche S [--db] [--data-dir] [--provider none] [--list]`
- `--discard ID --by NOMBRE --note T`: pasa la ficha a `descartado`. Es una acción humana registrada en `signals_json.discarded`.

Casos de borde:
- Un mismo producto en dos landings se deduplica por `product_key`.
- El checkout aparece solo en el anuncio y no en la landing.
- HTML ausente.
- Precio en otra moneda sin tasa: no se marca ticket bajo y se anota el motivo.
- El competidor pasa a `irrelevant` después: su ficha queda `descartado` con nota "irrelevante".

`test_product_detect.py`:
- Ingestar `fixtures/info/source_ads.json`.
- Insertar snapshots que apuntan a `fixtures/info/landings/*.html` y `observed_offers` (27 USD, garantía de 30 días).
- Llamar a `detect_niche` y verificar:
  - `kit_a`: hotmart, `is_infoproduct` = 1, 6 ítems de temario, `label` ∈ {candidato, persistente};
  - `kit_b`: gumroad;
  - SaaS: `is_infoproduct` = 0;
  - una segunda corrida no agrega filas;
  - un competidor irrelevante queda excluido;
  - `--discard` persiste el descarte entre corridas;
  - `checkout_platform("https://x.gumroad.com/l/a")` devuelve `("gumroad", "C")`.

## M1-P2 — Extracción con IA, huellas y reporte (edita solo `product_detect.py`)
- `ai_extract(page_text, ad_texts, cfg, provider) -> dict`, con `ai.run_json(tier="fast")`. El JSON pedido es `{"format","promise","syllabus":[...],"order_bump","upsell","bonuses":[...],"evidence":{campo: cita literal}}`.
- Validación: cada campo se acepta solo si su cita aparece en el texto de la página (comparación con `intel_db._norm`), tiene al menos 3 palabras y contiene los tokens del valor. Si no se verifica, el campo queda `not_found` y figura en `evidence_json.rejected`.
- Precedencia: precio y garantía de `observed_offers` mandan sobre la IA; la IA completa formato, promesa, temario y bonos. Con `--provider none` (o sin motor) no se llama a la IA y se anota `extraction: deterministic`.
- Huellas en dominio propio: si ninguna URL coincidió, buscar `html_fingerprints` en el HTML crudo (`src` y `action` de scripts y formularios). Si aparece, plataforma con confianza C y motivo "huella en HTML".
- Reporte `reportes/productos-<slug>.html` con `common.render_page`, cuatro secciones:
  - 01 resumen;
  - 02 tabla de productos: anunciante, plataforma, formato, precio, garantía, bump, señales, confianza, motivos;
  - 03 temario y evidencia citada de cada uno;
  - 04 descartados y motivos.
  Todo texto de terceros pasa por `common.esc`.

`test_product_detect.py` suma:
- `ai.run_json` simulado con una cita falsa: ese campo se rechaza y los demás se aceptan.
- Una landing sin checkout reconocible pero con `<script src="https://static.hotmart.com/...">` queda como hotmart con confianza C.
- Un `<script>` dentro de la promesa queda escapado en el HTML.
- Con proveedor `none` no se llama a `ai.run_json`.

## Dependencias
- P1 necesita M0-P1 (tablas), M0-P2 (configuración), M0-P6 (registro de etapas) y M10-P0 (fixtures).
- P2 necesita P1.
- M3 consume `info_detected`.
- M9-P3 agrega la lectura de aprendizajes a este módulo, en la Tanda 3.

## Aceptación
```powershell
cd skills/opportunity-machine/scripts
python test_product_detect.py; python test_funnel_spy.py; python test_machine.py
python product_detect.py --niche wedding-fixture --db .tmp_m1/intel.db --list   # después de ingestar fixtures
```
El orquestador verifica:
- `SELECT checkout_platform, is_infoproduct FROM info_detected` muestra hotmart y gumroad con 1 y el SaaS con 0.
- El reporte existe.

## Persona
Revisa `productos-<slug>.html` y descarta con `--discard` lo que no corresponda. La elección real ocurre en M3 (gate `elegir_traslado`).
