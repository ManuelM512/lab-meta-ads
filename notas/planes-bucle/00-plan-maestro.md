# 00 — Plan maestro: bucle de infoproductos sobre Build 08

Fecha: 2026-12-14. Insumos: `notas/metas-bucle-infoproductos-2026-12-14.md`, `notas/evaluacion-bucle-infoproductos-2026-12-14.md`, `notas/investigacion-bucle/01..07`. Todo el código nuevo vive en `skills/opportunity-machine/scripts/` salvo lo indicado.

## 1. Arquitectura elegida

**Perfil de negocio dentro del mismo runner.** `machine.py run --profile infoproducto` usa `info_stages.INFO_STAGES`: reutiliza `spy`, `ingest`, `relevance` y `funnel` y agrega etapas nuevas, cada una en un módulo chico. `machine.py` se toca una sola vez (M0-P6) y resuelve cada etapa por import perezoso; si el módulo no existe, la etapa queda `skipped`. Así cada paquete crea su archivo sin tocar archivos compartidos y una tanda corre en paralelo.

Etapas del perfil (orden fijo, definido en M0-P6):

| Etapa | Módulo | Meta |
|---|---|---|
| spy, ingest, relevance, funnel | existentes | — |
| detect | `product_detect.py` | M1 |
| estimate | `perf_estimate.py` | M2 |
| transfer | `transfer.py` | M3 |
| create | `product_build.py` | M4 |
| offer | `info_offer.py` | M5 |
| plan_test | `info_test_plan.py` | M7 |
| sales | `sales_core.py` | M6 |
| audit | `ad_audit.py` | M8 |
| board | `board.py` | M9 |

Contrato de etapa: `run_stage(ctx) -> {"status": ok|partial|skipped|blocked|error, "summary": str, "data": dict}`. `ctx` es `machine.Ctx` más `ctx.info_cfg`. Una etapa que espera aprobación humana devuelve `blocked` con `data.awaiting_approvals=[ids]`; después de aprobar, `--resume` la vuelve a correr. `score`, `memo`, `forge` y `plan` no están en el perfil: el score mide nichos B2B y la evaluación lo considera poco fiable; el ranking de infoproductos sale de M3, ordenado por reglas visibles.

**Variantes de un mismo módulo por "puntos de enchufe".** Los módulos esqueleto (Tanda 1) declaran ganchos perezosos (`_try("product_export", "export")`) con una implementación mínima por defecto. La profundización (Tanda 2) agrega el módulo enchufable sin editar el esqueleto.

**Configuración.** Archivo nuevo `infoproduct.config.json`, separado de `machine.config.json`. Cada hoja es `{"value", "source", "confidence"}` con confianza `A` (norma/documentación), `B` (varias fuentes), `C` (una fuente), `opinion` o `dueño`. Lectura con `info_config.val(cfg, "audit.kill_spend_multiple")`. Ningún umbral de la investigación va como constante en el código. Todas las claves las escribe M0-P2; si un paquete necesita otra, usa `val(cfg, clave, default)` y la informa en su reporte final para que el orquestador la agregue.

## 2. Modelo de datos

Todo se agrega a `intel.db` desde `info_schema.py` (M0-P1). `intel_db.init_schema` lo llama al final, con una sola línea. Los cambios solo suman tablas y columnas: las bases existentes migran solas.

Columnas nuevas en tablas actuales: `niches.business_profile` (`b2b` por defecto | `infoproducto`), `niches.parent_slug` (nicho destino → nicho origen), `experiments.profile`, `experiments.funnel_type` (`quiz` | `checkout_directo`), `experiments.info_offer_id`.

| Tabla | Clave | Para qué | Relación |
|---|---|---|---|
| `info_detected` | `(niche_slug, product_key)` | Infoproducto ajeno detectado: plataforma de checkout, formato, promesa, precio, garantía, bump, temario, evidencia, señales | → `competitors`, `landings` |
| `info_estimates` | id | Estimación de desempeño ajeno con rango o "sin dato" | → `info_detected` |
| `info_transfers` | id | Traslado propuesto (región o industria), hueco en destino, precio local, orden | → `info_detected`; `dest_niche_slug` → `niches` |
| `info_products` | id | Producto propio; `lifecycle` (`en_creacion`, `listo`, `en_prueba`, `validado`, `escalando`, `abandonado`) | → `info_transfers` |
| `info_product_versions` | `(product_id, version)` | Archivos, manifiesto con hash, originalidad, cifras a verificar, control de calidad, procedencia | → `info_products` |
| `info_offers` | id | Precio, bump, upsell, garantía, plataforma, URL de checkout | → `info_product_versions` |
| `info_claims` | id | Cada promesa o afirmación de la oferta y las piezas | → `info_offers` |
| `info_assets` | id; `asset_code` único (`A<id>`) | Textos, imágenes y página de venta | → `info_offers` |
| `approvals` | `(subject_type, subject_id, gate, snapshot_sha256)` | Aprobaciones humanas atadas al hash del contenido | polimórfica |
| `platform_products` | `(platform, external_product_id)` | Mapea el producto de la plataforma a la oferta y al rol (`principal`, `bump`, `upsell`) | → `info_offers` |
| `sales_events` | `(platform, event_id)` | Cada webhook o fila de CSV normalizada, con el crudo sin datos personales | — |
| `sales` | `(platform, transaction_id, role)` | Libro de ventas: un reembolso cambia el estado de la fila, no crea otra | → `info_offers` |
| `ad_accounts` | `account_id` | Moneda, zona horaria, estado | — |
| `ad_entities` | `ad_id` | Nombre, estado, `asset_code` leído del nombre `[A17]` | → `info_assets` |
| `ad_daily_metrics` | `(account_id, ad_id, date)` | Métricas diarias por anuncio; el upsert evita duplicar | → `ad_entities` |
| `ad_recommendations` | `(run_date, ad_id, rule_id)` | Consejo del auditor; estados `pendiente`, `aceptada`, `descartada` | → `decisions` |
| `decisions` | id | Lo que decidió una persona: por qué y qué aprendió | escribe `learnings` (tabla existente) |

El esquema completo, columna por columna, está en `M0-cimientos.md`.

## 3. Mapa de módulos

**Nuevos:** `info_schema.py`, `approvals.py`, `info_config.py`, `info_economics.py`, `info_stats.py`, `info_stages.py`, `product_detect.py`, `perf_estimate.py`, `transfer.py`, `product_build.py`, `product_content.py`, `product_export.py`, `sheet_spec.py`, `originality.py`, `info_offer.py`, `ad_images.py`, `info_kit.py`, `sales_core.py`, `sales_sim.py`, `sales_hotmart.py`, `sales_gumroad.py`, `sales_webhook.py`, `capi_purchase.py`, `setup_guide.py`, `info_test_plan.py`, `info_scorecard.py`, `meta_insights.py`, `ad_audit.py`, `board.py`, `decide.py`, `learnings_feed.py`, `cycle_sim.py`, `run_all_info_tests.py`, `infoproduct.config.json` y `fixtures/info/`.

**Modificados, una vez cada uno:** `intel_db.py` (una línea, M0-P1), `niche_score.py` (M0-P3), `validation_scorecard.py` (M0-P4), `skills/meta-judge/scripts/judge.py` (M0-P5 y M8-P2), `machine.py` y `offer_forge.py` (M0-P6, cambio mínimo), `product_detect.py` y `transfer.py` (M9-P3, solo el gancho de aprendizajes si falta), `requirements.txt` (M4-P3), `SKILL.md`, `llms.txt`, `AGENTS.md` y `.gitignore` (M10-P3).

**B2B, sin cambios:** `templates/quiz-capi-starter/` (el embudo de infoproducto es checkout directo, no quiz), `templates/operator-command-center/` (otra base, CRM B2B, sin autenticación) y `templates/remote-mcp-starter/`. Solo se reutiliza `ai_runtime.py` a través de `ai.py`. Sus defectos de seguridad (evaluación 3.2, puntos 1 a 3) quedan anotados: no desplegarlos.

**Archivos del producto e imágenes.** PDF: Playwright `page.pdf()` sobre HTML de impresión (A4 y Carta). Imágenes de anuncio: captura de pantalla de plantillas HTML con Playwright en 1440×1800, 1440×1440 y 1440×2560; las dimensiones se verifican leyendo la cabecera PNG con `struct`. Planillas: **dependencia nueva `openpyxl`** (Python puro). Se justifica porque escribir xlsx con fórmulas, formatos y validaciones a mano en XML es frágil. Las fórmulas salen de una especificación JSON con gramática restringida que `sheet_spec.py` también evalúa en Python, así la prueba de casos límite no necesita LibreOffice. Sin Chromium o sin openpyxl, se exporta HTML y CSV y el manifiesto marca `pendiente`; los tests saltan esos casos limpiamente. No se agregan WeasyPrint, Pillow ni reportlab.

**Tablero.** Pantalla nueva `board.py` sobre `intel.db`: genera `reportes/tablero.html` y tiene un modo `serve` con `http.server` de la biblioteca estándar, solo en `127.0.0.1` y con token para los POST. No se amplía el Command Center: es otra base, sin autenticación y con un modelo de CRM ajeno.

## 4. Orden de construcción: esqueleto de punta a punta

Elegido: **esqueleto primero**. Una versión mínima y determinista (`--provider none`) de cada meta, con fixtures, para que el ciclo M10 corra al final de la Tanda 1; después se profundiza. Motivos:

1. El riesgo principal no está dentro de cada meta, sino en las costuras entre metas (ids, monedas, aprobaciones, mapeo anuncio → venta). El esqueleto las prueba primero.
2. El dueño quiere probar el recorrido entero de una vez; con el esqueleto existe un ciclo simulado desde la mitad del trabajo.
3. Los puntos de enchufe permiten paralelizar al máximo sin conflictos de archivos.

| Tanda | Paquetes | En paralelo |
|---|---|---|
| T0a | M0-P1, M0-P2, M0-P3, M0-P5, M10-P0 (fixtures) | los 5 |
| T0b | M0-P4, M0-P6 | los 2 (dependen de P1 y P2) |
| T1a | M1-P1, M3-P1, M4-P1, M5-P1, M6-P1, M7-P1, M8-P1, M9-P1 | los 8 |
| T1b | M10-P1 (ciclo simulado esqueleto) | 1 |
| T2 | M1-P2, M3-P2, M4-P2, M4-P3, M4-P4, M5-P2, M5-P3, M6-P2, M6-P3, M6-P4, M6-P5, M7-P2, M8-P2, M8-P3, M9-P2 | los 15 (cada uno es dueño de su archivo) |
| T3a | M2-P1, M9-P3 | los 2 |
| T3b | M2-P2, M10-P2, después M10-P3 | en ese orden |

En total son 36 paquetes (M0 6, M1 2, M2 2, M3 2, M4 4, M5 3, M6 5, M7 2, M8 3, M9 3, M10 4); `[Haiku]`: M2-P2, M6-P5, M10-P0, M10-P3. Antes de cada tanda pasan todos los `test_*.py` de Build 08 y `test_judge.py` (desde M10-P2, `run_all_info_tests.py`).

## 5. Puntos de aprobación humana

Son estados en `approvals`. Una aprobación vale solo para el hash del contenido aprobado: si el contenido cambia, la fila pendiente anterior pasa a `caducado`.

| Gate | Sujeto | Lo pide | Bloquea |
|---|---|---|---|
| `elegir_traslado` | `transfer` | transfer | create |
| `firmar_producto` | `product_version` | create (después del control) | offer |
| `aprobar_promesa` | `claim` | offer | aprobación de piezas y publicabilidad |
| `aprobar_pieza` | `asset` | offer | kit publicable, plan_test |
| `aprobar_plan_test` | `experiment` | plan_test | gasto (presupuesto y criterios de muerte) |

Las decisiones de apagar, iterar, escalar o abandonar las toma una persona en `decide.py` o en el tablero; quedan en `decisions`. Las aprobaciones simuladas llevan `simulated=1` y nunca vuelven publicable un kit real.

## 6. Lista de verificación previa

| # | Hecho sin confirmar | Condiciona | Quién |
|---|---|---|---|
| 1 | Hotmart acepta vendedores residentes en Uruguay y qué documento pide | Plataforma principal | Dueño (alta real) |
| 2 | Gumroad paga a Uruguay (banco en UYU o PayPal) | Alternativa | Dueño |
| 3 | Payload real de Hotmart (compra, reembolso, contracargo, "enviar prueba"), nombre de la cabecera del `hottok` y si trae `src`/`sck`/UTM | `sales.hotmart.field_map` | Dueño captura; agente ajusta el mapa |
| 4 | Ping real de Gumroad y la forma de autenticarlo | `sales.gumroad.field_map` | Dueño y agente |
| 5 | Comisión real de Hotmart (9,9 % más fijo de 0,10, 0,50 o 1,00 USD) | Punto de equilibrio | Dueño (calculadora) |
| 6 | Si el píxel nativo de Hotmart deduplica con `event_id` | Modo de CAPI | Agente, con cuenta real |
| 7 | Versión de Graph vigente (v27.0) y nombres reales de `action_type` en Insights | `audit.graph_api_version`, mapa de acciones | Agente con token `ads_read` (un GET) |
| 8 | Moneda y zona horaria de la cuenta publicitaria | Auditoría | Dueño crea la cuenta; agente lee |
| 9 | Plazos de arrepentimiento para contenido digital en MX, CO y UY (vigencia de la Ley 20.531), e impuestos de exportación de servicios digitales | `offer.legal_withdrawal_days`, economía | Dueño con abogado o contador |
| 10 | Que la Biblioteca web muestre anuncios comerciales activos de países fuera de la UE, y desde qué cuenta o IP se raspa | M1, M3 en real | Dueño decide; agente prueba `spy_meta.py` |
| 11 | Dominios de checkout no confirmados (Kiwify, Eduzz, Ticto, Hubla, Braip, ClickBank) | `detect.checkout_domains` | Agente, contra capturas reales |
| 12 | Topes del dueño: tasa de reembolso máxima, presupuesto por producto, cantidad de creativos muertos para abandonar un producto | `validate.*` con `confidence: dueño` | Dueño |
| 13 | Techo de contracargos de Hotmart (0,9 %) | `audit.chargeback_*` | Agente (página oficial) |
| 14 | Chromium de Playwright instalado; LibreOffice opcional | PDF, imágenes | Agente |
| 15 | Endpoint HTTPS público para webhooks (túnel o hosting); mientras no exista se importa CSV | M6 en real | Dueño |

## 7. Riesgos

- **Términos de Meta por el scraping:** zona gris; la cuenta que raspa no debe ser la de la pauta.
- **Esquemas de payload no verificados:** mitigado con mapas de campos en la configuración, fixtures marcados `_synthetic` e importación de CSV.
- **Contenido con IA:** puede inventar cifras o parafrasear la fuente. Mitigado con cifras con fuente obligatoria, n-gramas, retrotraducción y firma humana; entre idiomas el control es parcial y se declara.
- **Muestras chicas:** las decisiones usan intervalos (Gamma-Poisson) y mínimos de compras; con poco dato el sistema dice "seguir" o "sin evidencia".
- **Cuello de botella humano:** muchas aprobaciones; el tablero las agrupa por gate.
- **Chromium ausente en Windows:** degradación declarada, nunca silenciosa.
- **Base compartida:** la migración solo suma; los tests usan bases temporales.

## 8. Fuera de alcance

Crear, editar, pausar o escalar campañas; checkout propio; generador de landings (solo una plantilla fija de página); email, WhatsApp, carrito abandonado; upsell de un clic configurado por código; video; estimar ingresos ajenos como cifra puntual; Etsy; nichos de salud, ingresos prometidos o finanzas reguladas; arreglar las plantillas B2B; más componentes del score de nicho.
