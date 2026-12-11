---
name: pain-hunter
description: Investigate a specific industry or desktop software to discover and verify live, high-value workflow pain points suitable for Claude-powered mini-solutions (MCPs, skills, micro-apps, or productized setups). Mines paid plugin marketplaces, active forums/Reddit, Upwork demand, and Meta Ad Library, documents visual Before/After workflow mockups, real clickable links, verbatim quotes, pricing/SOM economics, and outputs a visual self-contained HTML report in ./reportes/.
---

# Pain Hunter — Detector Visual y Validador de Dolores Vivos por Industria

Esta skill convierte la intuición ("¿qué pasa si le doy Claude a un trabajador de la industria X dentro de su programa diario?") en un **reporte visual comprensible para alguien de afuera del rubro**, respaldado por **links reales, citas literales y números de mercado**.

---

## Cuándo usar esta skill
- Cuando quieras explorar una industria o software específico (ej. AutoCAD/Revit, InDesign/Illustrator, Agro/QGIS, Excel/Contabilidad, Premiere/DaVinci, Word/Legal, KiCad, etc.).
- Cuando quieras **entender visualmente** cómo trabaja hoy alguien de un rubro que no conocés antes de pensar un producto o anuncio.

---

## Protocolo de Verificación en 6 Pasos

### Paso 1 — Entender Visualmente el Flujo Real (Para no-expertos del rubro)
Antes de hablar de IA, documentá el día a día del trabajador como si se lo explicaras a alguien que nunca abrió ese software:
- **Software exacto** que abre cada mañana y qué archivos entran/salen (`.dwg`, `.idml`, `.shp`, `.pdf`, `.xlsx`, etc.).
- **Diagrama visual / Mockup SVG "Antes vs. Después"** embebido en el HTML mostrando literalmente qué ve en pantalla hoy (dónde se traba, qué se rompe, cuántos pasos manuales hace) vs. cómo queda con Claude operando adentro.
- **Videos de referencia reales (YouTube):** buscar y enlazar **URLs directas a videos verificados (`https://www.youtube.com/watch?v=...`)** con duración y canal reales (NUNCA links a resultados de búsqueda `youtube.com/results?...`) para que el equipo pueda ver el dolor o la herramienta actual en acción con 1 clic.

### Paso 2 — Auditoría de Tiendas de Plugins Viejos y Extensiones Abandonadas (Evidencia de Pago + Links Oficiales)
Buscá en el marketplace o ecosistema del software y registrá **nombres reales, precios verificados, links directos a las páginas oficiales y quejas recientes (2024–2026)**:
- CAD/BIM: **Autodesk App Store** (`apps.autodesk.com`)
- Diseño/Video: **Adobe Exchange**, **aescripts**, **65bit / Meadows / Em Software**
- Office/Finanzas: **Microsoft AppSource**
- Agro / GIS: **QGIS Plugins (`plugins.qgis.org`)**, **Ag Leader SMS**, **FieldView**, **Auravant**, **SIMA**
- Web/E-commerce: **Chrome Web Store**, **Shopify App Store**, **G2 / Capterra** (reseñas de 2–3★ en *"What do you dislike?"*)

**Señales de oro (Playbook Greg Isenberg / Unbundling):**
- **Huecos de precio gigantes:** gratis roto vs. plugin enterprise de $300–$3.000.
- **Extensiones/Plugins abandonados:** herramientas con **1.000 a 10.000+ usuarios** pero rating **~3★** y reseñas diciendo *"se rompió tras el último update y el autor no responde"*.
- **Cambios de modelo:** plugins que pasaron de gratis a suscripción cara por asiento (generan éxodo inmediato).
- **Auditoría "Spreadsheet & Slack":** procesos que las pymes hoy parchan a mano entre Excel, PDFs y WhatsApp/Slack.

### Paso 3 — Minería de Foros y Subreddits (Citas Literales + Links Verificables)
Ejecutá búsquedas dirigidas filtradas por 2024–2026 en Reddit y foros del software:

```text
site:reddit.com/r/<SUBREDDIT> ("is there a script" OR "is there a plugin" OR "is there a macro" OR "is there a LISP") 2025 OR 2026
site:reddit.com/r/<SUBREDDIT> ("automate" OR "tedious" OR "hours every week" OR "manually") 2025 OR 2026
site:reddit.com/r/<SUBREDDIT> ("alternative to <PLUGIN_CARO>" OR "too expensive" OR "stopped working") 2025 OR 2026
```

**Trucos de filtrado de alto valor:**
- **Regla de "pocos upvotes, muchos comentarios":** en Reddit, un hilo con pocos likes pero 30+ comentarios casi siempre indica un dolor real y urgente que genera debate operativo.
- **Pre-venta directa en la fuente:** guardar los links de los hilos exactos para volver luego y validar el MVP directamente con las personas que expresaron el dolor.
- **Requisito obligatorio de evidencia:** guardar y mostrar **citas literales / extractos fieles** de usuarios reales (con mención del subreddit/fuente, contexto y link directo al hilo o búsqueda exacta para auditarlo en 1 clic). Nunca inventar citas ni precios.

### Paso 4 — Validación Cruzada de Demanda (Upwork + Meta Ad Library)
- **Upwork / Fiverr:** Confirmar si empresas pagan hoy a humanos por tareas manuales dentro de ese software.
- **Meta Ad Library:** Buscar keywords del dolor en EE.UU. y España (usando filtro UE/DSA para alcance/demografía) y verificar si hay anuncios activos hace **>30–60 días**.

### Paso 5 — Puerta Técnica, Anti-Copia y Test *"¿Por qué no ChatGPT?"*
- Confirmar la puerta trasera técnica (MCP, scripting embebido, formato abierto).
- Diseñar explícitamente la separación **Puente Tonto Local + Cerebro Remoto (MCP HTTPS / API + Stripe)** para evitar copias.
- Definir el funnel recomendado (**Quiz**, **Mini-VSL de demo en vivo** o **Híbrido Quiz → Mini-VSL**).

### Paso 6 — Scoring (0–25) + Mini-Economía (Pricing, Costo API/Infra y SOM)
- Puntuar 1–5 en: **Frecuencia**, **Horas/dinero ahorrados**, **Puerta técnica**, **Hueco de precio / pago B2B**, **Replicabilidad + Defensibilidad**.
- Estimar: precio objetivo (licencia mensual/anual o setup), costo variable aproximado (API Claude + hosting), y tamaño de mercado alcanzable (**SOM** inicial realista).

---

## Entregables Obligatorios (Regla del Repo)

1. **Reporte visual en HTML con el sistema Monograph (`reportes/theme.css`) (OBLIGATORIO):** Guardar en `reportes/deep-dive-<slug-industria>.html` enlazando `<link rel="stylesheet" href="theme.css" />` (estética Stripe Press / FT: papel `#FFFBF5`, serif editorial + monospace tabular, secciones numeradas `01..06`, esquinas `2px`, **cero emojis decorativos** y cero estética AI oscura). Debe incluir:
   - **Sección visual "Cómo trabaja hoy alguien de este rubro"** (diagrama/comparativa visual Antes vs. Después + links a videos reales de YouTube del flujo).
   - **Citas literales** con fuente y links clickeables directos (sitios oficiales de plugins, Reddit/foros, YouTube).
   - **Tabla de plugins/competidores con precios verificados** (cifras alineadas a la derecha con `class="num"`).
   - **Arquitectura técnica anti-copia + Funnel + Score (0–25) + Mini-economía**.
2. **Enlazar el nuevo reporte** en `reportes/index.html`.
3. **Resumen liviano para agentes:** Guardar en `notas/deep-dive-<slug-industria>.md` (solo base de conocimiento interna).

---

## Automatización CLI incluida (Build 03 — Pain Radar)
Para acelerar la recolección de señales primarias en cualquier vertical antes de redactar el dossier:
```powershell
python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign --youtube "EasyCatalog InDesign"
```
- Mina hilos de Reddit vía **Arctic Shift API** rankeados por ratio de debate (`comentarios / max(upvotes, 1)`).
- Resuelve URLs directas verificadas de YouTube (`watch?v=...`), nunca páginas de búsqueda.
- Genera `pain-radar-data/<slug>/radar.json` y un borrador visual en `reportes/radar-<slug>.html`.
