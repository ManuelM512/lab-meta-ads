# Skills Compartidas

Esta carpeta reúne las skills reutilizables del proyecto para que cualquiera del equipo pueda usarlas con **Claude Code**, **Antigravity** u otro agente compatible.

## Skills disponibles

| Skill | Carpeta | Para qué sirve |
| :--- | :--- | :--- |
| `youtube-transcribe` | [`youtube-transcribe/SKILL.md`](./youtube-transcribe/SKILL.md) | Transcribir videos de YouTube a Markdown estructurado (capítulos, links, timestamps y capturas opcionales) en `./transcripts/`. Requiere tener `yt-transcribe` instalado en el `PATH`. |
| `pain-hunter` | [`pain-hunter/SKILL.md`](./pain-hunter/SKILL.md) | Investigar y comprobar dolores vivos en cualquier industria o software de escritorio (tiendas de plugins pagos, foros/Reddit, Upwork y Meta Ad Library), puntuar oportunidades (0–25) y generar un reporte visual en `./reportes/`. |

## Cómo activarlas en tu entorno local

- **Claude Code:** copiá o creá un symlink de las carpetas dentro de `.claude/skills/` del repo (o `~/.claude/skills/` global).
- **Antigravity / otros agentes:** copiá o linkeá las carpetas en `~/.agents/skills/` (o `.agents/skills/` del proyecto).
- También podés simplemente pedirle al agente: *"Leé `skills/pain-hunter/SKILL.md` y corré el protocolo para la industria X"*.
