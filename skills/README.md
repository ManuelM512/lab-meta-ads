# Skills Compartidas

Esta carpeta reúne las skills reutilizables del proyecto para que cualquiera del equipo pueda usarlas con **Claude Code**, **Antigravity** u otro agente compatible.

## Skills disponibles

| Skill | Carpeta | Para qué sirve |
| :--- | :--- | :--- |
| `youtube-transcribe` | [`youtube-transcribe/SKILL.md`](./youtube-transcribe/SKILL.md) | Transcribir videos de YouTube a Markdown estructurado (capítulos, links, timestamps y capturas opcionales) en `./transcripts/`. Requiere tener `yt-transcribe` instalado en el `PATH`. |
| `pain-hunter` | [`pain-hunter/SKILL.md`](./pain-hunter/SKILL.md) | Investigar y comprobar dolores vivos en cualquier industria o software de escritorio (flujo visual Antes/Después, videos directos de YouTube, tiendas de plugins pagos, citas reales de foros/Reddit y economía/SOM) generando un reporte Monograph en `./reportes/`. |
| `ad-spy` | [`ad-spy/SKILL.md`](./ad-spy/SKILL.md) | Espiar anuncios pagos (Meta Ad Library, LinkedIn Ad Library, Google Transparency, YouTube), aplicar fórmulas forenses UE/DSA para inferir gasto/rentabilidad, detectar arbitraje USA/EN → ES/LATAM y generar un dossier visual en `./reportes/`. |

## Cómo activarlas en tu entorno local

- **Claude Code:** copiá o creá un symlink de las carpetas dentro de `.claude/skills/` del repo (o `~/.claude/skills/` global).
- **Antigravity / otros agentes:** copiá o linkeá las carpetas en `~/.agents/skills/` (o `.agents/skills/` del proyecto).
- También podés simplemente pedirle al agente: *"Leé `skills/pain-hunter/SKILL.md` y corré el protocolo para la industria X"*.
