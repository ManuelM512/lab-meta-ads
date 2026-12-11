# Meta Ads & AI Mini-Solutions Lab

Repositorio de investigación, reportes visuales, transcripciones y skills para descubrir dolores reales en industrias tradicionales, construir mini-soluciones defendibles con Claude y escalarlas con Meta Ads.

> **👉 Para leer todo con formato visual, abrí [`reportes/index.html`](reportes/index.html) en tu navegador.**

## Estructura del proyecto

- `reportes/` — **Entregables visuales en HTML (estética Monograph `theme.css`)**:
  - [`index.html`](reportes/index.html) — Hub visual interactivo con todo el conocimiento del proyecto.
  - [`deep-dive-3-industrias.html`](reportes/deep-dive-3-industrias.html) — Dossier 01: InDesign/Illustrator, Contabilidad/Excel y AutoCAD/Revit (citas, precios y videos directos).
  - [`deep-dive-agro.html`](reportes/deep-dive-agro.html) — Dossier 02: Agro & Agricultura de Precisión (QGIS, Ag Leader SMS, PDFs de suelo → prescripciones VRA, contexto UY/AR).
  - [`economia-pricing-y-proyecciones.html`](reportes/economia-pricing-y-proyecciones.html) — Dossier 03: Pricing MCP, costos API/infra, SOM por vertical y simulador interactivo a 12 meses.
  - [`ad-spy-4-industrias.html`](reportes/ad-spy-4-industrias.html) — Dossier 04: Espionaje de anuncios en las 4 industrias, fórmulas UE/DSA, calculadora de gasto estimado y arbitraje USA/EN → ES/LATAM.
  - [`playbooks-y-arquitectura-tecnica.html`](reportes/playbooks-y-arquitectura-tecnica.html) — Dossier 05: Playbooks reales 2025–2026 (video teardown multimodal, Hook/Hold Rate, 4 motores de Greg Isenberg, repos MCP open-source) y 6 implementaciones técnicas priorizadas.
  - [`guia-builds-tecnicos.html`](reportes/guia-builds-tecnicos.html) — Dossier 06: Guía operativa de los 6 builds técnicos construidos (qué hace cada uno, en qué playbook está basado y comandos de prueba).
  - [`arquitectura-plan-y-observabilidad.html`](reportes/arquitectura-plan-y-observabilidad.html) — Dossier 07: Plan maestro de técnicas/APIs, comparativa honesta Gratis vs. Pagas, auditoría de los 7 puntos ciegos para un operador comercial/marketing y diseño del Build 07.
- `skills/` — **Skills reutilizables** para Claude Code / Antigravity ([ver guía](skills/README.md)):
  - [`youtube-transcribe`](skills/youtube-transcribe/SKILL.md) — Transcribir videos de YouTube y extraer capturas.
  - [`pain-hunter`](skills/pain-hunter/SKILL.md) — Protocolo de 6 pasos (v3) + CLI `scripts/radar.py` para detectar y comprobar dolores vivos en cualquier industria.
  - [`ad-spy`](skills/ad-spy/SKILL.md) — Protocolo de 2 capas (v2) + `scripts/spy_meta.py` y `scripts/teardown_video.py` para espionaje y desarme de video ads.
  - [`meta-judge`](skills/meta-judge/SKILL.md) — El Juez v2 (`scripts/judge.py`): auditoría diaria CPA + Matriz 2×2 Hook/Hold + memoria JSONL.
- `templates/` — **Plantillas listas para producción**:
  - [`remote-mcp-starter/`](templates/remote-mcp-starter/README.md) — Servidor MCP remoto anti-copia (FastAPI + SQLite + cuotas + webhooks Stripe + puente local tonto).
  - [`quiz-capi-starter/`](templates/quiz-capi-starter/README.md) — Quiz Funnel interactivo en Node 24 + envío selectivo de eventos Meta CAPI SHA-256.
- `notas/` — Base de conocimiento en Markdown para los agentes.
- `transcripts/` — Transcripciones completas de videos de referencia.
- `CLAUDE.md` / `AGENTS.md` — Reglas del repo (incluye la regla de producir siempre salidas visuales en HTML para humanos con `reportes/theme.css`).

## Roadmap Técnico (6 / 6 Builds Completados — ver manual en Dossier 06)

- [x] **Build 01 — Meta Ad Library Scraper + Archiver (`skills/ad-spy/scripts/spy_meta.py`):** scraper real en Python + Playwright con intercepción GraphQL/SSR que baja anuncios activos (`--min-days`), variaciones, landings, URLs `.mp4`, previews locales y genera galería Monograph HTML (`reportes/spy-<slug>.html`) + JSON.
- [x] **Build 02 — Video Ad Teardown Pipeline (`skills/ad-spy/scripts/teardown_video.py`):** `ffmpeg` (3 keyframes + audio) + `faster-whisper` con VAD + **invocación CLI local sin API key (`--provider claude-cli` / `--provider agy-cli` usando suscripción activa)** o Gemini/Anthropic API opcional para desarmar hooks (0–3s visual/audio), ángulos y CTAs en JSON + HTML Monograph (`reportes/teardown-<slug>.html`).
- [x] **Build 03 — Pain Radar CLI (`skills/pain-hunter/scripts/radar.py`):** mina hilos de Reddit vía Arctic Shift API rankeados por ratio bajo-upvote/alto-comentario, resuelve URLs directas verificadas de YouTube (`watch?v=`) y genera links de auditoría + HTML Monograph (`reportes/radar-<slug>.html`).
- [x] **Build 04 — Remote MCP Server Template (`templates/remote-mcp-starter/`):** plantilla anti-copia (**Puente Tonto Local + Cerebro MCP Remoto** en FastAPI + SQLite + rate-limit + cuotas + webhooks Stripe + Docker + suite `test_server.py`).
- [x] **Build 05 — Motor de Quiz Funnels & Calculadoras + CAPI (`templates/quiz-capi-starter/`):** servidor zero-dependency en Node 24 + UI Monograph + Meta Conversions API selectivo con SHA-256 y `event_id` (`DRY_RUN=true` por defecto + suite `test_quiz.mjs`).
- [x] **Build 06 — El Juez v2 (`skills/meta-judge/scripts/judge.py` + `SKILL.md`):** auditoría diaria offline/Graph API v21.0 con reglas de apagado/escalado, Matriz 2×2 Hook Rate vs. Hold Rate, memoria persistente `memory/judge-learnings.jsonl` y parte matutino en `reportes/juez-diario-YYYY-MM-DD.html`.
