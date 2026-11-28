# Guía de Espionaje de Competidores en Meta Ads y Aplicación por Área

Esta guía combina lo visto en el curso de Benjamín Cordero con investigación externa actualizada sobre **Meta Ad Library**, APIs/MCPs, scrapers, herramientas pro y estrategias de funnels aplicadas específicamente a las áreas de los audios y tus objetivos (consultoría de IA, infoproductos semi-automatizados, skills/MCPs, micro-apps y fisioterapia a futuro).

---

## Parte 1: Cómo funciona el espionaje de competidores en Meta Ads

### 1. Qué datos son públicos y qué señales revelan un anuncio GANADOR
La **Meta Ad Library** (`facebook.com/ads/library`) es pública y gratuita, pero **no muestra ingresos ni ROAS**. Para detectar ganadores reales se leen **señales de escala y supervivencia**:

1. **Longevidad (la señal #1):** Si un anuncio comercial lleva activo **30 a 90+ días**, casi seguro es rentable (nadie mantiene un anuncio perdiendo dinero por meses).
   - *Cuidado:* verificá que **no** tenga la etiqueta *"Low impression count"* (<100 impresiones); un anuncio viejo con menos de 100 impresiones suele ser un test abandonado, no un ganador.
2. **Escalado por múltiples variaciones:** Si un competidor repite el mismo *hook*, oferta o guion en 5+ versiones (distintos videos, colores, formatos o páginas regionales), esa oferta está validada.
3. **Volumen total de ads activos:** Una marca con 30–100+ anuncios activos simultáneos está invirtiendo fuerte y validando un funnel que paga el tráfico.
4. **El truco de la Unión Europea / UK (DSA):** Por la *Digital Services Act*, Meta está obligado a publicar datos extra en Europa/UK:
   - **Alcance estimado (Estimated Reach)**
   - **Desglose demográfico real (edad y género)**
   - **Países/regiones exactas**
   - **Archivo histórico de 1 año** (incluso de anuncios ya apagados; en EE.UU./LATAM desaparecen apenas los apagan).
   - *Cómo aprovecharlo:* aunque tu mercado sea LATAM o EE.UU., buscá marcas globales filtrando por **España, UK, Francia o Alemania** para desbloquear su audiencia real y sus anuncios históricos.

---

### 2. La trampa técnica que pocos cuentan: API oficial vs. Scraping/MCP

> **⚠️ Error común:** Intentar usar la API oficial de Meta Ad Library (`ads_archive`) para espiar competidores comerciales en EE.UU. o LATAM.

| Método | Requiere verificación Meta | Comerciales UE/UK | Comerciales EE.UU./LATAM | Datos de gasto/alcance |
| :--- | :--- | :--- | :--- | :--- |
| **API oficial (`ads_archive`)** | Sí (DNI + 2FA + App Meta) | Sí (sin gasto) | ❌ **Devuelve vacío** (solo políticos) | Solo políticos |
| **Meta Ad Library Web (manual)** | No | Sí (+ Reach/Demo DSA) | Sí | Solo Reach DSA en UE/UK |
| **MCP con Playwright (local)** | No | Sí | Sí | Lo que expone la web |
| **Apify Scrapers + Agente IA** | No | Sí | Sí | Lo que expone la web + tracking histórico propio |
| **Herramientas Pro (Foreplay / Atria / AdSpy)** | No | Sí | Sí | Estimaciones propias + archivo permanente |

**Conclusión práctica:**
- El **MCP oficial de Meta (`https://mcp.facebook.com/ads`)** sirve para operar **tu propia cuenta** (métricas, subir ads, pausar, escalar).
- Para **espiar competidores en EE.UU. y LATAM** desde Claude/Antigravity necesitás un **scraper web / MCP basado en navegador (Playwright)**, **Apify** o un **MCP de terceros** (como Atria o Adspo).

---

### 3. Qué necesitás para hacerlo (3 niveles según presupuesto)

#### Nivel 1 — Arranque inmediato ($0 USD, manual inteligente)
- **Qué necesitás:** Navegador + Meta Ad Library + Notion/Sheets + (opcional) SimilarWeb / TikTok Creative Center.
- **Cómo usarlo:**
  1. No busques términos genéricos (*"curso IA"*). Usá **keywords estructurales de copy** (ver Parte 2).
  2. Filtrá por **Activos** y revisá fecha de inicio (>30 días).
  3. Chequeá también **España/UE** para ver alcance y demografía real.
  4. Hacé siempre un **Funnel Teardown completo** (no mires solo el anuncio: hacé clic y mapeá landing, precio, order bump, upsell y secuencia de emails).

#### Nivel 2 — Espía Automatizado con Claude Code / Agente IA (~$0 a $25 USD/mes) — *Recomendado para ustedes*
Dos caminos fáciles de montar (sobre todo teniendo perfil técnico en el equipo):

- **Opción A (Local gratis con Playwright MCP):**
  - Instalar un servidor MCP open-source de Meta Ad Library con Playwright (ej. `facebook-ads-library-mcp`) o armar un script propio en Python/Playwright que lea la librería pública y lo exponga como tool/skill al agente.
  - Beneficio: $0 en suscripciones; le pedís al agente *"Buscá los últimos 30 anuncios activos de [competidor/keyword], filtrá los que lleven >30 días y armame una tabla con Hook, Dolor, Oferta, Formato, Landing y CTA"*.

- **Opción B (Escalable y estable con Apify + LLM Vision):**
  - Usar un Actor de **Apify** (ej. `automation-lab/facebook-ads-library` o `leadsbrary/meta-ads-library-scraper`) programado 1 vez por semana (o disparado desde n8n / script Python).
  - Pipeline automático:
    1. Scrapea 15–30 competidores o keywords objetivo.
    2. Filtra solo ads activos con **>14–30 días** (descarta tests fallidos).
    3. Pasa el copy + imagen/frames del video por un **modelo con visión (Claude / Gemini)**.
    4. Genera una matriz en Markdown/CSV/Notion con: `Competidor | Días activo | Hook (3s) | Ángulo psicológico | Nivel de conciencia (Problem/Solution) | Oferta + Precio | Landing | Formato visual | Ideas para replicar`.
    5. Descarga los assets antes de que el competidor los apague (tu propio *swipe file* permanente).

#### Nivel 3 — Stack Pro (si escalan inversión o atienden clientes)
- **Foreplay (~$49+/mes):** Extensión de Chrome para guardar anuncios de Meta/TikTok/LinkedIn en tableros permanentes (no se pierden cuando los apagan) + creador de briefs.
- **Atria AI:** Base de datos de Meta + TikTok con etiquetado automático por hook/ángulo/oferta y **conector MCP nativo** para consultar desde agentes IA.
- **AdSpy (~$149/mes):** Ideal para infoproductos y B2C porque permite **buscar texto dentro de los comentarios** de los anuncios (ej. *"dónde compro"*, *"precio"*, *"link"*) y detectar ofertas explotando.

---

### 4. Checklist de "Funnel Teardown" (el anuncio es solo el 30%)

Cada vez que detectes un ganador (>30 días activo), documentá 4 capas:
1. **Creativo (los primeros 3 segundos):** ¿Es *talking head*, grabación de pantalla tipo Loom, gráfico comparativo, UGC, clip orgánico con *always-on title*? ¿Qué dolor nombra primero?
2. **Landing Page:** ¿Qué promesa está *above the fold*? ¿Qué prueba social usa (capturas de X/WhatsApp, ratings, casos con números)? ¿Cuánta fricción tiene el registro/checkout?
3. **Arquitectura de Oferta y Monetización:**
   - Infoproducto: ¿Tripwire ($9–$47) + Order Bump ($19–$39) + OTO/Upsell ($97–$297)? ¿O Lead Magnet gratis + email/webinar?
   - Micro-app: ¿Free trial con/sin tarjeta, suscripción anual con descuento, créditos o Lifetime Deal (LTD)?
   - B2B: ¿Auditoría gratis, calculadora interactiva, diagnóstico o Instant Form con calificación?
4. **Post-registro:** Dejá un email secundario para recibir su secuencia de correos y ver cómo convierten en el backend (recordá el consejo de Benjamín: gran parte de la plata está en el email marketing).

---

## Parte 2: Cómo aplicarlo a tus áreas y las de los audios

### La ventaja de la dinámica de a 2 (del Audio 2)
En los audios queda clarísimo un superpoder que pocos tienen:
- **Investigación + Estrategia + Operación de Marketing:** Espía Meta Ad Library y fuentes de demanda en EE.UU./España/LATAM → detecta ofertas y dolores que **ya están convirtiendo** → arma oferta, ángulos y corre el Laboratorio diariamente.
- **Build técnico rápido (Manuel):** Construye rápido el MVP, web app, skill o MCP **solo después de que la demanda fue validada con data real** (cero programar a ciegas esperando viralidad orgánica).

---

### Área 1: Infoproductos semi-automatizados
*Objetivo:* Flujo de caja rápido con ofertas low-ticket ($17–$67) o *Self-Liquidating Funnels (SLF)* donde los anuncios se pagan solos el Día 1.

- **Dónde y qué espiar:**
  - Espiá primero **EE.UU. y España** (suelen ir 6–18 meses adelantados a LATAM en formatos y ofertas) y después compará saturación en LATAM.
  - **Keywords de búsqueda en Ad Library:**
    - EN: `"the exact system"`, `"steal my"`, `"workbook"`, `"toolkit"`, `"prompt pack"`, `"blueprint"`, `"without coding"`, `"free workshop"`.
    - ES: `"el sistema exacto"`, `"plantillas"`, `"guía paso a paso"`, `"sin saber programar"`, `"en menos de"`, `"copia y pega"`, `"taller gratuito"`.
- **Qué detectar:** Productos digitales simples (guías, packs de plantillas, mini-cursos, sistemas en Notion/Excel/IA) con >45 días activos, y **revisá el checkout** para copiar la estructura de **Order Bump + OTO** (ahí está el margen real para que `LTV > CPA`).
- **Cómo aplicar la Marketing Machine:**
  - **Producción semi-automatizada:** Usá IA para acelerar guiones, diseño de PDFs/workbooks, páginas de venta y secuencias de email, manteniendo siempre un diferencial práctico real (plantillas ejecutables, casos reales, videos cortos de uso) para no vender "humo genérico" que dispare reembolsos.
  - **Campañas:** Optimizar directo al evento **Purchase** (no clics ni carrito). Laboratorio CBO con 1 adset de **gráficos estáticos (Higgsfield)** + 1 adset de **videos cortos demostrando el contenido por dentro** (versión adaptada del formato *"Qué hay adentro"* de Benjamín).
  - **Alternativa de bajo riesgo:** Campaña de leads baratos ($0.15–$0.30) ofreciendo una parte gratis (ej. 1 plantilla o mini-guía) → página de gracias con oferta low-ticket inmediata ($19–$29) + secuencia de 7 emails.

---

### Área 2: Packs de Skills, MCPs y kits técnicos de Claude por nicho
*Objetivo:* Monetizar la capacidad técnica del equipo vendiendo piezas listas para usar (skills, MCPs, scripts/workflows) sin competir solo por horas.

- **Trampa a evitar (clave):** En tráfico frío (TOFU) **no vendas "un MCP de Claude"**. El público *Solution Aware* que busca "MCP" es chico y muchas veces técnico (se lo arma solo). Vendé el **resultado de negocio para un nicho** (*Problem Aware*), donde el MCP/Skill es el motor invisible.
  - *Mal:* "Pack de 5 MCPs y Skills para Claude Code".
  - *Bien:* "El sistema que audita tus anuncios / cotizaciones / facturas / leads de inmobiliaria cada mañana en 2 minutos (instalable en 10 min)".
- **Qué espiar en Meta Ad Library:**
  - Creadores y vendedores de plantillas de **n8n, Make, Zapier, Notion, Excel, GoHighLevel** y comunidades de IA (en EE.UU. y España).
  - **Keywords:** `"automate your"`, `"plug and play"`, `"workflow"`, `"for agencies"`, `"for real estate"`, `"para agencias"`, `"para inmobiliarias"`, `"ahorra horas"`, `"sin contratar"`.
- **Escalera de valor ideal para este formato:**
  1. **Front-end ($27–$79):** Kit/Skill/MCP empaquetado + video de instalación paso a paso (compra rápida, escala con ads).
  2. **Upsell / Done-For-You ($300–$1.500):** *"¿No querés instalarlo vos? Te lo configuramos en tu empresa en 48 horas"* → **puente directo a tu consultoría de IA**.

---

### Área 3: Micro-apps / Web apps útiles (Micro-SaaS / Consumer Apps)
*Objetivo:* Crear apps chicas y útiles (como menciona el audio) que no dependan de "pegarla viral", sino que crezcan de forma predecible con anuncios pagos.

- **Regla de oro antes de escribir 1 línea de código:** Encontrá al menos **3 micro-apps en Meta Ad Library que lleven >60 días corriendo ads**. Eso demuestra que el dolor existe y que el LTV paga el costo de adquisición en Meta.
- **Qué espiar:**
  - **Keywords:** `"alternative to"`, `"stop paying for"`, `"finally a tool that"`, `"track your"`, `"AI-powered"`, `"meet your AI"`, `"chrome extension"`, `"iOS app"`, `"in just 5 minutes"`.
  - **Filtro UE obligatorio:** Revisá su alcance en España/Francia/UK para ver qué rango etario y género realmente las consume.
  - **Monetización a copiar:** Fijate si usan **Lifetime Deal ($39–$79)** para recuperar el CPA rápido al inicio, o **plan anual con descuento / trial de 7 días**.
- **Creativos que ganan en micro-apps:**
  - **Screen-recording tipo Loom (15–30s):** Mostrar el proceso tedioso actual (3 segundos) → clic en tu app → resultado instantáneo.
  - **UGC simple / Always-on title:** *"La app que reemplaza 3 horas de [tarea odiosa]"*.
- **Cómo cerrar el ciclo de a dos:** Tu socio detecta 5 micro-apps ganadoras en EE.UU. que no tengan versión bien localizada en español (o que tengan quejas claras en reviews) → arman un **test de humo** (landing + 5 creativos en Laboratorio con $50–$100 para medir interés/pre-ventas) → si valida, vos construís el MVP en 1–2 semanas.

---

### Área 4: Servicios de Consultoría de IA (B2B — tu foco principal a explorar)
*Objetivo:* Conseguir clientes B2B de ticket medio/alto ($1.500–$10.000+) de forma predecible.

- **Regla #1 de Meta Ads B2B:** **No pidas "Agendá una llamada" en tráfico frío.** A menos que tengas marca personal muy fuerte, el costo por llamada se dispara y entran curiosos sin presupuesto.
- **Qué espiar:** Agencias de automatización IA, consultores de RevOps, CRM y operaciones en EE.UU., UK y España.
  - **Keywords:** `"AI audit"`, `"AI readiness"`, `"B2B founders"`, `"still manually"`, `"operational bottleneck"`, `"automatiza tu empresa"`, `"para dueños de negocio"`, `"ahorra 20 horas"`.
- **Funnel B2B validado (Zero-Trust to Pipeline):**
  1. **TOFU (Problem Aware):** Video *talking head* directo o *Loom* mostrando una automatización real que construyeron (ej. *"Cómo automatizamos el seguimiento de leads / reportes / atención de un negocio sin sumar personal"*).
  2. **Conversión intermedia (baja fricción + filtro):** Ofrecer un **Diagnóstico / Calculadora de ROI IA** o un **Case Study detallado** vía *Meta Instant Form* o landing corta con **3–4 preguntas de calificación** (rubro, tamaño de equipo, facturación aproximada, cuello de botella principal).
  3. **CAPI + CRM (diferencial técnico):** Devolver a Meta mediante **Conversions API** solo los leads que califican como **SQL** (no todos los formularios). Así el algoritmo aprende a buscar decisores reales.
  4. **Remarketing (BOFU):** Anuncios mostrando casos concretos, demos cortas de 30s, testimonios y recién ahí invitación directa al calendario.
- **Sinergia brutal con las otras áreas:** Tus infoproductos (Área 1) y kits de Skills/MCPs (Área 2) funcionan como **imán de clientes B2B**: el dueño de negocio que te compra un kit de $49 y ve que funciona, te contrata la consultoría de $2.500 para implementarlo en toda su empresa.

---

### Área 5: Fisioterapia (Pauli — para etapa futura)
Cuando decidan activarlo, tienen **dos caminos distintos** para espiar y probar:

1. **Clínica / Consultas locales (tráfico geolocalizado):**
   - Espiar clínicas de fisioterapia/kinesiología en España, Argentina, Chile y Uruguay con ads >30 días (dolor lumbar, cervical, lesiones deportivas, suelo pélvico).
   - Creativos: formato *"Todo es un anuncio"* — clips cortos de Pauli explicando 1 error común o 1 ejercicio simple + *always-on title* (*"¿Te duele la espalda baja al levantarte?"*) + CTA directo a WhatsApp / agenda de primera evaluación.
2. **Infoproducto / Programa online de movilidad o alivio de dolor (sin techo geográfico):**
   - Espiar programas en EE.UU./España (*"5-minute morning routine for back pain"`, `"fix your posture"`*).
   - Ideal para aplicar el **Lego System** (10 hooks de dolores específicos + 30 clips cortos de ejercicios/explicaciones + CTAs) apuntando a un programa low-ticket ($27–$47) o membresía.

---

## Parte 3: Plan sugerido de primeros 14 días (sin dispersarse)

Para no intentar atacar las 5 vetas a la vez, la secuencia más inteligente para ustedes es:

1. **Días 1–3 (Montar el Radar Espía):**
   - Definir 2 vetas iniciales (por ejemplo: **Infoproducto/Kit de IA** para caja rápida + **Consultoría de IA** como back-end high-ticket, o **Micro-app** validada).
   - Configurar un script/MCP de espionaje (Playwright local o Apify) y hacer el primer barrido de **20 competidores en EE.UU. y España**.
2. **Días 4–6 (Funnel Teardown y Selección):**
   - Filtrar los **5–10 anuncios con >30 días activos**.
   - Desarmar sus landings, precios, order bumps y ángulos en una tabla comparativa.
   - Elegir **1 sola oferta ganadora** para adaptar y validar primero (vos construís el asset/MVP acotado solo tras esta decisión).
3. **Días 7–10 (Montar la Marketing Machine mínima):**
   - Conectar cuenta de Meta Ads vía MCP + token Graph API (System User).
   - Crear solo las **3 campañas CBO en pausa** (Laboratorio, Scaling, Remarketing) e instalar Pixel + CAPI.
   - Producir la primera tanda: **10 gráficos estáticos** (replicando ángulos ganadores espiados) + **5 videos cortos** (Lego System o screen-recordings/Loom con *always-on title*).
4. **Días 11–14 (Lanzar Laboratorio + El Juez):**
   - Prender Laboratorio con presupuesto controlado de testing.
   - Definir tu CPA máximo y correr la primera auditoría del Juez guardando los aprendizajes en memoria para iterar la semana 3.
