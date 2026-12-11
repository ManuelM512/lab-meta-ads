# Reglas del Proyecto (CLAUDE.md)

## 1. Regla de Salidas Visuales vs. Base de Conocimiento (OBLIGATORIA)
- **Para el usuario humano (siempre visual):** NO entregar reportes, investigaciones, catálogos, guías o análisis únicamente como archivos `.md` crudos.
- Siempre que se genere un entregable pensado para que el usuario lo lea o revise, producir un **archivo HTML visual** en `reportes/` enlazando la hoja de estilos compartida [`reportes/theme.css`](reportes/theme.css) (sin build steps, listo para abrir con doble clic en cualquier navegador) y enlazándolo desde `reportes/index.html`.
- **Estilo visual obligatorio — Monograph Editorial (referente: Stripe Press / Financial Times Research):**
  - Fondo papel crema `#FFFBF5`, tinta `#1A1816`, acento burdeos `#990F3D` y petróleo `#0D7680`.
  - Tipografía editorial serif + monospace con cifras tabulares (`tabular-nums`).
  - Secciones numeradas (`01`, `02`, `03`) con divisores superiores de `3px`, esquinas rectas/sutiles (`2px`).
  - **PROHIBIDO el estilo "AI genérico":** NO usar fondos azul marino oscuros, NO usar pills/cards muy redondeadas (`16px–20px`), NO usar degradados neón, y **NO usar emojis decorativos** en títulos ni tablas.
- **Para los agentes / base de conocimiento:** Los archivos `.md` dentro de `notas/` y `transcripts/` se mantienen solo como **base de conocimiento estructurada** para lectura rápida de agentes y versionado en Git.

## 2. Privacidad del Repositorio
- Este repositorio es compartido con el equipo.
- **Nunca** incluir acuerdos privados entre socios, repartos de equity/capital, credenciales, tokens (`.env`) ni audios crudos (`.ogg`).

## 3. Skills disponibles en el repo
- `skills/youtube-transcribe/SKILL.md` — Transcripción de videos de YouTube y extracción de capturas (`--frames`) a `./transcripts/`.
- `skills/pain-hunter/SKILL.md` — Protocolo de 6 pasos para investigar dolores vivos en industrias tradicionales (visuales Antes/Después, videos directos `watch?v=`, citas literales, links reales, plugins pagos y economía/SOM) y generar un reporte HTML con `reportes/theme.css`.
- `skills/ad-spy/SKILL.md` — Protocolo forense + scripts `spy_meta.py` y `teardown_video.py` para espiar anuncios, desarmar hooks de video y detectar arbitraje USA/EN → ES/LATAM.
- `skills/meta-judge/SKILL.md` — El Juez v2 (`scripts/judge.py`): auditoría diaria de campañas Meta Ads con Matriz 2×2 Hook/Hold y memoria persistente JSONL.

## 4. Filosofía de Producto
- Priorizar la **"Fórmula AutoCAD"**: conectar Claude al software que el trabajador ya usa todos los días (MCP, scripting embebido o formatos abiertos), validando el dolor antes de escribir código.
- Al diseñar soluciones vendibles, aplicar siempre la arquitectura **Puente Tonto Local + Cerebro en la Nube (MCP Remoto/API)** para dificultar copias.
