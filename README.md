# Meta Ads & AI Mini-Solutions Lab

**Knowledge base y toolkit open-source** de investigación de mercado, inteligencia competitiva, productos MCP anti-copia y control operativo de pauta/embudos. Reúne playbooks, skills reutilizables para agentes de IA y 8 implementaciones listas para clonar, adaptar a cualquier vertical y extender.

> **Privacidad por diseño:** Todos los reportes HTML generados por las skills y scripts viven **únicamente en local** (`reportes/*.html` está en `.gitignore`) usando la hoja de estilos compartida [`reportes/theme.css`](reportes/theme.css). En GitHub solo se versiona el código, las skills, las plantillas y las capturas demo mockeadas de abajo.  
> **Para Agentes IA (Claude Code, Antigravity, Codex, Cursor):** Leé primero [`llms.txt`](llms.txt) y [`AGENTS.md`](AGENTS.md) para ver todos los entrypoints, esquemas SQLite, endpoints REST y comandos de test en menos de 30 segundos.

---

## Qué logra este repositorio (De Cero a Caja Real Medible)

1. **Detecta dolores con intención de pago antes de escribir código (Build 03):** mina hilos reales de Reddit (vía Arctic Shift API, rankeados por ratio *comentarios/upvotes*) y resuelve videos directos de YouTube (`watch?v=`) para entender el flujo exacto del rubro.
2. **Espía qué anuncios pagan cuentas hoy y desarma sus primeros 3 segundos (Builds 01 + 02):** captura anuncios activos de Meta Ad Library vía Playwright/GraphQL (días activos, variantes, landings, `.mp4` HD) y desarma los videos con FFmpeg + `faster-whisper` + **`claude` / `agy` CLI sin gastar API key**.
3. **Empaqueta automatizaciones sin que te las copien (Build 04):** plantilla FastAPI de **Servidor MCP Remoto** (licencias, cuotas, rate-limit y webhooks Stripe) + *Puente Tonto Local* para que tus prompts y lógica nunca salgan de tu servidor.
4. **Entrena a Meta solo con compradores calificados (Build 05):** Quiz interactivo con calculadora de ROI que dispara **Meta Conversions API (`QualifiedLead` con SHA-256)** únicamente si el lead supera el puntaje mínimo, reenviando automáticamente cada lead al CRM.
5. **Controla cada dólar y atribuye ventas reales por creativo en una sola pantalla (Builds 06 + 07):** combina las reglas matemáticas de **El Juez v2** (Hook Rate vs. Hold Rate + memoria persistente) con el **Operator Command Center** (embudo completo Meta → Quiz → CRM, ficha del *"porqué"* de cada anuncio, cementerio de descartados con P&L y ROAS de caja real).
6. **Valida un nicho antes de gastar un dólar (Build 08):** un solo runner reanudable (`machine.py`) encadena anuncios de competidores, landings y ofertas observadas con **citas verificadas por código**, un **score de oportunidad (heurística v0 sin calibrar)**, un memo de una página, ofertas + kit de campaña con **linter de compliance bloqueante** y un **scorecard con criterios de muerte pre-registrados** (`SIN_EVIDENCIA` es un resultado válido). Todo queda en `intel.db` y corre 100 % sin IA con `--provider none`.

---

## Demo Visual End-to-End (Datos Mockeados)

Todas las capturas siguientes fueron generadas levantando los servidores reales del repositorio con datos de demostración (`seed_demo.py` + `sample_ads.json`):

### 1. Pantalla Única del Comercial: KPIs, Mix 40/40/20 y Embudo Completo (Build 07)
Arriba a la derecha el tablero **auto-detecta `claude-cli` o `agy-cli`** para generar briefs comerciales usando tu suscripción local sin API key. Debajo muestra el gasto total (y qué % se quemó en descartados), Leads Calificados (CAPI), **Caja Real Cobrada ($)**, ROAS de caja, el mix presupuestario *Laboratorio / Scaling / Remarketing* y el embudo de 10 pasos filtrable por creativo.

![Operator Command Center — KPIs, Mix 40/40/20 y Embudo Completo](docs/screenshots/01-command-center-overview.png)

### 2. Creativos Activos + Ficha Desplegable del "Porqué" (Build 07)
Al hacer clic en cualquier anuncio se despliega su **hipótesis exacta (*por qué se creó*)**, el formato (`video_7s`, `demo_ui`, `ugc`, `static`, `carousel`), el hook `0–3s`, el competidor de referencia, la fatiga por frecuencia y los controles para **escalar** o **enviar al cementerio de descartados** dejando motivo y lección en bitácora.

![Operator Command Center — Tabla de Creativos y Ficha del Porqué](docs/screenshots/02-command-center-why-and-graveyard.png)

### 3. Cementerio de Descartados (P&L), Rendimiento por Formato/Ángulo y CRM (Build 07)
El comercial ve qué anuncios se apagaron (cuánto quemaron vs. cuánto facturaron y la lección aprendida), qué **formato** y qué **ángulo** convierten más barato, y el **CRM conectado por `ad_id` / `fbclid`**: al mover un lead a `GANADO` con su monto cobrado, la Caja Real y el ROAS del anuncio se recalculan al instante.

![Operator Command Center — Cementerio, Rendimiento por Tipo/Ángulo y Pipeline CRM](docs/screenshots/03-command-center-angles-and-crm.png)

### 4. Quiz Funnel + Calculadora ROI + Meta CAPI Selectivo (Build 05)
El usuario responde 4 preguntas rápidas, recibe el diagnóstico de horas/USD perdidos por mes y la oferta según su perfil. El servidor calcula el score, hashea email/teléfono con SHA-256, dispara `QualifiedLead` a Meta CAPI **solo si califica** y crea automáticamente el deal en el CRM del Build 07.

![Quiz Funnel + Calculadora ROI + Meta CAPI Selectivo](docs/screenshots/04-quiz-funnel-capi.png)

### 5. Auditoría Matutina Automática: El Juez v2 + Matriz 2×2 Hook/Hold (Build 06)
Cada mañana `judge.py` evalúa las campañas con reglas matemáticas estrictas (`ESCALAR`, `APAGAR`, `ITERAR_HOOK`, `ITERAR_CUERPO`, `REVISAR_LANDING`, `ESPERAR_DATOS`), separa problemas de apertura `0–3s` vs. cuerpo vs. landing en la matriz 2×2 y guarda los aprendizajes en `memory/judge-learnings.jsonl`.

![El Juez v2 — Parte Diario, Matriz 2x2 Hook/Hold y Memoria Persistente](docs/screenshots/05-el-juez-diario.png)

---

## Mapa Visual Funcional y de Arquitectura (Capacidades, Flujo y Upgrade Path)

Este mapa resume el funcionamiento completo del laboratorio en **4 capas conectadas**: las primeras 3 ya están implementadas y corren a **$0 en APIs externas** (usando tus suscripciones locales `claude` / `agy`), y la Capa 4 marca los puntos exactos donde enchufar APIs pagas cuando el volumen lo justifique.

![Mapa Visual Funcional y de Arquitectura del Laboratorio](docs/screenshots/06-mapa-funcional-arquitectura.png)

### Recorrido narrativo del pipeline (Cómo leer el mapa de arriba hacia abajo)

El sistema está diseñado como una **cadena de evidencia**: ninguna capa inventa suposiciones; cada una consume datos reales validados por la capa anterior y alimenta a la siguiente.

#### Capa 1 · Inteligencia de Mercado y Creativos (Descubrir dolor real y desarmar qué ya convierte)
Todo arranca evitando el error más caro en software y marketing: *construir algo que nadie está buscando o grabar anuncios desde cero sin saber qué frena el scroll*.

1. **Primero, encontrar dolores vivos con intención de pago (`Build 03 · radar.py`):** en vez de hacer lluvia de ideas, el radar aplica la técnica de los **4 Motores de Greg Isenberg** sobre Reddit (vía la API pública de archivo *Arctic Shift*, evitando bloqueos `403` sin OAuth). Su métrica clave es el **ratio de debate** (`comentarios / max(upvotes, 1)`): un hilo con 3 upvotes y 25 comentarios donde trabajadores preguntan *"¿hay algún script o plugin para dejar de hacer esto a mano?"* vale oro operativo. En paralelo, el script resuelve **videos directos de YouTube (`watch?v=`)** para observar desde afuera el software real que usa esa industria hoy, y genera enlaces de auditoría rápida a tiendas de plugins pagos, G2 y Upwork.
2. **Segundo, validar si alguien ya paga pauta por ese dolor (`Build 01 · spy_meta.py`):** con el nicho o problema detectado, el scraper abre Meta Ad Library con Playwright headless e intercepta directamente el tráfico GraphQL/SSR interno (limpiando variables dinámicas como `{{product.name}}`). Aquí aplica tres técnicas forenses:
   - **Filtro de longevidad:** un anuncio activo `<14 días` es solo una prueba; `30–89 días` es un ganador probable (`WINNER`); y **`90+ días` es un `CONTROL`** (nadie paga 3 meses seguidos un anuncio que pierde plata).
   - **Transparencia europea (UE / DSA):** cuando una marca pauta en España/UE, se desbloquea alcance estimado para inferir inversión aproximada por CPM.
   - **Arbitraje de mercados (USA/EN → ES/LATAM):** detectar qué ángulos ya están validados y escalando en inglés donde aún casi no hay competencia pautando en español.
3. **Tercero, diseccionar los primeros 3 segundos del video ganador (`Build 02 · teardown_video.py`):** recibe el `ads.json` del paso anterior, descarga los `.mp4` ganadores y ejecuta un desarme multimodal en tres pasos: **FFmpeg** extrae 3 keyframes críticos (`0.5s` apertura, `2.5s` cierre del gancho y cuerpo medio) más la pista de audio; **`faster-whisper` local con filtro VAD** transcribe el gancho hablado exacto de `0–3s` (evitando alucinaciones en videos solo-música); y finalmente el script **auto-detecta si tenés `claude` o `agy` CLI instalados** para que el agente lea visualmente esas 3 imágenes usando tu suscripción activa (**$0 en API key**), reconstruya la estructura persuasiva y genere **4 variaciones de hooks en español** listas para el *Lego System* (mezclar 10 hooks × varios cuerpos × CTAs).

#### Capa 2 · Producto Defendible y Embudo de Adquisición Selectiva
Una vez validado el dolor y diseñada la promesa, el sistema resuelve los dos cuellos de botella clásicos al salir a vender: *que te copien el producto el primer día* y *que Meta Ads te llene de leads curiosos que nunca compran*.

4. **Proteger el producto sin perder velocidad (`Build 04 · remote-mcp-starter`):** aplica la **Fórmula AutoCAD** (conectar la IA al software que el trabajador ya usa todos los días) combinada con el patrón anti-copia **Puente Tonto Local + Cerebro en la Nube**. Si vendés un prompt o script local suelto, un comprador lo reenvía en 5 minutos. En cambio, esta plantilla FastAPI aloja la lógica valiosa detrás de un **Servidor MCP Remoto** (JSON-RPC 2.0 Streamable HTTP) con SQLite para licencias `Bearer`, *rate-limiting* por minuto, cuotas mensuales y webhooks de **Stripe** que activan o revocan el acceso automáticamente. En la PC del cliente solo corre un ejecutor mínimo (`bridge.py`) sin lógica sensible.
5. **Entrenar al algoritmo solo con compradores calificados (`Build 05 · quiz-capi-starter`):** el tráfico frío que llega desde los anuncios construidos en Capa 1 no aterriza en una página genérica, sino en un **Quiz Funnel interactivo con calculadora de ROI** (Node 24 sin dependencias externas). El visitante responde 4–5 preguntas rápidas y ve cuánto tiempo/dinero pierde por mes. Por detrás aplica **Meta Conversions API (CAPI) Selectivo**: hashea email y teléfono en **SHA-256** con `event_id` deduplicado, pero **dispara el evento `QualifiedLead` a Meta únicamente si el puntaje supera el umbral comercial** (evitando optimizar campañas para curiosos baratos). En el mismo instante, reenvía automáticamente el lead, su `utm_content` (`ad_id`) y `fbclid` hacia la Capa 3 vía `POST /api/ingest/quiz-event`.

#### Capa 3 · Control Diario, Atribución Comercial y Caja Real
Esta capa elimina la ceguera típica entre el equipo de anuncios (que mira clics y CPL) y el comercial (que mira quién pagó la factura 15 días después).

6. **Auditar cada mañana sin sesgo emocional (`Build 06 · judge.py`):** consulta las métricas de campaña (desde JSON o en vivo solo-lectura contra Meta Marketing API v21.0, complementable con `mcp.facebook.com/ads`) y cruza dos marcos de decisión:
   - **Reglas matemáticas de apagado y escalado (Benjamín Cordero):** no tocar anuncios jóvenes (`ESPERAR_DATOS`), apagar sin dudar lo que supera el tope de gasto sin ventas o el CPA límite (`APAGAR`), y escalar solo ganadores consistentes (`ESCALAR`).
   - **Matriz 2×2 Hook Rate (`vistas 3s / impresiones`) vs. Hold Rate (`thruplays / vistas 3s`):** separa con bisturí por qué un video no vende: si tiene bajo Hook y alto Hold solo hay que regrabar los primeros 3 segundos (`ITERAR_HOOK`); si tiene alto Hook y bajo Hold se recorta el desarrollo (`ITERAR_CUERPO`); y si tiene ambos altos pero 0 ventas, el video funciona y el cuello de botella está en el Quiz o la oferta (`REVISAR_LANDING`). Cada decisión se guarda en memoria persistente (`memory/judge-learnings.jsonl`), puede pedir un resumen accionable con `--ai-brief` vía `claude`/`agy` CLI y sincroniza todo al tablero central con `--push-command-center`.
7. **Ver todo en una sola pantalla comercial (`Build 07 · operator-command-center`):** unifica sobre 5 tablas SQLite (`creatives`, `daily_metrics`, `funnel_events`, `deals`, `operator_log`) todo lo que entra desde Meta, el Quiz y el equipo de ventas. El operador ve:
   - El **Mix Presupuestario real** contra el estándar **40% Laboratorio / 40% Scaling / 20% Remarketing**.
   - El **Embudo completo de 10 pasos** (`Impresiones → Hook 3s → Clics → Q1 → Q3 → Email → QualifiedLead CAPI → Demo → Propuesta → Venta Cerrada`), filtrable por creativo individual para detectar dónde se fuga el tráfico.
   - La **Ficha del "Porqué"** de cada anuncio (su hipótesis original, formato, ángulo, gancho `0–3s`, competidor fuente y nivel de fatiga por frecuencia).
   - El **Cementerio de Descartados (*Graveyard*) con P&L real**: cuánto dinero quemó cada anuncio apagado, cuánto generó antes de morir y la lección exacta para que nadie repita el error dos meses después.
   - El **CRM atribuido por anuncio** donde mover un deal a `GANADO` con el monto cobrado recalcula al instante la **Caja Real** y el **ROAS de Caja** del creativo que lo trajo, más un botón de **Brief Comercial IA** que auto-detecta `claude` o `agy` CLI.

#### Capa 4 · Upgrade Path (Cómo enchufar APIs Pagas sin rehacer el sistema)
La franja punteada inferior del mapa muestra que las herramientas pagas no reemplazan el núcleo: se conectan como aceleradores modulares sobre los contratos ya existentes (`ads.json`, `teardowns.json`, `/api/ingest/*` y `PATCH /api/deals/{id}`) para formar 4 bucles compuestos cuando crece el volumen de pauta (detallados en el Roadmap Técnico al final).

### Política IA "Subscription-First" (Sin API keys obligatorias)
Todos los módulos que usan análisis IA (`Build 02`, `Build 06 --ai-brief` y `Build 07`) **auto-detectan primero si el usuario tiene `claude` (Claude Code) o `agy` (Antigravity CLI) instalados** en el `PATH` para invocar su suscripción activa sin gastar API keys externas. Solo recurren a `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` si no encuentran ningún CLI local.

---

## Inventario de Implementaciones y Comandos de Prueba

| Build | Ruta | Qué hace | Comando rápido de prueba / ejecución |
| :--- | :--- | :--- | :--- |
| **01 · Meta Ad Spy** | `skills/ad-spy/scripts/spy_meta.py` | Scraper Playwright/GraphQL con **`fingerprint` + `copy_fingerprint` (`copy_variant_count`)**, **snapshots SQLite** (`ad_snapshots`), `--fetch-eu-reach` y `data_quality` (`ok`/`missing`/`not_applicable`). | `cd skills/ad-spy/scripts; python test_ad_spy.py`<br>`python skills/ad-spy/scripts/spy_meta.py --query "Holded" --country ES --fetch-eu-reach` |
| **02 · Video Teardown v2** | `skills/ad-spy/scripts/teardown_video.py` | FFmpeg (keyframes + **cortes `scene`**) + **features de audio** (`rms_db`, `speech_ratio`, `wps`) + `faster-whisper` VAD + **OCR multimodal y JSON taxonómico** vía **`claude-cli` / `agy-cli`** (en `--provider none` corre sin OCR). | `python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider auto` |
| **02b · Objection Miner** | `skills/ad-spy/scripts/objection_miner.py` | Mina comentarios públicos (**permalinks públicos de Meta/FB/IG vía Playwright + GraphQL/DOM**, `--input-txt` manual, JSON local o Reddit Arctic Shift) y los agrupa en objeciones con citas literales, links sanitizados y ángulos 0–3s (`claude-cli`/`agy-cli`/heurístico). | `cd skills/ad-spy/scripts; python test_objection_miner.py`<br>`python skills/ad-spy/scripts/objection_miner.py --ad-url "https://www.facebook.com/..." --provider auto` |
| **03 · Pain Radar** | `skills/pain-hunter/scripts/radar.py` | Mina Reddit vía Arctic Shift API (ratio comentarios/upvotes) + resuelve videos directos YouTube (`watch?v=`) + links G2/Upwork. | `python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign --youtube "EasyCatalog InDesign"` |
| **04 · Remote MCP** | `templates/remote-mcp-starter/` | Plantilla anti-copia: FastAPI Streamable HTTP MCP + SQLite + cuotas + rate-limit + webhooks Stripe + Puente Tonto Local (`local_bridge/bridge.py`). | `cd templates/remote-mcp-starter; python test_server.py` |
| **05 · Quiz + CAPI v2** | `templates/quiz-capi-starter/` | Quiz Node 24 con **resultado parcial antes del email**, cookies first-party `_fbp`/`_fbc`, drop-off (`/api/quiz-step`), teléfono E.164 por país y CAPI selectivo con **`value = LTV × close_rate`**. | `cd templates/quiz-capi-starter; node test_quiz.mjs` |
| **06 · El Juez v2 (Bayes)** | `skills/meta-judge/scripts/judge.py` | Auditor diario con **Bayes Beta-Binomial (IC 90% + pérdida esperada)**, `n_min`, **`max_cpa` por oferta**, validador **`--claims-file`** (también en `--live`), Matriz 2×2 Hook/Hold, `--push-command-center` y `--ai-brief`. | `cd skills/meta-judge/scripts; python test_judge.py` |
| **07 · Command Center v2** | `templates/operator-command-center/` | **Pantalla única comercial:** Embudo Meta→Quiz→CRM, ficha del *porqué*, Cementerio (P&L), **CRUD visual de `offers` y `experiments`**, CRM idempotente que dispara **Meta CAPI `Purchase` offline** al ganar y Brief IA vía `claude`/`agy` CLI. | `cd templates/operator-command-center; python test_command_center.py`<br>`uvicorn app:app --reload --port 8070` |
| **08 · Opportunity Machine** | `skills/opportunity-machine/` | Runner reanudable de 9 etapas (`pain → spy → ingest → relevance → funnel → score → memo → forge → plan`) sobre `intel.db`: filtro de anunciantes ajenos al nicho, landings con evidencia verificada, score v0 (demanda ≠ saturación), memo, ofertas + `quiz.config.json`, linter de compliance y scorecard Beta-Binomial. `--provider none` = offline. | `cd skills/opportunity-machine/scripts; python test_machine.py` (+ 9 tests más, ver `SKILL.md`)<br>`python machine.py run --niche "Yoga reservas" --queries "software reservas yoga" --provider none` |

---

## Cómo correr la demo integrada en tu máquina (3 terminales)

```powershell
# Terminal 1 — Operator Command Center (UI comercial + SQLite demo + auto-detect claude/agy CLI)
cd templates/operator-command-center; uvicorn app:app --reload --port 8070
# Abrir http://127.0.0.1:8070

# Terminal 2 — Quiz Funnel conectado al Command Center (DRY_RUN=true por defecto)
$env:COMMAND_CENTER_URL = "http://127.0.0.1:8070"
cd templates/quiz-capi-starter; node server.mjs
# Abrir http://127.0.0.1:3456

# Terminal 3 — Sincronizar auditoría de El Juez hacia el Command Center + brief IA local
python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run --push-command-center http://127.0.0.1:8070 --ai-brief
```

### Runbook Build 08: de un nicho al scorecard (sin gastar en pauta)

```powershell
cd skills/opportunity-machine/scripts

# 1. Todo junto (red + Playwright para Meta; --provider none evita cualquier IA)
python machine.py run --niche "Reservas para estudios de yoga" --country ES `
  --queries "software reservas yoga" --subreddits yogateachers `
  --product "Agenda con cobro de bonos; cuña: migración hecha por nosotros" --ltv 600 --margin 0.7 --provider none

# 2. Leer: reportes/maquina-<slug>.html (veredicto, etapas, próximas acciones) y memo-<slug>.html
python machine.py status --niche reservas-para-estudios-de-yoga

# 3. Si Meta bloquea o falta una etapa: reanudar sin repetir lo que ya salió bien
python machine.py run --niche "Reservas para estudios de yoga" --resume --ads-json ../../../ad-spy-data/mi-captura/ads.json

# 4. Tras el test de USD 100-300: cargar métricas y obtener la decisión pre-registrada
python machine.py evaluate --niche reservas-para-estudios-de-yoga --metrics-json metricas.json
```

El score es una heurística v0 sin calibrar: sirve para ordenar nichos y ver qué falta, no para predecir ventas. Detalles, límites legales y tablas en [`skills/opportunity-machine/SKILL.md`](skills/opportunity-machine/SKILL.md).

---

## Estructura del Repositorio

- `llms.txt` — Índice ultra-compacto para agentes IA (contratos, puertos, esquemas SQLite y comandos).
- `skills/` — Skills reutilizables ([ver guía](skills/README.md)): `youtube-transcribe`, `pain-hunter`, `ad-spy`, `meta-judge`, `opportunity-machine`.
- `templates/` — Plantillas desplegables: `remote-mcp-starter/`, `quiz-capi-starter/`, `operator-command-center/`.
- `reportes/theme.css` — Hoja de estilos Monograph compartida (los `reportes/*.html` se generan **solo en local**, ignorados en `.gitignore`).
- `docs/screenshots/` — Capturas sanitizadas de la demo y del mapa funcional para documentación.
- `notas/` y `transcripts/` — Base de conocimiento interna para agentes.
- `CLAUDE.md` / `AGENTS.md` — Reglas operativas obligatorias para cualquier agente que trabaje en este repo.

---

## Next Steps de Desarrollo (Roadmap Técnico del Repositorio)

> **Estado actual:** Los 8 Builds base están completos y funcionan a **$0 en APIs externas** priorizando suscripciones locales (`claude` / `agy` CLI) + Playwright + Arctic Shift + SQLite. Las siguientes iteraciones son mejoras técnicas abiertas para extender la plataforma y combinar integraciones pagas/freemium de forma modular.

### 1. Integraciones Técnicas Planificadas (APIs & Conectores Modulares)

| Prioridad | Módulo / Integración | En qué Build se enchufa | Alcance de desarrollo |
| :--- | :--- | :--- | :--- |
| **P1** | **PostHog Analytics + Session Replays** | Build 05 (`quiz-capi-starter`) | Sumar snippet opcional vía `POSTHOG_API_KEY` sobre el tracking por pregunta ya implementado en `/api/quiz-step`. |
| **P1** | **Docker Compose Unificado** | Raíz (`docker-compose.yml`) | Levantar Builds 04 (`:8000`), 05 (`:3456`) y 07 (`:8070`) con un solo comando, volúmenes persistentes SQLite y `.env` compartido. |
| **P1** | **Incrementalidad / Geo-Holdout Helper** | Build 06 + Build 07 | Módulo de diseño y análisis de holdout / switchback (10% sin pauta o 2 semanas on/off por geo) para separar incrementalidad real de cosecha. |
| **P2** | **Conector Batch en la Nube (`--source apify`)** | Build 01 (`spy_meta.py`) | Sumar flag opcional `--source apify` (Apify Meta Ad Library Actor) para correr 20–50 búsquedas en paralelo sin bloqueos de IP local manteniendo el mismo esquema `ads.json`. |
| **P2** | **Generador de Variantes Creativas (*Lego System*)** | Post-Build 02 (`teardowns.json`) | Script puente que tome `remix_hooks_es` de `teardowns.json` y genere borradores de locución/estáticos vía APIs opcionales (`ElevenLabs`, `Higgsfield`, `HeyGen`) registrando la hipótesis automáticamente en Build 07. |
| **P2** | **Notificaciones y Seguimiento Automático** | Build 05 + Build 07 | Webhooks opcionales hacia `Resend`, `WhatsApp Cloud API` o `Cal.com` al registrar un `QualifiedLead` en el Command Center. |
| **P2** | **Server-Side GTM / Stape.io Adapter** | Build 05 (`quiz-capi-starter`) | Soporte para enviar eventos CAPI vía endpoint custom first-party (`STAPE_ENDPOINT`) para elevar el *Event Match Quality* (EMQ). |
| **P3** | **Cron / GitHub Actions + Exportador Estático** | Build 06 + Build 07 | Plantilla de workflow programado para correr `judge.py --live --push-command-center` cada mañana y comando `export_snapshot.py` para generar un HTML autocontenido del tablero. |

### 2. Arquitectura de Sinergias (Cómo se combinan estas mejoras entre sí)
- **Pipeline Creativo Automatizado:** `Apify (batch)` → `Build 02 (claude/agy CLI desarma 0–3s)` → `Generador de variantes (ElevenLabs / Higgsfield)` → alta automática con hipótesis en `Build 07`.
- **Optimización de Conversión:** `PostHog (drop-off por pregunta)` + `Stape sGTM (EMQ CAPI)` → iteración de `quiz.config.json` con datos reales de abandono.
- **Bucle Cerrado de Atribución:** `Build 05 (QualifiedLead)` → `Build 07 (CRM + notificación Resend/WhatsApp)` → `Deal GANADO` → `Meta Offline Conversions (Purchase con fbclid)` → `Build 06 (El Juez v2)` ajusta recomendaciones sobre caja real.
