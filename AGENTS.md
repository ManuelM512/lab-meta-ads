# Reglas para Agentes (AGENTS.md)

Este archivo replica las reglas operativas del proyecto para compatibilidad con Antigravity, Codex, Cursor y Claude Code (ver también `CLAUDE.md`).

## Regla principal de entregables y diseño
1. **No entregar solo `.md` al usuario:** Los archivos `.md` en `notas/` y `transcripts/` existen exclusivamente como **base de conocimiento interna para los agentes**.
2. **Siempre producir salida visual en HTML usando `reportes/theme.css`:** Todo análisis, deep dive, investigación, catálogo o guía destinada a lectura humana debe generarse en `reportes/<nombre>.html` enlazando `theme.css` y enlazarse desde `reportes/index.html`.
3. **Estética obligatoria (Stripe Press / FT Monograph):** Papel crema `#FFFBF5`, tinta `#1A1816`, acentos `#990F3D` / `#0D7680`, serif editorial + monospace tabular, esquinas `2px`, secciones numeradas (`01`, `02`). **Sin emojis decorativos, sin fondos dark-navy ni cards burbuja.**
4. **Mantener el repo limpio para equipo:** No guardar acuerdos societarios privados, secretos ni archivos `.ogg`.
5. **Usar las skills del repo:** Revisar `skills/` (`youtube-transcribe`, `pain-hunter`, `ad-spy`, `meta-judge`) antes de ejecutar esas tareas. Todos los links a YouTube deben apuntar a videos directos verificados (`watch?v=...`), nunca a páginas de búsqueda.
