# Revisión Build 08 — Opportunity Machine (base interna)

> Entregable humano: `reportes/revision-build08-2026-12-14.html` (Dossier 12, Monograph, local).
> Spec: `notas/decisiones-y-plan-maquina-2026-12-13.md`. No mostrar crudo al usuario.

## Estado

- Build 08 implementado en `skills/opportunity-machine/` (10 módulos + runner, SKILL, config, fixtures).
- **10/10 tests pasan** (`test_intel_db`, `test_ai`, `test_relevance`, `test_funnel_spy`, `test_niche_score`,
  `test_opportunity_memo`, `test_compliance_lint`, `test_offer_forge`, `test_validation_scorecard`, `test_machine`).
- **No está commiteado:** `git status` muestra `?? skills/opportunity-machine/`; docs modificados; último commit
  `0cc6ac2`.
- Es un build real, no decorativo: intel.db, runner reanudable, evidencia por substring, linter, memo, kit,
  scorecard, modo offline.

## Hallazgos fuertes

### 1. Scorecard mata con 2 preventas al llegar al tope
- `min_presales=2`; G2c pasa con 2. Pero G3a/G3b exigen `MIN_CONVERSIONS=3`, así que con 2 quedan `SIN_EVIDENCIA`.
- Si `spend >= budget_cap`, `evaluate` decide `MATAR` antes de `ITERAR_*`.
- Probe: G1a 35% PASA, G1b 2% PASA, G2a 40% PASA, G2b 6,7% PASA, G2c 2 PASA, G3a/G3b SIN, spend 300/300
  → `MATAR` “tope de gasto alcanzado sin pasar los gates”.
- Contradice “0–2 conversiones = SIN_EVIDENCIA, no muerto”.
- Fix: separar tope de veredicto; si G1/G2 pasan y G3 SIN por 2 preventas → `SEGUIR_MIDIENDO`/`ITERAR_OFERTA`
  con “sin presupuesto”, no `MATAR`; o alinear `MIN_CONVERSIONS` para preventas.

### 2. Urgencia falsa solo warning
- `lint_text("Solo por hoy: cupos limitados, aprovechá ahora.")` → `ok=True` con `urgency_unbased` warn.
- `kit_lint.ok` y `publishable_kit` solo miran `block`; el runner reporta “kit valido” y `plan` agenda.
- Contradice la regla legal del SKILL (“sin escasez falsa”).
- Fix: `urgency_unbased` block para copy publicable, o `publishable=False`; `competitor_brand`/`outcome_multiplier`
  revisar si también deben bloquear.

### 3. `data_quality=not_applicable` penaliza nichos no-UE
- `niche_score._c_confidence`: `dq = data_quality == "ok" / total`.
- Para US/UY/AR todo es `not_applicable` → `dq=0` → confianza baja.
- Probe: 3 anuncios persistentes + 1 dolor; `ok` total 28,78/conf 1,03; `not_applicable` 27,89/conf 0,14.
- Fix: contar `ok + not_applicable`, o calcular `dq` solo sobre anuncios UE; `missing` es el único que penaliza.

## Otros

- `forge`/`plan` no respetan el veredicto `DESCARTAR`/`insufficient_data`; con `--product` pueden generar kit y
  experimento.
- `default_cta_url = https://example.com/checkout`; kit publicable con warning.
- `stage_plan` reutiliza un `PLANIFICADO` y lo reapunta a otra oferta; hipótesis/variable no se actualizan.
- `competitor_brand` solo warning.
- `--close-rate=20` cae al default 0,2 en silencio.
- AGENTS dice “otros 8 tests” y hay 9 (10 con `test_machine`).

## Límites ya documentados (honestos)

- Score heurístico v0 sin calibrar.
- Linter léxico (no detecta paráfrasis).
- DNS rebinding: resuelto el 2026-12-14 en httpx y en Playwright (ver abajo).
- Quiz con `innerHTML`; `validate_quiz_config` rechaza `<`, `>`, entidades y `javascript:`.
- `spy` real contra Meta y `teardown_video` con banderas nuevas no E2E.
- Sin datos reales de campañas.

## Prioridad

1. Corregir scorecard (2 preventas/tope), `urgency_unbased` block y `data_quality` no-UE.
2. Commitear Build 08 + docs; hoy untracked.
3. Corrida real con `--queries` + `--provider auto` en un nicho chico; smoke de teardown.
4. Gate de score en `forge/plan` o warning explícito.

## Decisión y resolución (2026-12-14)

Veredicto: **vale la pena implementarlo**. Los tres hallazgos fuertes se reprodujeron contra el código antes de tocar nada.

| Hallazgo | Estado | Regla que quedó |
|---|---|---|
| Scorecard mata con 2 preventas al tope | Corregido | `MATAR` solo con un gate en `FALLA` o un criterio de muerte disparado. Al tope sin fallas: `SEGUIR_MIDIENDO` con `budget_exhausted`. Ampliar presupuesto: `validation_scorecard.py extend-budget` (solo sube el tope, deja rastro). |
| Urgencia falsa solo warning | Corregido en el kit | Si la oferta no declara base real de urgencia, `urgency_unbased` sube a `block` (`urgency_false_in_kit`). `lint_text` aislado sigue en `warn`: sin la oferta no puede saber si la escasez es real. |
| `data_quality=not_applicable` penaliza no-UE | Corregido | `dq = (ok + not_applicable) / total`; solo `missing` penaliza. |
| `forge`/`plan` ignoran `DESCARTAR` | Corregido | Con `DESCARTAR` quedan `skipped` salvo `--ignore-verdict`. Con `INVESTIGAR` corren con advertencia. |
| CTA de ejemplo | Corregido | Placeholder ⇒ `publishable=False` con `publish_blocker`; no bloquea `plan`. `machine.py run` acepta `--cta-url`. |
| Reapuntado de `PLANIFICADO` | Corregido | Actualiza `hypothesis`/`variable`/`control` y registra `retargets`. |
| `--close-rate=20` silencioso | Corregido | `common.norm_fraction`; 0 o negativo es error. |
| Conteo de tests en AGENTS | Corregido | |
| `competitor_brand` como block | **No implementado** | La publicidad comparativa veraz es legítima; sigue en `warn`. |

Hallazgos nuevos de las pruebas que pedía la prioridad 3:

- Smoke de `teardown_video.py` con `--tools Read --strict-mcp-config`: pasa (lee los keyframes, devuelve el desglose completo).
- Corrida en vivo con `--queries` (nicho `conciliacion-bancaria`, ES, 2 búsquedas): scraper sin bloqueo, 13 anuncios, 4 landings capturadas.
  - Daba `DESCARTAR` porque el componente de dolor valía 0 al no haberse consultado. Regla nueva: `DESCARTAR` solo si `best_case_total` (total + máximos de componentes `no_data`) queda bajo `score_investigate`; si no, `INVESTIGAR` con `insufficient_data` y el comando que falta. El nicho quedó `INVESTIGAR` 32,9/100 (mejor caso 47,9).
  - El runner no pedía el reach de la UE: se agregó `--fetch-eu-reach` / `--eu-reach-limit`.

Pendiente, decisión del dueño del repo: commitear Build 08 y docs (prioridad 2). Antes de hacerlo, revisar las notas privadas de contexto de negocio contra la regla 3 de `CLAUDE.md` (datos privados).
Limitación abierta: `budget_extensions` y `retargets` viven dentro de `posterior_json`, no en columnas propias.

## Revisión de seguridad automática del commit `51d8884` (2026-12-14)

| Hallazgo | Estado |
|---|---|
| `agy -p` corre con herramientas mientras procesa texto scrapeado (`ai_runtime.py`) | Corregido. `agy` no ofrece bandera para desactivar herramientas ni MCP, así que `run_ai_prompt(..., untrusted=True)` no lo usa: en `auto` pasa a una API key o devuelve error; pedido explícito, lo rechaza. `ai.py` marca todos sus prompts como no confiables; `objection_miner.py` cae al clustering heurístico. Opt-in: `AI_RUNTIME_ALLOW_UNSAFE_AGY=1`. |
| SSRF por DNS rebinding en `funnel_spy.py` | Corregido en httpx: cada request resuelve, valida todas las IPs y conecta a la IP validada con `Host` y SNI originales; sin cache de veredictos. En Playwright (segunda pasada de la revisión automática, sobre `d30bac7`): prevención. Chromium se lanza sin resolución DNS propia y todo http/https lo sirve el cliente de IP fijada vía `route` + `fulfill`; solo GET/HEAD, WebSockets cerrados, TURN/TCP a puerto interno con cero conexiones. Costo medido en una landing real: 14–18 s contra 3 s de httpx; por eso `--funnel-render auto` solo recurre a Playwright cuando el texto de httpx es escaso. No verificado: STUN por UDP y proxy de entorno. |

Sin cambio, a sabiendas: el brief del command center puede seguir usando `agy` (datos propios), y la ruta `agy` de `teardown_video.py` procesa transcripciones ajenas con herramientas activas (solo se usa si no hay `claude` instalado).
