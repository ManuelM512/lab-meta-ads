# Build 07 — Operator Command Center (Marketing & Ventas en Una Pantalla)

Tablero operativo unificado (FastAPI + SQLite + estética Monograph `reportes/theme.css`) que conecta **Build 05 (Quiz + CAPI)**, **Build 06 (El Juez)** y un **CRM comercial** para responder en una sola pantalla:
1. Qué anuncios están activos, su **tipo/formato**, su **ángulo** y la **hipótesis ("porqué")** detrás de cada uno.
2. Dónde cae exactamente el embudo (`Impresiones -> Hook 3s -> Clics -> Quiz Q1..Q5 -> QualifiedLead CAPI -> Demo -> Venta Cerrada $`), filtrable por creativo.
3. Qué anuncios se **descartaron** (Cementerio / *Graveyard*), cuánto quemaron, cuánto generaron antes de apagarse y qué lección dejaron.
4. Qué **caja real** generó cada anuncio al mover leads a `GANADO` en el CRM (recalcula ROAS de caja real al instante).
5. **Auto-detección de suscripciones CLI locales (`claude` / `agy`)**: el botón *Generar Brief Comercial IA* detecta automáticamente si la máquina tiene `claude` o `agy` instalados para usarlos **sin API key**, cayendo a API keys solo si no existen los CLIs.

## Inicio rápido (30 segundos)

```powershell
# 1. Correr la suite de tests automatizada (7 checks)
cd templates/operator-command-center; python test_command_center.py

# 2. Levantar el Command Center (se autoseedea con datos demo la primera vez)
cd templates/operator-command-center; uvicorn app:app --reload --port 8070
# Abrir http://127.0.0.1:8070
```

## Conexión automática con Build 05 y Build 06

- **Desde Build 05 (`quiz-capi-starter`):** setear `$env:COMMAND_CENTER_URL = "http://127.0.0.1:8070"` antes de `node server.mjs`. Cada lead del Quiz se ingesta automáticamente en `/api/ingest/quiz-event` y aparece en el CRM con su `ad_id` (`utm_content`) y `fbclid`.
- **Desde Build 06 (`skills/meta-judge/scripts/judge.py`):** pasar `--push-command-center http://127.0.0.1:8070` para sincronizar automáticamente las métricas diarias del Juez en `/api/ingest/judge-metrics`.

## Endpoints REST clave
- `GET /api/dashboard?ad_id=...&campaign_type=...` — Todo el estado agregado en JSON.
- `GET /api/ai-runtime` — Reporta el motor IA auto-detectado (`claude-cli`, `agy-cli`, `gemini-api`, `anthropic-api`, `none`).
- `POST /api/ai-brief` — Genera un brief comercial ejecutivo usando `claude -p` o `agy -p` sin API key.
- `PATCH /api/creatives/{ad_id}` — Escalar, editar hipótesis o enviar un creativo al Cementerio con motivo y lección.
- `PATCH /api/deals/{deal_id}` — Mover etapa del CRM y valor cobrado (recalcula ROAS de caja real).
- `POST /api/ingest/quiz-event` — Ingesta directa desde Build 05.
- `POST /api/ingest/judge-metrics` — Ingesta directa desde Build 06.
