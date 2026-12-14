# Skills Compartidas

Esta carpeta reúne las skills reutilizables del proyecto para que cualquiera del equipo pueda usarlas con **Claude Code**, **Antigravity** u otro agente compatible.

## Skills disponibles

| Skill | Carpeta | Para qué sirve |
| :--- | :--- | :--- |
| `youtube-transcribe` | [`youtube-transcribe/SKILL.md`](./youtube-transcribe/SKILL.md) | Transcribir videos de YouTube a Markdown estructurado (capítulos, links, timestamps y capturas opcionales) en `./transcripts/`. Requiere tener `yt-transcribe` instalado en el `PATH`. |
| `pain-hunter` | [`pain-hunter/SKILL.md`](./pain-hunter/SKILL.md) | Investigar y comprobar dolores vivos en cualquier industria o software de escritorio (incluye CLI `scripts/radar.py` para minar Reddit por ratio de debate + videos directos de YouTube) generando un reporte Monograph en `./reportes/`. |
| `ad-spy` | [`ad-spy/SKILL.md`](./ad-spy/SKILL.md) | Descubrir qué productos ya existen para un problema/área, espiar sus anuncios pagos (incluye `scripts/spy_meta.py` + `scripts/teardown_video.py`), aplicar fórmulas forenses UE/DSA, detectar brechas EN → ES y generar un dossier visual en `./reportes/`. |
| `meta-judge` | [`meta-judge/SKILL.md`](./meta-judge/SKILL.md) | Auditar diariamente campañas de Meta Ads (`scripts/judge.py` offline o live vía Graph API v21.0) combinando reglas de apagado/escalado, Matriz 2×2 Hook Rate vs. Hold Rate y memoria persistente `memory/judge-learnings.jsonl`. |
| `opportunity-machine` | [`opportunity-machine/SKILL.md`](./opportunity-machine/SKILL.md) | Validar un nicho antes de gastar en pauta: runner reanudable (`scripts/machine.py`) que encadena anuncios de competidores, landings/ofertas con evidencia verificada, score de oportunidad (v0 sin calibrar), memo, kit de campaña y scorecard con criterios de muerte; opera 100 % sin IA con `--provider none`. |

## Cómo activarlas en tu entorno local

- **Claude Code:** copiá o creá un symlink de las carpetas dentro de `.claude/skills/` del repo (o `~/.claude/skills/` global).
- **Antigravity / otros agentes:** copiá o linkeá las carpetas en `~/.agents/skills/` (o `.agents/skills/` del proyecto).
- También podés simplemente pedirle al agente: *"Leé `skills/pain-hunter/SKILL.md` y corré el protocolo para la industria X"*.
