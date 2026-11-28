# Oportunidades: Claude dentro del Software Diario de Industrias Tradicionales ("La Fórmula AutoCAD")

## La tesis central

Ya demostraste algo enorme en la práctica: **conectar Claude a AutoCAD para técnicos/ingenieros de acondicionamiento térmico (HVAC)** para que dibuje planos directamente dentro del programa que ya usan y les ahorre horas de trabajo mecánico.

Ese mismo patrón existe en **docenas de industrias tradicionales** donde profesionales bien pagos pasan el 40–70% de su semana haciendo trabajo estructurado y repetitivo adentro de software pesado o viejo.

### Por qué este ángulo es superior a vender "apps de IA genéricas"
1. **Cero fricción de adopción:** El trabajador **no tiene que cambiar de programa** ni migrar sus datos a una app nueva. Sigue abriendo su AutoCAD, Excel, InDesign, Premiere, QGIS o Word — pero ahora Claude opera adentro.
2. **ROI inmediato y tangible:** No vendés "inteligencia artificial"; vendés *"terminar en 10 minutos el plano/presupuesto/catálogo/conciliación que hoy te lleva 6 horas"*.
3. **Barrera real (pasa el test *"¿por qué no usar ChatGPT?"*):** Un chat en el navegador no puede tocar capas en AutoCAD, modificar un timeline en Premiere, editar un `.docx` con control de cambios ni generar un `.dxf` de corte CNC.
4. **Puerta trasera técnica casi siempre disponible:** Casi todo software industrial tiene al menos una vía por la cual Claude puede controlarlo:
   - **MCP nativo o comunitario** (AutoCAD, Revit, Blender, Figma, QGIS, Excel, SolidWorks/ForgeMCP).
   - **Scripting embebido** (AutoLISP/.NET, Python API en Blender/QGIS/DaVinci/FreeCAD, ExtendScript/UXP en Adobe, VBA/Office Scripts en Office, COM en Windows).
   - **Formatos abiertos / estructurados** que Claude lee y genera directo (`.dxf`, `.ifc`, `.svg`, `.xlsx`, `.docx`, `.pptx`, `FCPXML`/`.edl`, `.geojson`/`.kml`, `.kicad_pcb`, `.csv`/`.xml` de ERPs).

---

## Catálogo de 15 oportunidades en industrias variadas

### 1. Ingeniería MEP: Eléctrica, Sanitaria y Detección de Incendios *(extensión directa de tu caso HVAC)*
- **Software:** AutoCAD / Revit / DIALux + Excel.
- **Flujo actual doloroso:** Reciben el plano arquitectónico en DWG, calculan cargas/cañerías/rociadores en Excel según normativa local y pasan días dibujando bloques, recorridos, capas, etiquetas y armando el cómputo de materiales a mano.
- **Mini-solución con Claude:** Lee el plano base + tabla de ambientes/normativa → calcula dimensionamientos, inserta bloques/capas/rutas en AutoCAD o Revit y escupe la planilla de materiales en Excel.
- **Conexión técnica:** AutoCAD/Revit MCP, AutoLISP, `.NET API`, `ezdxf` (Python).
- **Producto vendible:** Kit/Skill por especialidad (ej. *"Asistente de Planos Eléctricos / Incendio en AutoCAD"*) o setup productizado para estudios de ingeniería.

### 2. Estudios de Arquitectura y Constructoras (Cómputo Métrico y Control Municipal)
- **Software:** AutoCAD / Revit / SketchUp + Excel + PDFs de código de edificación.
- **Flujo actual doloroso:** Contar puertas, ventanas, m² de revoque/pisos bloque por bloque para presupuestar licitaciones, o revisar manualmente si un proyecto cumple retiros, ventilaciones, FOS/FOT del municipio.
- **Mini-solución con Claude:** Escanea el DWG/IFC/Revit, extrae cómputos exactos a una planilla de presupuesto en Excel y genera un informe de auditoría normativa contra el PDF del código municipal local.
- **Conexión técnica:** Revit/AutoCAD MCP, `ifcopenshell` / `ezdxf`, Python + `openpyxl`.

### 3. Carpintería Industrial, Muebles a Medida y Talleres de Corte CNC / Láser
- **Software:** AutoCAD / Rhino / SolidWorks / Fusion 360 + software de nesting/corte.
- **Flujo actual doloroso:** Un cliente pide un placard o cocina a medida por WhatsApp/medidas escritas; el dibujante tarda 2–4 horas en hacer el despiece de placas, asignar cantos, agujeros de bisagras, optimizar planchas y cotizar.
- **Mini-solución con Claude:** Entrada: medidas + tipo de mueble/materiales → Salida: archivos `.dxf` de despiece listos para CNC/corte láser + lista de herrajes + presupuesto en PDF/Excel.
- **Conexión técnica:** Generación paramétrica de `.dxf` (`ezdxf`) / OpenSCAD / API de Fusion 360 o Rhino Python.
- **Por qué vende muy bien:** Hay miles de carpinterías y talleres metalúrgicos en LATAM/España con cuello de botella en presupuestos y oficina técnica.

### 4. Agrimensores, Agro de Precisión, Inmobiliarias Rurales y Consultoras Ambientales
- **Software:** QGIS / AutoCAD Map / Google Earth + Excel.
- **Flujo actual doloroso:** Bajar capas catastrales, cruzarlas con índices de suelo/pendientes/cursos de agua, calcular hectáreas productivas reales y armar láminas presentables para clientes o organismos estatales.
- **Mini-solución con Claude:** Conecta Claude a QGIS/GeoPandas → "Cargá este padrón, cruzalo con la capa de suelos y cursos de agua, calculá hectáreas útiles por potrero y exportá el mapa con leyenda + resumen en PDF".
- **Conexión técnica:** QGIS MCP / PyQGIS / `geopandas` + generación de `.kml`/`.geojson`.

### 5. Estudios Contables y Administraciones PyME (LATAM / España)
- **Software:** Excel + PDFs bancarios/facturas + ERP contable local (Memory, Zeta, Tango, Siigo, Alegra, Holded, Xero).
- **Flujo actual doloroso:** Cada cierre de mes un auxiliar pasa 10–20 horas descargando extractos bancarios, MercadoPago, tarjetas y facturas en PDF con formatos distintos, conciliando a ojo en Excel y formateando columnas para que el sistema contable no tire error al importar.
- **Mini-solución con Claude:** Carpeta del cliente → Claude lee todos los PDFs/CSVs, concilia contra el mayor, lista las 12 diferencias/facturas faltantes en lenguaje claro y genera el archivo `.csv`/`.xml` exacto que importa su ERP local.
- **Conexión técnica:** Claude Code local + scripts Python (`pdfplumber`/`openpyxl`) + reglas por país/ERP.

### 6. Despachantes de Aduana, Comex y Freight Forwarders
- **Software:** Excel + PDFs de proveedores (Packing Lists, Invoices, Bill of Lading) + sistemas aduaneros.
- **Flujo actual doloroso:** Cada proveedor chino/europeo manda el *packing list* y factura en un formato distinto; el despachante transcribe ítems, pesos, bultos y códigos NCM/HS manualmente (y un error de tipeo cuesta multas y contenedores parados).
- **Mini-solución con Claude:** Arrastrás la carpeta del embarque → Claude extrae todos los ítems, valida consistencia entre Invoice / Packing List / BL (marca discrepancias de peso/cantidades/valores), sugiere partidas NCM y genera la planilla exacta para carga aduanera.
- **Conexión técnica:** Claude Code local + visión/OCR estructurado + validador determinista en Python.

### 7. Imprentas, Mayoristas y Diseñadores de Packaging (Catálogos y Etiquetas Masivas)
- **Software:** Adobe InDesign / Adobe Illustrator + Excel.
- **Flujo actual doloroso:** Un distribuidor o mayorista tiene 600 productos; cada cambio de precios o temporada un diseñador pasa 1 semana actualizando manualmente precios, códigos y fotos en InDesign, o adaptando 80 etiquetas de packaging a nuevos requisitos bromatológicos/idiomas en Illustrator.
- **Mini-solución con Claude:** Toma el Excel actualizado + carpeta de fotos → genera scripts ExtendScript/Data Merge que actualizan el documento nativo de InDesign/Illustrator manteniendo estilos, sangrados y tipografías.
- **Conexión técnica:** ExtendScript / UXP API de Adobe + generación/edición de `.svg`/`.idml` (IDML de InDesign es literalmente un ZIP de archivos XML!).

### 8. Editores de Video, Productoras y Canales de YouTube / Podcasts
- **Software:** Adobe Premiere Pro / DaVinci Resolve / After Effects.
- **Flujo actual doloroso:** Organizar 500 archivos crudos (`C0014.MP4`), sincronizar audios, cortar silencios/tomas malas, buscar los mejores 10 momentos de una entrevista de 2 horas y armar timelines en 16:9 y 9:16.
- **Mini-solución con Claude:** Renombra y clasifica material en disco, analiza transcripciones y genera directamente un archivo de proyecto/timeline editable (**FCPXML / EDL / DaVinci Python API**) con los cortes, marcadores de hooks y subtítulos ya puestos en el timeline nativo del editor.
- **Conexión técnica:** DaVinci Resolve Python API, Premiere ExtendScript, generación de `.fcpxml` / `.edl` + `ffmpeg`.

### 9. Estudios Jurídicos y Escribanías
- **Software:** Microsoft Word (`.docx`) + PDFs de expedientes, contratos y títulos.
- **Flujo actual doloroso:** Revisar contratos de alquiler/societarios/comerciales de 50 páginas buscando cláusulas riesgosas, o redactar escrituras/demandas transcribiendo datos de cédulas, padrones y certificados sin equivocarse en un número.
- **Mini-solución con Claude:** Compara el contrato recibido contra el *playbook* del estudio y entrega el **mismo `.docx` con *Track Changes* y comentarios nativos de Word** en cada cláusula desviada; o extrae datos de documentos escaneados y rellena plantillas notariales verificando consistencia.
- **Conexión técnica:** Manipulación directa de XML de `.docx` (`python-docx` / OOXML tracked changes) + Claude Code local (gran punto de venta: privacidad local).

### 10. Compras y Reposición en Distribuidoras, Farmacias y Comercios Medianos
- **Software:** Excel + POS/ERP + listas de precios de proveedores en PDF/WhatsApp/Excel.
- **Flujo actual doloroso:** Cada lunes llegan 15 listas de precios de droguerías o mayoristas en formatos horribles; el encargado de compras no llega a comparar SKU por SKU y termina comprando más caro o sufriendo quiebres de stock.
- **Mini-solución con Claude:** Normaliza todas las listas de proveedores en 1 minuto, detecta subas ocultas >X%, cruza contra el stock/rotación del POS y genera las órdenes de compra óptimas divididas por proveedor en Excel.
- **Conexión técnica:** Python (`pandas`/`openpyxl`) + matching difuso de SKUs asistido por Claude.

### 11. Clínicas Médicas, Odontología, Psicología y Fisioterapia
- **Software:** Grabaciones de consulta / PDFs de estudios + Word/PDF + planillas de obra social/mutualista.
- **Flujo actual doloroso:** El profesional pierde 1–2 horas por día escribiendo evoluciones, informes para seguros/obras sociales o armando planes de ejercicios/rehabilitación personalizados.
- **Mini-solución con Claude:** A partir de un audio de 60 segundos del profesional + estudios previos → genera el informe clínico formateado en la plantilla Word/PDF de la clínica y la rutina visual personalizada para el paciente.
- **Conexión técnica:** Whisper local + `python-docx` / HTML-to-PDF + plantillas específicas por especialidad.

### 12. Productores de Eventos, Sonido, Iluminación y Escenografía
- **Software:** AutoCAD / Vectorworks / SketchUp + Excel.
- **Flujo actual doloroso:** Cada evento corporativo o casamiento pide 4 revisiones del plano de mesas/escenario/barras según cantidad de invitados, aforo y salidas de emergencia, además de recalcular el *rider* de luces/sonido y presupuesto.
- **Mini-solución con Claude:** Recibe el plano base del salón + "220 personas, mesas redondas de 10, pista de 8x6m, escenario de 6x3m" → genera automáticamente el layout en AutoCAD/DXF con distancias reglamentarias y actualiza el Excel de mobiliario/catering.
- **Conexión técnica:** AutoCAD MCP / `ezdxf` + Excel.

### 13. Consultoras de Investigación de Mercado, RR.HH. y Analistas de Datos
- **Software:** Excel / SPSS / R + Microsoft PowerPoint (`.pptx`).
- **Flujo actual doloroso:** Después de correr una encuesta de 1.500 respuestas (clima laboral, satisfacción, mercado), un analista pasa 3 días limpiando respuestas abiertas, haciendo tablas cruzadas y pegando 40 gráficos a mano en PowerPoint.
- **Mini-solución con Claude:** Toma el CSV crudo de la encuesta → limpia, categoriza respuestas abiertas, corre cruces estadísticos y genera un **PowerPoint editable (`.pptx`)** con la plantilla corporativa, gráficos nativos y hallazgos clave listos para presentar.
- **Conexión técnica:** Python (`pandas`/`scipy`/`python-pptx`) orquestado por Claude Code.

### 14. Agencias de Turismo a Medida y Operadores Receptivos
- **Software:** Excel (tarifarios de hoteles/transfers en PDF) + Word/Canva + Google Maps.
- **Flujo actual doloroso:** Cotizar un viaje a medida de 12 días con 4 ciudades toma horas buscando tarifas por temporada en distintos PDFs de hoteles, armando márgenes y diseñando el itinerario lindo para el cliente.
- **Mini-solución con Claude:** Lee los tarifarios locales de la agencia + pedido del pasajero → calcula cotización en Excel con margen y genera itinerario visual en PDF + mapa interactivo `.kml` con todos los puntos del viaje.
- **Conexión técnica:** Base local de tarifarios + Claude Code + generación HTML→PDF y `.kml`.

### 15. Electrónica, Domótica e Integradores de Seguridad (CCTV / Alarmas / PCB)
- **Software:** AutoCAD (planos de cobertura de cámaras/sensores) o **KiCad** (archivos de texto plano `.kicad_sch`/`.kicad_pcb`) + hojas de datos PDF.
- **Flujo actual doloroso:** Revisar manualmente si la lista de materiales (BOM) coincide con pines/voltajes de datasheets de 100 páginas, o calcular ángulos de cobertura de cámaras y metraje de cableado sobre un plano arquitectónico.
- **Mini-solución con Claude:** Audita archivos de KiCad contra datasheets PDF buscando errores de pinout/alimentación, o calcula ubicación/cableado de cámaras y sensores sobre un `.dxf` generando presupuesto inmediato.
- **Conexión técnica:** KiCad (formato S-expression legible por texto!) / `ezdxf` + MCP/Python.

---

## Cómo cazar estas oportunidades sistemáticamente (sin adivinar)

Para elegir cuál atacar primero con tu compañero, usen estos **3 radares de campo**:

1. **El "Shadowing de 15 minutos" (tu red cercana):**
   Hablen con 10 conocidos de rubros aburridos (un contador, un arquitecto, un despachante, un dueño de imprenta, alguien de logística, un médico, un carpintero industrial) y hagan UNA sola pregunta:
   > *"Mostrame 10 minutos en tu pantalla cuál es la tarea más embolante que hacés todas las semanas adentro de tu programa principal."*
   Casi siempre vas a ver a alguien copiando datos entre 2 programas o haciendo 400 clics repetitivos.
2. **Espiar las tiendas de plugins viejos:**
   Entrar a **Autodesk App Store**, **Adobe Exchange**, **Microsoft AppSource** y **Shopify App Store** y ordenar por *Most Popular / Paid*. Lo que la gente ya paga ahí es una lista curada de dolores validados.
3. **Búsquedas quirúrgicas en foros de cada software:**
   En Reddit o grupos de Facebook del programa (ej. `r/AutoCAD`, `r/Revit`, `r/QGIS`, `r/InDesign`, `r/Accounting`, `r/excel`), buscar:
   - `"is there a LISP"` / `"is there a macro"` / `"is there a script"` / `"is there a plugin"`
   - `"how do you automate"` / `"takes me hours every week"`

---

## Matriz rápida para priorizar qué mini-solución armar primero

Antes de construir, puntuá cada idea del 1 al 5 en estos 5 criterios (buscá **≥ 20/25**):

| Criterio | Qué evaluar |
| :--- | :--- |
| **1. Frecuencia del dolor** | ¿Lo sufren todos los días o todas las semanas? (mejor que 1 vez al año). |
| **2. Horas ahorradas** | ¿Ahorra >5 horas/semana o evita errores caros (multas, planos mal cotizados)? |
| **3. Puerta técnica limpia** | ¿Existe MCP, API de scripting o formato abierto (DXF, DOCX, XLSX, IDML, FCPXML, KML)? |
| **4. Capacidad de pago** | ¿Lo paga una empresa o profesional que factura bien? (B2B paga mucho mejor que hobby). |
| **5. Replicabilidad** | ¿El 80% del skill sirve para 500 empresas iguales del mismo rubro, o es 100% artesanal cada vez? |

### Doble modelo de monetización para cada mini-solución
- **Versión Producto ($49 – $249 pago único o suscripción):** Skill + MCP/script + instalador guiado + video de 15 minutos (*escalable con Meta Ads usando un Loom de 20 segundos mostrando a Claude trabajando en vivo adentro de AutoCAD/Excel/InDesign/QGIS*).
- **Versión Setup Productizado ($1.000 – $5.000):** *"Te lo instalamos, lo conectamos a tus plantillas/normativas internas y capacitamos a tu equipo en 1 semana"* (ideal para estudios/pymes que no quieren tocar nada técnico).
