# Deep Dive de 3 Industrias: Plugins Viejos, Foros y Dolores Vivos (Base de Conocimiento)

> **Versión visual recomendada para leer:** abrir [`reportes/deep-dive-3-industrias.html`](../reportes/deep-dive-3-industrias.html) en el navegador.

## Resumen de Evidencia Real (2025–2026)

### 1. CAD / BIM — AutoCAD & Revit (Score: 22/25)
- **Marketplace:** Autodesk App Store.
- **Plugins reales y precios:** Ideate BIMLink/Explorer ($150–$500+/seat/año), KiwiCodes Bonus Tools (pago), Via BIM Tools MEP Level Mapper (pago), NonicaTab PRO (suscripción), DiRootsOne (pasó de gratis a freemium/pago por asiento, generando malestar y búsqueda de alternativas).
- **Dolores vivos comprobados (`r/AutoCAD`, `r/Revit`):**
  - Estandarizar capas de planos recibidos de terceros (agrimensores/arquitectos), renombrar bloques en masa, purgar *view templates*, extraer BOMs/cómputos a Excel y coordinar niveles MEP.
  - Muchos intentan pedir LISPs/pyRevit a ChatGPT a mano, pero el 90% de estudios no quiere debuggear código ni romper modelos.
- **Mini-solución defendible:** Asistente vertical MEP / Limpiador + Cómputo Automático a Excel con **Puente compilado local (AutoCAD/Revit) + Cerebro MCP Remoto con normativas locales**.
- **Funnel ideal:** Mini-VSL de 3–5 min mostrando demo real en vivo adentro de AutoCAD/Revit → licencia anual o setup productizado.

### 2. Diseño Editorial, Catálogos y Packaging — Adobe InDesign & Illustrator (Score: 24/25)
- **Marketplace:** Adobe Exchange + ecosistemas independientes (65bit, Meadows, Cacidi, Em Software, Esko).
- **Plugins reales y precios (hueco brutal):**
  - EasyCatalog (65bit): **$299 a $1.299+/licencia**.
  - DesignMerge Catalog: **$1.000+**.
  - Cacidi LiveMerge: **€300 a €900+**.
  - InCatalog/InData: **$300+**.
  - Esko / ManageArtworks (packaging y tablas regulatorias): miles de dólares/año Enterprise.
- **Dolores vivos comprobados (`r/indesign`, `r/AdobeIllustrator`):**
  - El **Data Merge nativo de InDesign se rompe** con textos de largo variable, tablas complejas o varios productos distintos por página.
  - Pymes, imprentas y distribuidores mayoristas quedan atrapados entre Data Merge (insuficiente) y EasyCatalog ($300–$1.300+, caro y complejo).
  - Piden constantemente scripts `.jsx` (ExtendScript) para limpiar tablas de Excel, encajar fotos en grillas y actualizar precios masivamente.
- **Mini-solución defendible:** *"Actualizador de Catálogos y Etiquetas con Claude + InDesign/Illustrator"* — lee Excel + fotos + `.idml`/plantilla nativa → genera/actualiza el catálogo nativo manteniendo estilos vía ExtendScript/`.idml` XML. Precio disruptivo ($29–$79/mes o setup $1.000).
- **Funnel ideal:** Quiz rápido (*"¿Cuántos productos tiene tu catálogo y cuántas horas tardás en actualizar precios?"*) → Mini-VSL con demo real de un Excel actualizando 200 páginas de InDesign en 30s.

### 3. Estudios Contables y Finanzas PyME — Excel + Extractos Bancarios PDF + ERPs (Score: 23/25)
- **Marketplace:** Microsoft AppSource + conversores especializados (DocuClipper, MoneyThumb, Autobankstatement).
- **Precios y quejas reales:**
  - Add-ins y SaaS cobran suscripciones caras con **límites por página/crédito** que explotan en cierres de mes; trials censuran filas o rompen columnas en saltos de página.
  - Excel nativo (`Get Data > From PDF`) falla con descripciones multi-línea, columnas débito/crédito juntas y PDFs escaneados.
- **Dolores vivos comprobados (`r/accounting`, `r/Bookkeeping`):**
  - **Privacidad extrema:** miedo real a subir extractos bancarios de clientes a la nube o ChatGPT público.
  - **Cero tolerancia a alucinaciones:** exigen prueba matemática determinista (**Saldo Inicial + Movimientos = Saldo Final** + columna *Running Balance* marcando la fila exacta del desvío).
  - **Falta el último paso:** los conversores tiran un CSV crudo, pero igual hay que conciliar con `XLOOKUP`/`SUMIFS` y formatear para el ERP contable local (Memory, Zeta, Tango, Siigo, Xero, QBO).
- **Mini-solución defendible:** *"Conciliador Bancario Local-First con Prueba Matemática + Exportador a ERP Local"* — parser determinista local (PII anonimizada), verificación matemática fila por fila + clasificación asistida por Claude + exportación exacta al ERP del país.
- **Funnel ideal:** Quiz/Calculadora de horas perdidas en cierres de mes (segmenta contador independiente vs. estudio contable) → Demo en vivo con prueba matemática.
