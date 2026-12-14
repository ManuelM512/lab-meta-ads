# Encargo común para los informes de investigación

Leé esto entero antes de empezar. Después leé `notas/metas-bucle-infoproductos-2026-12-14.md` (el objetivo y las metas) y la sección de tu tema en tu encargo.

## Para qué sirve tu informe

Un equipo va a construir software a partir de lo que escribas. Necesitan saber qué hace la gente que hoy vende infoproductos de ticket bajo con pauta en Meta, qué funciona, qué es humo, y qué de eso se puede convertir en reglas, pasos o datos que un programa pueda usar. No es un artículo de divulgación: es materia prima para un diseño.

Contexto fijo: el producto es una guía más plantillas (PDF, planillas), generado con IA y revisado por una persona. Los traslados que interesan son EE.UU. en inglés hacia Latinoamérica en español, Brasil hacia hispanohablantes, y misma región hacia otra industria. El operador está en Uruguay. El software lee y recomienda; no crea ni modifica campañas en Meta.

## Cómo investigar

- Buscá practicantes, no teoría: gente que muestra sus números, sus cuentas, sus errores. Blogs, hilos, foros, documentación oficial, videos. Fuentes en inglés, español y portugués.
- Fecha de hoy: 2026-12-14. Preferí material de 2025 y 2026; marcá la fecha de cada fuente. Lo que cambió en Meta en ese período importa más que los clásicos.
- Videos de YouTube: podés transcribir hasta 3 con la skill del repo (leé `skills/youtube-transcribe/SKILL.md`; comando `yt-transcribe "<URL>"`, guarda en `./transcripts/`). Elegí los que muestran un proceso completo. No transcribas un video que ya esté en `transcripts/`; leelo.
- Documentación oficial para todo lo que sea una regla, un límite, un precio o un nombre de campo. Si un dato técnico viene solo de un tercero, decilo.
- Privacidad, obligatorio: tus búsquedas y peticiones a la web deben ser genéricas. No incluyas el nombre del dueño del repo, del repo, de clientes, ni datos de `notas/` o de la base local.
- Desconfiá de quien vende un curso sobre vender cursos. Separá lo que alguien demuestra de lo que afirma. Si dos fuentes se contradicen, mostrá las dos.
- No leas las notas privadas de contexto de negocio (las que no están versionadas). No modifiques ningún archivo salvo tu informe y las transcripciones que generes. Sin commits.

## Formato del informe

Markdown, en español rioplatense neutro, sin emojis, entre 900 y 1.800 palabras. Secciones:

1. **Lo que hay que saber** — cinco a ocho hallazgos, cada uno con su fuente y marcado como `[demostrado]` (alguien mostró datos), `[consenso]` (varias fuentes independientes lo repiten) u `[opinión]`.
2. **Cómo lo hacen en la práctica** — el procedimiento paso a paso que siguen los que lo hacen bien, con números concretos cuando existan (umbrales, precios, presupuestos, tasas).
3. **Qué se puede automatizar y qué no** — para cada paso: lo puede hacer un programa solo, lo puede preparar un programa para que una persona decida, o solo una persona. Con el dato o la herramienta que haría falta.
4. **Reglas y números para el software** — lista de reglas con forma de regla ("si X entonces Y"), umbrales y valores por defecto recomendados, cada uno con fuente y con qué tan confiable es.
5. **Riesgos** — legales, de políticas de plataformas, de suspensión de cuentas, y los errores típicos.
6. **Lo que no encontré o no pude confirmar.**
7. **Fuentes** — lista con URL, autor o sitio, fecha y una línea de por qué es confiable o no.

Cuando termines devolvé un resumen de 200 palabras como máximo: los tres hallazgos que más cambian lo que hay que construir, y lo que quedó sin confirmar.
