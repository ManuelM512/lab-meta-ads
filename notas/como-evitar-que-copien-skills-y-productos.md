# Cómo hacer difícil que nos copien Skills, MCPs, Micro-apps e Infoproductos

En 2026, con herramientas como Claude Code y Cursor, **cualquier UI o script local suelto se puede clonar en un fin de semana**. Si vendés un `SKILL.md` y un script de Python en un `.zip`, el primer comprador puede subirlo a un grupo de Telegram en 5 minutos.

Para defender tus soluciones hay que combinar **3 capas**: protección técnica real, diseño de producto y *moats* estructurales.

---

## Capa 1: Protección Técnica para Skills y MCPs de Claude

### 1. Nunca entregues el "cerebro" en local (`stdio`): usá MCP Remoto (`HTTP/SSE`)
- **El problema del MCP local (`stdio`) o `.md` suelto:** Todo el código, prompts, cálculos y reglas quedan expuestos en la máquina del cliente. Un *license key* verificado en un script local de Python/Node se borra en 10 segundos.
- **La solución (Remote MCP Server + OAuth 2.1 / Tokens):**
  - Alojá el servidor MCP en tu propia infraestructura (HTTPS / Streamable HTTP).
  - Claude Desktop / Claude Code se conecta a tu endpoint remoto autenticándose vía **OAuth 2.1** (estándar oficial de MCP) o un **token efímero** emitido tras validar la suscripción activa en **Stripe**.
  - Tu servidor verifica la suscripción y permisos (`scopes`) en cada llamada a una *tool* antes de ejecutarla. Si un usuario cancela o filtra sus credenciales, revocás el acceso al instante.

### 2. Arquitectura "Puente Tonto Local + Cerebro en la Nube" *(clave para software de escritorio como AutoCAD, Revit, Excel, InDesign)*
Cuando la solución **necesita** tocar un programa local en Windows/Mac (como AutoCAD COM, archivos locales o plugins de Adobe), no pongas la inteligencia en la máquina del cliente:
- **En la máquina del cliente ("Puente Tonto"):** Un binario liviano compilado (**Go, Rust, C# o Python compilado con Nuitka**) que *solo* expone primitivas tontas y seguras (`read_layers`, `draw_polyline`, `insert_block`, `read_cells`). No tiene prompts, ni fórmulas de ingeniería, ni normativas, ni lógica de negocio.
- **En tu servidor ("El Cerebro"):** Ahí viven las reglas de dominio, cálculos normativos, bibliotecas de bloques/plantillas, validación de errores y la orquestación de pasos. El puente local consulta a tu API con un token efímero de sesión (validado contra Stripe) para recibir las instrucciones exactas a ejecutar.
- **Resultado:** Incluso si alguien intenta copiar el ejecutable local, sin una suscripción activa es una cáscara vacía que no sabe qué hacer.

### 3. Control contra cuentas compartidas ("softlifting") y abuso
- **Tokens efímeros cortos** (OAuth con *refresh token*) en vez de API keys eternas pegadas en un JSON.
- **Límites de concurrencia y tasa (*rate-limiting*):** Usar un API Gateway (ej. Zuplo, Cloudflare Workers o proxy propio) que limite llamadas simultáneas, detecte IPs/máquinas abusivas y mida consumo (*metering* por plano/documento procesado).
- **Watermarking invisible en outputs:** En plantillas, reportes o archivos generados (DXF metadata, propiedades de `.docx`/`.xlsx`/`.pdf`), embeber un ID de licencia discreto permite rastrear el origen si alguien revende tus archivos.

---

## Capa 2: Protección para Infoproductos y Kits Digitales

Un PDF o carpeta de videos estática siempre es fácil de piratear. La forma moderna de blindarlo no es DRM molesto (que solo frustra al cliente honesto), sino **acoplar el infoproducto a algo vivo**:

1. **Incluí una herramienta viva con login:** Que el infoproducto traiga acceso a una calculadora web, generador, o servidor MCP remoto incluido en el pago. El PDF se puede reenviar; el acceso autenticado a la herramienta, no.
2. **Actualizaciones continuas:** En IA y software, un método de hace 6 meses queda obsoleto. El comprador paga por tener siempre la versión actualizada (v2, v3, nuevos prompts/conectores).
3. **Comunidad / Feedback / Plantillas curadas en evolución:** Quien piratea un curso viejo se pierde las sesiones, correcciones y nuevas plantillas.

---

## Capa 3: Moats Estructurales (los más difíciles de copiar en 2026)

Aunque un competidor intente reescribir tu producto desde cero viendo tus demos, estos 5 *moats* son muy difíciles de replicar rápido:

1. **Integración profunda sin cambio de contexto (*No-Context-Switch*):**
   Estar metido adentro del software diario (AutoCAD, Revit, Excel, ERP local, InDesign, Word) con instalador 1-clic y manejo de edge cases reales (versiones distintas de Windows/AutoCAD, formatos raros de PDFs bancarios) requiere meses de fricción real con usuarios que un clonador de fin de semana no tiene.
2. **Conocimiento hiper-local y regulatorio ("lo aburrido"):**
   Normativas locales de Uruguay/Argentina/Chile/España (cálculo térmico, eléctrico, códigos municipales, formatos exactos de Memory/Zeta/Tango/Siigo, partidas NCM de aduana). Las big tech y los clonadores globales no se meten en mercados locales complejos porque les parecen chicos; para un equipo ágil son minas de oro blindadas.
3. **Mantenimiento continuo como ventaja (el clon viejo se rompe):**
   Cada vez que cambian APIs, modelos de IA, versiones de AutoCAD/Adobe o resoluciones impositivas, las copias pirateadas dejan de funcionar en 3–6 meses. Tu licencia activa incluye compatibilidad garantizada.
4. **Loop de datos y contexto del cliente (*Data Flywheel*):**
   Si tu herramienta recuerda las capas, bloques, estilos, criterios de precios o *playbooks* históricos de cada estudio/empresa, el costo de pasarse a un clon nuevo es altísimo porque tendría que re-entrenar todo desde cero.
5. **Velocidad de distribución (tu Marketing Machine):**
   Copiar un producto es relativamente fácil; copiar un **funnel optimizado (Quiz + VSL)**, meses de aprendizajes en **Meta Ads (El Juez)**, decenas de creativos ganadores y casos de estudio reales de clientes es muchísimo más difícil. **En 2026, la distribución y la marca son la mitad del moat.**

---

## Regla práctica: cuándo proteger y cuándo NO sobre-ingenierizar

- **En fase de validación (primeros 10–30 clientes):** No pierdas 2 meses armando DRM complejo ni infra enterprise antes de saber si el mercado paga. Validá primero el dolor y la oferta (incluso con instalación guiada o servicio productizado).
- **Apenas valida (cuando empezás a escalar con Meta Ads):** Migrá el cerebro a **MCP Remoto / API con licencia vinculada a Stripe**, dejá en local solo el puente compilado liviano, y pasá de pago único barato a **licencia anual o suscripción mensual** respaldada por actualizaciones continuas.
