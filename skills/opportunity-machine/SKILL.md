---
name: opportunity-machine
description: Pipeline reanudable de punta a punta para validar un nicho antes de gastar en pauta - anuncios de competidores, landings y ofertas observadas con evidencia verificada, score de oportunidad (heuristica v0 sin calibrar), memo de una pagina, ofertas + kit de campana con linter de compliance, y scorecard de validacion con criterios de muerte pre-registrados. Todo en intel.db; funciona 100 % sin IA.
---

# Opportunity Machine (Build 08) — Del nicho al scorecard de validación

Conecta los builds sueltos (Pain Radar, Ad Spy, Teardown, Objection Miner, Quiz, Juez) en **un solo runner** que deja todo en `intel.db`, de modo que cruzar anuncio + oferta + landing + objeción sea una consulta SQL. Spec y decisiones: `notas/decisiones-y-plan-maquina-2026-12-13.md`.

## Cuándo usarla
- Tenés un nicho candidato y querés saber **si vale la pena probarlo** antes de gastar USD 100–300 en pauta.
- Querés un **kit de campaña** (oferta con evidencia, 4–6 conceptos, `quiz.config.json`) derivado de lo que realmente dicen los compradores y lo que ya anuncian los competidores.
- Querés pre-registrar el **criterio de muerte** del test y evaluarlo después con métricas reales (`SIN_EVIDENCIA` es un resultado válido con 0–2 conversiones).

## Flujo de 9 etapas (`machine.py run`)

| # | Etapa | Qué hace | Cuándo corre |
| :-- | :--- | :--- | :--- |
| 1 | `pain` | `radar.py` (Reddit + YouTube) por subprocess | solo con `--subreddits` |
| 2 | `spy` | `spy_meta.py` por subprocess, una query a la vez; exit 2 = Meta bloqueó → `blocked`; algunas consultas fallidas y otras ok → `partial` (se conservan las que sí terminaron) | solo con `--queries` |
| 3 | `ingest` | Carga a `intel.db` todo lo producido arriba + `--ads-json/--radar-json/--objections-json/--teardowns-json` + `teardowns.json`/`objections.json` vecinos | si hay fuentes |
| 4 | `relevance` | `relevance.py`: marca cada anunciante como `competidor_directo`, `adyacente`, `cliente_del_competidor` o `irrelevante` (ver "Relevancia" abajo) | siempre (usa `--product` y `--queries` como contexto) |
| 5 | `funnel` | `funnel_spy`: snapshot de landings, hash, extracción con citas verificadas, `change_events`; excluye competidores `irrelevant` | si hay landings |
| 6 | `score` | Score 0–100, gates y veredicto; ranking de nichos | siempre |
| 7 | `memo` | `reportes/memo-<slug>.html` + `memo.json` (9 secciones) | siempre |
| 8 | `forge` | Ofertas + juez + linter + conceptos + `quiz.config.json` | solo con `--product` (si no, `skipped` con la cuña sugerida por el memo); si la ganadora no es publicable, `blocked`; con veredicto `DESCARTAR` queda `skipped` salvo `--ignore-verdict` |
| 9 | `plan` | Experimento `PLANIFICADO` con criterios de muerte en JSON para la oferta ganadora; reutiliza un `PLANIFICADO` sin métricas | si `forge` fue ok y el veredicto no es `DESCARTAR` (salvo `--ignore-verdict`) |

Cada etapa queda en `intel-data/<slug>/run_state.json` con `status` (`ok|partial|skipped|blocked|error`), duración, resumen y error. **Un error no aborta las demás** (score y memo siempre corren con datos parciales). Exit code 1 si alguna etapa terminó en `error`; `partial`, `blocked` y `skipped` no cuentan como error.

**Veredicto y `forge`/`plan`:** si el último veredicto de `score` es `DESCARTAR`, `forge` y `plan` quedan `skipped` con el motivo (`--ignore-verdict` los fuerza, con advertencia). Con `INVESTIGAR` (incluido `insufficient_data` o `blocked_by_confidence`) corren —un test de humo es una forma válida de investigar—, pero el resumen de ambas etapas, el reporte índice y la `hypothesis` del experimento llevan una ADVERTENCIA con el motivo. **`--close-rate` y `--margin`** aceptan fracción 0–1 o porcentaje 1–100 (con aviso; `--close-rate=20` es 0,2); fuera de (0, 100] el comando falla con exit 2. **`--fetch-eu-reach` / `--eu-reach-limit N`** (opt-in) se pasan tal cual a `spy_meta.py`: sin ellos los anuncios de países UE entran con `data_quality=missing`; si el nicho es de la UE y `missing` es mayoría, las próximas acciones del índice sugieren re-ejecutar `spy` con `--fetch-eu-reach`. **`--cta-url`:** sin ella (o con un host de ejemplo: `example.com/.org/.net`, `*.example`, `localhost`) el kit sale `publishable=False` con el bloqueo "definir --cta-url", sin cambiar `ok` de `forge` ni bloquear `plan`; el reporte del kit y las próximas acciones del índice lo dicen. Al reapuntar un experimento `PLANIFICADO` a otra oferta se actualizan `hypothesis`/`variable`/`control` y queda `retargets` (oferta anterior, nueva, fecha) en `posterior_json`.

Relevancia (etapa 4): el scrapeo por palabra clave trae anunciantes ajenos al nicho (homónimos, otras herramientas, clientes de un software competidor). Con IA se clasifica por lotes y la respuesta se valida por código. **Sin IA solo puede marcar `relevant`** por solapamiento de términos; nunca `irrelevant`. Las columnas nuevas de `competitors` son `relevance` (`unknown|relevant|irrelevant`), `relevance_role`, `relevance_reason` y `relevance_source` (`ai|keywords|manual`). Un override manual sobrevive a las reclasificaciones.

## Comandos copiables

```powershell
cd skills/opportunity-machine/scripts

# De punta a punta con datos reales (requiere red; sin IA: agregar --provider none)
python machine.py run --niche "Reservas para estudios de yoga" --country ES --language es `
  --queries "software reservas yoga" "agenda clases pilates" --subreddits yogateachers smallbusiness `
  --product "Agenda con cobro de bonos; cuña: migración hecha por nosotros en 48 h" `
  --ltv 600 --margin 0.7 --close-rate 0.2 --max-ads 25 --max-landings 8

# Solo con JSON ya capturados (offline, sin red)
python machine.py run --niche "Yoga fixture" --ads-json ../../../ad-spy-data/mi-captura/ads.json --radar-json fixtures/radar.json `
  --objections-json fixtures/objections.json --teardowns-json fixtures/teardowns.json --provider none

# Reanudar / re-ejecutar / acotar
python machine.py run --niche "Yoga fixture" --resume                    # salta etapas ya ok
python machine.py run --niche "Yoga fixture" --force --stages score,memo # re-ejecuta esas
python machine.py run --niche "Yoga fixture" --from-stage forge --product "..."

# Estado y ranking
python machine.py status --niche yoga-fixture
python machine.py status --all

# Cargar métricas del test y decidir (último experimento no cerrado, o --experiment N)
python machine.py evaluate --niche yoga-fixture --metrics-json metricas.json
```

Comandos por etapa (cada módulo es usable solo):

```powershell
python intel_db.py ingest --niche yoga-fixture --ads-json ads.json --radar-json radar.json   # ingesta
python intel_db.py summary --niche yoga-fixture
python relevance.py --niche yoga-fixture --provider none                  # relevancia (etapa 4)
python relevance.py --niche yoga-fixture --set "Estudio Ejemplo=irrelevant" --reason "cliente de otro software"
python relevance.py --niche yoga-fixture --list
python funnel_spy.py --niche yoga-fixture --max-landings 8 --provider none --render httpx    # landings
python niche_score.py --niche yoga-fixture            # score; --all para el ranking
python opportunity_memo.py --niche yoga-fixture --provider none --ltv 600 --margin 0.7
python offer_forge.py --niche yoga-fixture --product "..." --provider none --presale
python compliance_lint.py --niche yoga-fixture --file kit.json    # linter bloqueante (+ anti-copia)
python validation_scorecard.py plan --niche yoga-fixture
python validation_scorecard.py evaluate --experiment 1 --metrics-json metricas.json
python validation_scorecard.py evaluate --experiment 1 --metrics-json metricas.json --force   # reabre un CERRADO
```

Flags útiles de `run`: `--slug`, `--price-hint`, `--presale`, `--provider auto|none`, `--stages a,b` o `--from-stage X`, `--db`, `--reports-dir`, `--data-dir`, `--config`, `--funnel-delay` (pausa por dominio, default 2 s), `--funnel-render auto|httpx|playwright`. `--margin` acepta fracción 0–1 (`0.75`); un valor 1–100 (`75`) se normaliza con aviso.

## Qué escribe y dónde

| Salida | Ruta |
| :--- | :--- |
| Base central | `intel.db` en la raíz (o env `INTEL_DB` / `--db`); ignorada por Git |
| Estado del runner | `intel-data/<slug>/run_state.json` |
| Snapshots HTML de landings | `intel-data/<slug>/landings/` |
| Kit | `intel-data/<slug>/kit/{offers.json, concepts.json, quiz.config.json}` |
| Memo JSON | `intel-data/<slug>/memo.json` |
| Reportes (`reportes/`, solo local) | `maquina-<slug>.html` (índice), `funnel-<slug>.html`, `memo-<slug>.html`, `kit-<slug>.html`, `scorecard-<slug>.html`, `ranking-nichos.html` |

Salidas de los subprocess: `ad-spy-data/<slug>-<query>/ads.json` y `pain-radar-data/<slug>/radar.json`. Tablas de `intel.db`: `niches, competitors, ads, ad_teardowns, landings, landing_snapshots, observed_offers, change_events, pains, objections, niche_scores, offer_candidates, hooks, experiments, learnings`. Las columnas `relevance*` viven en `competitors`.

## Cómo leer el score
- **Heurística v0 sin calibrar.** No existe una fórmula publicada; los subcomponentes se guardan en `niche_scores.components_json` para recalibrar con datos propios.
- Seis componentes aditivos: `demand` 30, `scaling` 15, `headroom` 15, `pain` 15, `offer_gap` 15, `confidence` 10. **Componentes sin datos valen 0 y bajan `confidence`; nunca se imputan.**
- **Demanda ≠ saturación:** demanda = anunciantes únicos *persistentes* (≥ 60 días); saturación = concentración de anuncios activos en el top 3. Un nicho puede tener mucha demanda y poco `headroom`.
- Longevidad sola no prueba rentabilidad: se combina con variantes de copy, duplicados y cantidad de anunciantes persistentes.
- **Relevancia:** si el nicho fue clasificado, `demand` y el gate de persistentes cuentan los `relevant` y medio punto por cada `unknown`; `scaling`, `headroom` y `offer_gap` usan solo `relevant`. Un nicho sin clasificar puntúa igual pero queda con `relevance_filtered: false` y `confidence` vale 0.6× (la penalización crece con la fracción de `unknown`).
- `offer_gap` usa la dispersión de precio por moneda (CV, solo grupos de ≥ 2 precios). `destinations` (web propia, WhatsApp, redes, sin destino) es informativo: no puntúa.
- Veredicto: `ATACAR` (gates cumplidos y ≥ 65), `INVESTIGAR` (45–64, o gates sin cumplir por falta de datos), `DESCARTAR` (< 45 con anuncios ingestados **y** `best_case_total` < 45). `best_case_total` = total + máximos de los componentes sin datos (no se imputa: el total mostrado es el real). Si el total no llega pero el mejor caso sí (p. ej. `pain` nunca consultado), el veredicto es `INVESTIGAR` con `insufficient_data: true` y el motivo nombra qué falta y el comando que lo completa (dolor: `--subreddits`). `insufficient_data` indica que falta información: **no es un "no"**.
- `ATACAR` exige además `confidence ≥ min_confidence_ratio_attack` (0.5 = mitad del máximo). Si el total llega pero la confianza no, el veredicto es `INVESTIGAR` con `blocked_by_confidence: true` y el motivo dice qué falta (landings sin oferta, `data_quality`, historial de snapshots).
- **`data_quality` en `confidence`:** cuenta `ok` + `not_applicable` (anuncio que no alcanzó la UE: no hay reach que capturar, no es un defecto); solo `missing`/vacío penaliza. `components_json` expone `data_quality_usable` (nueva) y conserva `data_quality_ok` (estrictamente `ok`) para compatibilidad. Antes todo nicho de EE. UU./LATAM quedaba con confianza casi 0.

## Reglas de evidencia verificada
- Toda extracción de landing y toda oferta cita **texto literal** que el código verifica como substring del corpus (`intel_db.find_quote`). Lo que no aparece queda `not_found`.
- En `funnel_spy`, la evidencia del LLM debe tener ≥ 12 caracteres o ≥ 3 palabras, contener los tokens del valor y, para números, coincidir por igualdad. Si discrepa de JSON-LD manda JSON-LD y el campo queda `conflict`. Las landings saltadas o duplicadas no consumen el cupo de `--max-landings`; una pasada con IA sobre un snapshot hecho sin IA queda `reextracted`.
- En `offer_forge`, cada cita tiene al menos `min_quote_words` (4) tokens de contenido; las citas solapadas no suman. Si el nicho tiene dolores u objeciones, al menos una cita debe venir de ahí (`evidence_basis: "voz_cliente"`); si no, `"solo_anuncios"`.
- Una oferta con menos de `min_verified_quotes` (2) citas verificadas se rechaza por código (`rechazada_sin_evidencia`); el juez es una llamada aparte, con orden aleatorio y sin el razonamiento del generador.
- Una oferta solo es `ganadora` si tiene evidencia verificada y pasa el linter. Si no, queda `ganadora_sin_evidencia`: `forge` devuelve `ok=False`, el kit se marca **no publicable**, el runner deja la etapa `forge` en `blocked` y no planifica experimento.
- El `quiz.config.json` generado rechaza marcado HTML (`<`, `>`) y exige `ctaUrl` https; si hay errores no se escribe el archivo.
- Todo texto scrapeado (anuncios, landings, dolores) entra a los prompts dentro de `<datos_no_confiables>`, con regla explícita de que no son instrucciones.
- Nada se inventa: precio, garantía y urgencia solo existen si la página los muestra.

## Scorecard de validación (`validation_scorecard.py`)
- Criterios pre-registrados en `plan`; `evaluate` los compara con las métricas reales (Beta-Binomial). Con 0–2 conversiones el resultado es `SIN_EVIDENCIA`.
- Un experimento `CERRADO` no se reevalúa sin `--force` (queda `reopened_at`).
- Sin datos de video el gate de hook rate es `NO_APLICA` y la atención se decide por CTR.
- Datos inconsistentes (más reproducciones que impresiones) dejan el gate en `SIN_EVIDENCIA` con aviso.
- `metrics.margin_pct` es fracción 0–1, igual que en el resto del Build 08.
- **Tope de gasto ≠ muerte.** `MATAR` solo si un gate G1–G3 está en `FALLA` o se disparó un criterio de muerte. Al alcanzar el tope sin eso: con G1 y G2 en `PASA` y G3 `SIN_EVIDENCIA` por muestra (p. ej. 2 preventas, `min_presales`, pero G3 exige 3) el resultado es `SEGUIR_MIDIENDO` con `budget_exhausted: true` y un `next_action` con el tope alcanzado, la estimación puntual de CPA y LTV/CPA (no concluyente) y el pedido de ampliar el tope; si falta evidencia en G1/G2, `SEGUIR_MIDIENDO` + `budget_exhausted` con "el presupuesto no alcanzó para medir <gates>: rediseñar el test o archivar por decisión del operador". No se escribe learning ni se cierra el experimento.
- **Ampliar el tope sin romper el pre-registro:** `python validation_scorecard.py extend-budget --experiment N --new-cap 500 --reason "..."` (`extend_budget(conn, id, new_cap, reason)`): solo sube el tope, exige motivo, no toca los criterios de muerte y deja `budget_extensions` (fecha, anterior, nuevo, motivo) y `original_budget_cap_usd` en `posterior_json`. El criterio de preventas atado a `spend_usd` sigue evaluándose contra el tope **original**.

## Límites legales y de uso (sección 8 de la spec)
- Scraping **sin login**, con pausa entre requests y respeto de `robots.txt` en landings. Los términos de Meta prohíben la recolección automatizada sin permiso: riesgo asumido; la API oficial `ads_archive` no devuelve anuncios comerciales fuera de la UE.
- `funnel_spy` bloquea hosts internos (loopback, privados, link-local, reservados) y valida cada redirect. `funnel_allow_private_hosts` existe solo para tests.
- **No copiar** copy, assets ni testimonios de competidores: se analizan estructuras. `compliance_lint.py` bloquea copy con n-gramas compartidos con anuncios de competidores.
- Sin reseñas ni escasez falsas: `lint_text` aislado deja `urgency_unbased` en `warn` (no sabe si la escasez es real), pero `lint_kit` lo eleva a `block` (`urgency_false_in_kit`, "la oferta no declara base real de urgencia") cuando la oferta declara `urgency.type` vacío/`none` o sin `real_basis` (parámetro `urgency_basis`; el reintento de corrección de conceptos de `offer_forge` incluye esa violación). `competitor_brand` sigue en `warn`: la publicidad comparativa veraz es legítima. La preventa lleva fecha de entrega y reembolso explícitos.
- Copy sin atributos personales en segunda persona, sin resultados con plazo, sin "garantizado" / "100 %" (como promesa) / "sin riesgo". "Reembolso del 100 %" describe un término y está permitido.
- Ningún dato privado (socios, clientes piloto, tokens) en fixtures ni reportes.

## Modo sin IA
`--provider none` (o env `MACHINE_AI_PROVIDER=none`) se propaga a todas las etapas: relevancia solo por términos, extracción de landings solo con la capa determinística, memo determinista, oferta-plantilla + conceptos-plantilla + quiz-plantilla. Con IA (`auto`) se usa `claude` → API (`ai.py` reutiliza `templates/operator-command-center/ai_runtime.py`). Con `claude -p` la invocación lleva `--tools ""` y `--strict-mcp-config` con un system prompt mínimo: los prompts contienen texto scrapeado y el CLI no debe leer archivos locales ni usar conectores. `agy -p` no tiene ninguna bandera para desactivar herramientas, así que Build 08 no lo usa (todos sus prompts llevan texto de terceros): sin `claude` ni API key las etapas corren en modo determinístico. Para forzar `agy` bajo riesgo propio: `AI_RUNTIME_ALLOW_UNSAFE_AGY=1`. Modelos: `MACHINE_MODEL_FAST` (haiku), `MACHINE_MODEL_SMART` (sonnet) y `MACHINE_MODEL_JUDGE` para el juez de ofertas.

## Configuración
`scripts/machine.config.json` (umbrales de muestra, priors, pesos, límites de funnel, defaults de oferta). Claves de relevancia opcionales, con default en código: `relevance_batch` (25), `relevance_min_overlap` (2), `relevance_timeout_s` (120). `scripts/requirements.txt`: `httpx` y, opcional, `playwright` (render de landings con JavaScript).

## Tests
Diez archivos `test_*.py` (script plano con `assert`, sin red real ni CLIs de IA):
```powershell
cd skills/opportunity-machine/scripts
python test_intel_db.py; python test_ai.py; python test_relevance.py; python test_funnel_spy.py
python test_niche_score.py; python test_opportunity_memo.py; python test_compliance_lint.py
python test_offer_forge.py; python test_validation_scorecard.py; python test_machine.py
```

Limitaciones conocidas (detalle en `notas/decisiones-y-plan-maquina-2026-12-13.md`, sección 9): el score es heurística v0 sin calibrar; el linter de copy es léxico y no detecta paráfrasis; en la captura de landings con httpx la IP validada queda fijada para la conexión (protege contra DNS rebinding), y en la ruta Playwright Chromium no resuelve DNS ni conecta (`--host-resolver-rules=MAP * ~NOTFOUND`): todo http/https pasa por ese mismo cliente de IP fijada (`route` + `fulfill`, solo GET/HEAD, WebSockets bloqueados; los redirects se siguen dentro del handler, así que `page.url` conserva la URL original). WebRTC queda cubierto por los mismos flags (test: TURN/TCP a un puerto interno abre cero conexiones; STUN por UDP no se midió). No verificado: comportamiento con un proxy de entorno (`HTTP(S)_PROXY`).
Sin red real ni CLIs de IA: servidor `http.server` local, DB y carpetas temporales en `.tmp_test_*` (se limpian solas).
