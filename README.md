# Meta Ads & AI Mini-Solutions Lab

Repositorio operativo de investigación, inteligencia competitiva, plantillas anti-copia y tablero comercial para descubrir dolores reales en industrias tradicionales, construir mini-soluciones defendibles con Claude/MCP y operarlas con Meta Ads + Quiz CAPI + CRM.

> **Lectura humana (visual):** Abrí [`reportes/index.html`](reportes/index.html) en tu navegador (estética Stripe Press / FT Monograph).  
> **Lectura rápida para Agentes IA (Claude Code, Antigravity, Codex, Cursor):** Leé primero [`llms.txt`](llms.txt) y [`AGENTS.md`](AGENTS.md) para ver todos los entrypoints, contratos y comandos de verificación en menos de 30 segundos.

---

## Arquitectura End-to-End (Los 7 Builds)

```text
[03 Pain Radar] ──▶ [01 Meta Ad Spy] ──▶ [02 Video Teardown (claude/agy CLI)]
                                                     │
                                                     ▼
[04 Remote MCP Starter] ◀──── Producto Anti-Copia (Cerebro Remoto + Puente Local)
                                                     │
                                                     ▼
[05 Quiz + CAPI Selectivo] ──(POST /api/ingest/quiz-event)──┐
                                                             ▼
[06 El Juez v2 (Meta API)] ──(POST /api/ingest/judge-metrics)─▶ [07 Operator Command Center :8070]
                                                                (Embudo + Porqué + Descartados + CRM Caja)
```

### Política IA "Subscription-First" (Sin API keys obligatorias)
Todos los módulos que usan análisis IA (`Build 02`, `Build 06 --ai-brief` y `Build 07`) **auto-detectan primero si el usuario tiene `claude` (Claude Code) o `agy` (Antigravity CLI) instalados** en el `PATH` para invocar su suscripción activa sin gastar API keys externas. Solo recurren a `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` si no encuentran ningún CLI local.

---

## Inventario de Implementaciones y Comandos de Prueba

| Build | Ruta | Qué hace | Comando rápido de prueba / ejecución |
| :--- | :--- | :--- | :--- |
| **01 · Meta Ad Spy** | `skills/ad-spy/scripts/spy_meta.py` | Scraper Playwright con intercepción GraphQL/SSR de Meta Ad Library (textos, CTA, landings, `.mp4`, longevidad, HTML Monograph). | `python skills/ad-spy/scripts/spy_meta.py --query "Holded" --country ES --max-ads 15` |
| **02 · Video Teardown** | `skills/ad-spy/scripts/teardown_video.py` | FFmpeg (3 keyframes + WAV) + `faster-whisper` VAD + análisis multimodal vía **`claude-cli` / `agy-cli`** (sin API key) o Gemini/Anthropic. | `python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider auto` |
| **03 · Pain Radar** | `skills/pain-hunter/scripts/radar.py` | Mina Reddit vía Arctic Shift API (ratio comentarios/upvotes) + resuelve videos directos YouTube (`watch?v=`) + links G2/Upwork. | `python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign --youtube "EasyCatalog InDesign"` |
| **04 · Remote MCP** | `templates/remote-mcp-starter/` | Plantilla anti-copia: FastAPI Streamable HTTP MCP + SQLite + cuotas + rate-limit + webhooks Stripe + Puente Tonto Local (`local_bridge/bridge.py`). | `cd templates/remote-mcp-starter; python test_server.py` |
| **05 · Quiz + CAPI** | `templates/quiz-capi-starter/` | Quiz interactivo zero-deps en Node 24 + ROI + Meta CAPI selectivo SHA-256 (`QualifiedLead`) + forward opcional a Build 07 (`COMMAND_CENTER_URL`). | `cd templates/quiz-capi-starter; node test_quiz.mjs` |
| **06 · El Juez v2** | `skills/meta-judge/scripts/judge.py` | Auditor diario Meta Ads (offline o Graph API v21.0) con reglas de apagado/escalado, Matriz 2×2 Hook/Hold, memoria JSONL, `--push-command-center` y `--ai-brief`. | `python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run` |
| **07 · Command Center** | `templates/operator-command-center/` | **Pantalla única para el operador comercial/marketing:** Embudo Meta→Quiz→CRM, ficha creativa del *porqué*, Cementerio de descartados (P&L), Mix 40/40/20, CRM editable con ROAS de caja real y Brief IA por `claude`/`agy` CLI. | `cd templates/operator-command-center; python test_command_center.py`<br>`uvicorn app:app --reload --port 8070` |

---

## Estructura del Repositorio

- `llms.txt` — Índice ultra-compacto orientado a agentes IA (contratos, puertos, esquemas SQLite y comandos).
- `reportes/` — **Entregables visuales en HTML (estética Monograph `theme.css`)**:
  - [`index.html`](reportes/index.html) — Hub visual interactivo con todo el conocimiento del laboratorio.
  - [`deep-dive-3-industrias.html`](reportes/deep-dive-3-industrias.html) — Dossier 01: InDesign/Illustrator, Contabilidad/Excel y AutoCAD/Revit.
  - [`deep-dive-agro.html`](reportes/deep-dive-agro.html) — Dossier 02: Agro & Agricultura de Precisión (QGIS, Ag Leader SMS, VRA).
  - [`economia-pricing-y-proyecciones.html`](reportes/economia-pricing-y-proyecciones.html) — Dossier 03: Pricing MCP, costos API/infra, SOM y simulador 12 meses.
  - [`ad-spy-4-industrias.html`](reportes/ad-spy-4-industrias.html) — Dossier 04: Espionaje en 4 industrias, fórmulas UE/DSA y arbitraje USA → LATAM.
  - [`playbooks-y-arquitectura-tecnica.html`](reportes/playbooks-y-arquitectura-tecnica.html) — Dossier 05: Playbooks 2025–2026, Matriz Hook/Hold y repos open-source.
  - [`guia-builds-tecnicos.html`](reportes/guia-builds-tecnicos.html) — Dossier 06: Manual operativo de los builds técnicos y comandos de prueba.
  - [`arquitectura-plan-y-observabilidad.html`](reportes/arquitectura-plan-y-observabilidad.html) — Dossier 07: Plan maestro, APIs pagas vs. gratis y observabilidad comercial.
- `skills/` — **Skills reutilizables** para agentes ([ver guía](skills/README.md)): `youtube-transcribe`, `pain-hunter`, `ad-spy`, `meta-judge`.
- `templates/` — **Plantillas desplegables**: `remote-mcp-starter/`, `quiz-capi-starter/`, `operator-command-center/`.
- `notas/` — Base de conocimiento en Markdown (exclusiva para lectura de agentes).
- `transcripts/` — Transcripciones estructuradas de videos de referencia.
- `CLAUDE.md` / `AGENTS.md` — Reglas operativas obligatorias para cualquier agente que trabaje en este repo.

---

## Cómo levantar el flujo integrado local (Quiz + Juez + Command Center)

```powershell
# Terminal 1 — Operator Command Center (UI comercial + SQLite + detección claude/agy CLI)
cd templates/operator-command-center; uvicorn app:app --reload --port 8070
# Abrir http://127.0.0.1:8070

# Terminal 2 — Quiz Funnel conectado al Command Center (DRY_RUN=true por defecto)
$env:COMMAND_CENTER_URL = "http://127.0.0.1:8070"
cd templates/quiz-capi-starter; node server.mjs
# Abrir http://127.0.0.1:3456

# Terminal 3 — Sincronizar auditoría de El Juez hacia el Command Center
python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run --push-command-center http://127.0.0.1:8070
```
