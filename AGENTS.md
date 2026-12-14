# Reglas para Agentes (AGENTS.md)

Este archivo replica las reglas operativas del proyecto para compatibilidad con Antigravity, Codex, Cursor y Claude Code (ver también `CLAUDE.md` y el mapa rápido `llms.txt`).

## Onboarding rápido para agentes IA
1. **Leer primero `llms.txt`:** contiene el mapa completo de los 8 Builds, rutas exactas, esquemas SQLite, contratos REST y comandos de test en <120 líneas.
2. **Priorizar CLIs locales sobre API keys (`Subscription-First`):** antes de pedir `ANTHROPIC_API_KEY` o `GEMINI_API_KEY`, verificar si `claude` o `agy` están en el `PATH` (ver implementación en `templates/operator-command-center/ai_runtime.py` y `skills/ad-spy/scripts/teardown_video.py`).
3. **Configuración del perfil infoproducto:** los valores van en `skills/opportunity-machine/scripts/infoproduct.config.json`, cada uno con `source` y `confidence`; no escribir umbrales como constantes en el código (leerlos con `info_config.val`).

## Reglas obligatorias de entregables y diseño
1. **No entregar solo `.md` al usuario:** Los archivos `.md` en `notas/` y `transcripts/` existen exclusivamente como **base de conocimiento interna para los agentes**.
2. **Siempre producir salida visual en HTML usando `reportes/theme.css` (solo local, gitignored):** Todo análisis, deep dive, investigación, catálogo o guía destinada a lectura humana debe generarse localmente en `reportes/<nombre>.html` enlazando `theme.css`. Los archivos `reportes/*.html` están en `.gitignore` para no subir reportes privados a GitHub; solo se versiona `reportes/theme.css` y capturas demo sanitizadas en `docs/screenshots/`.
3. **Estética obligatoria (Stripe Press / FT Monograph):** Papel crema `#FFFBF5`, tinta `#1A1816`, acentos `#990F3D` / `#0D7680`, serif editorial + monospace tabular, esquinas `2px`, secciones numeradas (`01`, `02`). **Sin emojis decorativos, sin fondos dark-navy ni cards burbuja.**
4. **Mantener el repo limpio para equipo:** No guardar acuerdos societarios privados, secretos (`.env`), archivos `.db` de prueba ni audios `.ogg`.
5. **Usar las skills del repo:** Revisar `skills/` (`youtube-transcribe`, `pain-hunter`, `ad-spy`, `meta-judge`, `opportunity-machine`) antes de ejecutar esas tareas. Todos los links a YouTube deben apuntar a videos directos verificados (`watch?v=...`), nunca a páginas de búsqueda.

## Comandos de verificación (antes de commitear)
- Build 01 (Ad Spy dedupe/snapshots/EU): `cd skills/ad-spy/scripts; python test_ad_spy.py`
- Build 02b (Objection Miner + Meta comments): `cd skills/ad-spy/scripts; python test_objection_miner.py`
- Build 04 (Remote MCP): `cd templates/remote-mcp-starter; python test_server.py`
- Build 05 (Quiz + CAPI v2): `cd templates/quiz-capi-starter; node test_quiz.mjs`
- Build 06 (El Juez Bayes + claims): `cd skills/meta-judge/scripts; python test_judge.py`
- Build 07 (Command Center v2): `cd templates/operator-command-center; python test_command_center.py`
- Build 08 (Opportunity Machine): `cd skills/opportunity-machine/scripts; python test_machine.py` (y los otros 9 `test_*.py` del directorio; ver `llms.txt`)
