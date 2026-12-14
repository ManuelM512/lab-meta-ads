# M3 — Trasladar a otro mercado o industria

**Objetivo.** Por cada infoproducto detectado, proponer traslados y verificar si en el destino hay hueco y si el producto ya existe allí. También adaptar precio y promesa, ordenar los traslados con razones visibles y pedir a una persona que elija.

Tipos de traslado:
- de EE. UU. en inglés a Latinoamérica en español;
- de Brasil a países de habla hispana;
- dentro de la misma región, a otra industria.

**Versión 1:**
- P1: hueco calculado desde anuncios del destino ya ingeridos, precio por reglas, promesa de plantilla y gate de aprobación.
- P2: promesa localizada con IA, captura del destino en vivo y reporte.

**No incluye:**
- traducir material ajeno;
- buscar en marketplaces locales;
- pesos o puntajes nuevos (el orden es lexicográfico).

Común: `skills/opportunity-machine/scripts/`, tests planos, sin red.

## Configuración (sección `transfer`)

**`target_markets`**, un objeto por país:
- Campos: `language`, `currency`, `voseo`, `cpm_usd`, `paper`, `payment_notes`.
- CPM de Lebesgue, julio de 2026, confianza C: MX 3.92, CO 2.00, CL 2.44, ES 6.65. AR y UY quedan en `null`, "sin dato".
- Voseo según Translated.com (C): AR y UY `true`.
- Medios de pago según Adyen y PCMI (B):
  - MX: OXXO, SPEI, meses sin intereses.
  - CO: PSE, Nequi.
  - AR: cuotas.

**`region_pairs`** (confianza: dueño): `{"en": ["MX","CO","AR","CL","UY","ES"], "pt": ["MX","CO","AR","CL","UY","ES"]}`.

**Umbrales y parámetros:**

| Clave | Valor | Confianza / fuente |
|---|---|---|
| `min_dest_days` | 30 | C |
| `max_competitors_space` | 10 | opinión, informe 02 |
| `saturated_min_advertisers` | 20 | opinión, "decenas" |
| `price_factor_default` | 0.6 | opinión, sin fuente |
| `price_band_usd` | [7, 47] | B |
| `charm_endings` | [7, 9] | opinión |
| `fixed_fee_alert_pct` | 0.05 | B, HeroSpark |
| `max_to_request` | 3 | opinión |

**`format_terms`** (opinión), por idioma, en `es`:
- `plantilla`: plantilla, planilla, excel, organizador, kit
- `guia`: guía, ebook, manual
- `checklist`: checklist, lista

## M3-P1 — Propuestas, hueco, precio y elección (`transfer.py`)

```python
targets_for(detected_row, args, info_cfg) -> list[dict]   # {"kind","target_country","target_language","target_industry","dest_niche_slug"}
ingest_dest(conn, parent_slug, target, ads_json_paths) -> dict
check_gap(conn, dest_niche_slug, terms: list[str], source_row, info_cfg) -> dict
local_price(price, currency, target_country, dest_prices, info_cfg, platform) -> dict
propose(conn, detected_id, targets, info_cfg) -> list[int]
rank(conn, niche_slug) -> list[dict]
run_stage(ctx) -> dict
```

**Destinos.**
- `kind='region'`: `--dest-country` intersectado con `region_pairs[idioma de la ficha]`. `dest_niche_slug = f"{slug}--{cc.lower()}"`.
- `kind='industria'`: si viene `--target-industry`, mismo país de origen. `dest_niche_slug = f"{slug}--ind-{slugify(industria)}"`.
- El nicho destino se crea con `intel_db.upsert_niche`, `parent_slug` y `business_profile='infoproducto'`.

**Ingesta.** `ingest_dest` ingiere `--dest-ads-json` en el nicho destino con `intel_db.ingest_ads_json`. Solo entran anuncios cuyo `country` (o `meta.country`) coincide con el destino; para eso filtra en un JSON temporal dentro de `ctx.ddir`.

**`check_gap`.**
1. Cuenta anunciantes del destino con relevancia distinta de `irrelevant` y con al menos un anuncio que contenga algún término de `terms`. La comparación ignora mayúsculas y acentos.
2. `persistent`: los que tienen un anuncio de `min_dest_days` días o más.
3. `exists_in_dest`: un anuncio del destino comparte dominio de checkout, `product_key` o `page_name` con el anunciante de origen.
4. Clasifica:

| Clase | Condición | `gap_verified` |
|---|---|---|
| `sin_datos` | no hay anuncios ingeridos en el destino | false (motivo: "correr spy en destino") |
| `sin_competencia` | 0 coincidentes | false (motivo: "puede ser hueco o falta de demanda") |
| `demanda_con_espacio` | entre 1 y `max_competitors_space`, con ≥ 1 persistente | true |
| `competido` | ninguna de las otras | false |
| `saturado` | ≥ `saturated_min_advertisers` | false |

**`local_price`.**
1. Si en el destino hay 2 o más precios observados (`observed_offers` de sus landings) en la misma moneda, se usa la mediana. Base: `mercado_destino`.
2. Si no, precio de origen convertido a USD × `price_factor_default`, limitado a `price_band_usd`, y convertido a la moneda local con `fx.rates`. Si falta la tasa, queda en USD con el aviso "sin tasa".
3. Redondeo: se sube al entero siguiente que termine en un dígito de `charm_endings`.
4. Si `info_economics.unit_economics(...)["fixed_fee_share"]` > `fixed_fee_alert_pct`, se agrega un aviso.
5. Devuelve `{"amount","currency","basis","warnings","economics"}`.

**Promesa.** En P1 es una plantilla: `"{etiqueta del formato} para {tema}"`. El tema sale de `--target-industry`, o de la primera `--dest-queries`, o del nombre del nicho. Se marca `promise_source: plantilla`.

**`rank`.** Orden lexicográfico:
1. `gap_verified`, descendente;
2. `exists_in_dest`, ascendente;
3. clase, en este orden: `demanda_con_espacio`, `sin_competencia`, `competido`, `sin_datos`, `saturado`;
4. etiqueta de permanencia de origen;
5. `cpm_usd / precio_usd`, ascendente (sin CPM, al final).

`reasons_json` explica cada clave en texto. El resultado se guarda en `rank`.

**`run_stage`.**
1. Para cada ficha con `is_infoproduct=1` y `status != 'descartado'`: arma destinos, ingiere, propone y ordena.
2. Para los `max_to_request` primeros pide `approvals.request(..., "transfer", id, "elegir_traslado", snapshot)`. El snapshot lleva: `detected_id`, `kind`, `target_country`, `target_industry`, `price_amount`, `price_currency`, `promise_adapted`, `gap_class`.
3. Sin ninguno aprobado: devuelve `blocked` con `data.awaiting_approvals`. Con alguno aprobado: pone esos traslados en `aprobado` y devuelve `ok`.

**Casos de borde:**
- origen en moneda sin tasa;
- `--dest-country` fuera de `region_pairs`: se ignora con un aviso;
- volver a correr no duplica nada (clave única);
- un traslado aprobado no se reordena por encima de su aprobación: si el snapshot cambia, la aprobación caduca.

**`test_transfer.py`:**
- Con los fixtures MX (3 anunciantes, 2 persistentes), la clase es `demanda_con_espacio` y `gap_verified=true`.
- Sin anuncios en el destino: `sin_datos`.
- Con anuncios sin términos: `sin_competencia` y no verificado.
- Con 25 anunciantes sintéticos: `saturado`.
- 27 USD sin tasa da 17 USD con el aviso "sin tasa". Con `fx.rates.MXN=18`, el monto termina en 7 o 9.
- Un ticket de 7 da el aviso de comisión fija.
- El primero del ranking es el verificado.
- La etapa queda `blocked` y, después de `approvals.decide`, pasa a `ok`.
- La segunda corrida no agrega filas.

## M3-P2 — Promesa localizada, captura en vivo y reporte (edita solo `transfer.py`)

**`adapt_promise(source_row, target, info_cfg, provider) -> dict`.**
- Usa `ai.run_json(tier="smart")`. Los datos de origen van envueltos con `offer_forge._wrap`.
- Instrucciones del prompt: "trasladar el modelo, no el texto"; voseo o tuteo según `target_markets`; sin cifras de resultado ni plazos.
- El resultado pasa por `compliance_lint.lint_text(text, proof_strict=True)`. Si bloquea, se reintenta una vez. Si vuelve a bloquear, se usa la plantilla con un aviso.
- `originality`: 0 n-gramas de 8 compartidos con la promesa de origen (`compliance_lint.competitor_ngrams`).

**Captura en vivo.** Con `--dest-queries` y sin `--dest-ads-json`:
- se llama a `spy_meta.py` por país usando `machine._run_cli` (import dentro de la función);
- el código de salida 2 da la clase `sin_datos`, con el motivo "Meta bloqueó".

**Reporte `reportes/traslados-<slug>.html`:**
- 01: cómo se ordena;
- 02: ranking con clase, competidores, precio, economía y motivos;
- 03: promesas (origen → adaptada);
- 04: avisos.

**Tests:**
- Con `ai.run_json` simulado, una promesa con "en 7 días" queda bloqueada y se usa la plantilla.
- Con `_run_cli` simulado: el código 2 da `sin_datos` y el código 0 ingiere el JSON producido.
- El reporte escapa el HTML.

## Dependencias

- P1 necesita M0 (P1, P2, P6), M1-P1 y M10-P0.
- M4 consume los traslados aprobados.
- M9-P3 agrega aprendizajes a `reasons_json`.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_transfer.py; python test_product_detect.py; python test_machine.py
python approvals.py pending --db .tmp_m3/intel.db
```

El orquestador verifica que `SELECT rank, gap_class, json_extract(gap_json,'$.gap_verified') FROM info_transfers ORDER BY rank` muestre primero el verificado. `gap_verified` vive dentro de `gap_json`.

## Persona

Aprueba con `approvals.py approve` el traslado a construir, con el gate `elegir_traslado`. También puede rechazar con una nota. Revisa la promesa adaptada y los avisos de precio.
