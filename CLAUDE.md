# Reglas del Proyecto (CLAUDE.md)

## 1. Regla de Salidas Visuales vs. Base de Conocimiento (OBLIGATORIA)
- **Para el usuario humano (siempre visual):** NO entregar reportes, investigaciones, catálogos, guías o análisis únicamente como archivos `.md` crudos (son difíciles de leer con formato al abrirlos localmente).
- Siempre que se genere un entregable pensado para que el usuario lo lea o revise, producir un **archivo HTML autocontenido y visual** en `reportes/` (CSS embebido, tipografía limpia, tarjetas, tablas, badges y navegación/tabs sin dependencias de build; debe abrirse perfecto con doble clic en cualquier navegador).
- Actualizar también el índice visual en `reportes/index.html` cuando se agregue un nuevo reporte.
- **Para los agentes / base de conocimiento:** Los archivos `.md` dentro de `notas/` y `transcripts/` se mantienen solo como **base de conocimiento estructurada** para que los agentes la lean rápido y git la versione limpio.

## 2. Privacidad del Repositorio
- Este repositorio está pensado para compartirse entre el equipo.
- **Nunca** incluir acuerdos privados entre socios, repartos de equity/capital, credenciales, tokens (`.env`) ni audios crudos (`.ogg`).

## 3. Skills disponibles en el repo
- `skills/youtube-transcribe/SKILL.md` — Transcripción de videos de YouTube a `./transcripts/`.
- `skills/pain-hunter/SKILL.md` — Protocolo paso a paso para investigar dolores vivos en industrias tradicionales (foros, tiendas de plugins viejos, Upwork y Meta Ad Library) y generar un reporte HTML visual.

## 4. Filosofía de Producto
- Priorizar la **"Fórmula AutoCAD"**: conectar Claude al software que el trabajador ya usa todos los días (MCP, scripting embebido o formatos abiertos), validando el dolor antes de escribir código.
- Al diseñar soluciones vendibles, pensar siempre en la arquitectura **Puente Tonto Local + Cerebro en la Nube (MCP Remoto/API)** para dificultar copias.
