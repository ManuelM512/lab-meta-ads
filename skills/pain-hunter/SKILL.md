---
name: pain-hunter
description: Investigate a specific industry or desktop software to discover and verify live, high-value workflow pain points suitable for Claude-powered mini-solutions (MCPs, skills, micro-apps, or productized setups). Mines paid plugin marketplaces, active forums/Reddit, Upwork demand, and Meta Ad Library, scores opportunities (0-25), and outputs a visual self-contained HTML report in ./reportes/.
---

# Pain Hunter — Detector y Validador de Dolores Vivos por Industria

Esta skill convierte la intuición ("¿qué pasa si le doy Claude a un trabajador de la industria X dentro de su programa diario?") en un **protocolo reproducible con evidencia real** de que el dolor sigue vivo y la gente ya paga por aliviarlo.

---

## Cuándo usar esta skill
- Cuando quieras explorar una industria o software específico (ej. AutoCAD/Revit, InDesign/Illustrator, QGIS, SolidWorks, Excel/Contabilidad, Premiere/DaVinci, Word/Legal, KiCad, etc.).
- Cuando quieras comprobar si una idea de Skill, MCP o Micro-app tiene demanda real **antes** de escribir código.

---

## Protocolo de Verificación en 5 Pasos

### Paso 1 — Mapa de Software y Puertas Traseras Técnicas
Identificá el software diario del trabajador y verificá qué puerta trasera permite que Claude opere adentro sin cambiar de programa:
- **MCP existente** (nativo o comunitario)
- **Scripting embebido** (AutoLISP, Python API, ExtendScript/UXP, VBA/COM)
- **Formatos abiertos estructurados** (`.dxf`, `.ifc`, `.idml`, `.svg`, `.docx`, `.pptx`, `FCPXML`, `.geojson`/`.kml`, `.kicad_pcb`, `.csv`/`.xml`)

### Paso 2 — Auditoría de Tiendas de Plugins Viejos (Evidencia de Pago)
Buscá en el marketplace correspondiente al software y registrá **nombres reales, precios y quejas recientes (2024–2026)**:
- CAD/BIM: **Autodesk App Store** (`apps.autodesk.com`)
- Diseño/Video: **Adobe Exchange**, **aescripts**, **Envato**
- Office/Finanzas: **Microsoft AppSource**
- Web/E-commerce: **Chrome Web Store**, **Shopify App Store**
- GIS/3D: **QGIS Plugins**, **Blender Market**

**Señales de oro a buscar:**
- Plugins caros (**$200–$1.500+/año**) que dejan afuera a pymes/freelancers (*price gap*).
- Plugins que pasaron de gratis a suscripción cara (generan éxodo y búsqueda de alternativas).
- Reseñas de **1 a 3 estrellas** que dicen: *"se rompió en la versión 2025/2026"*, *"UI horrible de 2012"*, *"muy caro para la única función que necesito"*, *"soporte abandonado"*.

### Paso 3 — Minería de Foros y Subreddits (Comprobar que el dolor SIGUE VIVO)
Ejecutá búsquedas dirigidas filtradas por los últimos 12–18 meses (`2025 2026`) en Reddit y foros del software usando estos **Google Dorks**:

```text
site:reddit.com/r/<SUBREDDIT> ("is there a script" OR "is there a plugin" OR "is there a macro" OR "is there a LISP") 2025 OR 2026
site:reddit.com/r/<SUBREDDIT> ("automate" OR "tedious" OR "hours every week" OR "manually") 2025 OR 2026
site:reddit.com/r/<SUBREDDIT> ("alternative to <PLUGIN_CARO>" OR "too expensive" OR "stopped working") 2025 OR 2026
```

**Qué validar en los hilos:**
- ¿Hay gente preguntando esto **esta semana / este año**? (descarta dolores ya resueltos nativamente).
- ¿Qué objeciones mencionan respecto a soluciones actuales? (ej. privacidad de datos, precisión matemática, formatos locales, curva de aprendizaje).
- ¿Están intentando parchearlo con scripts DIY / ChatGPT pero se chocan contra una pared técnica?

### Paso 4 — Validación Cruzada de Demanda (Upwork + Meta Ad Library)
- **Upwork / Fiverr:** Buscar si empresas publican tareas manuales recurrentes dentro de ese software (`"<software> automation"`, `"manual <tarea>"`, `"convert <formato> to <formato>"`). Si pagan a humanos cada semana, hay ROI directo.
- **Meta Ad Library:** Buscar keywords del dolor en EE.UU. y España (usando el filtro UE/DSA para ver alcance y demografía). Si hay anunciantes activos hace **>30–60 días**, el tráfico pago ya está validado.

### Paso 5 — Scoring (0–25) y Diseño de Mini-Solución Defendible
Puntuá cada oportunidad encontrada de 1 a 5 en 5 ejes:
1. **Frecuencia del dolor** (diario/semanal = 5)
2. **Horas/dinero ahorrados** (>5 hs/sem o evita multas/errores = 5)
3. **Puerta técnica limpia** (MCP/API/formato abierto estable = 5)
4. **Capacidad de pago y hueco de precio** (competidores caros $300+ o B2B solvente = 5)
5. **Replicabilidad + Defensibilidad** (sirve a cientos de empresas + separable en *Puente Tonto Local + Cerebro Remoto* = 5)

**Filtro obligatorio:**
- Pasar el test *"¿Por qué no lo hacen gratis en ChatGPT/Claude web?"*.
- Definir cómo se protege contra copia (MCP remoto / API con licencia Stripe + puente local liviano).
- Definir el funnel de validación rápida (**Loom de 20s + Quiz o Mini-VSL** con $50–$100 en Meta Ads antes de construir a fondo).

---

## Entregables Obligatorios (Seguir Regla del Repo)

1. **Reporte visual para humanos (OBLIGATORIO):** Guardar un HTML autocontenido, limpio e interactivo en:
   `reportes/deep-dive-<slug-industria>.html`
   Debe incluir: tabla comparativa de plugins/precios reales, citas/patrones de dolores vivos en foros, score visual (0–25), arquitectura técnica propuesta (incluyendo anti-copia), funnel sugerido (Quiz/VSL) y links/queries exactos para seguir comprobando.
2. **Enlazar el nuevo reporte** en `reportes/index.html`.
3. **Resumen liviano para agentes:** Guardar un `.md` compacto en `notas/deep-dive-<slug-industria>.md` para mantener actualizada la base de conocimiento del repo.
