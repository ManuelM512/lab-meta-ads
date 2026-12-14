# Reglas del Proyecto (CLAUDE.md)

> **Mapa rápido para agentes IA:** Ver [`llms.txt`](llms.txt) para el inventario técnico completo de los 8 Builds, esquemas SQLite, endpoints REST y comandos de prueba.

## 1. Regla de Salidas Visuales vs. Base de Conocimiento (OBLIGATORIA)
- **Para el usuario humano (siempre visual):** NO entregar reportes, investigaciones, catálogos, guías o análisis únicamente como archivos `.md` crudos.
- Siempre que se genere un entregable pensado para que el usuario lo lea o revise, producir un **archivo HTML visual** local en `reportes/` enlazando la hoja de estilos compartida [`reportes/theme.css`](reportes/theme.css) (sin build steps, listo para abrir con doble clic en cualquier navegador). Los archivos `reportes/*.html` están en `.gitignore` y **no se suben a GitHub**; solo se versionan `reportes/theme.css` y capturas demo sanitizadas en `docs/screenshots/`.
- **Estilo visual obligatorio — Monograph Editorial (referente: Stripe Press / Financial Times Research):**
  - Fondo papel crema `#FFFBF5`, tinta `#1A1816`, acento burdeos `#990F3D` y petróleo `#0D7680`.
  - Tipografía editorial serif + monospace con cifras tabulares (`tabular-nums`).
  - Secciones numeradas (`01`, `02`, `03`) con divisores superiores de `3px`, esquinas rectas/sutiles (`2px`).
  - **PROHIBIDO el estilo "AI genérico":** NO usar fondos azul marino oscuros, NO usar pills/cards muy redondeadas (`16px–20px`), NO usar degradados neón, y **NO usar emojis decorativos** en títulos ni tablas.
- **Para los agentes / base de conocimiento:** Los archivos `.md` dentro de `notas/` y `transcripts/` se mantienen solo como **base de conocimiento estructurada** para lectura rápida de agentes y versionado en Git.

## 2. Política IA "Subscription-First" (`claude` / `agy` CLI)
- Siempre que un script o servicio necesite análisis de IA, auto-detectar primero si el usuario tiene `claude` (Claude Code) o `agy` (Antigravity CLI) instalados en el `PATH` para aprovechar su suscripción local sin requerir API keys pagas (referencia: `templates/operator-command-center/ai_runtime.py` y `skills/ad-spy/scripts/teardown_video.py`).

## 3. Privacidad del Repositorio
- Este repositorio es compartido con el equipo.
- **Nunca** incluir acuerdos privados entre socios, repartos de equity/capital, credenciales, tokens (`.env`), bases SQLite locales (`*.db`) ni audios crudos (`.ogg`).

## 4. Skills y Plantillas disponibles en el repo
- `skills/youtube-transcribe/SKILL.md` — Transcripción de videos de YouTube y extracción de capturas (`--frames`) a `./transcripts/`.
- `skills/pain-hunter/SKILL.md` + `scripts/radar.py` — Protocolo de 6 pasos + CLI Arctic Shift Reddit + YouTube directo (`watch?v=`).
- `skills/ad-spy/SKILL.md` + `scripts/spy_meta.py` + `scripts/teardown_video.py` — Scraper Meta Ad Library + Video Teardown FFmpeg/Whisper/CLI.
- `skills/meta-judge/SKILL.md` + `scripts/judge.py` — El Juez v2: auditoría diaria Meta Ads + Matriz 2×2 Hook/Hold + `--push-command-center` + `--ai-brief`.
- `templates/remote-mcp-starter/` — Build 04: Servidor MCP remoto anti-copia (FastAPI + SQLite + Stripe + Puente Local).
- `templates/quiz-capi-starter/` — Build 05: Quiz Funnel + Meta CAPI selectivo SHA-256 en Node 24.
- `templates/operator-command-center/` — Build 07: Pantalla única comercial/marketing (Embudo + Porqué + Descartados P&L + CRM Caja Real).
- `skills/opportunity-machine/SKILL.md` + `scripts/machine.py` — Build 08: Runner reanudable nicho → anuncios → landings/ofertas → score → memo → kit → scorecard sobre `intel.db` (`--provider none` = 100 % offline).

## 5. Filosofía de Producto
- Priorizar la **"Fórmula AutoCAD"**: conectar Claude al software que el trabajador ya usa todos los días (MCP, scripting embebido o formatos abiertos), validando el dolor antes de escribir código.
- Al diseñar soluciones vendibles, aplicar siempre la arquitectura **Puente Tonto Local + Cerebro en la Nube (MCP Remoto/API)** para dificultar copias.
