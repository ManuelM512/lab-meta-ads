# Aprendizajes: Meta Ads con Claude Code (Curso Completo 2026)

- **Fuente:** [META ADS con CLAUDE: Curso Completo en Español (2026)](https://www.youtube.com/watch?v=rVnDx6aTovg) — Benjamín Cordero (3h 09m)
- **Transcripción completa:** [META-ADS-con-CLAUDE-Curso-Completo-en-Español-(2026)_rVnDx6aTovg.md](../transcripts/META-ADS-con-CLAUDE-Curso-Completo-en-Español-(2026)_rVnDx6aTovg.md)
- **Contexto real mostrado en el video:** Cuenta publicitaria real con >$80.000 USD/mes (~$2.500–$3.000/día) y >$500.000 USD invertidos históricamente para escalar *Imperio Agéntico* (comunidad de suscripción en Skool).

---

## 1. El 80/20 Financiero (antes de gastar $1)

No hace falta dominar cada botón técnico de Meta Ads (de eso se encarga el agente), pero sí la matemática del negocio:

- **Por qué se corren anuncios:** Comprar volumen predecible de atención ("ojos") hacia una oferta cuya tasa de conversión tiende a mantenerse estable (en su caso, ~1%).
- **CPA (Costo por Adquisición):** Cuánto te cuesta conseguir un cliente (o CPL si optimizas para leads). En su caso: ~$100 USD.
- **LTV (Lifetime Value):** Cuánto deja un cliente durante toda su vida en el negocio. En su caso: ~$370 USD.
- **CPA máximo teórico:** `LTV - Costo variable por unidad` (los costos fijos no entran en la fórmula).
- **Golden Ratio:** `LTV / CPA` (en su caso `370 / 100 = 3.7x`). Cuanto más alto, más margen y capacidad de escala.

---

## 2. Cómo piensa Meta y por qué el creativo lo es todo

- Meta vende **atención** mediante subasta. Sus intereses están alineados con los del anunciante: si ganas dinero con tus anuncios, inviertes más.
- Un buen creativo retiene atención → Meta consigue más inventario → tus costos bajan.
- **Por qué sube tu CPA:** Casi siempre por dos causas:
  1. **Fatiga creativa:** La misma persona ve el mismo anuncio repetidamente y lo ignora.
  2. **Fatiga de mercado:** Saturación del segmento/país actual.
- Como no se puede inventar mercado infinito, la palanca principal del curso es **renovar creativos de forma constante y sistemática**.

---

## 3. Arquitectura de la "Marketing Machine" en Claude Code

### Conexión a Meta
- **Meta Ads MCP (`https://mcp.facebook.com/ads`):** Permite leer métricas, auditar campañas, pausar/activar, crear campañas/adsets/ads y pedir reportes en lenguaje natural.
- **Graph API (System User Token):** Muchas cuentas todavía tienen restricciones para subir videos por MCP, y el MCP requiere re-autenticaciones periódicas. Solución que muestra en vivo: crear un **Usuario del Sistema** en *Business Settings*, asignarle los activos y generar un token con permisos `ads_read` y `ads_management` para automatizaciones desatendidas.
- **Contexto del proyecto:** Crear una carpeta dedicada (`Marketing Machine`) y cargarle toda la info del negocio: oferta, promesa/garantía, avatar, ángulos, métricas objetivo y reglas.

### Estructura minimalista de 3 campañas (todas con CBO)

Usa **CBO (Campaign Budget Optimization)** y **Advantage+** en lugar de microgestionar presupuestos por conjunto (ABO).

| Campaña | Rol / Etapa | % Presupuesto ref. | Qué va adentro |
| :--- | :--- | :--- | :--- |
| 🟢 **Laboratorio** | Testing (TOFU / tráfico frío) | ~40% | **1 Adset por formato** (videos Lego, gráficos, clips orgánicos, etc.). Todo creativo nuevo entra aquí. |
| 🟠 **Scaling (Escala)** | Escalar ganadores | ~40% | Anuncios que demostraron buen CPA en el Laboratorio. Se escalan hasta que se fatigan. |
| 🔴 **Remarketing** | Tráfico caliente (BOFU) | ~20% | Visitantes web, seguidores últimos 90 días, personas que vieron >3s de un video (trackeados con Pixel / Conversions API). |

> **Regla de oro operativa:** Nunca borres campañas manualmente (en el video borró por error su Laboratorio real en Ads Manager y perdió el aprendizaje histórico). Siempre **pausar/apagar** y operar con controles del agente.

---

## 4. Fábrica de Creativos (4 sistemas para volumen infinito)

### A. El "Lego System" (Videos modulares reales — sin avatares IA)
1. Grabar **una sola toma larga** de corrido con pausas claras:
   - **10 ganchos (hooks)**
   - **50 cuerpos modulares** (cada uno explica un beneficio, módulo o prueba distinta)
   - **Varios CTAs** (llamados a la acción)
2. Claude Code corta automáticamente la toma en piezas etiquetadas, concatena combinaciones en formato vertical (`1 hook + 3 cuerpos + 1 CTA`), agrega un título fijo arriba y sube tandas de 5 anuncios al Laboratorio.
3. Combinatoria base: `10 × 50 × 49 × 48 × 10 = +11 millones` de combinaciones posibles con una sola grabación.

### B. Fábrica de Imágenes y Variaciones con Higgsfield (vía MCP)
- Conecta **Higgsfield** a Claude Code para generar anuncios estáticos (1:1 y Stories 9:16) tomando como referencia un banco de formatos ganadores:
  - Fotos nativas de escritorio/entorno real
  - Diagramas / infografías simples
  - Comparativas de planes ("elige tu plan")
  - Tier lists y formatos estilo correo/mensaje
- Costo mostrado: **20 anuncios por <$1 USD** (~$0.03/imagen usando GPT Image 2.5).
- **Espía de competencia:** Pide a Claude investigar competidores en Meta Ad Library (ej. Alex Hormozi) y replicar sus ángulos/formatos adaptados a su oferta.
- **Herramientas extra de Higgsfield mencionadas:**
  - *Ad Multiplier:* cambia la remera o el fondo de un video ganador para refrescarlo sin volver a grabar.
  - *Hook Multiplier*, *Ad Resizer*, *Ad Localizer*, *Ad Strategist*, *Campaign Analyst*.
  - Sketches cómicos / tropos con IA orientados a tráfico frío (más caros de producir, útiles para atención TOFU).

### C. "Todo es un anuncio" (Laboratorio mixto)
- Mantener una carpeta donde se vuelca todo el material ya existente: clips de YouTube, reels orgánicos, llamadas de Zoom, podcasts, testimonios, capturas de clientes, B-roll.
- Un skill de Claude recorta piezas útiles, les agrega un **CTA explícito al final** y las sube a testear. Cualquier pieza orgánica puede volverse un *outlier*.

### D. Copy, *Always-on Titles* y Localización
- **Always-on Title:** Título fijo en la parte superior del video durante toda la duración. Se ve nativo/orgánico y permite generar variaciones infinitas de ángulos sobre el mismo video.
- **Problem Aware vs. Solution Aware:**
  - En **TOFU (frío)** el 80% compite hablando de la solución (*"crea tu agente IA"*). Convierte mejor hablar del **dolor** (*"estás contestando 1.000 WhatsApps a mano"*).
  - En **BOFU (remarketing)** se muestran soluciones, beneficios, pruebas sociales y testimonios.
- **Estructura base:** AIDA (Atención → Interés → Deseo → Acción) + **Callout directo** al avatar (*"Dueño de negocio que..."*) + **CTA explícito** (qué botón tocar y qué transformación obtiene).
- **Localización por país:** Adaptar jerga/copy por mercado (ej. *"tapado en pega"* en Chile, *"laburo"* en Argentina, *"chambear"* en México).

---

## 5. El Juez, Memoria de Aprendizaje y Piloto Automático

### Métricas minimalistas
- Para ventas: solo **CPA** y **CPM** (o **CPL** si el objetivo son leads).

### Reglas del Juez (auditoría cada mañana)
- **Apagar:** Si un anuncio en Laboratorio gasta `>$150` con `0` compras, o si su CPA promedio supera `$150` (en su cuenta real usa `$120` porque su CPA medio es `$100`).
- **Escalar:** Si logra **2 o más compras con CPA < $150**, migrarlo a la campaña de `Scaling`.
- **Multiplicar:** Pasar ganadores por *Ad Multiplier* para generar variaciones visuales.

### El error #1: NO aprender
- Incluso anunciantes que gastan cientos de miles de dólares prueban creativos sin registrar conclusiones.
- El Juez debe guardar en un registro/memoria qué ángulos, hooks, formatos y copies ganan o pierden, para que el aprendizaje sea **compuesto** en cada ciclo.

### Piloto Automático (Claude Code Routines)
- Programar una rutina diaria (local, en la nube o en un Mac Mini 24/7) que cada mañana:
  1. Audite el Laboratorio y ejecute apagados/ascensos.
  2. Registre los aprendizajes en memoria.
  3. Genere y suba 5 videos Lego + 5 gráficos nuevos.
  4. Entregue un reporte matutino.
- **Nivel de control:**
  - *Full auto:* viable para pymes/marcas personales ágiles.
  - *Human-in-the-loop:* ideal para marcas más estrictas (pre-aprobar ~30 creativos una vez por semana y dejar solo al Juez corriendo automático cada mañana).

---

## 6. Bonus: Campañas de Leads Baratos + Email Marketing
- Corre campañas optimizadas para leads a ~$0.16–$0.20 USD/correo usando un recurso gratuito (ej. curso gratis de Claude Code).
- Flujo: Anuncio → Landing simple pide email → Redirección a video de YouTube. Gana un suscriptor en la lista de correo **y** una vista en YouTube al mismo tiempo.
- El email marketing sigue generando una parte muy importante de sus ventas.
