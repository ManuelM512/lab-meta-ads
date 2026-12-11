# Meta Ads & AI Mini-Solutions Lab

**Knowledge base y toolkit open-source** de investigación de mercado, inteligencia competitiva, productos MCP anti-copia y control operativo de pauta/embudos. Reúne playbooks, skills reutilizables para agentes de IA y 7 implementaciones listas para clonar, adaptar a cualquier vertical y extender.

> **Privacidad por diseño:** Todos los reportes HTML generados por las skills y scripts viven **únicamente en local** (`reportes/*.html` está en `.gitignore`) usando la hoja de estilos compartida [`reportes/theme.css`](reportes/theme.css). En GitHub solo se versiona el código, las skills, las plantillas y las capturas demo mockeadas de abajo.  
> **Para Agentes IA (Claude Code, Antigravity, Codex, Cursor):** Leé primero [`llms.txt`](llms.txt) y [`AGENTS.md`](AGENTS.md) para ver todos los entrypoints, esquemas SQLite, endpoints REST y comandos de test en menos de 30 segundos.

---

## Qué logra este repositorio (De Cero a Caja Real Medible)

1. **Detecta dolores con intención de pago antes de escribir código (Build 03):** mina hilos reales de Reddit (vía Arctic Shift API, rankeados por ratio *comentarios/upvotes*) y resuelve videos directos de YouTube (`watch?v=`) para entender el flujo exacto del rubro.
2. **Espía qué anuncios pagan cuentas hoy y desarma sus primeros 3 segundos (Builds 01 + 02):** captura anuncios activos de Meta Ad Library vía Playwright/GraphQL (días activos, variantes, landings, `.mp4` HD) y desarma los videos con FFmpeg + `faster-whisper` + **`claude` / `agy` CLI sin gastar API key**.
3. **Empaqueta automatizaciones sin que te las copien (Build 04):** plantilla FastAPI de **Servidor MCP Remoto** (licencias, cuotas, rate-limit y webhooks Stripe) + *Puente Tonto Local* para que tus prompts y lógica nunca salgan de tu servidor.
4. **Entrena a Meta solo con compradores calificados (Build 05):** Quiz interactivo con calculadora de ROI que dispara **Meta Conversions API (`QualifiedLead` con SHA-256)** únicamente si el lead supera el puntaje mínimo, reenviando automáticamente cada lead al CRM.
5. **Controla cada dólar y atribuye ventas reales por creativo en una sola pantalla (Builds 06 + 07):** combina las reglas matemáticas de **El Juez v2** (Hook Rate vs. Hold Rate + memoria persistente) con el **Operator Command Center** (embudo completo Meta → Quiz → CRM, ficha del *"porqué"* de cada anuncio, cementerio de descartados con P&L y ROAS de caja real).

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

Este mapa muestra cómo interactúan los **7 Builds** en 3 capas operativas (hoy $0 en APIs externas usando tus suscripciones locales `claude` / `agy`) y exactamente dónde enchufar la **Capa 4 de APIs Pagas a futuro** cuando escale el volumen:

![Mapa Visual Funcional y de Arquitectura del Laboratorio](docs/screenshots/06-mapa-funcional-arquitectura.png)

### Política IA "Subscription-First" (Sin API keys obligatorias)
Todos los módulos que usan análisis IA (`Build 02`, `Build 06 --ai-brief` y `Build 07`) **auto-detectan primero si el usuario tiene `claude` (Claude Code) o `agy` (Antigravity CLI) instalados** en el `PATH` para invocar su suscripción activa sin gastar API keys externas. Solo recurren a `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` si no encuentran ningún CLI local.

---

## Inventario de Implementaciones y Comandos de Prueba

| Build | Ruta | Qué hace | Comando rápido de prueba / ejecución |
| :--- | :--- | :--- | :--- |
| **01 · Meta Ad Spy** | `skills/ad-spy/scripts/spy_meta.py` | Scraper Playwright con intercepción GraphQL/SSR de Meta Ad Library (textos, CTA, landings, `.mp4`, longevidad, HTML Monograph local). | `python skills/ad-spy/scripts/spy_meta.py --query "Holded" --country ES --max-ads 15` |
| **02 · Video Teardown** | `skills/ad-spy/scripts/teardown_video.py` | FFmpeg (3 keyframes + WAV) + `faster-whisper` VAD + análisis multimodal vía **`claude-cli` / `agy-cli`** (sin API key) o Gemini/Anthropic. | `python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider auto` |
| **03 · Pain Radar** | `skills/pain-hunter/scripts/radar.py` | Mina Reddit vía Arctic Shift API (ratio comentarios/upvotes) + resuelve videos directos YouTube (`watch?v=`) + links G2/Upwork. | `python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign --youtube "EasyCatalog InDesign"` |
| **04 · Remote MCP** | `templates/remote-mcp-starter/` | Plantilla anti-copia: FastAPI Streamable HTTP MCP + SQLite + cuotas + rate-limit + webhooks Stripe + Puente Tonto Local (`local_bridge/bridge.py`). | `cd templates/remote-mcp-starter; python test_server.py` |
| **05 · Quiz + CAPI** | `templates/quiz-capi-starter/` | Quiz interactivo zero-deps en Node 24 + ROI + Meta CAPI selectivo SHA-256 (`QualifiedLead`) + forward opcional a Build 07 (`COMMAND_CENTER_URL`). | `cd templates/quiz-capi-starter; node test_quiz.mjs` |
| **06 · El Juez v2** | `skills/meta-judge/scripts/judge.py` | Auditor diario Meta Ads (offline o Graph API v21.0) con reglas de apagado/escalado, Matriz 2×2 Hook/Hold, memoria JSONL, `--push-command-center` y `--ai-brief`. | `python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run --ai-brief` |
| **07 · Command Center** | `templates/operator-command-center/` | **Pantalla única comercial/marketing:** Embudo Meta→Quiz→CRM, ficha del *porqué*, Cementerio de descartados (P&L), Mix 40/40/20, CRM editable con ROAS de caja real y Brief IA por `claude`/`agy` CLI. | `cd templates/operator-command-center; python test_command_center.py`<br>`uvicorn app:app --reload --port 8070` |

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

---

## Estructura del Repositorio

- `llms.txt` — Índice ultra-compacto para agentes IA (contratos, puertos, esquemas SQLite y comandos).
- `skills/` — Skills reutilizables ([ver guía](skills/README.md)): `youtube-transcribe`, `pain-hunter`, `ad-spy`, `meta-judge`.
- `templates/` — Plantillas desplegables: `remote-mcp-starter/`, `quiz-capi-starter/`, `operator-command-center/`.
- `reportes/theme.css` — Hoja de estilos Monograph compartida (los `reportes/*.html` se generan **solo en local**, ignorados en `.gitignore`).
- `docs/screenshots/` — Capturas sanitizadas de la demo y del mapa funcional para documentación.
- `notas/` y `transcripts/` — Base de conocimiento interna para agentes.
- `CLAUDE.md` / `AGENTS.md` — Reglas operativas obligatorias para cualquier agente que trabaje en este repo.

---

## Next Steps de Desarrollo (Roadmap Técnico del Repositorio)

> **Estado actual:** Los 7 Builds base están completos y funcionan a **$0 en APIs externas** priorizando suscripciones locales (`claude` / `agy` CLI) + Playwright + Arctic Shift + SQLite. Las siguientes iteraciones son mejoras técnicas abiertas para extender la plataforma y combinar integraciones pagas/freemium de forma modular.

### 1. Integraciones Técnicas Planificadas (APIs & Conectores Modulares)

| Prioridad | Módulo / Integración | En qué Build se enchufa | Alcance de desarrollo |
| :--- | :--- | :--- | :--- |
| **P1** | **PostHog Analytics + Drop-off Tracking** | Build 05 (`quiz-capi-starter`) | Agregar emisión opcional de eventos por pregunta (`q1..q5`) vía `POSTHOG_API_KEY` + envío al endpoint `/api/ingest/quiz-event` del Build 07. |
| **P1** | **Meta Offline Conversions Webhook** | Build 07 (`PATCH /api/deals/{id}`) | Cuando un deal pase a estado `GANADO`, disparar opcionalmente un evento server-side `Purchase` a Meta CAPI con `fbclid` y monto cobrado (controlado por `DRY_RUN`). |
| **P1** | **Docker Compose Unificado** | Raíz (`docker-compose.yml`) | Levantar Builds 04 (`:8000`), 05 (`:3456`) y 07 (`:8070`) con un solo comando, volúmenes persistentes SQLite y `.env` compartido. |
| **P2** | **Conector Batch en la Nube (`--source apify`)** | Build 01 (`spy_meta.py`) | Sumar flag opcional `--source apify` (Apify Meta Ad Library Actor) para correr 20–50 búsquedas en paralelo sin bloqueos de IP local manteniendo el mismo esquema `ads.json`. |
| **P2** | **Generador de Variantes Creativas (*Lego System*)** | Post-Build 02 (`teardowns.json`) | Script puente que tome `remix_hooks_es` de `teardowns.json` y genere borradores de locución/estáticos vía APIs opcionales (`ElevenLabs`, `Higgsfield`, `HeyGen`) registrando la hipótesis automáticamente en Build 07. |
| **P2** | **Notificaciones y Seguimiento Automático** | Build 05 + Build 07 | Webhooks opcionales hacia `Resend`, `WhatsApp Cloud API` o `Cal.com` al registrar un `QualifiedLead` en el Command Center. |
| **P2** | **Server-Side GTM / Stape.io Adapter** | Build 05 (`quiz-capi-starter`) | Soporte para enviar eventos CAPI vía endpoint custom first-party (`STAPE_ENDPOINT`) para elevar el *Event Match Quality* (EMQ). |
| **P3** | **Cron / GitHub Actions + Exportador Estático** | Build 06 + Build 07 | Plantilla de workflow programado para correr `judge.py --live --push-command-center` cada mañana y comando `export_snapshot.py` para generar un HTML autocontenido del tablero. |

### 2. Arquitectura de Sinergias (Cómo se combinan estas mejoras entre sí)
- **Pipeline Creativo Automatizado:** `Apify (batch)` → `Build 02 (claude/agy CLI desarma 0–3s)` → `Generador de variantes (ElevenLabs / Higgsfield)` → alta automática con hipótesis en `Build 07`.
- **Optimización de Conversión:** `PostHog (drop-off por pregunta)` + `Stape sGTM (EMQ CAPI)` → iteración de `quiz.config.json` con datos reales de abandono.
- **Bucle Cerrado de Atribución:** `Build 05 (QualifiedLead)` → `Build 07 (CRM + notificación Resend/WhatsApp)` → `Deal GANADO` → `Meta Offline Conversions (Purchase con fbclid)` → `Build 06 (El Juez v2)` ajusta recomendaciones sobre caja real.
