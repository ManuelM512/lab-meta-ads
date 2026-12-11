# Guía de Builds Técnicos (Base interna para agentes)

> Versión visual para lectura humana: `reportes/guia-builds-tecnicos.html` (Dossier 06).

## Inventario completo (Builds 01–06)

1. **Build 01 — Meta Ad Library Scraper (`skills/ad-spy/scripts/spy_meta.py`)**
   - Base: Dossier 04 (fórmulas DSA UE + longevidad) y Dossier 05 (captura GraphQL sin SaaS pago).
   - Prueba: `python skills/ad-spy/scripts/spy_meta.py --query "Holded" --country ES --max-ads 15`
   - Salida: `ad-spy-data/<slug>/ads.json` + `reportes/spy-<slug>.html`.

2. **Build 02 — Video Ad Teardown Pipeline (`skills/ad-spy/scripts/teardown_video.py`)**
   - Base: Dossier 05 (Pipeline multimodal Playwright/Apify → FFmpeg 3 keyframes → Whisper VAD → Gemini/Claude Vision).
   - Prueba offline: `python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider none --whisper-model tiny`
   - Prueba multimodal: setear `GEMINI_API_KEY` o `ANTHROPIC_API_KEY` y pasar `--provider gemini` o `--provider claude`.
   - Salida: `ad-spy-data/<slug>/teardowns.json` + `reportes/teardown-<slug>.html`.

3. **Build 03 — Pain Radar CLI (`skills/pain-hunter/scripts/radar.py`)**
   - Base: Greg Isenberg 4-Engine Pain Mining + `pain-hunter v3` (ratio `comentarios / max(upvotes, 1)` + videos directos de YouTube `watch?v=`).
   - Fuente Reddit: Arctic Shift public archive API (`arctic-shift.photon-reddit.com/api/posts/search`) con fallback a `reddit.com/search.json`.
   - Prueba: `python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign --youtube "EasyCatalog InDesign"`
   - Salida: `pain-radar-data/<slug>/radar.json` + `reportes/radar-<slug>.html`.

4. **Build 04 — Remote MCP Server Starter (`templates/remote-mcp-starter/`)**
   - Base: `notas/funnels-quiz-vsl-y-anticopia.md` (Puente Tonto Local + Cerebro en la Nube) + Dossier 03 (monetización MCP).
   - Prueba automatizada: `cd templates/remote-mcp-starter; python test_server.py` (6 checks de auth, cuota, rate-limit, Stripe).
   - Servidor local: `cd templates/remote-mcp-starter; uvicorn server.app:app --reload --port 8000`.

5. **Build 05 — Quiz Funnel + Meta CAPI Selectivo (`templates/quiz-capi-starter/`)**
   - Base: `notas/funnels-quiz-vsl-y-anticopia.md` (Quiz Funnel + CAPI solo en leads calificados con SHA-256 + `event_id`).
   - Prueba automatizada: `cd templates/quiz-capi-starter; node test_quiz.mjs`.
   - Servidor local: `cd templates/quiz-capi-starter; node server.mjs` (abre en `http://localhost:3080`, `DRY_RUN=true` por defecto).

6. **Build 06 — El Juez v2 (`skills/meta-judge/scripts/judge.py` + `skills/meta-judge/SKILL.md`)**
   - Base: Benjamín Cordero (reglas matemáticas de apagado/escalado) + Dossier 05 (Matriz 2×2 Hook Rate vs. Hold Rate + Meta Ads MCP + memoria persistente JSONL).
   - Prueba offline: `python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run`.
   - Live read-only: setear `META_ACCESS_TOKEN` y `META_AD_ACCOUNT_ID`, correr `python skills/meta-judge/scripts/judge.py --live --date-preset last_7d`.
   - Salida: `memory/judge-learnings.jsonl` + `reportes/juez-diario-YYYY-MM-DD.html`.
