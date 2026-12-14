# Máquina de oportunidades — decisiones y plan (2026-12-13)

> Base interna para agentes. Entregable humano: `reportes/maquina-oportunidades-2026-12-13.html`.
> Origen: catálogo `notas/ideas-construir-2026-12-13.md` (SYS-001..048) + roadmap `notas/roadmap-producto-validacion-2026-12-13.md`.
> Este archivo es la **spec** de Build 08. Si el código y este archivo difieren, se corrige uno de los dos en el mismo cambio.

## 1. Objetivo

Un solo pipeline reanudable: **nicho → anuncios de competidores → landings/ofertas observadas → score de oportunidad → memo → ofertas + kit de campaña → scorecard de validación**. Cada etapa lee y escribe en `intel.db`, de modo que cruzar anuncio + oferta + landing + objeción sea una consulta.

## 2. Diagnóstico (verificado en código)

- Los 7 builds existen pero se conectan a mano por rutas de JSON. No hay runner.
- `spy_meta.py` guarda solo `link_url` de la landing: el funnel no se captura.
- No hay score de nicho, ni generador de ofertas, ni generador de `quiz.config.json`, ni scorecard previo al gasto.
- La invocación de `claude`/`agy` está copiada 4 veces; `ai_runtime.py` no captura timeouts ni errores de red.
- Los `experiments` del command center guardan `kill_criterion` como texto que nadie evalúa.

## 3. Decisiones sobre el catálogo

### Construir ahora (Build 08)

| Idea | Decisión | Mejora respecto del catálogo |
|---|---|---|
| SYS-001 `intel.db` | Construir | Es el contrato central. Ingesta de `ads.json`, `teardowns.json`, `objections.json`, `radar.json`. |
| SYS-002 `funnel_spy` | Construir | Snapshot HTML + hash + extracción contra esquema con **evidencia verificada como substring** y `not_found` explícito. |
| SYS-003 `pricing_history` + SYS-009 `competitor_diff` | Fusionar en SYS-002 | No son módulos: son `change_events` calculados al comparar dos snapshots de la misma landing. |
| (nuevo) `niche_score` | Construir | El catálogo solo traía "filtros". Score aditivo y auditable que **separa demanda de saturación**. Absorbe la versión mínima de SYS-010 (brecha de idioma). |
| SYS-008 `opportunity_memo` | Construir | Una página con tesis, evidencia citada, cuña, economía y criterio de muerte. |
| SYS-030 `offer_stack_builder` + SYS-017 + SYS-018 + SYS-028 + SYS-021 `objection_ads` → SYS-027 `idea_to_campaign` | Construir como `offer_forge` (SYS-021 queda cubierta como ángulo "objeción" de los conceptos, con `objection_neutralized` en cada brief) | N candidatos + juez con rúbrica en llamada aparte; cada oferta lleva cita literal del corpus o se rechaza por código. Sale un kit: oferta, 4–6 conceptos, briefs, `quiz.config.json`. |
| SYS-022 `ad_compliance_linter` | Construir | Bloqueante. Suma chequeo **anti-copia** (n-gramas compartidos con copy de competidores), que resuelve la contradicción entre la guía de espionaje y la nota legal. |
| SYS-033 `validation_scorecard` + SYS-034 `experiment_registry` | Construir | Gates pre-registrados por etapa, Beta-Binomial, y `SIN_EVIDENCIA` como resultado válido. El criterio de muerte pasa a ser JSON evaluable. |
| SYS-040 `learning_memory` | Versión mínima | Tabla `learnings` que escribe el scorecard y que `offer_forge` reinyecta como restricciones. |
| SYS-016 `hook_library` | Versión mínima | Tabla `hooks` con hooks de competidores (teardowns) y generados. Sin performance todavía. |
| (nuevo) `machine.py` | Construir | Runner de punta a punta con etapas reanudables y modo offline. |

### Después (necesitan datos reales de campañas o el núcleo andando)

SYS-004 `review_miner` y SYS-012 `churn_reason_miner` (son scrapers nuevos: el roadmap pide funnel antes), SYS-041 `nightly_runner` (trivial una vez que existe `machine.py`), SYS-032 secuencias email/WhatsApp, SYS-019 `creative_factory`, SYS-037 `portfolio_allocator`, SYS-026 fatiga creativa, SYS-036 reembolsos/LTV, SYS-039 brief diario, SYS-011 `product_teardown`, SYS-029 `landing_generator`, SYS-031 `presale_checkout`, SYS-035 `pricing_simulator`, SYS-042 calidad de datos.

### No construir por ahora

- SYS-015 = SYS-044 (duplicadas): se reducen a un bloque de checklist dentro del memo.
- SYS-043 `consent_gate`: ya resuelto en el commit `0cc6ac2`.
- SYS-045 `remote_mcp_productizer`: es Build 04.
- SYS-046 watermarking, SYS-047 partners, SYS-048 comunidad, SYS-038 holdout, SYS-013 tamaño de mercado, SYS-020 VSL, SYS-025 remixer, SYS-023 localización, SYS-024 proof library, SYS-014 vertical graph, SYS-005/006/007: prematuras sin una oferta validada. `intel.db` ya deja los datos listos para SYS-005 y SYS-014.

## 4. Principios de diseño (de la investigación)

1. **Longevidad sola no prueba rentabilidad.** Se combina con variantes de copy, duplicados y cantidad de anunciantes persistentes. Fuente: blogs de vendors de ad-spy; reglas de dedo, sin validación independiente.
2. **Demanda ≠ saturación.** Demanda = anunciantes únicos persistentes. Saturación = concentración de anuncios en el top 3.
3. **La API oficial `ads_archive` no devuelve anuncios comerciales fuera de UE.** El scraper sigue siendo necesario; queda aislado detrás del runner. Los términos de Meta prohíben la recolección automatizada sin permiso: riesgo asumido, sin login, con límite de ritmo.
4. **Nada inventado.** Toda extracción y toda oferta citan texto literal verificable por código. Lo que no aparece se marca `not_found`.
5. **Criterios de muerte antes de gastar**, guardados en el registro.
6. **Con 0–2 conversiones el resultado es `SIN_EVIDENCIA`, no "muerto".**
7. **Diversidad de conceptos, no de variantes**: 4–6 conceptos con presupuesto bajo.
8. **Score sin calibrar.** No existe fórmula publicada; es heurística v0 con subcomponentes guardados para recalibrar con datos propios.
9. **Subscription-first**: `claude` → `agy` → API → fallback determinístico. Modelo chico para extracción, mediano para generación y juez.
10. Los assets de competidores se guardan para análisis interno y nunca se republican.

## 5. Umbrales por defecto (`machine.config.json`, todos editables)

| Clave | Valor | Origen |
|---|---|---|
| `persistent_days` | 60 | roadmap ("3+ competidores >60 días") |
| `min_persistent_competitors` | 3 | roadmap |
| `test_budget_usd` | 100–300 en 48 h | roadmap |
| `ctr_min_pct` | 1.2 | roadmap |
| `hook_rate_min_pct` | 25 | roadmap |
| `quiz_completion_min_pct` | 20 | roadmap |
| `deposit_rate_min_pct` | 5 | roadmap |
| `min_presales` | 2 | roadmap |
| `ltv_cpa_min` | 3 | nota de economía |
| `min_clicks_decide` | 100 | heurística propia |
| `score_attack` / `score_investigate` | 65 / 45 | heurística propia |

Las bandas de `signal` de `spy_meta.py` (TEST <14, EARLY 14–29, WINNER 30–89, CONTROL 90+) no se tocan; "persistente" es un umbral aparte del score.

## 6. Arquitectura

Ubicación: `skills/opportunity-machine/` con `SKILL.md` y `scripts/`. `REPO_ROOT = Path(__file__).resolve().parents[3]`.
Datos: `intel.db` en la raíz (o env `INTEL_DB`; `*.db` ya está en `.gitignore`) y `intel-data/<slug>/` (agregar a `.gitignore`).

| Módulo | Rol |
|---|---|
| `common.py` | `REPO_ROOT`, `slugify`, `load_config`, helper HTML Monograph (`render_page`, `write_report`) con las clases de `reportes/theme.css`. |
| `ai.py` | Carga `templates/operator-command-center/ai_runtime.py` por ruta (sin quinta copia), captura timeouts/errores, extrae JSON de la respuesta. `run_text`, `run_json`. Env `MACHINE_AI_PROVIDER=none` fuerza offline. Niveles `MACHINE_MODEL_FAST` (default `haiku`) y `MACHINE_MODEL_SMART` (default `sonnet`). |
| `intel_db.py` | Esquema, migraciones idempotentes, ingestas y consultas (`niche_corpus`). CLI `ingest`. |
| `funnel_spy.py` | Landings: fetch, snapshot, hash, extracción, `change_events`. |
| `niche_score.py` | Score + gates + veredicto. |
| `opportunity_memo.py` | Memo HTML + JSON. |
| `compliance_lint.py` | Linter bloqueante de copy. |
| `offer_forge.py` | Ofertas, conceptos, briefs, quiz config, kit. |
| `validation_scorecard.py` | Gates, posterior, decisión, aprendizaje. |
| `machine.py` | Runner: `run`, `status`. |

### Tablas de `intel.db`

- `niches(slug PK, name, country, language, notes, created_at)`
- `competitors(id PK, niche_slug, page_id, page_name, domain, first_seen, last_seen, UNIQUE(niche_slug, page_name))`
- `ads(niche_slug, ad_archive_id, competitor_id, country, fingerprint, copy_fingerprint, format, title, body, cta_text, link_url, landing_domain, start_date, days_active, is_active, signal, copy_variant_count, duplicate_count, eu_total_reach, data_quality, first_seen, last_seen, PK(niche_slug, ad_archive_id))`
- `ad_teardowns(niche_slug, ad_archive_id, hook_type, hook_0_3s, core_angle, framework_structure, offer_detected, taxonomy_json, transcript, PK(niche_slug, ad_archive_id))`
- `landings(id PK, niche_slug, competitor_id, url, canonical_url, UNIQUE(niche_slug, canonical_url))`
- `landing_snapshots(id PK, landing_id, captured_at, http_status, content_hash, html_path, screenshot_path, text_excerpt, extractor_version, provider, extraction_json, UNIQUE(landing_id, content_hash))`
- `observed_offers(id PK, landing_id, snapshot_id, promise, price_amount, price_currency, billing, guarantee_type, guarantee_days, bonuses_json, urgency, order_bump, upsell, cta, evidence_json, confidence)`
- `change_events(id PK, landing_id, detected_at, field, old_value, new_value)`
- `pains(id PK, niche_slug, source, quote, url, score, UNIQUE(niche_slug, url))`
- `objections(id PK, niche_slug, category, label, count, quotes_json, suggested_angle, source)`
- `niche_scores(id PK, niche_slug, scored_at, total, verdict, components_json, gates_json, config_json)`
- `offer_candidates(id PK, niche_slug, created_at, rank, judge_score, offer_json, evidence_ok, lint_json, status)`
- `hooks(id PK, niche_slug, source, concept_id, angle, format, text, evidence_ref, ad_archive_id, status, performance_json)`
- `experiments(id PK, niche_slug, offer_candidate_id, hypothesis, variable, control, metric_primary, kill_criteria_json, budget_cap_usd, status, started_at, ended_at, metrics_json, posterior_json, decision, learning)`
- `learnings(id PK, niche_slug, created_at, scope, rule, evidence_level, n, source_experiment_id)`

### Score de nicho v0 (0–100)

| Componente | Peso | Cálculo |
|---|---|---|
| `demand` | 30 | Anunciantes únicos con ≥1 anuncio de `persistent_days` o más; satura hacia 8. |
| `scaling` | 15 | Proporción de persistentes con `copy_variant_count`/`duplicate_count` ≥3 o varios anuncios activos. |
| `headroom` | 15 | 1 − cuota de anuncios activos del top 3. |
| `pain` | 15 | Dolores y objeciones con cita. |
| `offer_gap` | 15 | Dispersión de precio, ofertas sin garantía o sin precio visible, brecha de idioma. |
| `confidence` | 10 | Cobertura: landings extraídas, `data_quality`, tamaño de muestra. |

Gates: `min_persistent_competitors` cumplido y al menos una evidencia de dolor. Veredicto: `ATACAR` (gates + total ≥65), `INVESTIGAR` (45–64, o gates sin cumplir por falta de datos), `DESCARTAR`. Componentes sin datos valen 0 y bajan `confidence`; nunca se imputan.

## 7. Plan de implementación

| Ola | Trabajo | Agente |
|---|---|---|
| 1 | `common.py`, `ai.py`, `intel_db.py`, `machine.config.json`, fixtures, tests | Sonnet |
| 2a | `funnel_spy.py` + test con servidor local | Sonnet |
| 2b | `niche_score.py` + `opportunity_memo.py` + tests | Sonnet |
| 2c | `compliance_lint.py` + `offer_forge.py` + tests | Opus (prompts y verificación de evidencia) |
| 2d | `validation_scorecard.py` + tests | Sonnet |
| 3 | `machine.py`, test e2e offline, `SKILL.md`, `llms.txt`, `README.md`, `CLAUDE.md` §4 | Sonnet |
| 4 | Revisión independiente + corrida real + reporte HTML | Sonnet / Haiku; decisiones del orquestador |

Convenciones obligatorias: tests como script plano con `assert` (`cd skills/opportunity-machine/scripts; python test_x.py`), sin red real (servidor `http.server` local y DB temporales en `.tmp_test_*` dentro del directorio), `encoding="utf-8"` explícito, `ensure_ascii=False`, sin `shell=True`, sin dependencias nuevas fuera de `httpx` y `playwright` (este último opcional y con import perezoso). Reportes humanos en `reportes/*.html` enlazando `theme.css`, sin emojis.

## 8. Límites que el código debe respetar

- Scraping sin login, con pausa entre requests y respeto de `robots.txt` en landings.
- No copiar copy, assets ni testimonios de competidores: se analizan estructuras.
- Sin reseñas ni escasez falsas; preventa con fecha de entrega y reembolso explícitos.
- Copy sin atributos personales en segunda persona, sin resultados con plazo, sin "garantizado"/"100%"/"sin riesgo".
- Ningún dato privado (socios, clientes piloto, tokens) en fixtures ni reportes.

## 9. Estado de implementación (Olas 1-3 construidas; ajustes de revisión incorporados)

Todo lo de las secciones 3 y 6 está implementado en `skills/opportunity-machine/scripts/` (diez módulos + `machine.py`), con `SKILL.md`, `requirements.txt` (`httpx`; `playwright` opcional), `machine.config.json` y entradas en `llms.txt`, `README.md`, `CLAUDE.md` §4 y `AGENTS.md`. Pendiente: Ola 4 (revisión independiente + corrida real contra Meta y con IA).

### Cambios posteriores a la implementación inicial
- **Etapa `relevance`** (`relevance.py`) entre `ingest` y `funnel`: el pipeline tiene 9 etapas. Motivo: los scrapes por palabra clave traen anunciantes ajenos al nicho y sin filtro inflan la demanda. Clasifica en `competidor_directo|adyacente|cliente_del_competidor|irrelevante`; sin IA solo marca `relevant`. Columnas `relevance`, `relevance_role`, `relevance_reason`, `relevance_source` en `competitors`; override con `--set "Nombre=irrelevant"` y `--list`. `funnel_spy` excluye `irrelevant`.
- **Score:** `demand` y el gate de persistentes cuentan `relevant` + 0,5 × `unknown` si el nicho fue clasificado; `scaling`, `headroom` y `offer_gap` usan solo `relevant`; `confidence` baja con la fracción de `unknown`; un nicho sin clasificar se penaliza (`relevance_filtered: false`). Dispersión de precios por moneda. Bloque informativo `destinations`.
- **`funnel_spy`:** evidencia del LLM con ≥ 12 caracteres o ≥ 3 palabras, tokens del valor y, en números, igualdad; si discrepa de JSON-LD manda JSON-LD y el campo queda `conflict`. Bloqueo de hosts internos con validación de cada redirect; `funnel_allow_private_hosts` solo para tests. Saltadas y duplicadas no consumen `--max-landings`. Estado `reextracted`.
- **`offer_forge`:** `ganadora` exige evidencia verificada y linter sin bloqueos; si no, `ganadora_sin_evidencia` (kit no publicable, `ok=False`, etapa `blocked`, sin experimento). Citas: ≥ 4 tokens de contenido, las solapadas no suman, `evidence_basis` (`voz_cliente|solo_anuncios`). `quiz.config.json` rechaza marcado HTML y exige `ctaUrl` https. Todo texto scrapeado entra a los prompts dentro de `<datos_no_confiables>`.
- **`validation_scorecard`:** un `CERRADO` no se reevalúa sin `--force`; sin datos de video el gate de hook rate es `NO_APLICA` y la atención se decide por CTR; datos inconsistentes (más reproducciones que impresiones) dejan el gate `SIN_EVIDENCIA` con aviso.
- **`machine.py`:** estado `partial` en `spy` (se conservan las búsquedas que terminaron); `--margin` normalizado (0.75 y 75 equivalen, con aviso); un `PLANIFICADO` sin métricas se reutiliza.
- **Margen:** `margin_pct` es fracción 0–1 en todo el Build 08 (`common.norm_margin`).
- **Runtime de IA:** `claude -p` se invoca con `--tools ""`, `--strict-mcp-config` y un system prompt mínimo (`templates/operator-command-center/ai_runtime.py`), porque los prompts llevan texto scrapeado. Mismo criterio en `skills/ad-spy/scripts/objection_miner.py`; `teardown_video.py` queda limitado a `Read`. `skills/meta-judge/scripts/judge.py` no se cambió.

### Revisión 2026-12-14
Corrige defectos confirmados en `notas/revision-build08-2026-12-14.md`; spec de reglas ya decidida, tests nuevos que reproducen cada defecto.
- **Scorecard / tope de gasto:** con `spend >= tope`, `MATAR` solo si hay un gate G1–G3 en `FALLA` o un criterio de muerte disparado. Si G1 y G2 pasan y G3 queda `SIN_EVIDENCIA` por muestra (caso 2 preventas), `SEGUIR_MIDIENDO` + `budget_exhausted: true` con estimación puntual no concluyente de CPA y LTV/CPA; si falta evidencia en G1/G2, `SEGUIR_MIDIENDO` + `budget_exhausted` ("el presupuesto no alcanzó para medir..."). Motivo: la regla de la spec es que 0–2 conversiones es `SIN_EVIDENCIA`, no muerte; el tope no puede afirmar lo que no se midió. Nuevo `extend_budget` / subcomando `extend-budget`: solo sube el tope, deja `budget_extensions` y `original_budget_cap_usd` en `posterior_json`, y los criterios de muerte (preventas atado a `spend_usd`) siguen contra el tope original.
- **Linter:** `lint_text(..., urgency_basis=None)`; `lint_kit` pasa `False` si la oferta no declara base real de urgencia y `urgency_unbased` pasa a `block` (`urgency_false_in_kit`). Aislado sigue `warn`. `offer_forge` pasa el mismo parámetro al lint de candidatas y al reintento de corrección de conceptos. `competitor_brand` se queda en `warn` (publicidad comparativa veraz legítima).
- **Score:** en `confidence`, `data_quality` cuenta `ok` + `not_applicable`; solo `missing`/vacío penaliza (un anuncio fuera de la UE no tiene reach que capturar). Clave nueva `data_quality_usable`; `data_quality_ok` se conserva.
- **Runner:** `DESCARTAR` deja `forge` y `plan` en `skipped` salvo `--ignore-verdict`; `INVESTIGAR` corre con advertencia visible (resumen, índice, `hypothesis`). Motivo: un veredicto negativo no debe producir un kit y un experimento como si nada.
- **CTA de ejemplo:** un `ctaUrl` de marcador pone `publishable=False` con "definir --cta-url" sin tocar `ok` ni bloquear `plan`; `machine.py run` acepta `--cta-url`.
- **Reapuntado:** al cambiar la oferta de un `PLANIFICADO` se actualizan `hypothesis`/`variable`/`control` y queda `retargets` en `posterior_json`.
- **`--close-rate`:** `common.norm_fraction(value, name)` (misma semántica que `norm_margin`, que ahora la usa); `--close-rate=20` es 0,2 con aviso, fuera de (0, 100] falla.
- **Score, no descartar por lo no pedido:** `best_case_total` = total + máximos de los componentes `no_data`; `DESCARTAR` solo si también es < `score_investigate`, si no `INVESTIGAR` con `insufficient_data` y el comando que falta (p. ej. `--subreddits`). Motivo: una corrida en vivo sin fuentes de dolor dio `DESCARTAR` 32,9 con `pain` en 0 por no consultarse. No se imputa nada.
- **Reach UE:** `machine.py run --fetch-eu-reach [--eu-reach-limit N]` se pasa a `spy_meta.py` (opt-in); el índice sugiere activarlo si el nicho es UE y `data_quality` es mayormente `missing`.
- **Docs:** `AGENTS.md` corregido ("otros 9"); `SKILL.md` refleja estas reglas.

#### Revisión v2 (urgencia y prueba social inventadas)
- **Los 4 agujeros (reproducidos):** (A) `urgency.real_basis` lo escribía el LLM y el código solo comprobaba que no estuviera vacío: `{"type":"capacity","real_basis":"cupo real de 10 personas"}` volvía `kit_urgency_basis` en `True` y "Quedan solo 3 lugares, aprovechá hoy" quedaba en `warn`. (B) `_DATE_RE`/`_URGENCY_BASIS_RE` eximían la urgencia si el propio copy traía una fecha o un "porque" ("Últimos cupos: cierra el 15 de enero de 2027") aunque la oferta declarara no tener urgencia. (C) `_PROOF_RE` era estrecho (no detectaba "el 87 % de los estudios", "9 de cada 10", casos con nombre, citas atribuidas) y `proof_unsourced` era solo `warn`, así que el kit salía publicable. (D) `_SOURCE_RE` eximía con solo decir "según" ("Según nuestros datos, más de 200 estudios ya confían en nosotros"). Además un falso positivo: "pagás 30 % menos en la preventa" disparaba `proof_unsourced`.
- **Regla que quedó:** la urgencia solo la declara el operador (`--urgency-type` + `--urgency-basis`); lo que devuelve el LLM se descarta y la oferta lleva `urgency.source` (`operator`|`none`); `kit_urgency_basis` exige `source=="operator"`; con base falsa toda coincidencia de urgencia es `urgency_false_in_kit` (block) sin importar fecha ni "porque" dentro del texto. En el kit, prueba social y cifras de resultado son `proof_unverified_in_kit` (block, `proof_strict=True`) y la fuente de palabra no exime; la única salida es `--approved-claims` (`{text, source}`, aparición literal normalizada, se registra con su fuente). Kit con cualquiera de los dos bloqueos: `publishable=False`. `lint_text` suelto no cambia (warn). Descuentos de precio, fecha de entrega y plazos de reembolso no cuentan.
- **Decisión rechazada: verificar `real_basis` contra el corpus.** El corpus son textos de competidores y foros: puede mostrar la escasez de otros, nunca probar un cupo, una fecha de cierre o un aumento de precio propios, así que "verificarlo" daría una falsa sensación de respaldo (o bloquearía urgencias reales). Un hecho de negocio propio solo lo puede afirmar quien lo controla: el operador.

### Limitaciones conocidas
- El score es heurística v0 sin calibrar: pesos y umbrales no están validados contra resultados de campañas.
- El linter de copy es léxico: no detecta paráfrasis del copy de competidores.
- DNS rebinding: httpx fija la IP validada por request (Host + SNI originales, sin cache de veredictos). En Playwright Chromium se lanza con `--host-resolver-rules=MAP * ~NOTFOUND` y `service_workers="block"`; todo http/https se atiende en `context.route` con ese mismo cliente de IP fijada y `route.fulfill` (solo GET/HEAD, tope de bytes/subrecursos/deadline, WebSockets bloqueados). Los redirects se siguen dentro del handler (Chromium no re-enruta un 3xx servido por `fulfill`), por lo que `page.url` conserva la URL original. Se quitó la verificación con `server_addr()`: con `fulfill` no hay conexión real que inspeccionar. WebRTC: con los flags de lanzamiento, TURN/TCP a un puerto interno abre cero conexiones (test con control sin flags); STUN por UDP no se midió. No verificado: comportamiento con proxy de entorno (`HTTP(S)_PROXY`).
- `templates/quiz-capi-starter/public/index.html` sigue insertando la config con `innerHTML`; la defensa hoy está en `validate_quiz_config`.
- La ruta `spy` del runner contra Meta real y `teardown_video.py` con las banderas nuevas no se ejecutaron de punta a punta.
- No hay datos de campañas reales: el scorecard solo se probó con métricas de ejemplo.

### Tests (script plano con `assert`, sin red real ni CLIs de IA)
```
cd skills/opportunity-machine/scripts
python test_intel_db.py; python test_ai.py; python test_relevance.py; python test_funnel_spy.py
python test_niche_score.py; python test_opportunity_memo.py; python test_compliance_lint.py
python test_offer_forge.py; python test_validation_scorecard.py; python test_machine.py
```
`test_machine.py` corre el pipeline completo offline contra un `http.server` local (el hook de test `main(argv, hooks={"before:funnel": fn})` reescribe las landings del nicho al servidor local) y simula `spy_meta.py`/`radar.py` reemplazando `machine._run_cli`.

### Desvíos respecto de la spec (leídos en el código)
- **Veredicto con `insufficient_data`:** además de `ATACAR/INVESTIGAR/DESCARTAR`, `score_niche` devuelve `insufficient_data` (sin anuncios o algún gate `sin_datos`) y `verdict_reason`. Los gates tienen tres estados (`cumplido`, `no_cumplido`, `sin_datos`); un gate sin cumplir impide `ATACAR` pero no fuerza `DESCARTAR`. `DESCARTAR` exige al menos un anuncio ingestado. `headroom` se marca sin datos con menos de 4 anunciantes activos (el top 3 abarcaría todo el mercado).
- **Gates G0 y G4 informativos:** en `validation_scorecard.evaluate`, G0 (veredicto de `niche_scores`) y G4 (entrevistas) se muestran pero no deciden; la decisión sale de G1-G3, de los criterios de muerte y del tope de gasto. Los criterios de muerte se pre-registran con `kill_factor` (0,5) y `kill_factor_deposit` (0,25) sobre los umbrales de la sección 5, no con los umbrales a secas; con 0-2 conversiones el resultado es `SIN_EVIDENCIA`. `status` del experimento: `PLANIFICADO -> EN_CURSO -> CERRADO`; decisiones `CONSTRUIR|ITERAR_ANUNCIO|ITERAR_FUNNEL|ITERAR_OFERTA|MATAR|SEGUIR_MIDIENDO`.
- **Estados extra de `offer_candidates`:** `ganadora`, `ganadora_sin_evidencia`, `candidata`, `rechazada_sin_evidencia`, `descartada_duplicada`, `bloqueada_lint` (más `evidence_ok` y `lint_json`). Sin candidata válida, la ganadora es la oferta-plantilla offline.
- **Columnas e índices extra en `intel.db`:** `pains.title/comments/date/first_seen/last_seen`; índices UNIQUE en `objections(niche_slug,category,label,source)` y `hooks(niche_slug,source,ad_archive_id,text)`; sin FK hacia `niches`.
- **`ai.py`:** `run_text`/`run_json` aceptan `model=` (reemplaza al modelo del `tier`); `offer_forge` usa `MACHINE_MODEL_JUDGE` por esa vía en lugar de tocar el entorno. El modelo solo viaja con `claude-cli`.
- **`compliance_lint`:** "100%" no bloquea si describe un término de reembolso (ventana estrecha: "reembolso del 100%", "te devolvemos el 100%", "100% refund"); sigue bloqueando como promesa.
- **`opportunity_memo`:** vuelve a puntuar el nicho (`save=True`), así que una corrida del runner deja dos filas en `niche_scores`; con `--reports-dir` escribe `memo.json` bajo `<reports-dir>/intel-data/<slug>/` y el runner lo copia a `<data-dir>/<slug>/memo.json`.
- **`machine.py`:** una `forge` no publicable (`ok=False`) deja la etapa `blocked` y no planifica experimento; `blocked` no cuenta como error para el exit code; `plan` reutiliza un experimento `PLANIFICADO` de la misma oferta; `spy_meta.py` se llama con `--no-html --no-images` y escribe en `ad-spy-data/<slug>-<query>/`, `radar.py` en `pain-radar-data/<slug>/` (no aceptan directorio de salida). Flags no previstos: `--config`, `--funnel-delay`, `--funnel-render`. `machine.py` no expone `--push-command-center` (sigue en `offer_forge.py`).
- **Config:** `machine.config.json` incluye, con el mismo default del código, las claves que los módulos leen con `cfg.get(...)` (scaling/headroom/pain, funnel, memo, forge, scorecard); `spy_timeout_s`, `spy_pause_s` y `radar_timeout_s` de `machine.py` son opcionales y no están en el archivo.
