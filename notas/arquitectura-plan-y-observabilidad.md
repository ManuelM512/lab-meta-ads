# Plan Maestro, Revisión de APIs (Gratis vs. Pagas) y Observabilidad del Operador (Base interna para agentes)

> Versión visual para lectura humana: `reportes/arquitectura-plan-y-observabilidad.html` (Dossier 07).

## 1. Resumen completo del stack y técnicas implementadas (Builds 01–06)
1. **Descubrimiento de dolores (`pain-hunter` + Build 03 `radar.py`):** Arctic Shift Reddit Archive API (sin OAuth) + ratio de debate Greg Isenberg (`comentarios / max(upvotes, 1)`) + extracción directa de videos YouTube (`watch?v=` vía `ytInitialData`) + auditoría 1-clic de tiendas de plugins, G2 y Upwork.
2. **Espionaje de anuncios (`ad-spy` + Build 01 `spy_meta.py`):** Playwright headless + intercepción GraphQL/SSR interna de Meta Ad Library + limpieza DCO + señales de longevidad (`<14d`, `30-89d`, `90d+`) + fórmulas forenses UE/DSA.
3. **Desarme multimodal de video ads (Build 02 `teardown_video.py`):** FFmpeg (3 keyframes `0.5s`, `2.5s`, `mid` + audio WAV) + `faster-whisper` local con VAD + **proveedores CLI sin API key (`--provider claude-cli` y `--provider agy-cli` usando suscripciones activas)** + fallback opcional a Gemini Flash / Anthropic API.
4. **Producto anti-copia (Build 04 `templates/remote-mcp-starter/`):** FastAPI Streamable HTTP MCP (JSON-RPC 2.0) + SQLite + rate-limit + cuotas mensuales + webhooks Stripe + patrón Puente Tonto Local + Cerebro Remoto.
5. **Embudo de calificación (Build 05 `templates/quiz-capi-starter/`):** Quiz zero-deps en Node 24 + calculadora ROI + Meta CAPI selectivo (`QualifiedLead` con SHA-256 + `event_id` deduplicado).
6. **Auditoría diaria de campañas (Build 06 `skills/meta-judge/scripts/judge.py`):** Meta Marketing API v21.0 solo-lectura (complementable con `mcp.facebook.com/ads`) + reglas de apagado/escalado de Benjamín Cordero + Matriz 2×2 Hook/Hold Rate + memoria `memory/judge-learnings.jsonl`.

## 2. Opciones pagas evaluadas (Cuándo conviene pagar vs. cuándo no)
- **Etapa 0 ($0–$500/mes pauta):** $0/mes en herramientas externas. Usar `claude-cli`/`agy-cli` (suscripción ya paga), PostHog Free (replays y drop-off del quiz), Cal.com Free y SQLite local.
- **Etapa 1 ($1k–$5k/mes pauta, ~$55–$90/mes stack):** Apify Meta Ad Library pay-as-you-go ($5–$25/mes para scraping masivo sin bloqueos IP), Stape.io Server-Side CAPI ($20/mes para subir Event Match Quality), Higgsfield/ElevenLabs ($20–$40/mes para producir variantes del Lego System), Railway/Fly ($10/mes para MCP + Quiz).
- **Etapa 2 (>$10k/mes pauta, ~$400–$600/mes):** Foreplay ($49/mes) o Motion ($250+/mes) para creative analytics de equipo + CRM pago conectado por webhook a CAPI offline conversions.

## 3. Los 7 puntos ciegos actuales para un operador comercial/marketing (Gap Analysis)
1. **Ficha creativa con el "Porqué":** falta guardar hipótesis, dolor, formato (UGC/Demo/Estático/Carrusel), competidor de inspiración y preview visual junto a las métricas del Juez.
2. **Cementerio de descartados ("Graveyard") con P&L:** cuánto gastó cada ad apagado, cuánto generó antes de apagarse y lección aprendida.
3. **Drop-off del Quiz por anuncio:** Build 05 y Build 06 no comparten base de datos; no se ve en qué pregunta abandona el usuario ni qué anuncio manda tráfico no calificado.
4. **Pipeline comercial / CRM conectado (`fbclid` / `utm_content`):** en B2B el cierre ocurre 7–21 días después en WhatsApp/llamada; falta trazabilidad de `Ad → Lead Calificado → Demo → Propuesta → Venta $`.
5. **Curva temporal y fatiga (3d/7d/14d):** `judge.py` muestra una foto estática; falta ver Frecuencia, CPM y CPA a lo largo del tiempo.
6. **Rendimiento agregado por Tipo de Ad y por Ángulo:** saber qué formato y qué mensaje convierten mejor, no solo qué `ad_id`.
7. **Control de mix presupuestario y bitácora del operador:** ratio Laboratorio (40%) / Scaling (40%) / Remarketing (20%) + registro de decisiones aprobadas/descartadas.

## 4. Solución propuesta — Build 07 (Operator Command Center)
Unificar Build 05 + Build 06 + CRM liviano sobre 4 tablas SQLite (`creatives`, `daily_metrics`, `funnel_events`, `deals`) sirviendo un dashboard Monograph con 5 vistas: Resumen Ejecutivo, Ficha por Creativo (con porqué + video), Embudo End-to-End, Cementerio de Descartados (P&L) y Mix por Formato/Ángulo.
