# Reglas para Agentes (AGENTS.md)

Este archivo replica las reglas operativas del proyecto para compatibilidad con Antigravity, Codex, Cursor y Claude Code (ver también `CLAUDE.md`).

## Regla principal de entregables
1. **No entregar solo `.md` al usuario:** Los archivos `.md` en `notas/` y `transcripts/` existen exclusivamente como **base de conocimiento interna para los agentes**.
2. **Siempre producir salida visual en HTML para humanos:** Todo análisis, deep dive, investigación, catálogo o guía destinada a lectura humana debe generarse como un **HTML autocontenido** en `reportes/<nombre>.html` (sin build steps, diseño limpio y legible con doble clic en el navegador) y enlazarse desde `reportes/index.html`.
3. **Mantener el repo limpio para equipo:** No guardar acuerdos societarios privados, secretos ni archivos `.ogg`.
4. **Usar las skills del repo:** Revisar `skills/` (`youtube-transcribe`, `pain-hunter`) antes de ejecutar esas tareas.
