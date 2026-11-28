# Investigación: Descubrimiento de Problemas y Consultoría de IA

Documento de referencia para detectar problemas reales con evidencia de pago antes de construir soluciones (infoproductos, skills/MCPs de Claude, micro-apps o servicios productizados de IA).

---

## Parte 1: Cómo descubrir problemas reales (Problem Discovery)

La regla de oro para no programar ni crear infoproductos en el vacío es **no inventar problemas**: buscar lugares donde la gente **ya se queja con furia** o **ya está pagando dinero** por resolverlo de forma ineficiente.

### A. Para Micro-apps / Web apps y Skills / MCPs de Claude

Ambos productos resuelven el mismo tipo de oportunidad: **tareas repetitivas, caras, lentas o mal resueltas por software existente**.

#### 1. Upwork y Fiverr Mining (la fuente #1 para Skills/MCPs y Micro-apps)
- **Por qué funciona:** Son empresas publicando **explícitamente** tareas manuales por las que ya están dispuestas a pagarle a un humano. Si un trabajo manual de 5–10 hs/semana aparece 40 veces en Upwork, eso es un Skill/MCP empaquetado o una Micro-app validada.
- **Qué buscar:** `"data entry"`, `"PDF parsing"`, `"weekly report"`, `"manual reporting"`, `"sync CRM"`, `"scrape"`, `"clean spreadsheets"`, `"Zapier"`, `"Make.com"`, `"reconcile invoices"`, `"lead enrichment"`.
- **Herramientas:** Extensiones como **Instant Data Scraper**, **Simplescraper**, **Bardeen**, **Octoparse** o un scraper simple con **Apify / Playwright** → exportar 200 avisos a CSV y pedirle a Claude que agrupe los 10 dolores repetitivos con mayor presupuesto.

#### 2. Reseñas de 1 a 3 estrellas en G2, Capterra, Chrome Web Store, Shopify App Store y App Store
- **Por qué funciona:** La estrategia de *Unbundling* (desempaquetar) consiste en tomar un software gigante y caro (HubSpot, Salesforce, Zendesk, Notion, Asana, softwares contables/inmobiliarios) y leer las reseñas de **1 a 3 estrellas dejadas por pymes o freelancers**.
- **Frases señal:** *"too expensive for small teams"*, *"bloated"*, *"I only use 10% of the features"*, *"wish it integrated with..."*, *"clunky UI"*, *"support never fixed..."*.
- **Oportunidad directa:**
  - Si se quejan de falta de integración o exportación tediosa → **Skill / MCP de Claude o conector específico**.
  - Si se quejan de precio/complejidad cuando solo necesitan 1 función → **Micro-app enfocada en esa sola función** (ej. *"[Competidor gigante] pero solo para hacer X, por $19/mes"*).
- **Herramientas:** **Instant Data Scraper** (Chrome, gratis) + Claude para clusterizar quejas; **Sensor Tower / AppMagic** si se evalúan consumer apps móviles.

#### 3. Marketplaces de Plugins de Software Tradicional (mina de oro subestimada)
- Revisar **Autodesk App Store** (plugins de AutoCAD/Revit), **Adobe Exchange** (Premiere/InDesign/Illustrator), **Microsoft AppSource** (add-ins de Excel/Word), **QGIS Plugins**, **Shopify App Store**.
- Si miles de personas pagan $20–$300/año por un plugin feo de 2014 que automatiza una tarea aburrida, ahí hay una demanda validada para una mini-solución moderna con Claude.

#### 4. Reddit Mining y Foros Técnicos (frustración humana sin filtro)
- **Subreddits de alto valor:** `r/smallbusiness`, `r/Entrepreneur`, `r/agencies`, `r/accounting`, `r/realestate`, `r/shopify`, `r/ecommerce`, `r/excel`, `r/freelance`, `r/microsaas`, `r/AutoCAD`, `r/Revit`, `r/QGIS`, `r/InDesign`, `r/premiere`.
- **Búsquedas exactas:** `"I hate how"`, `"is there a tool that"`, `"is there a script/macro/LISP/plugin"`, `"alternative to"`, `"manually doing every week"`, `"willing to pay for"`.
- **Herramientas:**
  - **BigIdeasDB:** Agrega automáticamente quejas de Reddit, G2, Capterra, Upwork y App Stores y las puntúa por demanda.
  - **SaaS Miner / Micro-SaaS Idea Finder** (extensiones de Chrome para minar hilos de Reddit/G2 en 1 clic).
  - **Reddit Comment Scraper** o script propio en Python (`PRAW` / endpoints JSON) + Claude.

#### 5. El filtro anti-humo de 2026: el test *"¿Por qué no lo hacen en ChatGPT/Claude?"*
Antes de construir cualquier micro-app o skill/MCP, pasarlo por este filtro. Solo tiene sentido si aporta al menos **1 de estas 4 cosas** que un prompt suelto no resuelve bien:
1. **Conexión directa al software/archivos del trabajador** (AutoCAD, Excel, ERP, Word, InDesign, CRM, APIs con auth persistente).
2. **Ejecución automática en segundo plano** (cron jobs, webhooks, monitoreo 24/7).
3. **UI o instalador sin fricción** para alguien no técnico (que no quiere abrir una terminal ni copiar/pegar prompts).
4. **Flujo determinista + conocimiento de dominio local** (normativas, formatos contables/aduaneros locales, plantillas exactas, cálculo verificado).

---

### B. Para Infoproductos y Nichos Rentables

> **Regla de 2026:** La información genérica ya vale $0 (la IA la regala). Los infoproductos que venden hoy venden **implementación, atajos, plantillas ejecutables, sistemas curados o pertenencia**.

1. **Hotmart Marketplace (LATAM y España):** Filtrar por **Más Calientes (Temperatura)** y **Más Queridos**. Si un producto mantiene temperatura alta por meses, significa que productores y afiliados están pagando Meta Ads rentables.
2. **Gumroad, Whop y Skool Directories:** Buscar micro-nichos con alto volumen de ventas/reviews (Gumroad) o comunidades de $30–$150/mes activas (Skool/Whop = dolor urgente y recurrente).
3. **Amazon Books / Kindle (reseñas de 2 y 3 estrellas):** Saltear las de 5 estrellas y buscar quejas como *"muy teórico, faltaron planillas/checklists/paso a paso"* o *"desactualizado"*. Eso dicta el infoproducto práctico exacto.
4. **Meta Ad Library + TikTok Creative Center + Comentarios de YouTube:** Confirmar si hay anunciantes corriendo el ángulo hace **>30–60 días** y minar preguntas repetidas en comentarios.

---

### C. Cómo automatizar el "Radar de Problemas"

Se puede armar en 1–2 días un **script/skill en Claude Code (Python + Apify/Playwright + Claude)** que cada semana:
1. Raspee 100 avisos nuevos de Upwork + 50 hilos de subreddits objetivo + anuncios >30 días de 15 páginas en Meta Ad Library.
2. Clasifique cada hallazgo en una tabla:
   `Problema | Industria/Nicho | Software involucrado | Evidencia de pago | Formato ideal (Skill-MCP / Micro-app / Infoproducto) | Complejidad (1-5) | Ángulo Problem-Aware`
3. A partir de ese radar se seleccionan las 2–3 mejores oportunidades para validar demanda antes de desarrollar a fondo.

---

## Parte 2: Qué implicaría ofrecer Consultoría de IA (B2B)

### 1. La realidad operativa (por qué la consultoría a medida tradicional quema)
- **Murió el generalista:** Las empresas ya no pagan tickets altos por workshops genéricos de prompts ni wrappers simples. Exigen impacto medible en **P&L** (ahorro de horas/costos o más ventas) y foco vertical.
- **Fricción comercial y técnica:** Ciclos de venta de 30–90 días, llamadas de descubrimiento, datos sucios del cliente (Excel rotos, CRM desordenado), *scope creep* y mantenimiento constante cuando cambian APIs o modelos.

### 2. El modelo rentable y escalable (3 capas productizadas)

| Etapa | Qué se vende | Precio típico de referencia | Por qué funciona |
| :--- | :--- | :--- | :--- |
| **1. Auditoría IA Paga** | Diagnóstico de 1–2 semanas: mapeo de cuellos de botella, revisión de datos y roadmap con ROI. | **$1.500 – $5.000** (pyme/mid-market; más alto en EE.UU.) | Filtra curiosos, paga el tiempo de análisis y deja vendida la implementación. |
| **2. Servicio Productizado** | 2 o 3 sistemas ya estandarizados (ej. *AutoCAD + Claude para HVAC*, *Conciliación contable*, *Triaje de leads + CRM*) con alcance cerrado. | **$3.500 – $12.000** setup fijo | El 70–80% ya está construido y reutilizable; margen alto y entrega rápida. |
| **3. Retainer Obligatorio** | Monitoreo, mantenimiento de APIs/prompts, ajustes menores y soporte mensual. | **$1.000 – $3.000+/mes** | Convierte proyectos puntuales en ingreso recurrente y cubre cambios en modelos/APIs. |

- **Puente con los productos digitales:** Un **kit de Skills/MCPs ($49–$199)** o **infoproducto vertical** vendido por Meta Ads funciona como puerta de entrada paga: el profesional/empresa que lo compra y ve el ahorro de horas pide la implementación a medida (*Done-For-You*).
